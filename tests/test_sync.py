"""Unit tests for optional sync URL builders and safety invariants (fakes only, no Chrome)."""

from __future__ import annotations

import base64
import io
import json
import urllib.request
from pathlib import Path

import pytest

from gmaps_organizer.models import Place
from gmaps_organizer.sync import (
    PlaywrightCDPAdapter,
    RuntimeTokens,
    SyncConfig,
    SyncError,
    _NoRedirectHandler,
    build_add_url,
    build_delete_url,
    build_getlist_url,
    build_update_note_url,
    default_chrome_profile_dir,
    execute_sync,
    plan_sync,
    validate_cdp_url,
    validate_google_maps_tab_url,
    validate_list_type,
    validate_relative_sync_url,
    validate_xsrf_token,
    verify_cdp_websocket_endpoint,
)


def _decode_b64u(val: str) -> str:
    padded = val + "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")


class FakeSyncAdapter:
    """In-memory fake Google Maps entitylist backend."""

    def __init__(self, initial_lists: dict[str, list[tuple[int, int, str, str]]], fail_on: str | None = None) -> None:
        self.lists: dict[str, dict[tuple[int, int], tuple[str, str]]] = {}
        for lid, entries in initial_lists.items():
            self.lists[lid] = {(y1, y2): (title, note) for y1, y2, title, note in entries}
        self.fail_on = fail_on
        self.calls: list[str] = []

    def extract_candidate_tokens(self) -> list[str]:
        return ["FAKE_TOKEN_IN_MEMORY:1700000000000"]

    def fetch_text(self, relative_url: str) -> tuple[int, str]:
        self.calls.append(relative_url)
        if self.fail_on and self.fail_on in relative_url:
            return 500, "error"

        if "/entitylist/getlist?" in relative_url:
            lid = self._extract_list_id(relative_url)
            items = []
            for (y1, y2), (title, note) in self.lists.get(lid, {}).items():
                items.append([None, [None, None, None, None, None, None, [str(y1), str(y2)]], title, note])
            payload = [[None, None, None, None, None, None, None, None, items]]
            return 200, ")]}'\n" + json.dumps(payload)

        if "/entitylist/createitem?" in relative_url:
            lid = self._extract_list_id(relative_url)
            y1, y2 = self._extract_y1_y2(relative_url)
            if self.fail_on != "skip_store_on_add":
                self.lists.setdefault(lid, {})[(y1, y2)] = ("Added", "")
            return 200, ")]}'\n[[\"ok_created_response_body\"]]"

        if "/entitylist/updateitem?" in relative_url:
            if self.fail_on == "silent_null_update":
                return 200, ")]}'\n[null]"
            lid = self._extract_list_id(relative_url)
            y1, y2 = self._extract_y1_y2(relative_url)
            note = self._extract_note(relative_url)
            if self.fail_on != "skip_store_on_update":
                title = self.lists.get(lid, {}).get((y1, y2), ("Added", ""))[0]
                self.lists.setdefault(lid, {})[(y1, y2)] = (title, note)
            return 200, ")]}'\n[[\"ok_updated\"]]"

        if "/entitylist/deleteitem?" in relative_url:
            if self.fail_on == "silent_null_delete":
                return 200, ")]}'\n[null]"
            lid = self._extract_list_id(relative_url)
            y1, y2 = self._extract_y1_y2(relative_url)
            self.lists.get(lid, {}).pop((y1, y2), None)
            return 200, ")]}'\n[[\"ok_deleted\"]]"

        return 404, "not found"

    @staticmethod
    def _extract_list_id(url: str) -> str:
        for part in url.split("!"):
            if part.startswith("1s"):
                return part[2:]
        return ""

    @staticmethod
    def _extract_y1_y2(url: str) -> tuple[int, int]:
        y1 = y2 = 0
        for part in url.split("!"):
            if part.startswith("1y"):
                y1 = int(part[2:])
            elif part.startswith("2y"):
                y2 = int(part[2:])
        return y1, y2

    @staticmethod
    def _extract_note(url: str) -> str:
        for part in url.split("!"):
            if part.startswith("2z"):
                return _decode_b64u(part[2:])
        return ""


