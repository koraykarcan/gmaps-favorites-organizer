"""Optional Google Maps list sync over a localhost Chrome CDP session.

Safety invariants:
1. Dry-run by default (`apply=False`). Writes require explicit `--apply`.
2. Connects only to localhost CDP endpoints (`127.0.0.1`, `localhost`, `::1`) with
   an explicit port, no userinfo, and a verified loopback `webSocketDebuggerUrl`.
3. Default Chrome profile directory lives outside the repository (user cache dir).
4. XSRF tokens are captured at runtime in memory only — NEVER written to disk or logged,
   and all query strings/tokens are redacted from error messages.
5. Destination list IDs come from user-provided config (never hardcoded).
6. Only exact `https://www.google.com/maps...` or `https://maps.google.com/maps...`
   tabs are selected, origin is re-checked before every request, and only the four
   endpoints `getlist`, `createitem`, `updateitem`, and `deleteitem` are allowed.
7. Existing non-empty live notes in destination lists are never overwritten unless
   identical; add + note update + post-update `getlist` verification MUST succeed
   (and live source notes must be present in destination) before any source removal.
8. Lists returning `>= limit` items are treated as possibly truncated; writes are refused.
9. Source list removal requires an explicit separate `--remove-from-source` flag.
10. Stops immediately on the first error.
11. Never changes list sharing/visibility settings (never makes lists public/shared).

IMPORTANT: Sync is optional and uses unofficial Google Maps endpoints that may change at any time or conflict with Google's Terms of Service.
"""

from __future__ import annotations

import base64
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from gmaps_organizer.models import Place

_LOCALHOST_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_GOOGLE_MAPS_TAB_HOSTS = frozenset({"www.google.com", "maps.google.com"})
_ALLOWED_ENTITYLIST_PATHS = frozenset(
    {
        "/maps/preview/entitylist/getlist",
        "/maps/preview/entitylist/createitem",
        "/maps/preview/entitylist/updateitem",
        "/maps/preview/entitylist/deleteitem",
    }
)
_LIST_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{6,128}$")
_LIST_TYPE_RE = re.compile(r"^[0-9]+[a-z][0-9]+$")
_FTID_RE = re.compile(r"^0x([0-9a-fA-F]+):0x([0-9a-fA-F]+)$")
_MAX_TOKEN_LEN = 512
_MAX_CDP_VERSION_BYTES = 1024 * 1024
_DEFAULT_GETLIST_LIMIT = 500
_TOKEN_REDACT_RE = re.compile(r"[A-Za-z0-9_\-]{12,}:\d{6,}")
_QUERY_REDACT_RE = re.compile(r"\?[^\s'\"`<>)]+")


class SyncError(RuntimeError):
    """Raised when sync encounters an error or safety violation (stops immediately)."""


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {value}")


def _has_control_or_backslash(value: str) -> bool:
    if "\\" in value:
        return True
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _redact_url(url: str) -> str:
    """Strip query strings, fragments, and userinfo from URLs before logging/errors."""
    if not isinstance(url, str):
        return "<invalid-url>"
    base = url.split("#", 1)[0]
    has_query = "?" in base
    base = base.split("?", 1)[0]
    if "://" in base:
        scheme, rest = base.split("://", 1)
        if "/" in rest:
            authority, path = rest.split("/", 1)
            path = "/" + path
        else:
            authority, path = rest, ""
        if "@" in authority:
            authority = "<redacted>@" + authority.rsplit("@", 1)[1]
        base = f"{scheme}://{authority}{path}"
    base = _TOKEN_REDACT_RE.sub("<redacted>", base)
    return f"{base}?<redacted>" if has_query else base


def _redact_error_text(text: str) -> str:
    """Redact query strings and token-like substrings from exception messages."""
    redacted = _QUERY_REDACT_RE.sub("?<redacted>", text)
    redacted = _TOKEN_REDACT_RE.sub("<redacted>", redacted)
    return redacted


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block all HTTP redirects when querying the local CDP /json/version endpoint."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SyncError("Redirects are not allowed on CDP /json/version endpoint.")


def validate_xsrf_token(token: str, *, label: str = "XSRF") -> str:
    """Validate an ephemeral runtime XSRF token without echoing its value in errors."""
    if not isinstance(token, str) or not token:
        raise SyncError(f"Missing runtime {label} token")
    if len(token) > _MAX_TOKEN_LEN:
        raise SyncError(f"Invalid runtime {label} token: exceeds maximum length")
    for ch in token:
        if ch in ("!", "&", "?", "#", "/", "\\") or ch.isspace() or ord(ch) < 32 or ord(ch) == 127:
            raise SyncError(f"Invalid runtime {label} token: contains disallowed characters")
    return token


