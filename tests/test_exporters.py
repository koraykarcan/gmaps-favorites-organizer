"""Security and correctness tests for CSV, KML, and HTML dashboard exporters."""

from __future__ import annotations

import csv
import os
import stat
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from gmaps_organizer.exporters import (
    _render_dashboard_html,
    csv_safe_cell,
    export_csv,
    export_html_dashboard,
    export_kml,
    is_safe_http_url,
    safe_json_for_html,
    sanitize_filename,
)
from gmaps_organizer.models import Place


def test_csv_formula_injection_protection(tmp_path: Path) -> None:
    assert csv_safe_cell("=HYPERLINK(\"http://evil\")").startswith("'")
    assert csv_safe_cell("+1+1").startswith("'")
    assert csv_safe_cell("-2+3").startswith("'")
    assert csv_safe_cell("@SUM(A1:A2)").startswith("'")
    assert csv_safe_cell("\t=1").startswith("'")
    assert csv_safe_cell("  =CMD()").startswith("'")
    # Negative coordinates remain numeric when allow_numeric=True
    assert csv_safe_cell(-33.8688, allow_numeric=True) == "-33.8688"

    evil = Place(
        index=1,
        title='=cmd|" /C calc"!A0',
        category_id="coffee_tea",
        category_label="☕ Coffee",
        final_note="+2+5",
        address="@evil",
        lat=-33.8688,
        lng=151.2093,
        url="https://www.google.com/maps/place/Test",
    )
    master_csv, cat_dir = export_csv([evil], tmp_path)
    with master_csv.open("r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["Title"].startswith("'=cmd")
    assert rows[0]["Final_Note"].startswith("'+2+5")
    assert rows[0]["Address"].startswith("'@evil")
    assert rows[0]["Latitude"] == "-33.8688"
    assert (cat_dir / "coffee_tea.csv").exists()


def test_kml_xml_escaping_and_validity(tmp_path: Path) -> None:
    tricky = Place(
        index=1,
        title='Café <Alpha> & "Beta"',
        category_id="coffee_tea",
        category_label="☕ Coffee & Tea",
        final_note="Notes with <script> & ]]> \x00 control chars",
        lat=35.68,
        lng=139.76,
        url="https://www.google.com/maps/place/Test?a=1&b=2",
    )
    kml_path = export_kml([tricky], tmp_path / "out.kml", lang="en")
    raw = kml_path.read_text(encoding="utf-8")
    # Must parse cleanly as strict XML 1.0
    root = ET.fromstring(raw)
    assert root.tag.endswith("kml")
    assert "<script>" not in raw
    assert "139.76,35.68,0" in raw


def test_html_dashboard_xss_safety_and_rtl(tmp_path: Path) -> None:
    payload = safe_json_for_html({"x": "</script><script>alert(1)</script>"})
    assert "</script>" not in payload
    assert "\\u003c/script\\u003e" in payload

    assert is_safe_http_url("https://www.google.com/maps")
    assert not is_safe_http_url("javascript:alert(1)")
    assert not is_safe_http_url("data:text/html,<script>alert(1)</script>")

    xss_place = Place(
        index=1,
        title='</script><img src=x onerror=alert(1)>',
        category_id="coffee_tea",
        category_label="☕ Coffee",
        final_note='<script>alert("xss")</script>',
        url="javascript:alert(1)",
    )
    html_path = export_html_dashboard([xss_place], tmp_path / "index.html", lang="ar")
    text = html_path.read_text(encoding="utf-8")

    # RTL attribute set for Arabic
    assert '<html lang="ar" dir="rtl">' in text
    # CSP blocks external requests
    assert "default-src 'none'" in text
    # Zero innerHTML anywhere in script
    assert "innerHTML" not in text
    # Unescaped closing script tag never appears in JSON payload
    assert "</script><img" not in text
    # Unsafe javascript: URL stripped before embedding
    assert "javascript:alert(1)" not in text


def test_csv_formula_injection_unicode_whitespace_fullwidth_and_nan_inf() -> None:
    payloads = [
        ("\n=HYPERLINK(\"http://evil\",\"click\")", False),
        ("\n\t=1+1", False),
        ("\u00a0=1+1", False),
        ("\u200b=1+1", False),
        ("\ufeff=1+1", False),
        ("\u3000=1+1", False),
        ("\x0b=1+1", False),
        ("\x0c=1+1", False),
        ("＝1+1", False),
        ("＋1+1", False),
        ("－1+1", False),
        ("＠SUM(1,1)", False),
        ("+nan", True),
        ("-inf", True),
        ("+inf", True),
        (float("-inf"), True),
    ]
    for raw_val, allow_num in payloads:
        res = csv_safe_cell(raw_val, allow_numeric=allow_num)
        assert res.startswith("'"), f"Expected quoted cell for {raw_val!r}, got {res!r}"

    # Normal finite numbers remain unquoted when allow_numeric=True
    assert csv_safe_cell(-33.8688, allow_numeric=True) == "-33.8688"
    assert csv_safe_cell("-12.34", allow_numeric=True) == "-12.34"
    assert csv_safe_cell("Normal Cafe") == "Normal Cafe"


def test_kml_strips_all_xml_1_0_illegal_chars_and_skips_invalid_coords(tmp_path: Path) -> None:
    places = [
        Place(
            index=1,
            title="Bad\ufffe\uffff\ud800\udfff\x00\x07Title",
            category_id="coffee_tea",
            final_note="Valid\t\n\rText\x0b\x0c\x1f\x7f\ufffe\uffff",
            lat=10.0,
            lng=20.0,
        ),
        Place(
            index=2,
            title="NaN Coords",
            category_id="coffee_tea",
            final_note="ok",
            lat=float("nan"),
            lng=float("inf"),
        ),
    ]
    # Also test post-construction mutation with NaN/out-of-range
    mutated = Place(index=3, title="Mutated Bad Coords", category_id="coffee_tea", lat=10.0, lng=20.0)
    mutated.lat = float("nan")
    places.append(mutated)

    kml_path = export_kml(places, tmp_path / "clean.kml", lang="en")
    raw = kml_path.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    assert root.tag.endswith("kml")
    assert "BadTitle" in raw
    assert "\ufffe" not in raw and "\uffff" not in raw
    assert "nan" not in raw.lower()
    assert "inf" not in raw.lower()
    # Only the valid-coordinate place appears as a Placemark
    assert raw.count("<Placemark>") == 1


def test_html_attribute_escaping_and_csv_filename_safety_and_collisions(tmp_path: Path) -> None:
    # 1. Attribute breakout prevented with html.escape(quote=True)
    rendered = _render_dashboard_html(
        lang='en" onload="alert(1)',
        direction="ltr",
        title='Title" onmouseover="alert(1)',
        embedded_json="{}",
    )
    assert '<html lang="en&quot; onload=&quot;alert(1)" dir="ltr">' in rendered
    assert 'onload="alert(1)"' not in rendered
    assert not is_safe_http_url("https://evil.com/x\n")

    # 2. Leading '-' and Windows reserved names sanitized
    assert not sanitize_filename("-rf").startswith("-")
    for reserved in ("CON", "con", "NUL", "PRN", "AUX", "COM1", "LPT9"):
        sanitized = sanitize_filename(reserved)
        assert sanitized.upper() != reserved.upper()
        assert not sanitized.startswith("-")

    # 3. Colliding category IDs do not overwrite each other
    pls = [
        Place(index=1, title="Place A", category_id="a/b"),
        Place(index=2, title="Place B", category_id="a_b"),
        Place(index=3, title="Place C", category_id="A_B"),
    ]
    _, cat_dir = export_csv(pls, tmp_path / "col_out")
    csv_files = sorted(cat_dir.glob("*.csv"))
    assert len(csv_files) == 3
    combined = "\n".join(f.read_text(encoding="utf-8-sig") for f in csv_files)
    assert "Place A" in combined
    assert "Place B" in combined
    assert "Place C" in combined


def test_dashboard_rejects_nan_and_guards_prototype_keys(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        safe_json_for_html({"x": float("nan")})
    with pytest.raises(ValueError):
        safe_json_for_html({"x": float("inf")})

    p_nan = Place(index=1, title="NaN Place", category_id="coffee_tea", rating=1.0, confidence=0.5)
    p_nan.rating = float("nan")
    p_nan.confidence = float("inf")

    p_proto = Place(
        index=2,
        title="Proto Place",
        category_id="constructor",
        category_label="My Custom Cat",
        cuisine_id="toString",
        continent_id="valueOf",
        dietary_tags=["__proto__", "toString"],
        final_note="test",
    )
    out = export_html_dashboard([p_nan, p_proto], tmp_path / "dash.html", lang="en")
    raw = out.read_text(encoding="utf-8")
    assert ":NaN" not in raw
    assert ":Infinity" not in raw
    assert "Object.prototype.hasOwnProperty.call" in raw


def test_export_refuses_symlinks_sets_0600_0700_and_only_deletes_tool_csvs(tmp_path: Path) -> None:
    victim_file = tmp_path / "victim.txt"
    victim_file.write_text("DO_NOT_OVERWRITE", encoding="utf-8")

    # 1. Symlinked KML / HTML target refused
    sym_kml = tmp_path / "out.kml"
    sym_kml.symlink_to(victim_file)
    with pytest.raises(ValueError, match="symlink"):
        export_kml([Place(index=1, title="X", lat=1.0, lng=2.0)], sym_kml)
    assert victim_file.read_text(encoding="utf-8") == "DO_NOT_OVERWRITE"

    sym_html = tmp_path / "out.html"
    sym_html.symlink_to(victim_file)
    with pytest.raises(ValueError, match="symlink"):
        export_html_dashboard([Place(index=1, title="X")], sym_html)
    assert victim_file.read_text(encoding="utf-8") == "DO_NOT_OVERWRITE"

    # 2. Symlinked csv_by_category refused and victim's CSV untouched
    victim_dir = tmp_path / "victim_dir"
    victim_dir.mkdir()
    precious = victim_dir / "precious.csv"
    precious.write_text("important,data\n1,2\n", encoding="utf-8")

    out_with_sym = tmp_path / "out_sym"
    out_with_sym.mkdir()
    (out_with_sym / "csv_by_category").symlink_to(victim_dir)
    with pytest.raises(ValueError, match="symlink"):
        export_csv([Place(index=1, title="X", category_id="coffee_tea")], out_with_sym)
    assert precious.exists()

    # 3. Manifest-scoped deletion keeps user CSVs while removing stale tool CSVs, and sets 0600/0700
    clean_out = tmp_path / "clean_out"
    master, cat_dir = export_csv([Place(index=1, title="A", category_id="coffee_tea")], clean_out)
    assert (cat_dir / "coffee_tea.csv").exists()
    if os.name != "nt":
        assert stat.S_IMODE(clean_out.stat().st_mode) == 0o700
        assert stat.S_IMODE(cat_dir.stat().st_mode) == 0o700
        assert stat.S_IMODE(master.stat().st_mode) == 0o600
        assert stat.S_IMODE((cat_dir / "coffee_tea.csv").stat().st_mode) == 0o600

    # User places their own CSV inside csv_by_category
    user_csv = cat_dir / "user_notes.csv"
    user_csv.write_text("col1,col2\n1,2\n", encoding="utf-8")

    # Re-exporting with a different category removes stale coffee_tea.csv, keeps user_notes.csv
    export_csv([Place(index=1, title="B", category_id="bakery_pastry")], clean_out)
    assert not (cat_dir / "coffee_tea.csv").exists()
    assert (cat_dir / "bakery_pastry.csv").exists()
    assert user_csv.exists()