def test_cdp_validation_and_external_profile_dir() -> None:
    assert validate_cdp_url("http://127.0.0.1:9222") == "http://127.0.0.1:9222"
    assert validate_cdp_url("http://localhost:9222") == "http://localhost:9222"
    assert validate_cdp_url("http://[::1]:9222") == "http://[::1]:9222"
    assert validate_cdp_url("ws://127.0.0.1:9222/devtools/browser/1") == "ws://127.0.0.1:9222/devtools/browser/1"

    for bad in [
        "http://192.168.1.50:9222",
        "https://example.com:9222",
        "http://evil.com@127.0.0.1:9222",
        "http://user:pass@localhost:9222",
        "http://127.0.0.1",
        "http://localhost",
        "http://127.0.0.2:9222",
        "http://0.0.0.0:9222",
        "http://localhost.:9222",
        "https://127.0.0.1:9222",
        "file:///etc/passwd",
    ]:
        with pytest.raises(SyncError):
            validate_cdp_url(bad)

    profile = default_chrome_profile_dir()
    assert "gmaps-favorites-organizer" in str(profile)
    assert Path.cwd() not in profile.parents


def test_cdp_version_endpoint_blocks_redirects_and_non_loopback_ws() -> None:
    class _FakeResp:
        def __init__(self, body: bytes, status: int = 200) -> None:
            self._buf = io.BytesIO(body)
            self.status = status

        def read(self, n: int = -1) -> bytes:
            return self._buf.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    class _StubOpener:
        def __init__(self, payload: dict) -> None:
            self.payload = payload

        def open(self, req, timeout=5.0):
            return _FakeResp(json.dumps(self.payload).encode("utf-8"))

    # Loopback ws URL succeeds
    ws_ok = verify_cdp_websocket_endpoint(
        "http://127.0.0.1:9222",
        opener=_StubOpener({"webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/browser/abc"}),
    )
    assert ws_ok == "ws://127.0.0.1:9222/devtools/browser/abc"

    # Non-loopback, userinfo, missing port, or non-ws webSocketDebuggerUrl must be rejected
    for bad_ws in [
        "ws://attacker.example:9222/devtools/browser/abc",
        "ws://evil@127.0.0.1:9222/devtools/browser/abc",
        "ws://127.0.0.1/devtools/browser/abc",
        "http://127.0.0.1:9222/devtools/browser/abc",
    ]:
        with pytest.raises(SyncError):
            verify_cdp_websocket_endpoint(
                "http://127.0.0.1:9222",
                opener=_StubOpener({"webSocketDebuggerUrl": bad_ws}),
            )

    # Redirect handler must refuse any redirect on /json/version
    handler = _NoRedirectHandler()
    req = urllib.request.Request("http://127.0.0.1:9222/json/version")
    with pytest.raises(SyncError, match="Redirects are not allowed"):
        handler.redirect_request(req, None, 302, "Found", {}, "http://attacker.example/json/version")


def test_google_maps_tab_url_validation_and_origin_recheck() -> None:
    assert validate_google_maps_tab_url("https://www.google.com/maps") == "https://www.google.com"
    assert validate_google_maps_tab_url("https://www.google.com/maps/@35.6,139.7,12z") == "https://www.google.com"
    assert validate_google_maps_tab_url("https://maps.google.com:443/maps/") == "https://maps.google.com"

    for evil in [
        "https://attacker.example/google.com/maps",
        "https://attacker.example/?q=google.com/maps",
        "https://accounts.google.com/ServiceLogin?continue=https://www.google.com/maps",
        "http://www.google.com/maps",
        "https://user:pass@www.google.com/maps",
        "https://www.google.com:8443/maps",
        "https://www.google.com/maps-evil",
        "https://www.google.com/search?q=maps",
        "https://www.google.com./maps",
        "https://www.google.com\\@evil.com/maps",
    ]:
        with pytest.raises(SyncError):
            validate_google_maps_tab_url(evil)

    class _FakePage:
        def __init__(self, url: str) -> None:
            self.url = url
            self.eval_calls: list[object] = []

        def evaluate(self, script: str, arg: object = None):
            self.eval_calls.append(arg)
            return {"status": 200, "text": ")]}'\n[[]]"}

    adapter = PlaywrightCDPAdapter("http://127.0.0.1:9222")
    page = _FakePage("https://www.google.com/maps/@0,0,5z")
    adapter._page = page
    rel = "/maps/preview/entitylist/getlist?authuser=0&pb=!1m1"
    status, _ = adapter.fetch_text(rel)
    assert status == 200
    assert page.eval_calls == [[f"https://www.google.com{rel}", "https://www.google.com"]]

    # Tab navigates away to attacker page: next request must be blocked immediately
    page.url = "https://attacker.example/google.com/maps"
    with pytest.raises(SyncError):
        adapter.fetch_text(rel)
    with pytest.raises(SyncError):
        adapter.extract_candidate_tokens()