def validate_list_type(list_type: str) -> str:
    """Validate a Google Maps entitylist type descriptor such as '2e1' or '2e2'."""
    if not isinstance(list_type, str) or not _LIST_TYPE_RE.match(list_type):
        raise SyncError(f"Invalid Google Maps list type format: {list_type!r}")
    return list_type


def validate_google_maps_tab_url(url: str) -> str:
    """Validate that a browser tab URL is strictly Google Maps HTTPS and return its origin."""
    if not isinstance(url, str) or not url or _has_control_or_backslash(url):
        raise SyncError("Refusing invalid browser tab URL")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise SyncError(f"Refusing non-HTTPS Google Maps tab URL: {_redact_url(url)}")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise SyncError(f"Refusing Google Maps tab URL with userinfo: {_redact_url(url)}")
    try:
        port = parsed.port
    except ValueError as exc:
        raise SyncError(f"Refusing Google Maps tab URL with invalid port: {_redact_url(url)}") from exc
    if port not in (None, 443):
        raise SyncError(f"Refusing Google Maps tab URL with non-443 port: {_redact_url(url)}")
    host = (parsed.hostname or "").lower()
    if host not in _GOOGLE_MAPS_TAB_HOSTS:
        raise SyncError(f"Refusing non-Google-Maps tab host '{host}': {_redact_url(url)}")
    if parsed.path != "/maps" and not parsed.path.startswith("/maps/"):
        raise SyncError(f"Refusing Google tab outside /maps path: {_redact_url(url)}")
    return f"https://{host}"


def validate_relative_sync_url(relative_url: str) -> str:
    """Allow ONLY the four entitylist read/write endpoints; never share/visibility endpoints."""
    if (
        not isinstance(relative_url, str)
        or not relative_url.startswith("/")
        or relative_url.startswith("//")
        or _has_control_or_backslash(relative_url)
    ):
        raise SyncError(f"Refusing disallowed relative sync URL: {_redact_url(str(relative_url))}")
    parts = urllib.parse.urlsplit(relative_url)
    if parts.scheme or parts.netloc or parts.fragment or not parts.query:
        raise SyncError(f"Refusing disallowed relative sync URL: {_redact_url(relative_url)}")
    if parts.path not in _ALLOWED_ENTITYLIST_PATHS:
        raise SyncError(f"Refusing disallowed sync endpoint: {_redact_url(relative_url)}")
    return relative_url


class RuntimeTokens:
    """In-memory-only container for runtime XSRF tokens.

    Redacts values in __repr__ and __str__ to prevent accidental logging.
    """

    __slots__ = ("_add", "_upd", "_delete")

    def __init__(self, *, add: str = "", upd: str = "", delete: str = "") -> None:
        self._add = validate_xsrf_token(add, label="add") if add else ""
        self._upd = validate_xsrf_token(upd, label="update") if upd else ""
        self._delete = validate_xsrf_token(delete, label="delete") if delete else ""

    @property
    def add(self) -> str:
        return self._add

    @property
    def upd(self) -> str:
        return self._upd

    @property
    def delete(self) -> str:
        return self._delete

    def __repr__(self) -> str:
        return (
            f"RuntimeTokens(add={'<set>' if self._add else '<unset>'}, "
            f"upd={'<set>' if self._upd else '<unset>'}, "
            f"delete={'<set>' if self._delete else '<unset>'})"
        )

    __str__ = __repr__


@dataclass
class SyncConfig:
    """User-supplied mapping of category IDs -> Google Maps list IDs."""

    list_ids: dict[str, str]
    source_list_id: str | None = None
    source_list_type: str = "2e2"  # Favorites default list type in Google Maps
    lang: str = "en"
    region: str = "US"

    def __post_init__(self) -> None:
        validated: dict[str, str] = {}
        for cat_id, lid in self.list_ids.items():
            lid_str = str(lid).strip()
            validate_list_id(lid_str)
            validated[str(cat_id)] = lid_str
        self.list_ids = validated
        if self.source_list_id is not None:
            src_str = str(self.source_list_id).strip()
            if src_str:
                validate_list_id(src_str)
                self.source_list_id = src_str
            else:
                self.source_list_id = None
        validate_list_type(self.source_list_type)

    @classmethod
    def from_file(cls, path: str | Path) -> SyncConfig:
        p = Path(path)
        try:
            raw = json.loads(p.read_text(encoding="utf-8"), parse_constant=_reject_json_constant)
        except (OSError, json.JSONDecodeError, RecursionError, ValueError) as exc:
            raise SyncError(f"Failed to read sync config '{p}': {exc}") from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("list_ids"), dict):
            raise SyncError("Sync config JSON must contain a 'list_ids' object mapping category_id -> list_id")
        list_ids: dict[str, str] = {}
        for cat_id, lid in raw["list_ids"].items():
            if not isinstance(lid, str):
                raise SyncError(f"List ID for category {cat_id!r} must be a string")
            lid_str = lid.strip()
            validate_list_id(lid_str)
            list_ids[str(cat_id)] = lid_str
        src_id = raw.get("source_list_id")
        if src_id is not None:
            if not isinstance(src_id, str):
                raise SyncError("'source_list_id' must be a string")
            src_id = src_id.strip()
            if src_id:
                validate_list_id(src_id)
            else:
                src_id = None
        src_type = raw.get("source_list_type", "2e2")
        if not isinstance(src_type, str):
            raise SyncError("'source_list_type' must be a string")
        validate_list_type(src_type)
        return cls(
            list_ids=list_ids,
            source_list_id=src_id,
            source_list_type=src_type,
            lang=str(raw.get("lang", "en")),
            region=str(raw.get("region", "US")),
        )


