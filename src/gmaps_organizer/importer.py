"""Google Takeout Saved Places importer (multilingual CSV & GeoJSON)."""

from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from gmaps_organizer.fs_safe import atomic_write_text
from gmaps_organizer.models import Place, is_valid_lat, is_valid_lng
from gmaps_organizer.text_norm import normalize_fold, sanitize_untrusted_text


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"Non-finite JSON constant not allowed: {value}")

_FTID_RE = re.compile(r"(0x[0-9a-fA-F]+:0x[0-9a-fA-F]+)")
_GMAPS_URL_RE = re.compile(
    r"^https?://(?:(?:www\.|maps\.)?google\.[^/\s]+/maps|maps\.app\.goo\.gl/|goo\.gl/maps/)",
    re.IGNORECASE,
)

# Known translated CSV column headers from Google Takeout across languages.
_TITLE_HEADERS = {
    "title", "name", "place", "place name",
    "baslik", "ad", "isim", "yer",  # tr
    "titulo", "nombre", "lugar",  # es / pt
    "titre", "nom", "lieu",  # fr
    "titel", "ort",  # de
    "titolo", "nome", "luogo",  # it
    "название", "имя", "место",  # ru
    "العنوان", "الاسم", "المكان",  # ar
    "शीर्षक", "नाम", "स्थान",  # hi
    "judul", "nama", "tempat",  # id
    "タイトル", "名前", "場所",  # ja
    "제목", "이름", "장소",  # ko
    "标题", "名称", "地点",  # zh-Hans
    "kichwa", "jina", "mahali",  # sw
}

_URL_HEADERS = {
    "url", "link", "google maps url", "maps url",
    "baglanti",  # tr
    "enlace", "vinculo",  # es
    "ligacao",  # pt
    "lien",  # fr
    "verknupfung",  # de
    "collegamento",  # it
    "ссылка",  # ru
    "رابط", "الرابط",  # ar
    "लिंक", "यूआरएल",  # hi
    "tautan",  # id
    "リンク",  # ja
    "링크",  # ko
    "链接", "网址",  # zh-Hans
    "kiungo",  # sw
}

_NOTE_HEADERS = {
    "note", "notes",
    "not", "notlar",  # tr
    "nota", "notas",  # es / pt / it
    "remarque", "remarques",  # fr
    "notiz", "notizen",  # de
    "примечание", "заметка",  # ru
    "ملاحظة", "ملاحظات",  # ar
    "नोट", "टिप्पणी",  # hi
    "catatan",  # id
    "メモ",  # ja
    "메모",  # ko
    "备注", "笔记",  # zh-Hans
    "maelezo",  # sw
}

_COMMENT_HEADERS = {
    "comment", "comments", "description",
    "yorum", "yorumlar", "aciklama",  # tr
    "comentario", "comentarios", "descripcion",  # es / pt
    "commentaire", "commentaires",  # fr
    "kommentar", "kommentare", "beschreibung",  # de
    "commento", "commenti", "descrizione",  # it
    "комментарий", "описание",  # ru
    "تعليق", "وصف",  # ar
    "विवरण",  # hi
    "komentar", "deskripsi",  # id
    "コメント", "説明",  # ja
    "댓글", "설명",  # ko
    "评论", "说明",  # zh-Hans
    "maoni",  # sw
}


def extract_ftid(url: str) -> str:
    """Extract Google Maps feature ID (0x...:0x...) from a URL if present."""
    if not url:
        return ""
    m = _FTID_RE.search(url)
    return m.group(1) if m else ""


