"""Tests for the optional Google Maps preview enricher (mocked HTTP only)."""

from __future__ import annotations

import io
import json
import urllib.request
from pathlib import Path

import pytest

from gmaps_organizer.enricher import (
    MAX_ENRICH_RESPONSE_BYTES,
    _GoogleOnlyRedirectHandler,
    build_preview_url,
    default_http_fetch,
    enrich_place,
    enrich_places,
    parse_preview_response,
    validate_google_https_url,
)
from gmaps_organizer.importer import save_places_json
from gmaps_organizer.models import Place


def _make_fake_preview_payload(
    *,
    name: str = "Harbor Ramen",
    categories: list[str] | None = None,
    neighborhood: str = "Shibuya",
    address: str = "1-2-3 Example St, Tokyo",
    lat: float = 35.6595,
    lng: float = 139.7004,
    rating: float = 4.7,
    review_count: int = 412,
    price: str = "$$",
    summary1: str = "Rich tonkotsu broth and handmade noodles",
    reviews: list[str] | None = None,
) -> str:
    place_arr: list = [None] * 180
    place_arr[4] = [None, None, price, None, None, None, None, rating, review_count]
    place_arr[9] = [None, None, lat, lng]
    place_arr[11] = name
    place_arr[13] = categories if categories is not None else ["Ramen restaurant"]
    place_arr[14] = neighborhood
    place_arr[18] = address
    place_arr[32] = [[None, summary1], [None, "Counter seating"]]

    if reviews:
        rev_entries = []
        for txt in reviews:
            inner = [None] * 16
            inner[15] = [[txt]]
            rev_entries.append([[None, None, inner]])
        place_arr[175] = [None] * 10
        place_arr[175][9] = [[rev_entries]]

    outer: list = [None] * 7
    outer[6] = place_arr
    return ")]}'\n" + json.dumps(outer)


def test_build_preview_url_uses_requested_lang_region_and_neutral_coords() -> None:
    pl = Place(index=1, title="Bistro Lumière", ftid="0x111:0x222")
    url = build_preview_url(pl, lang="fr", region="FR")
    assert url.startswith("https://www.google.com/maps/preview/place?")
    assert "hl=fr" in url
    assert "gl=FR" in url
    # Must NEVER contain Istanbul fallback coordinates
    assert "!2d28.9!3d41.0" not in url
    assert "!2d0.0!3d0.0" in url


def test_validate_google_https_url_blocks_non_https_and_non_google() -> None:
    assert validate_google_https_url("https://www.google.com/maps/preview/place?q=test")
    assert validate_google_https_url("https://maps.google.com/?q=test")
    with pytest.raises(ValueError):
        validate_google_https_url("http://www.google.com/maps/preview/place?q=test")
    with pytest.raises(ValueError):
        validate_google_https_url("https://evil.example.com/maps/preview/place")
    with pytest.raises(ValueError):
        validate_google_https_url("https://google.com.evil.example/maps")


def test_parse_preview_response_tolerant_of_missing_fields() -> None:
    # Minimal short array with only name and categories
    place_arr: list = [None] * 14
    place_arr[11] = "Minimal Place"
    place_arr[13] = ["Cafe"]
    raw = ")]}'\n" + json.dumps([None, None, None, None, None, None, place_arr])
    meta = parse_preview_response(raw)
    assert meta["fetched_name"] == "Minimal Place"
    assert meta["categories"] == ["Cafe"]
    assert meta["lat"] is None
    assert meta["reviews"] == []


def test_enrich_place_retries_with_backoff_and_succeeds() -> None:
    calls = {"n": 0}
    sleeps: list[float] = []

    def flaky_fetcher(url: str, lang: str, timeout: float) -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise TimeoutError("transient timeout")
        return _make_fake_preview_payload(reviews=["Best ramen in town!"])

    pl = Place(index=1, title="Harbor Ramen", ftid="0x1:0x2")
    enriched = enrich_place(
        pl,
        lang="en",
        region="US",
        retries=3,
        base_backoff=0.1,
        fetcher=flaky_fetcher,
        sleep_fn=sleeps.append,
    )
    assert enriched.enrich_status == "ok"
    assert calls["n"] == 3
    assert len(sleeps) == 2
    assert enriched.rating == 4.7
    assert enriched.reviews == ["Best ramen in town!"]


