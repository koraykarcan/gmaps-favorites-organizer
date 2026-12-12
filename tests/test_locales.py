"""Tests for locale parity, placeholders, RTL support, and English fallback."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from gmaps_organizer.i18n import (
    SUPPORTED_LOCALES,
    _read_locale_raw,
    list_locales,
    load_locale,
    normalize_locale_code,
)
from gmaps_organizer.taxonomy import load_taxonomy

REQUIRED_15 = {
    "en",
    "tr",
    "es",
    "pt",
    "fr",
    "de",
    "it",
    "ru",
    "ar",
    "hi",
    "id",
    "ja",
    "ko",
    "zh-Hans",
    "sw",
}

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


def _flatten(obj: dict, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in obj.items():
        path = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(_flatten(v, path))
        else:
            out[path] = str(v)
    return out


def test_required_15_locales_present() -> None:
    assert REQUIRED_15.issubset(set(SUPPORTED_LOCALES))
    listed = {item["code"] for item in list_locales()}
    assert REQUIRED_15.issubset(listed)


@pytest.mark.parametrize("code", SUPPORTED_LOCALES)
def test_locale_keys_and_placeholders_match_english(code: str) -> None:
    en_flat = _flatten(_read_locale_raw("en"))
    loc_flat = _flatten(_read_locale_raw(code))

    missing = set(en_flat) - set(loc_flat)
    extra = set(loc_flat) - set(en_flat)
    assert not missing, f"{code}.json missing keys: {sorted(missing)}"
    assert not extra, f"{code}.json has extra keys: {sorted(extra)}"

    for key, en_val in en_flat.items():
        assert loc_flat[key].strip(), f"{code}.json has empty string at {key}"
        en_ph = set(_PLACEHOLDER_RE.findall(en_val))
        loc_ph = set(_PLACEHOLDER_RE.findall(loc_flat[key]))
        assert loc_ph == en_ph, f"{code}.json placeholder mismatch at {key}: {loc_ph} != {en_ph}"


def test_rtl_direction_for_arabic_and_ltr_for_others() -> None:
    for code in SUPPORTED_LOCALES:
        bundle = load_locale(code)
        if code == "ar":
            assert bundle.direction == "rtl"
        else:
            assert bundle.direction == "ltr"


def test_all_taxonomy_ids_have_translations() -> None:
    en_data = _read_locale_raw("en")
    for preset in ("global", "turkish-24"):
        tax = load_taxonomy(preset)
        for cat in tax.categories:
            assert cat.id in en_data["categories"], f"Missing category translation for {cat.id}"
        for cui in tax.cuisines:
            assert cui.id in en_data["cuisines"], f"Missing cuisine translation for {cui.id}"
            assert cui.continent in en_data["continents"], f"Missing continent translation for {cui.continent}"
        for diet in tax.dietary:
            assert diet.id in en_data["dietary"], f"Missing dietary translation for {diet.id}"


def test_english_fallback_for_partial_custom_locale(tmp_path: Path) -> None:
    partial = {
        "meta": {"code": "xx", "name": "Test", "native_name": "Test", "dir": "ltr"},
        "ui": {"reset_filters": "Clear All"},
    }
    p = tmp_path / "xx.json"
    p.write_text(json.dumps(partial), encoding="utf-8")
    bundle = load_locale("xx", custom_file=p)
    assert bundle.t("reset_filters") == "Clear All"
    assert bundle.t("all_categories") == "All lists"
    assert bundle.category_label("coffee_tea") == "☕ Coffee, Tea & Cafes"


def test_locale_aliases() -> None:
    assert normalize_locale_code("zh-CN") == "zh-Hans"
    assert normalize_locale_code("tr_TR") == "tr"
    assert normalize_locale_code("AR") == "ar"
    assert load_locale("unknown-xx").code == "en"


def test_landing_page_all_15_languages_have_every_key() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    app_js = (repo_root / "site" / "assets" / "app.js").read_text(encoding="utf-8")
    index_html = (repo_root / "site" / "index.html").read_text(encoding="utf-8")

    match = re.search(r"const\s+COPY\s*=\s*(\{.*?\n  \});", app_js, re.S)
    assert match is not None, "Could not locate COPY object in site/assets/app.js"
    copy_data = json.loads(match.group(1))

    assert set(copy_data.keys()) == set(SUPPORTED_LOCALES)
    en_keys = set(copy_data["en"].keys())

    # Every data-i18n attribute in site/index.html must exist in COPY.en
    html_keys = set(re.findall(r'data-i18n="([a-zA-Z0-9_]+)"', index_html))
    assert html_keys, "No data-i18n attributes found in site/index.html"
    missing_in_en = html_keys - en_keys
    assert not missing_in_en, f"site/index.html uses keys missing from COPY.en: {sorted(missing_in_en)}"

    for code in SUPPORTED_LOCALES:
        bundle = copy_data[code]
        missing = en_keys - set(bundle.keys())
        extra = set(bundle.keys()) - en_keys
        assert not missing, f"Landing page COPY[{code!r}] missing keys: {sorted(missing)}"
        assert not extra, f"Landing page COPY[{code!r}] has extra keys: {sorted(extra)}"
        for key, val in bundle.items():
            assert isinstance(val, str) and val.strip(), f"Landing page COPY[{code!r}][{key!r}] is empty"
        assert bundle["dir"] == ("rtl" if code == "ar" else "ltr")
