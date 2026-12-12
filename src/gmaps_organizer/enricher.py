"""Public Google Maps place metadata enricher (optional pipeline stage).

Uses Google Maps' undocumented `/maps/preview/place` endpoint with:
- Configurable language (`hl`) and region (`gl`) defaulting to neutral `en` / `US`
- Neutral coordinates (0.0, 0.0) when a place has no prior coordinates
- Strict HTTPS + Google host allowlist (never follows arbitrary hosts)
- Rate limiting, retries with exponential backoff, and resumable checkpoints
- Defensive parsing tolerant of missing or shifted array fields

Note: Undocumented endpoints may break or conflict with Google's Terms of Service.
Enrichment is strictly optional — the classifier works on titles alone without network calls.
"""

from __future__ import annotations

import json
import math
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from gmaps_organizer.importer import load_places_json, save_places_json
from gmaps_organizer.models import Place
from gmaps_organizer.text_norm import sanitize_untrusted_text

ALLOWED_GOOGLE_HOSTS: frozenset[str] = frozenset({"www.google.com", "maps.google.com"})
MAX_ENRICH_RESPONSE_BYTES: int = 5 * 1024 * 1024  # 5 MiB
ENRICH_DISCLOSURE_LINE: str = (
    "Notice: Sending place title, place ID (FTID), and coordinates (if present) to Google Maps "
    "for public metadata enrichment; personal notes and addresses are not sent."
)
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {value}")


def _has_backslash_or_control(url: str) -> bool:
    if "\\" in url:
        return True
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in url)


class _GoogleOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block redirects to non-HTTPS, non-Google hosts, userinfo, alt ports, or backslash URLs."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not isinstance(newurl, str) or not newurl or _has_backslash_or_control(newurl):
            raise ValueError(f"Refusing unsafe redirect URL: {newurl!r}")
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        validate_google_https_url(resolved)
        return super().redirect_request(req, fp, code, msg, headers, resolved)


def validate_google_https_url(url: str) -> str:
    """Validate that a URL is HTTPS on port 443, has no userinfo/backslashes, and targets Google Maps."""
    if not isinstance(url, str) or not url or _has_backslash_or_control(url):
        raise ValueError(f"Refusing URL with backslashes or control characters: {url!r}")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"Refusing non-HTTPS URL: {url}")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError(f"Refusing URL with userinfo: {url}")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Refusing URL with invalid port: {url}") from exc
    if port not in (None, 443):
        raise ValueError(f"Refusing non-443 port {port} in URL: {url}")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_GOOGLE_HOSTS:
        raise ValueError(f"Refusing non-Google host '{host}' in URL: {url}")
    return url


def _pb_escape(value: str) -> str:
    """Remove pb delimiters from untrusted strings before embedding in a pb query string."""
    return sanitize_untrusted_text(value, max_len=200).replace("!", " ").replace("\n", " ")