@dataclass
class SyncAction:
    kind: str  # "add", "update_note", "remove_from_source"
    place_title: str
    ftid: str
    target_list_id: str
    category_id: str
    source_list_id: str | None = None
    note: str = ""


@dataclass
class SyncReport:
    dry_run: bool
    planned: list[SyncAction] = field(default_factory=list)
    added: int = 0
    notes_updated: int = 0
    removed_from_source: int = 0
    skipped_no_ftid: int = 0
    skipped_unmapped_category: int = 0
    skipped_existing_note: int = 0
    skipped_source_note_unverified: int = 0
    skipped_duplicate_ftid: int = 0
    errors: list[str] = field(default_factory=list)


class SyncPageAdapter(Protocol):
    """Minimal browser-page interface so sync logic can be tested cleanly with fakes."""

    def fetch_text(self, relative_url: str) -> tuple[int, str]: ...

    def extract_candidate_tokens(self) -> list[str]: ...


def default_chrome_profile_dir() -> Path:
    """Return a dedicated Chrome profile directory OUTSIDE the repository."""
    xdg_cache = os.environ.get("XDG_CACHE_HOME")
    if xdg_cache:
        base = Path(xdg_cache)
    else:
        base = Path.home() / ".cache"
    return base / "gmaps-favorites-organizer" / "chrome-profile"