def test_endpoint_allowlist_redaction_and_playwright_error_wrapping() -> None:
    for ok in [
        "/maps/preview/entitylist/getlist?pb=!1sABC",
        "/maps/preview/entitylist/createitem?pb=!1sABC",
        "/maps/preview/entitylist/updateitem?pb=!1sABC",
        "/maps/preview/entitylist/deleteitem?pb=!1sABC",
    ]:
        assert validate_relative_sync_url(ok) == ok

    secret_tok = "SYNTHETIC_SECRET_TOKEN_XYZ:1700000000000"
    for bad in [
        f"/maps/preview/entitylist/sharelist?pb=!4s{secret_tok}",
        f"/maps/preview/entitylist/getlist/../sharelist?pb=!4s{secret_tok}",
        f"https://evil.com/?pb=!4s{secret_tok}",
        f"//evil.com/maps/preview/entitylist/getlist?pb=!4s{secret_tok}",
        "/maps/preview/entitylist/getlist",
    ]:
        with pytest.raises(SyncError) as excinfo:
            validate_relative_sync_url(bad)
        assert secret_tok not in str(excinfo.value)
        assert "!4s" not in str(excinfo.value)

    class _CrashingPage:
        url = "https://www.google.com/maps"

        def evaluate(self, script: str, arg: object = None):
            raise RuntimeError(f"net::ERR_ABORTED https://www.google.com/maps/preview/entitylist/createitem?pb=!4s{secret_tok}")

    adapter = PlaywrightCDPAdapter("http://127.0.0.1:9222")
    adapter._page = _CrashingPage()
    with pytest.raises(SyncError) as excinfo:
        adapter.fetch_text(f"/maps/preview/entitylist/createitem?pb=!4s{secret_tok}")
    assert secret_tok not in str(excinfo.value)
    assert "!4s" not in str(excinfo.value)