def build_preview_url(
    place: Place,
    lang: str = "en",
    region: str = "US",
) -> str:
    """Build a language/region-aware preview URL with neutral coordinates and no session IDs."""
    lat = (
        float(place.lat)
        if place.lat is not None
        and not isinstance(place.lat, bool)
        and math.isfinite(float(place.lat))
        and -90.0 <= float(place.lat) <= 90.0
        else 0.0
    )
    lng = (
        float(place.lng)
        if place.lng is not None
        and not isinstance(place.lng, bool)
        and math.isfinite(float(place.lng))
        and -180.0 <= float(place.lng) <= 180.0
        else 0.0
    )
    ftid = _pb_escape(place.ftid)
    title_pb = _pb_escape(place.title)

    # Minimal structural pb payload without hardcoded personal session/event IDs or city coords.
    pb = (
        f"!1m15!1s{ftid}!2s{title_pb}"
        f"!3m12!1m3!1d15000.0!2d{lng}!3d{lat}"
        "!2m3!1f0.0!2f0.0!3f0.0!3m2!1i1024!2i768!4f13.1"
        "!12m4!2m3!1i360!2i120!4i8"
        "!13m53!2m2!1i203!2i100!3m2!2i4!5b1!6m6!1m2!1i86!2i86!1m2!1i408!2i240"
        "!7m29!1m3!1e1!2b0!3e3!1m3!1e2!2b1!3e2!1m3!1e2!2b0!3e3!1m3!1e8!2b0!3e3"
        "!1m3!1e10!2b0!3e3!1m3!1e10!2b1!3e2!1m3!1e10!2b0!3e4!2b1!9b0"
        "!15m8!1m7!1m2!1m1!1e2!2m2!1i195!2i195!3i20"
        "!15m26!13m9!2b1!3b1!4b1!6i1!8b1!9b1!14b1!20b1!25b1"
        "!18m15!3b1!4b1!5b1!6b1!13b1!14b1!17b1!21b1!22b1!30b1!32b1!33m1!1b1!34b1!36e2"
        "!72m22!1m8!2b1!5b1!7b1!12m4!1b1!2b1!4m1!1e1!4b1"
        "!8m10!1m6!4m1!1e1!4m1!1e3!4m1!1e4"
        "!3sother_user_google_review_posts__and__hotel_and_vr_partner_review_posts"
        "!6m1!1e1!9b1"
    )

    params = urllib.parse.urlencode(
        {
            "authuser": "0",
            "hl": lang,
            "gl": region,
            "q": sanitize_untrusted_text(place.title, max_len=200),
            "pb": pb,
        },
        safe="!",
    )
    url = f"https://www.google.com/maps/preview/place?{params}"
    return validate_google_https_url(url)


def _safe_index(obj: Any, *indices: int) -> Any:
    cur = obj
    for idx in indices:
        if isinstance(cur, list) and 0 <= idx < len(cur):
            cur = cur[idx]
        else:
            return None
    return cur


def parse_preview_response(raw_text: str, fallback_title: str = "") -> dict[str, Any]:
    """Defensively parse Google's undocumented preview JSON array payload."""
    if len(raw_text) > MAX_ENRICH_RESPONSE_BYTES:
        raise ValueError("Enricher response exceeds 5 MiB limit")
    cleaned = raw_text.lstrip()
    if cleaned.startswith(")]}'"):
        cleaned = cleaned[4:].lstrip("\r\n")
    try:
        parsed = json.loads(cleaned, parse_constant=_reject_json_constant)
    except RecursionError as exc:
        raise ValueError("Enricher JSON nesting too deep") from exc
    place = _safe_index(parsed, 6)
    if not isinstance(place, list) or not place:
        raise ValueError("Empty or unrecognized place payload")

    fetched_name = sanitize_untrusted_text(_safe_index(place, 11) or fallback_title, max_len=300)

    raw_cats = _safe_index(place, 13)
    categories: list[str] = []
    if isinstance(raw_cats, list):
        categories = [
            sanitize_untrusted_text(c, max_len=120)
            for c in raw_cats
            if isinstance(c, str) and c.strip()
        ]

    neighborhood = sanitize_untrusted_text(_safe_index(place, 14), max_len=160) or None
    address = sanitize_untrusted_text(_safe_index(place, 18), max_len=400) or None

    lat: float | None = None
    lng: float | None = None
    raw_lat = _safe_index(place, 9, 2)
    raw_lng = _safe_index(place, 9, 3)
    try:
        if (
            raw_lat is not None
            and raw_lng is not None
            and not isinstance(raw_lat, bool)
            and not isinstance(raw_lng, bool)
        ):
            cand_lat = float(raw_lat)
            cand_lng = float(raw_lng)
            if (
                math.isfinite(cand_lat)
                and math.isfinite(cand_lng)
                and -90.0 <= cand_lat <= 90.0
                and -180.0 <= cand_lng <= 180.0
            ):
                lat, lng = cand_lat, cand_lng
    except (TypeError, ValueError):
        lat, lng = None, None

    price = sanitize_untrusted_text(_safe_index(place, 4, 2), max_len=40) or None
    rating: float | None = None
    review_count: int | None = None
    try:
        r_val = _safe_index(place, 4, 7)
        if r_val is not None and not isinstance(r_val, bool):
            cand_rating = float(r_val)
            if math.isfinite(cand_rating) and 0.0 <= cand_rating <= 5.0:
                rating = cand_rating
    except (TypeError, ValueError):
        rating = None
    try:
        rc_val = _safe_index(place, 4, 8)
        if rc_val is not None and not isinstance(rc_val, bool):
            rc_float = float(rc_val)
            if math.isfinite(rc_float) and rc_float >= 0:
                review_count = int(rc_float)
    except (TypeError, ValueError):
        review_count = None

    summary1 = sanitize_untrusted_text(_safe_index(place, 32, 0, 1), max_len=300) or None
    summary2 = sanitize_untrusted_text(_safe_index(place, 32, 1, 1), max_len=300) or None

    reviews: list[str] = []
    raw_reviews = _safe_index(place, 175, 9, 0, 0)
    if isinstance(raw_reviews, list):
        for r in raw_reviews:
            txt = _safe_index(r, 0, 2, 15, 0, 0)
            if isinstance(txt, str) and txt.strip():
                reviews.append(sanitize_untrusted_text(txt.replace("\n", " "), max_len=240))
            if len(reviews) >= 6:
                break

    return {
        "fetched_name": fetched_name,
        "categories": categories,
        "neighborhood": neighborhood,
        "address": address,
        "lat": lat,
        "lng": lng,
        "rating": rating,
        "review_count": review_count,
        "price": price,
        "summary1": summary1,
        "summary2": summary2,
        "reviews": reviews,
    }


