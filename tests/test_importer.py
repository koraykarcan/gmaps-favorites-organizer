"""Tests for multilingual Google Takeout CSV and GeoJSON importer."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from gmaps_organizer.importer import (
    import_csv,
    import_geojson,
    import_takeout,
    load_places_json,
    save_places_json,
)
from gmaps_organizer.models import Place


def test_import_english_csv(tmp_path: Path) -> None:
    csv_file = tmp_path / "Favourite places.csv"
    csv_file.write_text(
        "\ufeffTitle,Note,URL,Comment\n"
        "Harbor Ramen,Try spicy miso,https://www.google.com/maps/place/Harbor/data=!4m2!3m1!1s0x1111111111111111:0x2222222222222222,\n"
        ",,,\n"
        "Old Town Gelato,,https://www.google.com/maps/place/Gelato/data=!4m2!3m1!1s0x3333333333333333:0x4444444444444444,Great pistachio\n",
        encoding="utf-8",
    )
    places = import_csv(csv_file)
    assert len(places) == 2
    assert places[0].title == "Harbor Ramen"
    assert places[0].existing_note == "Try spicy miso"
    assert places[0].ftid == "0x1111111111111111:0x2222222222222222"
    assert places[1].existing_note == "Great pistachio"


def test_import_turkish_and_japanese_localized_headers(tmp_path: Path) -> None:
    tr_csv = tmp_path / "Favori yerler.csv"
    tr_csv.write_text(
        "Başlık,Not,Bağlantı,Yorum\n"
        "Marmara Pide,Kaşarlı pide harika,https://www.google.com/maps/place/Pide/data=!1s0xaaa:0xbbb,\n",
        encoding="utf-8",
    )
    tr_places = import_csv(tr_csv)
    assert len(tr_places) == 1
    assert tr_places[0].title == "Marmara Pide"
    assert tr_places[0].existing_note == "Kaşarlı pide harika"
    assert tr_places[0].ftid == "0xaaa:0xbbb"

    ja_csv = tmp_path / "お気に入り.csv"
    ja_csv.write_text(
        "タイトル,メモ,リンク,コメント\n"
        "渋谷ラーメン,塩ラーメンがおすすめ,https://www.google.com/maps/place/Ramen/data=!1s0xccc:0xddd,\n",
        encoding="utf-8",
    )
    ja_places = import_csv(ja_csv)
    assert len(ja_places) == 1
    assert ja_places[0].title == "渋谷ラーメン"
    assert ja_places[0].existing_note == "塩ラーメンがおすすめ"


def test_import_unknown_headers_by_url_column_content(tmp_path: Path) -> None:
    # Headers in an unknown/custom language -> importer detects URL column from content!
    weird_csv = tmp_path / "custom_export.csv"
    weird_csv.write_text(
        "ColAlpha,ColBeta,ColGamma\n"
        "Lagos Jollof Kitchen,My spicy spot,https://maps.google.com/?cid=12345\n"
        "Accra Suya Grill,,https://www.google.com/maps/place/Suya/data=!1s0x1234:0x5678\n",
        encoding="utf-8",
    )
    places = import_csv(weird_csv)
    assert len(places) == 2
    assert places[0].title == "Lagos Jollof Kitchen"
    assert places[0].url == "https://maps.google.com/?cid=12345"
    assert places[0].existing_note == "My spicy spot"
    assert places[1].ftid == "0x1234:0x5678"


def test_import_geojson_saved_places(tmp_path: Path) -> None:
    geojson_path = tmp_path / "Saved Places.json"
    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [36.8219, -1.2921]},
                "properties": {
                    "Title": "Savannah Nyama Choma House",
                    "Google Maps URL": "https://www.google.com/maps/place/Savannah/data=!1s0xabc1:0xdef2",
                    "Location": {
                        "Business Name": "Savannah Nyama Choma House",
                        "Address": "12 Acacia Rd, Nairobi",
                        "Country Code": "KE",
                    },
                    "Comment": "Order goat ribs with ugali",
                },
            },
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [0, 0]},
                "properties": {
                    "location": {
                        "name": "Cordillera Cevicheria",
                        "address": "Av. Pacifico 100, Lima",
                        "geo_coordinates": {"latitude": -12.0464, "longitude": -77.0428},
                    },
                    "google_maps_url": "https://www.google.com/maps/place/Ceviche/data=!1s0x9991:0x8882",
                },
            },
        ],
    }
    geojson_path.write_text(json.dumps(payload), encoding="utf-8")
    places = import_geojson(geojson_path)
    assert len(places) == 2
    assert places[0].title == "Savannah Nyama Choma House"
    assert places[0].lat == -1.2921
    assert places[0].lng == 36.8219
    assert places[0].country_code == "KE"
    assert places[0].existing_note == "Order goat ribs with ugali"
    assert places[1].title == "Cordillera Cevicheria"
    assert places[1].lat == -12.0464
    assert places[1].lng == -77.0428


def test_import_directory_deduplicates(tmp_path: Path) -> None:
    (tmp_path / "a.csv").write_text(
        "Title,Note,URL\nSpot One,,https://www.google.com/maps/place/One/data=!1s0x1:0x2\n",
        encoding="utf-8",
    )
    (tmp_path / "b.csv").write_text(
        "Title,Note,URL\n"
        "Spot One Duplicate,,https://www.google.com/maps/place/One/data=!1s0x1:0x2\n"
        "Spot Two,,https://www.google.com/maps/place/Two/data=!1s0x3:0x4\n",
        encoding="utf-8",
    )
    places = import_takeout(tmp_path, deduplicate=True)
    assert len(places) == 2
    places_all = import_takeout(tmp_path, deduplicate=False)
    assert len(places_all) == 3


def test_import_takeout_skips_symlinks_in_directory(tmp_path: Path) -> None:
    secret = tmp_path / "outside_secret.txt"
    secret.write_text("Title,Note,URL\nSecretLine,,https://www.google.com/maps/place/S\n", encoding="utf-8")

    takeout_dir = tmp_path / "takeout"
    takeout_dir.mkdir()
    (takeout_dir / "real.csv").write_text(
        "Title,Note,URL\nReal Cafe,,https://www.google.com/maps/place/Real/data=!1s0x1:0x2\n",
        encoding="utf-8",
    )
    (takeout_dir / "evil_link.csv").symlink_to(secret)

    places = import_takeout(takeout_dir)
    assert [p.title for p in places] == ["Real Cafe"]


def test_save_places_json_atomic_0600_0700_and_symlink_safe(tmp_path: Path) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_text("DO_NOT_OVERWRITE", encoding="utf-8")

    out_dir = tmp_path / "new_out"
    out_json = out_dir / "places.json"
    save_places_json([Place(index=1, title="Cafe")], out_json)

    if os.name != "nt":
        assert stat.S_IMODE(out_dir.stat().st_mode) == 0o700
        assert stat.S_IMODE(out_json.stat().st_mode) == 0o600

    # Predictable .tmp symlink must NOT be touched because unique mkstemp is used
    (out_dir / "places.json.tmp").symlink_to(victim)
    save_places_json([Place(index=1, title="Cafe 2")], out_json)
    assert victim.read_text(encoding="utf-8") == "DO_NOT_OVERWRITE"

    # Symlinked target file must be refused
    sym_target = out_dir / "sym_places.json"
    sym_target.symlink_to(victim)
    with pytest.raises(ValueError, match="symlink"):
        save_places_json([Place(index=1, title="Cafe 3")], sym_target)
    assert victim.read_text(encoding="utf-8") == "DO_NOT_OVERWRITE"

    # Symlinked output directory must be refused
    sym_dir = tmp_path / "sym_dir"
    sym_dir.symlink_to(out_dir)
    with pytest.raises(ValueError, match="symlink"):
        save_places_json([Place(index=1, title="Cafe 4")], sym_dir / "out.json")


def test_import_geojson_and_places_json_reject_nan_infinity_and_bad_coords(tmp_path: Path) -> None:
    # 1. Raw JSON NaN/Infinity rejected on import_geojson
    nan_geo = tmp_path / "nan.geojson"
    nan_geo.write_text('{"type":"FeatureCollection","features":[{"type":"Feature","geometry":{"type":"Point","coordinates":[NaN, Infinity]},"properties":{"Title":"X"}}]}', encoding="utf-8")
    with pytest.raises(ValueError):
        import_geojson(nan_geo)

    # 2. Out-of-range and string NaN coordinates dropped safely to None
    bad_coords_geo = tmp_path / "bad_coords.geojson"
    bad_coords_geo.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [200.0, 95.0]},
                        "properties": {"Title": "OutOfRange"},
                    },
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": ["NaN", "Infinity"]},
                        "properties": {"Title": "StringNaN"},
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    places = import_geojson(bad_coords_geo)
    assert len(places) == 2
    assert places[0].lat is None and places[0].lng is None
    assert places[1].lat is None and places[1].lng is None

    # 3. Raw JSON NaN rejected on load_places_json
    nan_places = tmp_path / "nan_places.json"
    nan_places.write_text('[{"index":1,"title":"X","rating":NaN}]', encoding="utf-8")
    with pytest.raises(ValueError):
        load_places_json(nan_places)

    # 4. Direct Place construction sanitizes NaN/Inf and out-of-range coords
    p = Place(index=1, title="X", lat=95.0, lng=float("inf"), rating=float("nan"), confidence=float("inf"))
    assert p.lat is None and p.lng is None and p.rating is None and p.confidence == 0.0