def test_source_list_type_and_token_validation(tmp_path: Path) -> None:
    assert validate_list_type("2e2") == "2e2"
    assert validate_list_type("2e1") == "2e1"
    for bad_type in ["2e2!9m1!1sINJECTED", "", "2E2", "abc", "2e2&x=1"]:
        with pytest.raises(SyncError):
            validate_list_type(bad_type)

    cfg_path = tmp_path / "evil_sync_cfg.json"
    cfg_path.write_text(
        json.dumps(
            {
                "list_ids": {"coffee_tea": "VALID_LIST_ID_12345"},
                "source_list_id": "VALID_SRC_ID_12345",
                "source_list_type": "2e2!9m1!1sINJECTED_PB",
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(SyncError):
        SyncConfig.from_file(cfg_path)

    for bad_tok in ["", "TOK!INJECT:1", "TOK&x=1:1", "TOK WITH SPACE:1", "TOK\nLINE:1", "A" * 600]:
        with pytest.raises(SyncError) as excinfo:
            validate_xsrf_token(bad_tok)
        if bad_tok:
            assert bad_tok not in str(excinfo.value)


def test_runtime_tokens_are_redacted_in_repr_and_str() -> None:
    toks = RuntimeTokens(add="SECRET_ADD:123", upd="SECRET_UPD:456", delete="SECRET_DEL:789")
    assert "SECRET_ADD" not in repr(toks)
    assert "SECRET_UPD" not in str(toks)
    assert "SECRET_DEL" not in repr(toks)


def test_url_builders_parameterize_lang_region_and_avoid_istanbul_coords() -> None:
    pl = Place(index=1, title="Sydney Pie", ftid="0x10:0x20", lat=-33.86, lng=151.20)
    add_u = build_add_url("FAKE_LIST_ID_01", pl, "TOK_A:1", lang="en", region="AU")
    assert "hl=en" in add_u and "gl=AU" in add_u
    assert "!3d-33.86!4d151.2" in add_u
    assert "41.0082" not in add_u

    upd_u = build_update_note_url("FAKE_LIST_ID_01", pl, "Oceanian | meat pie", "TOK_U:1", lang="en", region="AU")
    assert "/entitylist/updateitem?" in upd_u

    del_u = build_delete_url("FAKE_SRC_LIST_01", pl, "TOK_D:1", lang="en", region="AU")
    assert "/entitylist/deleteitem?" in del_u

    get_u = build_getlist_url("FAKE_LIST_ID_01", lang="ja", region="JP")
    assert "hl=ja" in get_u and "gl=JP" in get_u


def test_dry_run_default_performs_zero_writes() -> None:
    pl = Place(
        index=1,
        title="Accra Jollof",
        ftid="0x100:0x200",
        category_id="curry_spice",
        final_note="West African | jollof",
    )
    cfg = SyncConfig(list_ids={"curry_spice": "DEST_LIST_001"}, source_list_id="SRC_FAV_001")
    adapter = FakeSyncAdapter({"DEST_LIST_001": [], "SRC_FAV_001": [(0x100, 0x200, "Accra Jollof", "")]})

    report = execute_sync([pl], cfg, adapter, apply=False, remove_from_source=True, delay_seconds=0)
    assert report.dry_run is True
    assert report.added == 0
    assert report.removed_from_source == 0
    assert len(report.planned) == 3  # add, update_note, remove_from_source
    # Only getlist read calls should have happened — zero write endpoints!
    assert all("/entitylist/getlist?" in c for c in adapter.calls)


def test_apply_adds_and_verifies_before_source_removal() -> None:
    pl = Place(
        index=1,
        title="Accra Jollof",
        ftid="0x100:0x200",
        category_id="curry_spice",
        final_note="West African | jollof",
    )
    cfg = SyncConfig(list_ids={"curry_spice": "DEST_LIST_001"}, source_list_id="SRC_FAV_001")
    adapter = FakeSyncAdapter({"DEST_LIST_001": [], "SRC_FAV_001": [(0x100, 0x200, "Accra Jollof", "")]})
    toks = RuntimeTokens(add="TOK_ADD:1", upd="TOK_UPD:1", delete="TOK_DEL:1")

    report = execute_sync(
        [pl],
        cfg,
        adapter,
        tokens=toks,
        apply=True,
        remove_from_source=True,
        delay_seconds=0,
        sleep_fn=lambda _: None,
    )
    assert report.added == 1
    assert report.notes_updated == 1
    assert report.removed_from_source == 1

    # Strict order: createitem -> getlist (verify add) -> updateitem -> getlist (verify note) -> deleteitem
    write_and_verify = adapter.calls[2:]  # skip initial 2 getlists
    assert "/entitylist/createitem?" in write_and_verify[0]
    assert "/entitylist/getlist?" in write_and_verify[1]
    assert "/entitylist/updateitem?" in write_and_verify[2]
    assert "/entitylist/getlist?" in write_and_verify[3]
    assert "/entitylist/deleteitem?" in write_and_verify[4]
    # Never touches any share/visibility endpoint
    assert not any("share" in c or "visibility" in c for c in adapter.calls)


def test_stop_on_first_error_and_never_delete_unverified() -> None:
    pl = Place(
        index=1,
        title="Unverified Spot",
        ftid="0x100:0x200",
        category_id="curry_spice",
        final_note="West African | jollof",
    )
    cfg = SyncConfig(list_ids={"curry_spice": "DEST_LIST_001"}, source_list_id="SRC_FAV_001")
    # Simulate Google returning 200 on add, but item NOT appearing in getlist!
    adapter = FakeSyncAdapter(
        {"DEST_LIST_001": [], "SRC_FAV_001": [(0x100, 0x200, "Unverified Spot", "")]},
        fail_on="skip_store_on_add",
    )
    toks = RuntimeTokens(add="TOK_ADD:1", upd="TOK_UPD:1", delete="TOK_DEL:1")

    with pytest.raises(SyncError, match="Verification failed"):
        execute_sync(
            [pl],
            cfg,
            adapter,
            tokens=toks,
            apply=True,
            remove_from_source=True,
            delay_seconds=0,
            sleep_fn=lambda _: None,
        )

    # Source item MUST still be untouched!
    assert (0x100, 0x200) in adapter.lists["SRC_FAV_001"]
    assert not any("/entitylist/deleteitem?" in c for c in adapter.calls)


def test_never_overwrite_non_empty_live_destination_note_and_report_skipped() -> None:
    pl = Place(
        index=1,
        title="Spot",
        ftid="0x10:0x20",
        category_id="coffee_tea",
        final_note="Coffee | auto generated note",
        note_preserved=False,
    )
    cfg = SyncConfig(list_ids={"coffee_tea": "DEST_LIST_001"})
    live = {"DEST_LIST_001": {(0x10, 0x20): {"title": "Spot", "note": "Live user note in Maps!"}}}
    acts, _, _ = plan_sync([pl], cfg, live, remove_from_source=False)
    assert not any(a.kind == "update_note" for a in acts)

    adapter = FakeSyncAdapter({"DEST_LIST_001": [(0x10, 0x20, "Spot", "Live user note in Maps!")]})
    toks = RuntimeTokens(add="T1:1", upd="T2:1", delete="T3:1")
    report = execute_sync([pl], cfg, adapter, tokens=toks, apply=True, delay_seconds=0)
    assert report.notes_updated == 0
    assert report.skipped_existing_note == 1
    assert adapter.lists["DEST_LIST_001"][(0x10, 0x20)][1] == "Live user note in Maps!"
    assert not any("/entitylist/updateitem?" in c for c in adapter.calls)


def test_refuses_source_removal_when_source_live_note_missing_from_destination() -> None:
    pl = Place(
        index=1,
        title="Spot",
        ftid="0x10:0x20",
        category_id="coffee_tea",
        final_note="Coffee | auto note",
        note_preserved=False,
    )
    cfg = SyncConfig(list_ids={"coffee_tea": "DEST_LIST_001"}, source_list_id="SRC_LIST_001")
    adapter = FakeSyncAdapter(
        {
            "DEST_LIST_001": [(0x10, 0x20, "Spot", "Different destination note")],
            "SRC_LIST_001": [(0x10, 0x20, "Spot", "Precious note added live in source")],
        }
    )
    toks = RuntimeTokens(add="T1:1", upd="T2:1", delete="T3:1")
    report = execute_sync(
        [pl], cfg, adapter, tokens=toks, apply=True, remove_from_source=True, delay_seconds=0
    )
    assert report.removed_from_source == 0
    assert report.skipped_source_note_unverified == 1
    assert (0x10, 0x20) in adapter.lists["SRC_LIST_001"]
    assert not any("/entitylist/deleteitem?" in c for c in adapter.calls)


def test_silent_update_or_delete_failure_and_unpersisted_note_stop_before_removal() -> None:
    pl = Place(
        index=1,
        title="Spot",
        ftid="0x10:0x20",
        category_id="coffee_tea",
        final_note="MY_PRECIOUS_ORIG_NOTE",
        note_preserved=True,
    )
    cfg = SyncConfig(list_ids={"coffee_tea": "DEST_LIST_001"}, source_list_id="SRC_LIST_001")
    toks = RuntimeTokens(add="T1:1", upd="T2:1", delete="T3:1")

    # 1. HTTP 200 with [null] body on updateitem
    adapter1 = FakeSyncAdapter(
        {"DEST_LIST_001": [], "SRC_LIST_001": [(0x10, 0x20, "Spot", "MY_PRECIOUS_ORIG_NOTE")]},
        fail_on="silent_null_update",
    )
    with pytest.raises(SyncError, match="Note update failed"):
        execute_sync([pl], cfg, adapter1, tokens=toks, apply=True, remove_from_source=True, delay_seconds=0)
    assert (0x10, 0x20) in adapter1.lists["SRC_LIST_001"]
    assert not any("/entitylist/deleteitem?" in c for c in adapter1.calls)

    # 2. HTTP 200 with ok body on updateitem, but getlist shows note was NOT saved
    adapter2 = FakeSyncAdapter(
        {"DEST_LIST_001": [], "SRC_LIST_001": [(0x10, 0x20, "Spot", "MY_PRECIOUS_ORIG_NOTE")]},
        fail_on="skip_store_on_update",
    )
    with pytest.raises(SyncError, match="Verification failed"):
        execute_sync([pl], cfg, adapter2, tokens=toks, apply=True, remove_from_source=True, delay_seconds=0)
    assert (0x10, 0x20) in adapter2.lists["SRC_LIST_001"]
    assert not any("/entitylist/deleteitem?" in c for c in adapter2.calls)

    # 3. HTTP 200 with [null] body on deleteitem raises SyncError
    adapter3 = FakeSyncAdapter(
        {"DEST_LIST_001": [(0x10, 0x20, "Spot", "MY_PRECIOUS_ORIG_NOTE")], "SRC_LIST_001": [(0x10, 0x20, "Spot", "MY_PRECIOUS_ORIG_NOTE")]},
        fail_on="silent_null_delete",
    )
    with pytest.raises(SyncError, match="Source removal failed"):
        execute_sync([pl], cfg, adapter3, tokens=toks, apply=True, remove_from_source=True, delay_seconds=0)


def test_truncated_list_at_limit_refuses_to_write() -> None:
    full_dest = [(i, i + 1, f"Place {i}", "") for i in range(1, 501)]
    pl = Place(index=1, title="New Place", ftid="0x999:0x888", category_id="coffee_tea", final_note="note")
    cfg = SyncConfig(list_ids={"coffee_tea": "DEST_LIST_001"})
    adapter = FakeSyncAdapter({"DEST_LIST_001": full_dest})
    toks = RuntimeTokens(add="T1:1", upd="T2:1", delete="T3:1")

    with pytest.raises(SyncError, match="truncated"):
        execute_sync([pl], cfg, adapter, tokens=toks, apply=True, delay_seconds=0)
    assert all("/entitylist/getlist?" in c for c in adapter.calls)


def test_duplicate_ftids_exact_and_conflicting_handled_safely() -> None:
    cfg = SyncConfig(
        list_ids={"coffee_tea": "DEST_COFFEE", "bakery_pastry": "DEST_BAKERY"},
        source_list_id="SRC_LIST_001",
    )
    toks = RuntimeTokens(add="T1:1", upd="T2:1", delete="T3:1")

    # 1. Exact duplicate FTID (different hex padding/case): processed once
    p1 = Place(index=1, title="Cafe A", ftid="0x10:0x20", category_id="coffee_tea", final_note="Same note")
    p2 = Place(index=2, title="Cafe A", ftid="0x0010:0x0020", category_id="coffee_tea", final_note="Same note")
    adapter_dup = FakeSyncAdapter(
        {"DEST_COFFEE": [], "DEST_BAKERY": [], "SRC_LIST_001": [(0x10, 0x20, "Cafe A", "Same note")]}
    )
    rep1 = execute_sync(
        [p1, p2], cfg, adapter_dup, tokens=toks, apply=True, remove_from_source=True, delay_seconds=0
    )
    assert rep1.added == 1
    assert rep1.notes_updated == 1
    assert rep1.removed_from_source == 1
    assert rep1.skipped_duplicate_ftid == 1

    # 2. Conflicting duplicate FTID (different target categories): skipped completely, source untouched
    c1 = Place(index=1, title="Spot X", ftid="0x30:0x40", category_id="coffee_tea", final_note="Note 1")
    c2 = Place(index=2, title="Spot X", ftid="0x30:0x40", category_id="bakery_pastry", final_note="Note 2")
    adapter_conflict = FakeSyncAdapter(
        {"DEST_COFFEE": [], "DEST_BAKERY": [], "SRC_LIST_001": [(0x30, 0x40, "Spot X", "Note 1")]}
    )
    rep2 = execute_sync(
        [c1, c2], cfg, adapter_conflict, tokens=toks, apply=True, remove_from_source=True, delay_seconds=0
    )
    assert rep2.added == 0
    assert rep2.removed_from_source == 0
    assert rep2.skipped_duplicate_ftid == 2
    assert (0x30, 0x40) in adapter_conflict.lists["SRC_LIST_001"]