class RateLimiter:
    """Thread-safe minimum-interval rate limiter."""

    def __init__(self, min_interval_seconds: float = 0.35) -> None:
        self._min_interval = max(0.0, float(min_interval_seconds))
        self._lock = threading.Lock()
        self._last_time = 0.0

    def wait(self) -> None:
        if self._min_interval <= 0:
            return
        with self._lock:
            now = time.monotonic()
            sleep_for = self._min_interval - (now - self._last_time)
            if sleep_for > 0:
                time.sleep(sleep_for)
            self._last_time = time.monotonic()


def default_http_fetch(url: str, lang: str, timeout: float) -> str:
    """Fetch a validated Google HTTPS URL using stdlib urllib with a 5 MiB response cap."""
    validate_google_https_url(url)
    opener = urllib.request.build_opener(_GoogleOnlyRedirectHandler())
    accept_lang = f"{lang},en;q=0.7" if lang.lower() != "en" else "en-US,en;q=0.9"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept-Language": accept_lang,
        },
    )
    with opener.open(req, timeout=timeout) as resp:
        status = getattr(resp, "status", 200)
        if status >= 400:
            raise urllib.error.HTTPError(url, status, f"HTTP {status}", resp.headers, None)
        content_len = resp.headers.get("Content-Length") if getattr(resp, "headers", None) else None
        if content_len is not None:
            try:
                if int(content_len) > MAX_ENRICH_RESPONSE_BYTES:
                    raise ValueError("Enricher response exceeds 5 MiB limit")
            except ValueError as exc:
                if "5 MiB" in str(exc):
                    raise
        raw_bytes = resp.read(MAX_ENRICH_RESPONSE_BYTES + 1)
        if len(raw_bytes) > MAX_ENRICH_RESPONSE_BYTES:
            raise ValueError("Enricher response exceeds 5 MiB limit")
        return raw_bytes.decode("utf-8", errors="ignore")


