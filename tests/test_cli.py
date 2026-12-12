"""End-to-end CLI tests across multiple locales and presets."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import gmaps_organizer.cli as cli_mod
from gmaps_organizer.cli import main


@pytest.mark.parametrize("lang", ["en", "tr", "ar", "ja", "sw"])
def test_cli_run_end_to_end_across_languages(tmp_path: Path, lang: str) -> None:
    sample_csv = tmp_path / "takeout.csv"
    sample_csv.write_text(
        "Title,Note,URL\n"
        "Addis Injera House,,https://www.google.com/maps/place/Addis/data=!1s0x11:0x22\n"
        "Tokyo Tonkotsu Ramen,My own ramen note,https://www.google.com/maps/place/Ramen/data=!1s0x33:0x44\n"
        "Oaxaca Taqueria,,https://www.google.com/maps/place/Taco/data=!1s0x55:0x66\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / f"out_{lang}"
    rc = main(["run", str(sample_csv), "-o", str(out_dir), "--lang", lang])
    assert rc == 0
    assert (out_dir / "places_classified.json").exists()
    assert (out_dir / "places_organized.csv").exists()
    assert (out_dir / "places_organized.kml").exists()
    assert (out_dir / "index.html").exists()

    html = (out_dir / "index.html").read_text(encoding="utf-8")
    if lang == "ar":
        assert 'dir="rtl"' in html
    else:
        assert 'dir="ltr"' in html
    assert "My own ramen note" in html


def test_cli_list_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list", "languages"]) == 0
    out_lang = capsys.readouterr().out
    assert "zh-Hans" in out_lang
    assert "sw" in out_lang

    assert main(["list", "presets"]) == 0
    out_pr = capsys.readouterr().out
    assert "global" in out_pr
    assert "turkish-24" in out_pr

    assert main(["list", "categories", "--preset", "turkish-24", "--lang", "tr"]) == 0
    out_cat = capsys.readouterr().out
    assert "🫓 Lahmacun" in out_cat
    assert "🧆 Köfte" in out_cat

    assert main(["list", "cuisines", "--lang", "en"]) == 0
    out_cui = capsys.readouterr().out
    assert "west_african" in out_cui
    assert "oceanian_pacific" in out_cui


def test_cli_clean_errors_for_csv_error_and_malformed_json_taxonomy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 1. Oversized CSV field triggering _csv.Error
    big_csv = tmp_path / "big.csv"
    big_csv.write_text("Title,Note,URL\nA," + ("x" * 200_000) + ",https://www.google.com/maps/place/A\n", encoding="utf-8")
    rc = main(["import", str(big_csv), "-o", str(tmp_path / "out.json")])
    assert rc == 1
    assert "Error:" in capsys.readouterr().err

    # 2. Malformed JSON input
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    rc = main(["classify", str(bad_json), "-o", str(tmp_path / "cls.json")])
    assert rc == 1
    assert "Error:" in capsys.readouterr().err

    # 3. Malformed custom taxonomy (missing required 'id')
    valid_places = tmp_path / "places.json"
    valid_places.write_text(json.dumps([{"index": 1, "title": "Cafe"}]), encoding="utf-8")
    bad_tax = tmp_path / "bad_tax.json"
    bad_tax.write_text(json.dumps({"categories": [{"emoji": "x"}]}), encoding="utf-8")
    rc = main(["classify", str(valid_places), "-o", str(tmp_path / "cls2.json"), "--taxonomy", str(bad_tax)])
    assert rc == 1
    assert "Error:" in capsys.readouterr().err


def test_cli_enrich_prints_privacy_disclosure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    places_file = tmp_path / "imported.json"
    places_file.write_text(json.dumps([{"index": 1, "title": "Cafe"}]), encoding="utf-8")

    monkeypatch.setattr(cli_mod, "enrich_places", lambda places, **kwargs: places)
    rc = main(["enrich", str(places_file), "-o", str(tmp_path / "enriched.json")])
    assert rc == 0
    out = capsys.readouterr().out
    assert "title" in out.lower()
    assert "coordinates" in out.lower()
    assert "notes" in out.lower() and "addresses" in out.lower()