def verify_cdp_websocket_endpoint(
    cdp_url: str,
    *,
    timeout: float = 5.0,
    opener: Any = None,
) -> str:
    """Query local CDP /json/version (redirects disabled) and verify webSocketDebuggerUrl is loopback."""
    validate_cdp_url(cdp_url)
    parsed = urllib.parse.urlparse(cdp_url)
    if parsed.scheme == "ws":
        return cdp_url

    host = (parsed.hostname or "").lower()
    host_fmt = f"[{host}]" if ":" in host else host
    port = parsed.port
    version_url = f"http://{host_fmt}:{port}/json/version"

    http_opener = opener if opener is not None else urllib.request.build_opener(_NoRedirectHandler())
    req = urllib.request.Request(version_url, method="GET")
    try:
        with http_opener.open(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if status != 200:
                raise SyncError(f"CDP /json/version returned HTTP {status}")
            raw = resp.read(_MAX_CDP_VERSION_BYTES + 1)
            if len(raw) > _MAX_CDP_VERSION_BYTES:
                raise SyncError("CDP /json/version response exceeded 1 MiB limit")
    except SyncError:
        raise
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise SyncError(f"Failed to query CDP /json/version: {_redact_error_text(str(exc))}") from None

    try:
        payload = json.loads(raw.decode("utf-8", errors="replace"), parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise SyncError(f"Invalid JSON from CDP /json/version: {exc}") from None

    if not isinstance(payload, dict):
        raise SyncError("CDP /json/version response must be a JSON object")
    ws_url = payload.get("webSocketDebuggerUrl")
    if not isinstance(ws_url, str) or not ws_url:
        raise SyncError("CDP /json/version missing 'webSocketDebuggerUrl'")

    validate_cdp_url(ws_url)
    if urllib.parse.urlparse(ws_url).scheme != "ws":
        raise SyncError("CDP webSocketDebuggerUrl must use ws:// scheme")
    return ws_url


def validate_cdp_url(
    cdp_url: str,
    *,
    verify_version: bool = False,
    timeout: float = 5.0,
    opener: Any = None,
) -> str:
    """Ensure CDP endpoint is strictly localhost, without userinfo, with an explicit port."""
    if not isinstance(cdp_url, str) or not cdp_url or _has_control_or_backslash(cdp_url):
        raise SyncError("Invalid CDP URL")
    parsed = urllib.parse.urlparse(cdp_url)
    if parsed.scheme not in ("http", "ws"):
        raise SyncError(f"Unsupported CDP URL scheme: {_redact_url(cdp_url)}")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise SyncError(f"Refusing CDP URL with userinfo: {_redact_url(cdp_url)}")
    host = (parsed.hostname or "").lower()
    if host not in _LOCALHOST_HOSTS:
        raise SyncError(f"Refusing non-localhost CDP host '{host}'. Only localhost is allowed.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise SyncError(f"Invalid port in CDP URL: {_redact_url(cdp_url)}") from exc
    if port is None or not (1 <= port <= 65535):
        raise SyncError(
            f"CDP URL must include an explicit port (e.g. http://127.0.0.1:9222): {_redact_url(cdp_url)}"
        )
    if verify_version:
        return verify_cdp_websocket_endpoint(cdp_url, timeout=timeout, opener=opener)
    return cdp_url


def validate_list_id(list_id: str) -> str:
    if not isinstance(list_id, str) or not _LIST_ID_RE.match(list_id):
        raise SyncError(f"Invalid Google Maps list ID format: {list_id!r}")
    return list_id


def parse_ftid_ints(ftid: str) -> tuple[int, int]:
    """Parse hex FTID ('0x...:0x...') into the two 64-bit unsigned integers used by entitylist."""
    m = _FTID_RE.match(ftid.strip())
    if not m:
        raise SyncError(f"Invalid FTID format: {ftid!r}")
    return int(m.group(1), 16) % (1 << 64), int(m.group(2), 16) % (1 << 64)


def b64u(text: str) -> str:
    """URL-safe base64 without padding."""
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def _safe_coord(val: float | None, low: float, high: float) -> float:
    if val is None or isinstance(val, bool):
        return 0.0
    try:
        num = float(val)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(num) or not (low <= num <= high):
        return 0.0
    return num


def build_getlist_url(
    list_id: str,
    *,
    list_type: str = "2e1",
    lang: str = "en",
    region: str = "US",
    limit: int = _DEFAULT_GETLIST_LIMIT,
) -> str:
    validate_list_id(list_id)
    validate_list_type(list_type)
    limit_int = int(limit)
    if limit_int <= 0:
        raise SyncError(f"Invalid getlist limit: {limit}")
    params = urllib.parse.urlencode(
        {
            "authuser": "0",
            "hl": lang,
            "gl": region,
            "pb": f"!1m6!1s{list_id}!{list_type}!3m1!1e1!4e1!5e1!2e2!3e3!4i{limit_int}!8i3!16b1",
        },
        safe="!",
    )
    return f"/maps/preview/entitylist/getlist?{params}"


def build_add_url(
    list_id: str,
    place: Place,
    xsrf_add: str,
    *,
    lang: str = "en",
    region: str = "US",
) -> str:
    validate_list_id(list_id)
    validate_xsrf_token(xsrf_add, label="add")
    y1, y2 = parse_ftid_ints(place.ftid)
    lat = _safe_coord(place.lat, -90.0, 90.0)
    lng = _safe_coord(place.lng, -180.0, 180.0)
    pb = (
        f"!1m4!1s{list_id}!2e1!3m1!1e1"
        f"!2m14!2m6!6m2!3d{lat}!4d{lng}!7m2!1y{y1}!2y{y2}"
        f"!3z{b64u(place.title)}!9m5!1m1!1e1!2m2!1y{y1}!2y{y2}"
        f"!4s{xsrf_add}"
    )
    params = urllib.parse.urlencode({"authuser": "0", "hl": lang, "gl": region, "pb": pb}, safe="!")
    return f"/maps/preview/entitylist/createitem?{params}"


def build_update_note_url(
    list_id: str,
    place: Place,
    note: str,
    xsrf_upd: str,
    *,
    lang: str = "en",
    region: str = "US",
) -> str:
    validate_list_id(list_id)
    validate_xsrf_token(xsrf_upd, label="update")
    y1, y2 = parse_ftid_ints(place.ftid)
    pb = (
        f"!1m4!1s{list_id}!2e1!3m1!1e1"
        f"!2m7!1m5!1m1!1e1!2m2!1y{y1}!2y{y2}!2z{b64u(note)}"
        f"!4s{xsrf_upd}"
    )
    params = urllib.parse.urlencode({"authuser": "0", "hl": lang, "gl": region, "pb": pb}, safe="!")
    return f"/maps/preview/entitylist/updateitem?{params}"


def build_delete_url(
    list_id: str,
    place: Place,
    xsrf_del: str,
    *,
    list_type: str = "2e2",
    lang: str = "en",
    region: str = "US",
) -> str:
    validate_list_id(list_id)
    validate_list_type(list_type)
    validate_xsrf_token(xsrf_del, label="delete")
    y1, y2 = parse_ftid_ints(place.ftid)
    lat = _safe_coord(place.lat, -90.0, 90.0)
    lng = _safe_coord(place.lng, -180.0, 180.0)
    pb = (
        f"!1m4!1s{list_id}!{list_type}!3m1!1e1"
        f"!2m14!2m6!6m2!3d{lat}!4d{lng}!7m2!1y{y1}!2y{y2}"
        f"!3z{b64u(place.title)}!9m5!1m1!1e1!2m2!1y{y1}!2y{y2}"
        f"!4s{xsrf_del}"
    )
    params = urllib.parse.urlencode({"authuser": "0", "hl": lang, "gl": region, "pb": pb}, safe="!")
    return f"/maps/preview/entitylist/deleteitem?{params}"


def _check_mutation_response(status: int, body: str) -> bool:
    """Validate that an entitylist mutation response succeeded (HTTP 200 + non-empty/non-null payload)."""
    if status != 200:
        return False
    cleaned = body.strip()
    if len(cleaned) <= 12:
        return False
    if cleaned.startswith(")]}'"):
        cleaned = cleaned[4:].lstrip("\r\n")
    try:
        parsed = json.loads(cleaned, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, RecursionError, ValueError):
        return False
    if parsed is None or parsed == [] or parsed == {}:
        return False
    if isinstance(parsed, list) and all(item is None for item in parsed):
        return False
    return True


def parse_getlist_response(raw_text: str) -> tuple[dict[tuple[int, int], dict[str, Any]], int]:
    """Parse `entitylist/getlist` payload into ((y1, y2) -> {title, note}, raw_item_count)."""
    cleaned = raw_text.lstrip()
    if cleaned.startswith(")]}'"):
        cleaned = cleaned[4:].lstrip("\r\n")
    try:
        data = json.loads(cleaned, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise SyncError(f"Failed to parse getlist response JSON: {exc}") from None
    items = (
        data[0][8]
        if isinstance(data, list)
        and data
        and isinstance(data[0], list)
        and len(data[0]) > 8
        and isinstance(data[0][8], list)
        else []
    )
    out: dict[tuple[int, int], dict[str, Any]] = {}
    for it in items:
        try:
            title = str(it[2]) if len(it) > 2 and it[2] is not None else ""
            note = str(it[3]) if len(it) > 3 and it[3] is not None else ""
            y1_s, y2_s = it[1][6]
            key = (int(y1_s) % (1 << 64), int(y2_s) % (1 << 64))
            out[key] = {"title": title, "note": note}
        except Exception:
            continue
    return out, len(items)


def parse_getlist_items(raw_text: str) -> dict[tuple[int, int], dict[str, Any]]:
    """Parse `entitylist/getlist` payload into a map of (y1, y2) -> {title, note}."""
    items, _ = parse_getlist_response(raw_text)
    return items


def _fetch_list_state_with_count(
    adapter: SyncPageAdapter,
    list_id: str,
    *,
    list_type: str = "2e1",
    lang: str = "en",
    region: str = "US",
    limit: int = _DEFAULT_GETLIST_LIMIT,
) -> tuple[dict[tuple[int, int], dict[str, Any]], int]:
    url = build_getlist_url(list_id, list_type=list_type, lang=lang, region=region, limit=limit)
    status, text = adapter.fetch_text(url)
    if status != 200:
        raise SyncError(f"Failed to read list {list_id}: HTTP {status}")
    return parse_getlist_response(text)


def fetch_list_state(
    adapter: SyncPageAdapter,
    list_id: str,
    *,
    list_type: str = "2e1",
    lang: str = "en",
    region: str = "US",
    limit: int = _DEFAULT_GETLIST_LIMIT,
    refuse_if_truncated: bool = False,
) -> dict[tuple[int, int], dict[str, Any]]:
    items, raw_count = _fetch_list_state_with_count(
        adapter,
        list_id,
        list_type=list_type,
        lang=lang,
        region=region,
        limit=limit,
    )
    if refuse_if_truncated and (raw_count >= limit or len(items) >= limit):
        raise SyncError(
            f"List {list_id} returned {max(raw_count, len(items))} items (limit={limit}); "
            "list may be truncated, refusing to write."
        )
    return items


@dataclass
class _PlanDetails:
    actions: list[SyncAction]
    skipped_no_ftid: int = 0
    skipped_unmapped: int = 0
    skipped_existing_note: int = 0
    skipped_source_note_unverified: int = 0
    skipped_duplicate_ftid: int = 0
    place_by_key: dict[tuple[int, int], Place] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _plan_sync_detailed(
    places: list[Place],
    config: SyncConfig,
    live_lists: dict[str, dict[tuple[int, int], dict[str, Any]]],
    *,
    remove_from_source: bool = False,
) -> _PlanDetails:
    """Compute deterministic sync actions with duplicate-FTID and live-note protections."""
    details = _PlanDetails(actions=[])

    # Group places by canonical (y1, y2) key to handle duplicate FTIDs safely.
    grouped: dict[tuple[int, int], list[Place]] = {}
    ordered_keys: list[tuple[int, int]] = []
    for pl in places:
        if not pl.ftid or not _FTID_RE.match(pl.ftid.strip()):
            details.skipped_no_ftid += 1
            continue
        key = parse_ftid_ints(pl.ftid)
        if key not in grouped:
            grouped[key] = []
            ordered_keys.append(key)
        grouped[key].append(pl)

    deduped: list[tuple[tuple[int, int], Place]] = []
    for key in ordered_keys:
        group = grouped[key]
        if len(group) == 1:
            deduped.append((key, group[0]))
            continue
        # Check whether duplicate entries conflict in target list or final note.
        targets = {config.list_ids.get(p.category_id) for p in group}
        notes = {p.final_note.strip() for p in group}
        if len(targets) > 1 or len(notes) > 1:
            details.skipped_duplicate_ftid += len(group)
            details.warnings.append(
                f"Skipped conflicting duplicate FTID {group[0].ftid!r} ({len(group)} entries with different categories/notes)"
            )
            continue
        # Exact duplicates: process once and skip redundant copies.
        details.skipped_duplicate_ftid += len(group) - 1
        deduped.append((key, group[0]))

    source_items = live_lists.get(config.source_list_id, {}) if config.source_list_id else {}

    for key, pl in deduped:
        target_lid = config.list_ids.get(pl.category_id)
        if not target_lid:
            details.skipped_unmapped += 1
            continue

        details.place_by_key[key] = pl
        target_items = live_lists.get(target_lid, {})
        in_target = key in target_items
        desired_note = pl.final_note.strip()

        if not in_target:
            details.actions.append(
                SyncAction(
                    kind="add",
                    place_title=pl.title,
                    ftid=pl.ftid,
                    target_list_id=target_lid,
                    category_id=pl.category_id,
                    note=pl.final_note,
                )
            )
            if desired_note:
                details.actions.append(
                    SyncAction(
                        kind="update_note",
                        place_title=pl.title,
                        ftid=pl.ftid,
                        target_list_id=target_lid,
                        category_id=pl.category_id,
                        note=pl.final_note,
                    )
                )
                expected_dest_note = desired_note
            else:
                expected_dest_note = ""
        else:
            existing_live_note = str(target_items[key].get("note", "")).strip()
            if existing_live_note:
                # Never overwrite a non-empty live note in destination unless identical.
                if desired_note and desired_note != existing_live_note:
                    details.skipped_existing_note += 1
                expected_dest_note = existing_live_note
            else:
                if desired_note:
                    details.actions.append(
                        SyncAction(
                            kind="update_note",
                            place_title=pl.title,
                            ftid=pl.ftid,
                            target_list_id=target_lid,
                            category_id=pl.category_id,
                            note=pl.final_note,
                        )
                    )
                    expected_dest_note = desired_note
                else:
                    expected_dest_note = ""

        if (
            remove_from_source
            and config.source_list_id
            and config.source_list_id != target_lid
            and key in source_items
        ):
            source_live_note = str(source_items[key].get("note", "")).strip()
            if source_live_note and expected_dest_note != source_live_note:
                # Live source item has a note that will not be present in destination: do not remove.
                details.skipped_source_note_unverified += 1
            else:
                details.actions.append(
                    SyncAction(
                        kind="remove_from_source",
                        place_title=pl.title,
                        ftid=pl.ftid,
                        target_list_id=target_lid,
                        category_id=pl.category_id,
                        source_list_id=config.source_list_id,
                    )
                )

    return details


def plan_sync(
    places: list[Place],
    config: SyncConfig,
    live_lists: dict[str, dict[tuple[int, int], dict[str, Any]]],
    *,
    remove_from_source: bool = False,
) -> tuple[list[SyncAction], int, int]:
    """Compute deterministic sync actions without performing any writes."""
    details = _plan_sync_detailed(places, config, live_lists, remove_from_source=remove_from_source)
    return details.actions, details.skipped_no_ftid, details.skipped_unmapped


def execute_sync(
    places: list[Place],
    config: SyncConfig,
    adapter: SyncPageAdapter,
    *,
    tokens: RuntimeTokens | None = None,
    apply: bool = False,
    remove_from_source: bool = False,
    delay_seconds: float = 0.8,
    sleep_fn=time.sleep,
    limit: int = _DEFAULT_GETLIST_LIMIT,
) -> SyncReport:
    """Plan and optionally apply Google Maps list synchronization.

    - Dry-run by default (`apply=False`).
    - Refuses to write if any read list returns >= `limit` items (possible truncation).
    - Never overwrites a non-empty live note in the destination list.
    - Verifies each add and note update via `getlist` BEFORE removing from `source_list_id`.
    - Refuses to remove a source item whose live note is not present in the destination.
    - Stops immediately on the first HTTP, payload, or verification error.
    - Never writes tokens to disk or logs them, and never changes list sharing settings.
    """
    live_lists: dict[str, dict[tuple[int, int], dict[str, Any]]] = {}
    truncated_errors: list[str] = []

    for lid in sorted(set(config.list_ids.values())):
        items, raw_count = _fetch_list_state_with_count(
            adapter, lid, list_type="2e1", lang=config.lang, region=config.region, limit=limit
        )
        live_lists[lid] = items
        if raw_count >= limit or len(items) >= limit:
            truncated_errors.append(
                f"List {lid} returned {max(raw_count, len(items))} items (limit={limit}); "
                "list may be truncated, refusing to write."
            )

    if config.source_list_id:
        items, raw_count = _fetch_list_state_with_count(
            adapter,
            config.source_list_id,
            list_type=config.source_list_type,
            lang=config.lang,
            region=config.region,
            limit=limit,
        )
        live_lists[config.source_list_id] = items
        if raw_count >= limit or len(items) >= limit:
            truncated_errors.append(
                f"Source list {config.source_list_id} returned {max(raw_count, len(items))} items "
                f"(limit={limit}); list may be truncated, refusing to write."
            )

    if apply and truncated_errors:
        raise SyncError(truncated_errors[0])

    details = _plan_sync_detailed(places, config, live_lists, remove_from_source=remove_from_source)
    report = SyncReport(
        dry_run=not apply,
        planned=details.actions,
        skipped_no_ftid=details.skipped_no_ftid,
        skipped_unmapped_category=details.skipped_unmapped,
        skipped_existing_note=details.skipped_existing_note,
        skipped_source_note_unverified=details.skipped_source_note_unverified,
        skipped_duplicate_ftid=details.skipped_duplicate_ftid,
        errors=list(truncated_errors) + list(details.warnings),
    )
    if not apply:
        return report

    if tokens is None:
        raise SyncError("Runtime tokens are required when --apply is set.")

    verified_target_notes: dict[tuple[str, tuple[int, int]], str] = {}
    for lid, items in live_lists.items():
        for key, entry in items.items():
            verified_target_notes[(lid, key)] = str(entry.get("note", ""))

    source_items = live_lists.get(config.source_list_id, {}) if config.source_list_id else {}

    for act in details.actions:
        key = parse_ftid_ints(act.ftid)
        pl = details.place_by_key[key]

        if act.kind == "add":
            url = build_add_url(act.target_list_id, pl, tokens.add, lang=config.lang, region=config.region)
            status, body = adapter.fetch_text(url)
            if not _check_mutation_response(status, body):
                msg = f"Add failed for '{pl.title}' into list {act.target_list_id} (HTTP {status})"
                report.errors.append(msg)
                raise SyncError(msg)

            # Verify destination actually contains the item before allowing any subsequent write/removal.
            refreshed = fetch_list_state(
                adapter,
                act.target_list_id,
                list_type="2e1",
                lang=config.lang,
                region=config.region,
                limit=limit,
                refuse_if_truncated=True,
            )
            if key not in refreshed:
                msg = f"Verification failed: '{pl.title}' not found in list {act.target_list_id} after add"
                report.errors.append(msg)
                raise SyncError(msg)
            verified_target_notes[(act.target_list_id, key)] = str(refreshed[key].get("note", ""))
            report.added += 1

        elif act.kind == "update_note":
            current_live_note = verified_target_notes.get((act.target_list_id, key), "").strip()
            if current_live_note:
                if current_live_note != act.note.strip():
                    report.skipped_existing_note += 1
                continue

            url = build_update_note_url(
                act.target_list_id, pl, act.note, tokens.upd, lang=config.lang, region=config.region
            )
            status, body = adapter.fetch_text(url)
            if not _check_mutation_response(status, body):
                msg = f"Note update failed for '{pl.title}' in list {act.target_list_id} (HTTP {status})"
                report.errors.append(msg)
                raise SyncError(msg)

            # Verify with getlist AFTER the note update that both the place and expected note are present.
            refreshed = fetch_list_state(
                adapter,
                act.target_list_id,
                list_type="2e1",
                lang=config.lang,
                region=config.region,
                limit=limit,
                refuse_if_truncated=True,
            )
            if key not in refreshed:
                msg = (
                    f"Verification failed: '{pl.title}' missing from list {act.target_list_id} after note update"
                )
                report.errors.append(msg)
                raise SyncError(msg)
            saved_note = str(refreshed[key].get("note", ""))
            if saved_note.strip() != act.note.strip():
                msg = (
                    f"Verification failed: note for '{pl.title}' in list {act.target_list_id} "
                    "did not match expected note after update"
                )
                report.errors.append(msg)
                raise SyncError(msg)
            verified_target_notes[(act.target_list_id, key)] = saved_note
            report.notes_updated += 1

        elif act.kind == "remove_from_source":
            if not remove_from_source:
                continue
            if (act.target_list_id, key) not in verified_target_notes:
                msg = (
                    f"Safety stop: refusing to remove '{pl.title}' before verifying it exists in "
                    f"{act.target_list_id}"
                )
                report.errors.append(msg)
                raise SyncError(msg)
            assert act.source_list_id is not None

            source_live_note = str(source_items.get(key, {}).get("note", "")).strip()
            dest_live_note = verified_target_notes[(act.target_list_id, key)].strip()
            if source_live_note and dest_live_note != source_live_note:
                report.skipped_source_note_unverified += 1
                continue

            url = build_delete_url(
                act.source_list_id,
                pl,
                tokens.delete,
                list_type=config.source_list_type,
                lang=config.lang,
                region=config.region,
            )
            status, body = adapter.fetch_text(url)
            if not _check_mutation_response(status, body):
                msg = f"Source removal failed for '{pl.title}' from list {act.source_list_id} (HTTP {status})"
                report.errors.append(msg)
                raise SyncError(msg)
            report.removed_from_source += 1

        if delay_seconds > 0:
            sleep_fn(delay_seconds)

    return report


class PlaywrightCDPAdapter:
    """Optional Playwright CDP adapter (requires `pip install gmaps-favorites-organizer[sync]`).

    Uses unofficial Google Maps endpoints; dry-run preview is the default and `--apply` writes.
    """

    def __init__(self, cdp_url: str = "http://127.0.0.1:9222") -> None:
        self.cdp_url = validate_cdp_url(cdp_url)
        self._pw: Any = None
        self._browser: Any = None
        self._page: Any = None

    def __enter__(self) -> PlaywrightCDPAdapter:
        try:
            from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
        except ImportError as exc:
            raise SyncError(
                "Playwright is not installed. Install optional sync extra: "
                "pip install 'gmaps-favorites-organizer[sync]'"
            ) from exc

        ws_url = validate_cdp_url(self.cdp_url, verify_version=True)
        try:
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.connect_over_cdp(ws_url)
            if not self._browser.contexts:
                raise SyncError("No browser context found on CDP endpoint.")
            matching_pages = []
            for pg in self._browser.contexts[0].pages:
                try:
                    validate_google_maps_tab_url(pg.url)
                    matching_pages.append(pg)
                except SyncError:
                    continue
            if not matching_pages:
                raise SyncError(
                    "No open Google Maps tab found in Chrome. Open https://www.google.com/maps first."
                )
            self._page = matching_pages[0]
            return self
        except SyncError:
            self._cleanup()
            raise
        except Exception as exc:
            self._cleanup()
            raise SyncError(f"CDP browser connection error: {_redact_error_text(str(exc))}") from None

    def _cleanup(self) -> None:
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None
        self._browser = None
        self._page = None

    def __exit__(self, exc_type, exc, tb) -> None:
        self._cleanup()

    def fetch_text(self, relative_url: str) -> tuple[int, str]:
        if self._page is None:
            raise SyncError("CDP page not connected")
        validated_rel = validate_relative_sync_url(relative_url)
        origin = validate_google_maps_tab_url(getattr(self._page, "url", ""))
        abs_url = f"{origin}{validated_rel}"
        try:
            result = self._page.evaluate(
                """async ([absUrl, expectedOrigin]) => {
                    if (window.location.origin !== expectedOrigin) {
                        throw new Error("Origin changed before sync request");
                    }
                    const r = await fetch(absUrl, { credentials: "include", redirect: "error" });
                    const text = await r.text();
                    return { status: r.status, text };
                }""",
                [abs_url, origin],
            )
            return int(result["status"]), str(result["text"])
        except SyncError:
            raise
        except Exception as exc:
            raise SyncError(f"Browser sync request failed: {_redact_error_text(str(exc))}") from None

    def extract_candidate_tokens(self) -> list[str]:
        """Read ephemeral XSRF tokens from the live Maps page into memory (never written to disk)."""
        if self._page is None:
            raise SyncError("CDP page not connected")
        origin = validate_google_maps_tab_url(getattr(self._page, "url", ""))
        try:
            tokens = self._page.evaluate(
                """(expectedOrigin) => {
                    if (window.location.origin !== expectedOrigin) {
                        throw new Error("Origin changed before token extraction");
                    }
                    const str = JSON.stringify(window.APP_OPTIONS || {});
                    const matches = str.match(/[A-Za-z0-9_\\-]{20,}:\\d{10,}/g) || [];
                    return Array.from(new Set(matches));
                }""",
                origin,
            )
        except SyncError:
            raise
        except Exception as exc:
            raise SyncError(f"Browser token extraction failed: {_redact_error_text(str(exc))}") from None

        valid: list[str] = []
        for raw_tok in tokens or []:
            tok_str = str(raw_tok)
            try:
                valid.append(validate_xsrf_token(tok_str, label="candidate"))
            except SyncError:
                continue
        return valid