def enrich_place(
    place: Place,
    *,
    lang: str = "en",
    region: str = "US",
    timeout: float = 12.0,
    retries: int = 3,
    base_backoff: float = 0.8,
    rate_limiter: RateLimiter | None = None,
    fetcher: Callable[[str, str, float], str] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Place:
    """Enrich a single Place with retry/backoff, preserving user data on errors."""
    fetch = fetcher or default_http_fetch
    url = build_preview_url(place, lang=lang, region=region)
    last_error = ""

    for attempt in range(max(1, retries)):
        if rate_limiter is not None:
            rate_limiter.wait()
        try:
            raw = fetch(url, lang, timeout)
            meta = parse_preview_response(raw, fallback_title=place.title)
            place.fetched_name = meta["fetched_name"] or place.title
            place.categories = meta["categories"]
            if meta["neighborhood"]:
                place.neighborhood = meta["neighborhood"]
            if meta["address"]:
                place.address = meta["address"]
            if meta["lat"] is not None and meta["lng"] is not None:
                place.lat = meta["lat"]
                place.lng = meta["lng"]
            place.rating = meta["rating"]
            place.review_count = meta["review_count"]
            place.price = meta["price"]
            place.summary1 = meta["summary1"]
            place.summary2 = meta["summary2"]
            place.reviews = meta["reviews"]
            place.enrich_status = "ok"
            return place
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt + 1 < retries:
                jitter = random.uniform(0.0, 0.25 * base_backoff)
                sleep_fn(base_backoff * (2**attempt) + jitter)

    place.enrich_status = f"error: {sanitize_untrusted_text(last_error, max_len=200)}"
    if not place.fetched_name:
        place.fetched_name = place.title
    return place


def enrich_places(
    places: list[Place],
    *,
    lang: str = "en",
    region: str = "US",
    workers: int = 4,
    rate_limit: float = 0.35,
    timeout: float = 12.0,
    retries: int = 3,
    base_backoff: float = 0.8,
    checkpoint_path: str | Path | None = None,
    checkpoint_every: int = 25,
    force: bool = False,
    fetcher: Callable[[str, str, float], str] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    progress_callback: Callable[[int, int, int], None] | None = None,
) -> list[Place]:
    """Enrich a list of places with rate limiting and resumable checkpoint support."""
    # Merge previous checkpoint if resuming
    if checkpoint_path is not None and not force:
        cp = Path(checkpoint_path)
        if cp.exists():
            prev_places = load_places_json(cp)
            prev_by_key = {
                (p.ftid or p.url or p.title): p
                for p in prev_places
                if p.enrich_status == "ok"
            }
            for i, pl in enumerate(places):
                key = pl.ftid or pl.url or pl.title
                if pl.enrich_status != "ok" and key in prev_by_key:
                    cached = prev_by_key[key]
                    cached.index = pl.index
                    # Never lose an updated existing_note from input
                    if pl.existing_note:
                        cached.existing_note = pl.existing_note
                    places[i] = cached

    todo_indices = [
        i for i, p in enumerate(places) if force or p.enrich_status != "ok"
    ]
    total = len(places)
    done = total - len(todo_indices)
    ok_count = sum(1 for p in places if p.enrich_status == "ok")

    if not todo_indices:
        if checkpoint_path is not None:
            save_places_json(places, checkpoint_path)
        return places

    limiter = RateLimiter(rate_limit)
    completed_since_save = 0

    def _run_one(idx: int) -> tuple[int, Place]:
        updated = enrich_place(
            places[idx],
            lang=lang,
            region=region,
            timeout=timeout,
            retries=retries,
            base_backoff=base_backoff,
            rate_limiter=limiter,
            fetcher=fetcher,
            sleep_fn=sleep_fn,
        )
        return idx, updated

    max_workers = max(1, int(workers))
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(_run_one, idx): idx for idx in todo_indices}
        for fut in as_completed(futures):
            idx, updated = fut.result()
            places[idx] = updated
            done += 1
            if updated.enrich_status == "ok":
                ok_count += 1
            completed_since_save += 1
            if progress_callback is not None:
                progress_callback(done, total, ok_count)
            if (
                checkpoint_path is not None
                and checkpoint_every > 0
                and completed_since_save >= checkpoint_every
            ):
                save_places_json(places, checkpoint_path)
                completed_since_save = 0

    if checkpoint_path is not None:
        save_places_json(places, checkpoint_path)
    return places