def _is_http_url(val: str) -> bool:
    s = val.strip()
    if not s:
        return False
    parsed = urlparse(s)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _detect_csv_columns(fieldnames: list[str], rows: list[dict[str, str]]) -> dict[str, str | None]:
    """Detect title, url, note, and comment columns using header translations + content heuristics."""
    norm_to_orig: dict[str, str] = {}
    for col in fieldnames:
        if col is None:
            continue
        cleaned = col.lstrip("\ufeff").strip()
        norm_to_orig[normalize_fold(cleaned)] = col

    url_col: str | None = None
    title_col: str | None = None
    note_col: str | None = None
    comment_col: str | None = None

    # 1. Exact/translated header matching
    for norm_name, orig_name in norm_to_orig.items():
        if url_col is None and norm_name in _URL_HEADERS:
            url_col = orig_name
        elif title_col is None and norm_name in _TITLE_HEADERS:
            title_col = orig_name
        elif note_col is None and norm_name in _NOTE_HEADERS:
            note_col = orig_name
        elif comment_col is None and norm_name in _COMMENT_HEADERS:
            comment_col = orig_name

    # 2. Content-based URL column detection (works for unknown header languages!)
    sample = rows[: min(len(rows), 50)]
    if url_col is None and sample:
        best_url_col = None
        best_hits = 0
        for col in fieldnames:
            if col is None:
                continue
            gmaps_hits = sum(1 for r in sample if _GMAPS_URL_RE.match((r.get(col) or "").strip()))
            http_hits = sum(1 for r in sample if _is_http_url(r.get(col) or ""))
            score = gmaps_hits * 3 + http_hits
            if score > best_hits:
                best_hits = score
                best_url_col = col
        if best_url_col is not None and best_hits > 0:
            url_col = best_url_col

    # 3. Content-based Title column detection (first non-URL, non-note column with text)
    used = {c for c in (url_col, note_col, comment_col) if c is not None}
    if title_col is None:
        candidates = [c for c in fieldnames if c is not None and c not in used]
        if candidates and sample:
            # Prefer column with highest non-empty rate (and avoid pure URLs)
            def _col_score(col: str) -> tuple[int, int]:
                non_empty = sum(
                    1
                    for r in sample
                    if (r.get(col) or "").strip() and not _is_http_url(r.get(col) or "")
                )
                # Prefer earlier columns on tie
                return (non_empty, -fieldnames.index(col))

            title_col = max(candidates, key=_col_score)
        elif candidates:
            title_col = candidates[0]

    # 4. Remaining columns fallback for note/comment if still unset
    used = {c for c in (url_col, title_col, note_col, comment_col) if c is not None}
    remaining = [c for c in fieldnames if c is not None and c not in used]
    if note_col is None and remaining:
        note_col = remaining[0]
        remaining = remaining[1:]
    if comment_col is None and remaining:
        comment_col = remaining[0]

    return {
        "title": title_col,
        "url": url_col,
        "note": note_col,
        "comment": comment_col,
    }


def import_csv(path: str | Path, start_index: int = 1) -> list[Place]:
    """Import a Google Takeout CSV file regardless of localized filename or column headers."""
    p = Path(path)
    source_list = sanitize_untrusted_text(p.stem, max_len=120)

    try:
        with p.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames:
                return []
            raw_rows = list(reader)
            cols = _detect_csv_columns(list(reader.fieldnames), raw_rows)
    except csv.Error as exc:
        raise ValueError(f"Malformed CSV in {p}: {exc}") from exc

    places: list[Place] = []
    idx = start_index
    for row in raw_rows:
        title = sanitize_untrusted_text(row.get(cols["title"] or "", "") if cols["title"] else "", max_len=300)
        url = sanitize_untrusted_text(row.get(cols["url"] or "", "") if cols["url"] else "", max_len=1000)
        raw_note = (row.get(cols["note"] or "", "") if cols["note"] else "") or ""
        raw_comment = (row.get(cols["comment"] or "", "") if cols["comment"] else "") or ""
        note = raw_note if raw_note.strip() else ""
        comment = raw_comment if raw_comment.strip() else ""

        if not title and not url:
            continue

        if note and comment and note.strip() != comment.strip():
            existing_note = f"{note} — {comment}"
        else:
            existing_note = note or comment

        places.append(
            Place(
                index=idx,
                title=title or url,
                url=url,
                ftid=extract_ftid(url),
                existing_note=existing_note,
                source_list=source_list,
            )
        )
        idx += 1

    return places