def test_enrich_places_resumes_from_checkpoint(tmp_path: Path) -> None:
    checkpoint = tmp_path / "enriched.json"
    already_ok = Place(
        index=1,
        title="Cached Place",
        ftid="0x1:0x1",
        categories=["Bakery"],
        enrich_status="ok",
    )
    save_places_json([already_ok], checkpoint)

    fetched_titles: list[str] = []

    def fetcher(url: str, lang: str, timeout: float) -> str:
        fetched_titles.append(url)
        return _make_fake_preview_payload(name="New Place", categories=["Coffee shop"])

    places = [
        Place(index=1, title="Cached Place", ftid="0x1:0x1", existing_note="My fresh note"),
        Place(index=2, title="New Place", ftid="0x2:0x2"),
    ]
    out = enrich_places(
        places,
        workers=1,
        rate_limit=0.0,
        checkpoint_path=checkpoint,
        fetcher=fetcher,
        sleep_fn=lambda _: None,
    )
    # Only the second place should have been fetched!
    assert len(fetched_titles) == 1
    assert out[0].categories == ["Bakery"]
    assert out[0].existing_note == "My fresh note"
    assert out[1].enrich_status == "ok"
    assert out[1].categories == ["Coffee shop"]


def test_validate_google_https_url_blocks_userinfo_alt_port_backslashes_and_redirects() -> None:
    assert validate_google_https_url("https://maps.google.com:443/maps/preview/place")
    for bad in [
        "https://user:pass@www.google.com/maps/preview/place",
        "https://evil.com@www.google.com/maps/preview/place",
        "https://www.google.com:8443/maps/preview/place",
        "https://www.google.com\\@evil.com/maps",
        "https://www.google.com/maps\\evil",
        "https://www.google.com/maps\r\nX-Injected: 1",
    ]:
        with pytest.raises(ValueError):
            validate_google_https_url(bad)

    handler = _GoogleOnlyRedirectHandler()
    req = urllib.request.Request("https://www.google.com/maps/preview/place")
    for bad_redir in [
        "//evil.com/x",
        "http://www.google.com/maps",
        "https://www.google.com:8443/maps",
        "https://user:pass@www.google.com/maps",
        "https://www.google.com\\@evil.com/maps",
        "/\\evil.com/maps",
    ]:
        with pytest.raises(ValueError):
            handler.redirect_request(req, None, 302, "Found", {}, bad_redir)


def test_default_http_fetch_caps_response_at_5_mib(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeResp:
        def __init__(self, body: bytes, headers: dict[str, str] | None = None) -> None:
            self._buf = io.BytesIO(body)
            self.status = 200
            self.headers = headers or {}

        def read(self, n: int = -1) -> bytes:
            return self._buf.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    class _FakeOpener:
        def __init__(self, resp: _FakeResp) -> None:
            self._resp = resp

        def open(self, req, timeout=12.0):
            return self._resp

    oversize = b"x" * (MAX_ENRICH_RESPONSE_BYTES + 10)
    monkeypatch.setattr(urllib.request, "build_opener", lambda *a, **kw: _FakeOpener(_FakeResp(oversize)))
    with pytest.raises(ValueError, match="5 MiB"):
        default_http_fetch("https://www.google.com/maps/preview/place?q=test", "en", 5.0)

    # Also rejected via Content-Length header
    hdr_resp = _FakeResp(b"small", headers={"Content-Length": str(MAX_ENRICH_RESPONSE_BYTES + 1)})
    monkeypatch.setattr(urllib.request, "build_opener", lambda *a, **kw: _FakeOpener(hdr_resp))
    with pytest.raises(ValueError, match="5 MiB"):
        default_http_fetch("https://www.google.com/maps/preview/place?q=test", "en", 5.0)


def test_parse_preview_response_rejects_nan_infinity_and_out_of_range() -> None:
    arr: list = [None] * 18
    arr[4] = [None, None, "$$", None, None, None, None, "NaN", "10"]
    arr[9] = [None, None, "NaN", "Infinity"]
    arr[11] = "Evil Place"
    arr[13] = ["Cafe"]
    meta = parse_preview_response(")]}'\n" + json.dumps([None, None, None, None, None, None, arr]))
    assert meta["lat"] is None
    assert meta["lng"] is None
    assert meta["rating"] is None
    assert meta["review_count"] == 10

    # Out-of-range coordinates rejected
    arr2: list = [None] * 18
    arr2[4] = [None, None, "$$", None, None, None, None, 9.9, -5]
    arr2[9] = [None, None, 95.0, 200.0]
    arr2[11] = "Out of Bounds"
    arr2[13] = ["Cafe"]
    meta2 = parse_preview_response(")]}'\n" + json.dumps([None, None, None, None, None, None, arr2]))
    assert meta2["lat"] is None
    assert meta2["lng"] is None
    assert meta2["rating"] is None
    assert meta2["review_count"] is None

    # Raw JSON NaN/Infinity constant rejected
    with pytest.raises(ValueError):
        parse_preview_response(")]}'\n[null, null, null, null, null, null, [NaN]]")