def import_geojson(path: str | Path, start_index: int = 1) -> list[Place]:
    """Import Google Takeout GeoJSON ('Saved Places.json') FeatureCollection.

    Handles standard Takeout GeoJSON structure where each Feature contains:
    - geometry.coordinates: [longitude, latitude]
    - properties: 'Title'/'title'/'name', 'Google Maps URL'/'url',
      'Location' or 'location' ('Business Name', 'Address', 'Country Code', 'Geo Coordinates'),
      'Comment'/'Note'.
    """
    p = Path(path)
    source_list = sanitize_untrusted_text(p.stem, max_len=120)
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"), parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise ValueError(f"Malformed GeoJSON in {p}: {exc}") from exc
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        raise ValueError(f"{p} is not a GeoJSON FeatureCollection")

    features = data.get("features")
    if not isinstance(features, list):
        return []

    places: list[Place] = []
    idx = start_index
    for feat in features:
        if not isinstance(feat, dict):
            continue
        props = feat.get("properties") or {}
        if not isinstance(props, dict):
            continue
        loc = props.get("Location") or props.get("location") or {}
        if not isinstance(loc, dict):
            loc = {}

        title = sanitize_untrusted_text(
            props.get("Title")
            or props.get("title")
            or loc.get("Business Name")
            or loc.get("name")
            or props.get("name")
            or "",
            max_len=300,
        )
        url = sanitize_untrusted_text(
            props.get("Google Maps URL")
            or props.get("google_maps_url")
            or props.get("url")
            or "",
            max_len=1000,
        )
        address = sanitize_untrusted_text(
            loc.get("Address") or loc.get("address") or props.get("address") or "",
            max_len=400,
        ) or None
        country_code = sanitize_untrusted_text(
            loc.get("Country Code") or loc.get("country_code") or "",
            max_len=16,
        ) or None
        raw_note = (
            props.get("Note")
            or props.get("note")
            or props.get("Comment")
            or props.get("comment")
            or ""
        )
        note = str(raw_note) if str(raw_note).strip() else ""

        lat: float | None = None
        lng: float | None = None
        geom = feat.get("geometry") or {}
        coords = geom.get("coordinates") if isinstance(geom, dict) else None
        if isinstance(coords, list) and len(coords) >= 2:
            try:
                if not isinstance(coords[0], bool) and not isinstance(coords[1], bool):
                    c_lng, c_lat = float(coords[0]), float(coords[1])
                    if (
                        is_valid_lat(c_lat)
                        and is_valid_lng(c_lng)
                        and not (c_lat == 0.0 and c_lng == 0.0)
                    ):
                        lat, lng = c_lat, c_lng
            except (TypeError, ValueError):
                pass
        if lat is None or lng is None:
            geo = loc.get("Geo Coordinates") or loc.get("geo_coordinates") or {}
            if isinstance(geo, dict):
                try:
                    raw_lat = geo.get("Latitude", geo.get("latitude"))
                    raw_lng = geo.get("Longitude", geo.get("longitude"))
                    if (
                        raw_lat is not None
                        and raw_lng is not None
                        and not isinstance(raw_lat, bool)
                        and not isinstance(raw_lng, bool)
                    ):
                        c_lat = float(raw_lat)
                        c_lng = float(raw_lng)
                        if (
                            math.isfinite(c_lat)
                            and math.isfinite(c_lng)
                            and is_valid_lat(c_lat)
                            and is_valid_lng(c_lng)
                            and not (c_lat == 0.0 and c_lng == 0.0)
                        ):
                            lat, lng = c_lat, c_lng
                except (TypeError, ValueError):
                    pass

        if not title and not url:
            continue

        places.append(
            Place(
                index=idx,
                title=title or url,
                url=url,
                ftid=extract_ftid(url),
                existing_note=note,
                source_list=source_list,
                address=address,
                country_code=country_code,
                lat=lat,
                lng=lng,
            )
        )
        idx += 1

    return places


def import_takeout(input_path: str | Path, deduplicate: bool = True) -> list[Place]:
    """Import a CSV file, GeoJSON file, or directory of Takeout Saved files."""
    p = Path(input_path)
    if not p.exists():
        raise FileNotFoundError(f"Input path not found: {p}")

    files: list[Path]
    if p.is_dir():
        files = sorted(
            f
            for f in p.iterdir()
            if not f.is_symlink() and f.is_file() and f.suffix.lower() in (".csv", ".json", ".geojson")
        )
    else:
        files = [p]

    all_places: list[Place] = []
    seen_keys: set[str] = set()
    next_idx = 1

    for fpath in files:
        suffix = fpath.suffix.lower()
        if suffix == ".csv":
            batch = import_csv(fpath, start_index=next_idx)
        elif suffix in (".json", ".geojson"):
            batch = import_geojson(fpath, start_index=next_idx)
        else:
            raise ValueError(f"Unsupported input format: {fpath.suffix}")

        for place in batch:
            if deduplicate:
                dedup_key = place.ftid or place.url or f"{place.title}|{place.lat}|{place.lng}"
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
            place.index = next_idx
            all_places.append(place)
            next_idx += 1

    return all_places


def save_places_json(places: list[Place], path: str | Path) -> None:
    """Write normalized Place list to UTF-8 JSON atomically (0600, refusing symlinks)."""
    payload: list[dict[str, Any]] = [pl.to_dict() for pl in places]
    serialized = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
    atomic_write_text(path, serialized, encoding="utf-8")


def load_places_json(path: str | Path) -> list[Place]:
    """Load Place list from JSON (rejecting NaN/Infinity and deeply nested payloads)."""
    p = Path(path)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"), parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise ValueError(f"Malformed places JSON in {p}: {exc}") from exc
    if not isinstance(raw, list):
        raise ValueError(f"Expected a JSON array of places in {p}")
    return [Place.from_dict(item) for item in raw if isinstance(item, dict)]
