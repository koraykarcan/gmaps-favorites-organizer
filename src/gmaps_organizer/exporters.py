"""Safe exporters: CSV (formula-injection protected), KML (XML-escaped), and offline HTML dashboard."""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import math
import re
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from xml.sax.saxutils import escape as xml_escape

from gmaps_organizer.fs_safe import atomic_write_text, ensure_safe_output_dir
from gmaps_organizer.i18n import SUPPORTED_LOCALES, load_all_locales, load_locale
from gmaps_organizer.models import Place, is_valid_lat, is_valid_lng

_FORMULA_CHARS = frozenset({"=", "+", "-", "@", "\u2212"})
_LEADING_STRIP_CATEGORIES = frozenset({"Cc", "Cf", "Zs", "Zl", "Zp"})
_XML_INVALID_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
_SAFE_FILENAME_RE = re.compile(r"[^\w\-]+", re.UNICODE)
_WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_CSV_MANIFEST_NAME = ".gmaps_organizer_manifest.json"


def _strip_leading_invisible_and_space(text: str) -> str:
    idx = 0
    length = len(text)
    while idx < length:
        ch = text[idx]
        if ch.isspace() or unicodedata.category(ch) in _LEADING_STRIP_CATEGORIES:
            idx += 1
        else:
            break
    return text[idx:]


def csv_safe_cell(value: Any, *, allow_numeric: bool = False) -> str:
    """Protect text cells against spreadsheet formula injection (CSV/DDE injection).

    Strips leading ASCII/Unicode whitespace, newlines, BOM, zero-width, and control
    characters, NFKC-normalizes the first remaining character, and prefixes with a
    single quote if it could be interpreted as a formula (`=`, `+`, `-`, `@`, full-width
    equivalents, or leading tab/CR). When `allow_numeric=True`, only finite numbers
    (checked via `math.isfinite`) bypass quoting.
    """
    if value is None or value == "":
        return ""
    if allow_numeric:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if math.isfinite(float(value)):
                return str(value)
        else:
            raw_num = str(value).strip()
            if raw_num and not raw_num.startswith("+") and "_" not in raw_num:
                try:
                    num = float(raw_num)
                    if math.isfinite(num):
                        return raw_num
                except ValueError:
                    pass

    text = str(value)
    if text.startswith(("\t", "\r")):
        return "'" + text

    stripped = _strip_leading_invisible_and_space(text)
    if stripped:
        first_norm = unicodedata.normalize("NFKC", stripped[0])
        if any(ch in _FORMULA_CHARS for ch in first_norm):
            return "'" + text
    return text


def sanitize_filename(name: str, fallback: str = "category") -> str:
    """Create a path-traversal-safe, cross-platform filename stem from a category id or label."""
    cleaned = name.replace("/", "_").replace("\\", "_").replace("..", "_")
    cleaned = _SAFE_FILENAME_RE.sub("_", cleaned)
    cleaned = cleaned.strip("_.").lstrip("-").strip("_.")
    if not cleaned:
        cleaned = fallback
    if cleaned.upper() in _WINDOWS_RESERVED_NAMES:
        cleaned = f"cat_{cleaned}"
    cleaned = cleaned[:80].rstrip("_.")
    if not cleaned or cleaned.upper() in _WINDOWS_RESERVED_NAMES:
        return fallback
    return cleaned


def is_safe_http_url(url: str | None) -> bool:
    """Return True only for http:// or https:// URLs with a valid host and no control chars."""
    if not url or not isinstance(url, str):
        return False
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in url):
        return False
    stripped = url.strip()
    if not stripped:
        return False
    parsed = urlparse(stripped)
    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


def safe_json_for_html(obj: Any) -> str:
    """Serialize JSON safely for embedding inside an HTML <script> tag.

    Uses `allow_nan=False` and escapes `<`, `>`, `&`, U+2028, and U+2029 so `</script>`,
    HTML comments, or non-JSON NaN/Infinity tokens can never break or corrupt the script.
    """
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return (
        raw.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _xml_clean(text: Any) -> str:
    if text is None:
        return ""
    return xml_escape(_XML_INVALID_RE.sub("", str(text)))


def _html_escape_attr(text: Any) -> str:
    if text is None:
        return ""
    return html.escape(_XML_INVALID_RE.sub("", str(text)), quote=True)


def _render_csv_string(fieldnames: list[str], rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue()


def _read_csv_manifest(cat_dir: Path) -> set[str]:
    manifest_path = cat_dir / _CSV_MANIFEST_NAME
    if not manifest_path.exists() or manifest_path.is_symlink() or not manifest_path.is_file():
        return set()
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, RecursionError, ValueError):
        return set()
    if not isinstance(raw, dict) or raw.get("tool") != "gmaps-favorites-organizer":
        return set()
    files = raw.get("files")
    if not isinstance(files, list):
        return set()
    valid: set[str] = set()
    for item in files:
        if isinstance(item, str) and item.endswith(".csv") and Path(item).name == item and item not in (".", ".."):
            valid.add(item)
    return valid


def _allocate_category_filename(cat_id: str, used_stems_lower: set[str]) -> str:
    base_stem = sanitize_filename(cat_id)
    stem = base_stem
    if stem.lower() in used_stems_lower:
        digest = hashlib.sha256(cat_id.encode("utf-8")).hexdigest()[:8]
        stem = f"{base_stem[:71]}_{digest}"
        counter = 2
        while stem.lower() in used_stems_lower:
            stem = f"{base_stem[:66]}_{digest}_{counter}"
            counter += 1
    used_stems_lower.add(stem.lower())
    return f"{stem}.csv"


def export_csv(places: list[Place], out_dir: str | Path) -> tuple[Path, Path]:
    """Export master CSV and per-category CSV files safely (atomic 0600, symlink-safe)."""
    out = ensure_safe_output_dir(out_dir)
    master_path = out / "places_organized.csv"
    cat_dir = ensure_safe_output_dir(out / "csv_by_category")

    previous_tool_csvs = _read_csv_manifest(cat_dir)

    master_fields = [
        "Index",
        "Category_ID",
        "Category",
        "Cuisine",
        "Continent",
        "Dietary",
        "Title",
        "Final_Note",
        "Original_Note",
        "Note_Preserved",
        "Confidence",
        "Needs_Review",
        "Google_Categories",
        "Rating",
        "Review_Count",
        "Address",
        "Latitude",
        "Longitude",
        "URL",
        "FTID",
    ]
    master_rows: list[dict[str, Any]] = []
    for idx, p in enumerate(places, start=1):
        master_rows.append(
            {
                "Index": idx,
                "Category_ID": csv_safe_cell(p.category_id),
                "Category": csv_safe_cell(p.category_label or p.category_id),
                "Cuisine": csv_safe_cell(p.cuisine_label or p.cuisine_id or ""),
                "Continent": csv_safe_cell(p.continent_label or p.continent_id or ""),
                "Dietary": csv_safe_cell(", ".join(p.dietary_tags)),
                "Title": csv_safe_cell(p.title),
                "Final_Note": csv_safe_cell(p.final_note),
                "Original_Note": csv_safe_cell(p.existing_note),
                "Note_Preserved": "true" if p.note_preserved else "false",
                "Confidence": csv_safe_cell(p.confidence, allow_numeric=True),
                "Needs_Review": "true" if p.needs_review else "false",
                "Google_Categories": csv_safe_cell(", ".join(p.categories)),
                "Rating": csv_safe_cell(p.rating, allow_numeric=True),
                "Review_Count": csv_safe_cell(p.review_count, allow_numeric=True),
                "Address": csv_safe_cell(p.address),
                "Latitude": csv_safe_cell(p.lat, allow_numeric=True),
                "Longitude": csv_safe_cell(p.lng, allow_numeric=True),
                "URL": csv_safe_cell(p.url),
                "FTID": csv_safe_cell(p.ftid),
            }
        )
    atomic_write_text(
        master_path,
        _render_csv_string(master_fields, master_rows),
        encoding="utf-8-sig",
        newline="",
    )

    by_cat: dict[str, list[Place]] = {}
    for p in places:
        by_cat.setdefault(p.category_id or "other", []).append(p)

    cat_fields = ["Title", "Note", "Cuisine", "Dietary", "Category", "Rating", "Address", "Latitude", "Longitude", "URL"]
    used_stems_lower: set[str] = set()
    written_csvs: set[str] = set()
    for cat_id, items in sorted(by_cat.items()):
        fname = _allocate_category_filename(cat_id, used_stems_lower)
        cpath = cat_dir / fname
        cat_rows = [
            {
                "Title": csv_safe_cell(p.title),
                "Note": csv_safe_cell(p.final_note),
                "Cuisine": csv_safe_cell(p.cuisine_label or ""),
                "Dietary": csv_safe_cell(", ".join(p.dietary_tags)),
                "Category": csv_safe_cell(", ".join(p.categories)),
                "Rating": csv_safe_cell(p.rating, allow_numeric=True),
                "Address": csv_safe_cell(p.address),
                "Latitude": csv_safe_cell(p.lat, allow_numeric=True),
                "Longitude": csv_safe_cell(p.lng, allow_numeric=True),
                "URL": csv_safe_cell(p.url),
            }
            for p in items
        ]
        atomic_write_text(
            cpath,
            _render_csv_string(cat_fields, cat_rows),
            encoding="utf-8-sig",
            newline="",
        )
        written_csvs.add(fname)

    # Only delete old CSV files that were previously created by this tool.
    for old_name in previous_tool_csvs - written_csvs:
        old_path = cat_dir / old_name
        if old_path.is_symlink() or not old_path.is_file():
            continue
        old_path.unlink(missing_ok=True)

    manifest_payload = json.dumps(
        {"tool": "gmaps-favorites-organizer", "files": sorted(written_csvs)},
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    )
    atomic_write_text(cat_dir / _CSV_MANIFEST_NAME, manifest_payload, encoding="utf-8")

    return master_path, cat_dir


def export_kml(
    places: list[Place],
    out_path: str | Path,
    *,
    lang: str = "en",
    title: str | None = None,
) -> Path:
    """Export organized places with valid coordinates to an XML-escaped KML 2.2 file."""
    loc = load_locale(lang)
    doc_title = title or loc.t("default_title")
    by_cat: dict[str, list[Place]] = {}
    for p in places:
        label = p.category_label or loc.category_label(p.category_id)
        by_cat.setdefault(label, []).append(p)

    doc_desc = loc.t("kml_description", total=len(places), categories=len(by_cat))

    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<kml xmlns="http://www.opengis.net/kml/2.2">',
        "  <Document>",
        f"    <name>{_xml_clean(doc_title)}</name>",
        f"    <description>{_xml_clean(doc_desc)}</description>",
    ]

    for cat_label, items in by_cat.items():
        geo_items = [
            p
            for p in items
            if p.lat is not None
            and p.lng is not None
            and not isinstance(p.lat, bool)
            and not isinstance(p.lng, bool)
            and is_valid_lat(float(p.lat))
            and is_valid_lng(float(p.lng))
        ]
        if not geo_items:
            continue
        lines.append("    <Folder>")
        lines.append(f"      <name>{_xml_clean(f'{cat_label} ({len(geo_items)})')}</name>")
        for p in geo_items:
            desc_parts = [p.final_note]
            if p.cuisine_label:
                desc_parts.append(f"{loc.t('kml_cuisine_label')}: {p.cuisine_label}")
            if p.categories:
                desc_parts.append(f"{loc.t('kml_category_label')}: {', '.join(p.categories)}")
            if p.rating is not None and not isinstance(p.rating, bool) and math.isfinite(float(p.rating)):
                rc = p.review_count or 0
                desc_parts.append(f"{loc.t('kml_rating_label')}: {p.rating} ({rc})")
            if p.address:
                desc_parts.append(f"{loc.t('kml_address_label')}: {p.address}")
            if is_safe_http_url(p.url):
                desc_parts.append(f"{loc.t('kml_link_label')}: {p.url}")
            desc = "\n".join(part for part in desc_parts if part)

            lines.append("      <Placemark>")
            lines.append(f"        <name>{_xml_clean(p.title)}</name>")
            lines.append(f"        <description>{_xml_clean(desc)}</description>")
            lines.append("        <Point>")
            lines.append(f"          <coordinates>{float(p.lng)},{float(p.lat)},0</coordinates>")
            lines.append("        </Point>")
            lines.append("      </Placemark>")
        lines.append("    </Folder>")

    lines.append("  </Document>")
    lines.append("</kml>")

    return atomic_write_text(out_path, "\n".join(lines) + "\n", encoding="utf-8")


def export_html_dashboard(
    places: list[Place],
    out_path: str | Path,
    *,
    lang: str = "en",
    title: str | None = None,
) -> Path:
    """Export an offline, XSS-safe, accessible, multi-language interactive HTML dashboard."""
    loc = load_locale(lang)
    all_locales = load_all_locales()
    doc_title = title or loc.t("default_title")

    compact_places: list[dict[str, Any]] = []
    for idx, p in enumerate(places, start=1):
        conf_val = (
            float(p.confidence)
            if isinstance(p.confidence, (int, float))
            and not isinstance(p.confidence, bool)
            and math.isfinite(float(p.confidence))
            else 0.0
        )
        rating_val: float | str = (
            float(p.rating)
            if p.rating is not None
            and not isinstance(p.rating, bool)
            and math.isfinite(float(p.rating))
            else ""
        )
        rc_val: int | str = (
            int(p.review_count)
            if p.review_count is not None
            and not isinstance(p.review_count, bool)
            else ""
        )
        compact_places.append(
            {
                "i": idx,
                "t": p.title,
                "cid": p.category_id or "other",
                "cl": p.category_label or loc.category_label(p.category_id),
                "cuid": p.cuisine_id or "",
                "con": p.continent_id or "",
                "dt": list(p.dietary_tags),
                "n": p.final_note,
                "o": bool(p.note_preserved),
                "rev": bool(p.needs_review),
                "cf": round(conf_val * 100),
                "gc": ", ".join(p.categories),
                "r": rating_val,
                "rc": rc_val,
                "a": p.address or p.neighborhood or "",
                "u": p.url if is_safe_http_url(p.url) else "",
            }
        )

    # Compact locale payload containing only what the dashboard needs
    dash_locales: dict[str, Any] = {}
    for code in SUPPORTED_LOCALES:
        raw = all_locales[code]
        dash_locales[code] = {
            "meta": raw["meta"],
            "ui": raw["ui"],
            "continents": raw["continents"],
            "dietary": raw["dietary"],
            "cuisines": raw["cuisines"],
            "categories": raw["categories"],
        }

    config_payload = {
        "defaultLang": loc.code,
        "customTitle": title or "",
        "places": compact_places,
        "locales": dash_locales,
    }
    embedded_json = safe_json_for_html(config_payload)
    html_text = _render_dashboard_html(
        lang=loc.code,
        direction=loc.direction,
        title=doc_title,
        embedded_json=embedded_json,
    )

    return atomic_write_text(out_path, html_text, encoding="utf-8")


def _render_dashboard_html(lang: str, direction: str, title: str, embedded_json: str) -> str:
    safe_title = _html_escape_attr(title)
    safe_lang = _html_escape_attr(lang)
    safe_dir = "rtl" if direction == "rtl" else "ltr"
    return f"""<!DOCTYPE html>
<html lang="{safe_lang}" dir="{safe_dir}">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:;" />
  <title>{safe_title}</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f4f6f6;
      --surface: #ffffff;
      --surface-alt: #ebf0f0;
      --row-hover: #f5f8f8;
      --active-bg: #dce8e9;
      --border: #d0dbdd;
      --border-strong: #9ab0b4;
      --text: #0e1b1e;
      --text-soft: #24383d;
      --muted: #4f6469;
      --accent: #164e54;
      --accent-ink: #ffffff;
      --review: #9a5710;
      --review-bg: #f6ead8;
      --focus: #164e54;
    }}
    [data-theme="dark"] {{
      color-scheme: dark;
      --bg: #0d1719;
      --surface: #122124;
      --surface-alt: #182b2f;
      --row-hover: #16282c;
      --active-bg: #213a3f;
      --border: #243b40;
      --border-strong: #3d5f66;
      --text: #eaf2f3;
      --text-soft: #c9dbde;
      --muted: #93adb1;
      --accent: #e59a3c;
      --accent-ink: #0b1517;
      --review: #e59a3c;
      --review-bg: #2a2417;
      --focus: #e59a3c;
    }}
    *, *::before, *::after {{ box-sizing: border-box; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans", "Helvetica Neue", Arial, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
      min-height: 100vh;
    }}
    .skip-link {{
      position: absolute;
      inset-inline-start: 12px;
      top: -48px;
      background: var(--accent);
      color: var(--accent-ink);
      padding: 8px 14px;
      border-radius: 4px;
      text-decoration: none;
      font-weight: 600;
      z-index: 100;
    }}
    .skip-link:focus {{ top: 12px; }}
    :focus-visible {{
      outline: 2px solid var(--focus);
      outline-offset: 2px;
    }}
    select, input[type="search"], button {{
      font: inherit;
    }}
    .shell {{
      max-width: 1280px;
      margin: 0 auto;
      padding: 0 20px 32px;
    }}
    .topbar {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      padding: 16px 0 14px;
      border-bottom: 1px solid var(--border);
      margin-bottom: 18px;
    }}
    .title-block {{
      min-width: 0;
    }}
    h1 {{
      margin: 0;
      font-size: 1.25rem;
      font-weight: 700;
      letter-spacing: -0.02em;
      line-height: 1.25;
    }}
    .subtitle {{
      color: var(--muted);
      font-size: 0.84rem;
      margin-top: 2px;
    }}
    .header-actions {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }}
    .select-wrap {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 0.82rem;
      color: var(--muted);
    }}
    select, .btn {{
      height: 32px;
      padding: 0 9px;
      border-radius: 4px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.83rem;
      cursor: pointer;
    }}
    select:hover, .btn:hover {{
      border-color: var(--border-strong);
    }}
    .btn {{
      font-weight: 500;
      white-space: nowrap;
    }}
    .btn[aria-pressed="true"] {{
      background: var(--accent);
      color: var(--accent-ink);
      border-color: var(--accent);
      font-weight: 600;
    }}
    .workspace {{
      display: grid;
      grid-template-columns: 272px minmax(0, 1fr);
      gap: 22px;
      align-items: start;
    }}
    .sidebar {{
      position: sticky;
      top: 12px;
      max-height: calc(100vh - 24px);
      overflow-y: auto;
      padding-inline-end: 4px;
    }}
    .cat-list {{
      display: flex;
      flex-direction: column;
      gap: 1px;
    }}
    .cat-row {{
      width: 100%;
      display: flex;
      align-items: baseline;
      gap: 7px;
      padding: 6px 8px;
      border: 0;
      border-radius: 4px;
      background: transparent;
      color: var(--text-soft);
      font-size: 0.83rem;
      text-align: start;
      cursor: pointer;
      line-height: 1.3;
    }}
    .cat-row:hover {{
      background: var(--surface-alt);
      color: var(--text);
    }}
    .cat-row[aria-pressed="true"] {{
      background: var(--active-bg);
      color: var(--text);
      font-weight: 600;
    }}
    .cat-emoji {{
      flex: 0 0 1.35em;
      text-align: center;
    }}
    .cat-name {{
      flex: 1 1 auto;
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }}
    .cat-count {{
      flex: 0 0 auto;
      font-size: 0.78rem;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
      margin-inline-start: 4px;
    }}
    .cat-row[aria-pressed="true"] .cat-count {{
      color: var(--text);
    }}
    .main-col {{
      min-width: 0;
    }}
    .mobile-list-picker {{
      display: none;
      margin-bottom: 10px;
    }}
    .mobile-list-picker select {{
      width: 100%;
      height: 36px;
    }}
    .toolbar {{
      margin-bottom: 12px;
    }}
    .filter-controls {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      margin-bottom: 10px;
    }}
    .search-input {{
      flex: 1 1 200px;
      min-width: 0;
      height: 32px;
      padding: 0 10px;
      border-radius: 4px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.85rem;
    }}
    .search-input:hover {{
      border-color: var(--border-strong);
    }}
    .filter-select {{
      height: 32px;
      max-width: 158px;
      font-size: 0.81rem;
    }}
    .status-row {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      padding-bottom: 8px;
    }}
    .status-count {{
      font-size: 0.84rem;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
    }}
    .status-actions {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }}
    .places-list {{
      background: var(--surface);
      border-top: 1px solid var(--border);
      border-bottom: 1px solid var(--border);
    }}
    .place-row {{
      padding: 9px 14px;
      border-bottom: 1px solid var(--border);
    }}
    .place-row:last-child {{
      border-bottom: 0;
    }}
    .place-row:hover {{
      background: var(--row-hover);
    }}
    .row-head {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: baseline;
      gap: 6px 14px;
    }}
    .row-title-group {{
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      gap: 8px;
      min-width: 0;
      flex: 1 1 260px;
    }}
    .place-title {{
      font-weight: 600;
      font-size: 0.94rem;
      color: var(--text);
      text-decoration: none;
      word-break: break-word;
      unicode-bidi: plaintext;
    }}
    a.place-title:hover {{
      color: var(--accent);
      text-decoration: underline;
    }}
    .orig-mark {{
      font-size: 0.76rem;
      font-style: italic;
      color: var(--muted);
      white-space: nowrap;
    }}
    .review-mark {{
      font-size: 0.74rem;
      color: var(--review);
      background: var(--review-bg);
      border-radius: 3px;
      padding: 1px 6px;
      line-height: 1.45;
      white-space: nowrap;
      font-variant-numeric: tabular-nums;
    }}
    .row-meta {{
      display: flex;
      flex-wrap: wrap;
      align-items: baseline;
      gap: 4px 12px;
      font-size: 0.81rem;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
      flex-shrink: 0;
    }}
    .row-note {{
      margin: 2px 0 0;
      font-size: 0.87rem;
      color: var(--text-soft);
      line-height: 1.42;
      word-break: break-word;
      unicode-bidi: plaintext;
    }}
    .row-sub {{
      margin-top: 2px;
      font-size: 0.76rem;
      color: var(--muted);
    }}
    .empty-state {{
      text-align: center;
      padding: 40px 20px;
      background: var(--surface);
    }}
    .empty-state h2 {{
      margin: 0 0 6px;
      font-size: 1rem;
    }}
    .empty-state p {{
      margin: 0;
      font-size: 0.88rem;
      color: var(--muted);
    }}
    footer {{
      margin-top: 24px;
      padding-top: 12px;
      border-top: 1px solid var(--border);
      font-size: 0.79rem;
      color: var(--muted);
    }}
    @media (max-width: 859px) {{
      .shell {{ padding: 0 12px 24px; }}
      .workspace {{
        grid-template-columns: 1fr;
        gap: 0;
      }}
      .sidebar {{ display: none; }}
      .mobile-list-picker {{ display: block; }}
      .filter-controls {{
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
      }}
      .search-input {{
        grid-column: 1 / -1;
        width: 100%;
      }}
      .filter-select {{
        max-width: none;
        width: 100%;
        min-width: 0;
      }}
      .place-row {{
        display: flex;
        flex-direction: column;
        padding: 9px 10px;
      }}
      .row-head {{
        display: contents;
      }}
      .row-title-group {{
        order: 1;
        flex: none;
      }}
      .row-note {{
        order: 2;
        margin-top: 3px;
      }}
      .row-meta {{
        order: 3;
        margin-top: 4px;
        font-size: 0.78rem;
      }}
      .row-sub {{
        order: 4;
      }}
    }}
    @media (max-width: 520px) {{
      .filter-controls {{
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 6px;
      }}
      .filter-select {{
        font-size: 0.77rem;
        padding: 0 5px;
      }}
      .header-actions {{
        width: 100%;
        justify-content: space-between;
      }}
      .select-wrap {{
        min-width: 0;
        flex: 1 1 auto;
      }}
      .select-wrap select {{
        min-width: 0;
        max-width: 100%;
      }}
      .status-row {{
        flex-direction: column;
        align-items: flex-start;
      }}
    }}
  </style>
</head>
<body>
  <a class="skip-link" id="skipLink" href="#placesGrid">Skip to places</a>
  <div class="shell">
    <header class="topbar">
      <div class="title-block">
        <h1 id="pageTitle">{safe_title}</h1>
        <div class="subtitle" id="pageSubtitle"></div>
      </div>
      <div class="header-actions">
        <label class="select-wrap" for="langSelect">
          <span id="langLabel">Language</span>
          <select id="langSelect"></select>
        </label>
        <button type="button" class="btn" id="themeToggle"></button>
      </div>
    </header>

    <div class="workspace">
      <aside class="sidebar" aria-label="Lists">
        <nav class="cat-list" id="categoryList" aria-label="Categories"></nav>
      </aside>

      <div class="main-col">
        <div class="mobile-list-picker">
          <select id="categorySelect" aria-label="Lists"></select>
        </div>

        <section class="toolbar" aria-label="Filters">
          <div class="filter-controls">
            <input type="search" id="searchInput" class="search-input" autocomplete="off" />
            <select id="cuisineSelect" class="filter-select" aria-label="Cuisine"></select>
            <select id="continentSelect" class="filter-select" aria-label="Continent"></select>
            <select id="dietarySelect" class="filter-select" aria-label="Dietary"></select>
          </div>
          <div class="status-row">
            <div class="status-count" id="countDisplay" aria-live="polite"></div>
            <div class="status-actions">
              <button type="button" class="btn" id="toggleOriginal" aria-pressed="false"></button>
              <button type="button" class="btn" id="toggleReview" aria-pressed="false"></button>
              <button type="button" class="btn" id="resetBtn"></button>
            </div>
          </div>
        </section>

        <main id="placesGrid" class="places-list"></main>
      </div>
    </div>

    <footer id="footerNote"></footer>
  </div>

  <script type="application/json" id="atlas-data">{embedded_json}</script>
  <script>
    (function () {{
      "use strict";
      const dataEl = document.getElementById("atlas-data");
      const DATA = JSON.parse(dataEl.textContent || "{{}}");
      const PLACES = Array.isArray(DATA.places) ? DATA.places : [];
      const LOCALES = DATA.locales || {{}};

      function own(obj, key) {{
        return obj != null && Object.prototype.hasOwnProperty.call(obj, key) ? obj[key] : undefined;
      }}

      const params = new URLSearchParams(window.location.search || "");
      const qLang = params.get("lang");
      const qTheme = params.get("theme");

      const initialLang = (qLang && own(LOCALES, qLang))
        ? qLang
        : (DATA.defaultLang && own(LOCALES, DATA.defaultLang) ? DATA.defaultLang : "en");

      const state = {{
        lang: initialLang,
        category: "ALL",
        continent: "ALL",
        cuisine: "ALL",
        dietary: "ALL",
        onlyOriginal: false,
        onlyReview: false,
        query: "",
        theme: "light"
      }};

      const el = {{
        skipLink: document.getElementById("skipLink"),
        pageTitle: document.getElementById("pageTitle"),
        pageSubtitle: document.getElementById("pageSubtitle"),
        langLabel: document.getElementById("langLabel"),
        langSelect: document.getElementById("langSelect"),
        themeToggle: document.getElementById("themeToggle"),
        categoryList: document.getElementById("categoryList"),
        categorySelect: document.getElementById("categorySelect"),
        searchInput: document.getElementById("searchInput"),
        cuisineSelect: document.getElementById("cuisineSelect"),
        continentSelect: document.getElementById("continentSelect"),
        dietarySelect: document.getElementById("dietarySelect"),
        toggleOriginal: document.getElementById("toggleOriginal"),
        toggleReview: document.getElementById("toggleReview"),
        resetBtn: document.getElementById("resetBtn"),
        countDisplay: document.getElementById("countDisplay"),
        placesGrid: document.getElementById("placesGrid"),
        footerNote: document.getElementById("footerNote")
      }};

      function fmt(template, vars) {{
        return String(template || "").replace(/\\{{(\\w+)\\}}/g, (_, k) =>
          Object.prototype.hasOwnProperty.call(vars, k) ? String(vars[k]) : ""
        );
      }}

      function loc() {{
        return own(LOCALES, state.lang) || own(LOCALES, "en") || {{}};
      }}

      function enLoc() {{
        return own(LOCALES, "en") || {{}};
      }}

      function t(key, vars) {{
        const bundle = loc();
        const raw = own(bundle.ui, key) || own(enLoc().ui, key) || key;
        return vars ? fmt(raw, vars) : String(raw);
      }}

      function catName(cid, fallbackLabel) {{
        const bundle = loc();
        const hit = own(bundle.categories, cid) || own(enLoc().categories, cid);
        return typeof hit === "string" && hit ? hit : String(fallbackLabel || cid || "");
      }}

      function cuisineName(cuid) {{
        if (!cuid) return "";
        const bundle = loc();
        const hit = own(bundle.cuisines, cuid) || own(enLoc().cuisines, cuid);
        return typeof hit === "string" && hit ? hit : String(cuid);
      }}

      function continentName(con) {{
        if (!con) return "";
        const bundle = loc();
        const hit = own(bundle.continents, con) || own(enLoc().continents, con);
        return typeof hit === "string" && hit ? hit : String(con);
      }}

      function dietaryName(dt) {{
        const bundle = loc();
        const hit = own(bundle.dietary, dt) || own(enLoc().dietary, dt);
        return typeof hit === "string" && hit ? hit : String(dt || "");
      }}

      function splitEmojiLabel(fullLabel) {{
        const str = String(fullLabel || "").trim();
        const idx = str.indexOf(" ");
        if (idx > 0 && idx <= 6) {{
          const first = str.slice(0, idx);
          if (/[^\\u0000-\\u007F]/.test(first) && !/^[A-Za-z\\u00C0-\\u024F\\u0400-\\u04FF\\u0600-\\u06FF\\u0900-\\u097F\\u3040-\\u30FF\\u4E00-\\u9FFF\\uAC00-\\uD7AF]+$/.test(first)) {{
            return {{ emoji: first, name: str.slice(idx + 1).trim() }};
          }}
        }}
        return {{ emoji: "", name: str }};
      }}

      function isSafeUrl(u) {{
        if (!u || typeof u !== "string") return false;
        try {{
          const parsed = new URL(u);
          return parsed.protocol === "http:" || parsed.protocol === "https:";
        }} catch (_) {{
          return false;
        }}
      }}

      function initTheme() {{
        let saved = null;
        try {{ saved = window.localStorage.getItem("gmaps-atlas-theme"); }} catch (_) {{}}
        if (qTheme === "dark" || qTheme === "light") {{
          state.theme = qTheme;
        }} else if (saved === "dark" || saved === "light") {{
          state.theme = saved;
        }} else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {{
          state.theme = "dark";
        }}
        applyTheme();
      }}

      function applyTheme() {{
        document.documentElement.setAttribute("data-theme", state.theme);
        el.themeToggle.textContent = state.theme === "dark" ? t("theme_light") : t("theme_dark");
        el.themeToggle.setAttribute("aria-label", t("theme_toggle"));
      }}

      function populateLangSelect() {{
        el.langSelect.textContent = "";
        Object.keys(LOCALES).forEach(code => {{
          const bundle = own(LOCALES, code) || {{}};
          const meta = bundle.meta || {{}};
          const opt = document.createElement("option");
          opt.value = code;
          opt.textContent = meta.native_name ? (meta.native_name + " (" + code + ")") : code;
          if (code === state.lang) opt.selected = true;
          el.langSelect.appendChild(opt);
        }});
      }}

      function renderStaticText() {{
        const meta = loc().meta || {{}};
        document.documentElement.lang = state.lang;
        document.documentElement.dir = meta.dir === "rtl" ? "rtl" : "ltr";

        const titleText = DATA.customTitle || t("default_title");
        document.title = titleText;
        el.pageTitle.textContent = titleText;
        const uniqueCats = new Set(PLACES.map(p => p.cid)).size;
        const preserved = PLACES.filter(p => p.o).length;
        const rawSub = t("subtitle", {{
          total: PLACES.length,
          categories: uniqueCats,
          preserved: preserved
        }});
        el.pageSubtitle.textContent = rawSub.replace(/\\s*•\\s*/g, ", ");
        el.skipLink.textContent = t("skip_to_content");
        el.langLabel.textContent = t("filter_language");
        el.searchInput.placeholder = t("search_placeholder");
        el.searchInput.setAttribute("aria-label", t("search_label"));
        el.cuisineSelect.setAttribute("aria-label", t("filter_cuisine"));
        el.continentSelect.setAttribute("aria-label", t("filter_continent"));
        el.dietarySelect.setAttribute("aria-label", t("filter_dietary"));
        el.categorySelect.setAttribute("aria-label", t("all_categories"));
        el.toggleOriginal.textContent = t("only_original_notes");
        el.toggleReview.textContent = t("only_review");
        el.resetBtn.textContent = t("reset_filters");
        el.footerNote.textContent = t("footer_privacy");
        applyTheme();
      }}

      function renderControls() {{
        // Cuisines select
        const presentCuisines = Array.from(new Set(PLACES.map(p => p.cuid).filter(Boolean))).sort((a, b) =>
          cuisineName(a).localeCompare(cuisineName(b))
        );
        el.cuisineSelect.textContent = "";
        el.cuisineSelect.style.display = presentCuisines.length > 0 ? "" : "none";
        const allCuiOpt = document.createElement("option");
        allCuiOpt.value = "ALL";
        allCuiOpt.textContent = t("all_cuisines");
        el.cuisineSelect.appendChild(allCuiOpt);
        presentCuisines.forEach(cuid => {{
          const opt = document.createElement("option");
          opt.value = cuid;
          opt.textContent = cuisineName(cuid);
          if (state.cuisine === cuid) opt.selected = true;
          el.cuisineSelect.appendChild(opt);
        }});

        // Continents select
        const presentContinents = Array.from(new Set(PLACES.map(p => p.con).filter(Boolean)));
        el.continentSelect.textContent = "";
        el.continentSelect.style.display = presentContinents.length > 0 ? "" : "none";
        const allConOpt = document.createElement("option");
        allConOpt.value = "ALL";
        allConOpt.textContent = t("all_continents");
        el.continentSelect.appendChild(allConOpt);
        presentContinents.forEach(con => {{
          const opt = document.createElement("option");
          opt.value = con;
          opt.textContent = continentName(con);
          if (state.continent === con) opt.selected = true;
          el.continentSelect.appendChild(opt);
        }});

        // Dietary select
        const presentDietary = Array.from(new Set(PLACES.flatMap(p => p.dt || [])));
        el.dietarySelect.textContent = "";
        el.dietarySelect.style.display = presentDietary.length > 0 ? "" : "none";
        const allDietOpt = document.createElement("option");
        allDietOpt.value = "ALL";
        allDietOpt.textContent = t("filter_dietary");
        el.dietarySelect.appendChild(allDietOpt);
        presentDietary.forEach(dt => {{
          const opt = document.createElement("option");
          opt.value = dt;
          opt.textContent = dietaryName(dt);
          if (state.dietary === dt) opt.selected = true;
          el.dietarySelect.appendChild(opt);
        }});

        // Category sidebar rows + mobile select
        const counts = new Map();
        const catFallbacks = new Map();
        PLACES.forEach(p => {{
          counts.set(p.cid, (counts.get(p.cid) || 0) + 1);
          if (p.cl && !catFallbacks.has(p.cid)) catFallbacks.set(p.cid, p.cl);
        }});
        const catIds = Array.from(counts.keys()).sort((a, b) => (counts.get(b) || 0) - (counts.get(a) || 0));

        el.categoryList.textContent = "";
        el.categorySelect.textContent = "";

        ["ALL", ...catIds].forEach(cid => {{
          const count = cid === "ALL" ? PLACES.length : (counts.get(cid) || 0);
          const fullLabel = cid === "ALL" ? t("all_categories") : catName(cid, catFallbacks.get(cid));
          const parts = cid === "ALL" ? {{ emoji: "", name: fullLabel }} : splitEmojiLabel(fullLabel);

          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "cat-row";
          btn.setAttribute("aria-pressed", String(state.category === cid));
          btn.title = fullLabel;

          if (parts.emoji) {{
            const emojiEl = document.createElement("span");
            emojiEl.className = "cat-emoji";
            emojiEl.setAttribute("aria-hidden", "true");
            emojiEl.textContent = parts.emoji;
            btn.appendChild(emojiEl);
          }}

          const nameEl = document.createElement("span");
          nameEl.className = "cat-name";
          nameEl.textContent = parts.name;
          btn.appendChild(nameEl);

          const countEl = document.createElement("span");
          countEl.className = "cat-count";
          countEl.textContent = String(count);
          btn.appendChild(countEl);

          btn.addEventListener("click", () => {{
            state.category = cid;
            renderControls();
            renderGrid();
          }});
          el.categoryList.appendChild(btn);

          const opt = document.createElement("option");
          opt.value = cid;
          opt.textContent = fullLabel + " (" + count + ")";
          if (state.category === cid) opt.selected = true;
          el.categorySelect.appendChild(opt);
        }});

        el.toggleOriginal.setAttribute("aria-pressed", String(state.onlyOriginal));
        el.toggleReview.setAttribute("aria-pressed", String(state.onlyReview));
      }}

      function renderGrid() {{
        const q = state.query.toLowerCase();
        const filtered = PLACES.filter(p => {{
          if (state.category !== "ALL" && p.cid !== state.category) return false;
          if (state.continent !== "ALL" && p.con !== state.continent) return false;
          if (state.cuisine !== "ALL" && p.cuid !== state.cuisine) return false;
          if (state.dietary !== "ALL" && !(p.dt || []).includes(state.dietary)) return false;
          if (state.onlyOriginal && !p.o) return false;
          if (state.onlyReview && !p.rev) return false;
          if (!q) return true;
          const haystack = [
            p.t, p.n, p.a, p.gc,
            catName(p.cid, p.cl),
            cuisineName(p.cuid),
            continentName(p.con),
            ...(p.dt || []).map(dietaryName)
          ].join(" ").toLowerCase();
          return haystack.includes(q);
        }});

        el.countDisplay.textContent = t("showing_count", {{ shown: filtered.length, total: PLACES.length }});
        el.placesGrid.textContent = "";

        if (filtered.length === 0) {{
          const empty = document.createElement("div");
          empty.className = "empty-state";
          const h2 = document.createElement("h2");
          h2.textContent = t("no_results_title");
          const p = document.createElement("p");
          p.textContent = t("no_results_body");
          empty.appendChild(h2);
          empty.appendChild(p);
          el.placesGrid.appendChild(empty);
          return;
        }}

        const frag = document.createDocumentFragment();
        filtered.forEach(p => {{
          const row = document.createElement("article");
          row.className = "place-row";

          const head = document.createElement("div");
          head.className = "row-head";

          const titleGroup = document.createElement("div");
          titleGroup.className = "row-title-group";

          if (isSafeUrl(p.u)) {{
            const link = document.createElement("a");
            link.className = "place-title";
            link.href = p.u;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            link.textContent = p.t;
            link.title = t("open_in_maps");
            titleGroup.appendChild(link);
          }} else {{
            const span = document.createElement("span");
            span.className = "place-title";
            span.textContent = p.t;
            titleGroup.appendChild(span);
          }}

          if (p.o) {{
            const origMark = document.createElement("span");
            origMark.className = "orig-mark";
            origMark.textContent = t("badge_original_note");
            titleGroup.appendChild(origMark);
          }}

          if (p.rev) {{
            const revMark = document.createElement("span");
            revMark.className = "review-mark";
            const revParts = [t("badge_needs_review")];
            if (typeof p.cf === "number") {{
              revParts.push(t("confidence_label", {{ pct: p.cf }}));
            }}
            revMark.textContent = revParts.join(", ");
            titleGroup.appendChild(revMark);
          }}

          head.appendChild(titleGroup);

          const meta = document.createElement("div");
          meta.className = "row-meta";
          const areaText = p.a || p.gc || "";
          if (areaText) {{
            const areaSpan = document.createElement("span");
            areaSpan.textContent = areaText;
            meta.appendChild(areaSpan);
          }}
          if (p.r !== "") {{
            const ratingSpan = document.createElement("span");
            const rcStr = p.rc !== "" ? " (" + t("reviews_count", {{ count: p.rc }}) + ")" : "";
            ratingSpan.textContent = "★ " + p.r + rcStr;
            meta.appendChild(ratingSpan);
          }}
          if (meta.childNodes.length > 0) {{
            head.appendChild(meta);
          }}

          row.appendChild(head);

          if (p.n) {{
            const noteEl = document.createElement("p");
            noteEl.className = "row-note";
            noteEl.textContent = p.n;
            row.appendChild(noteEl);
          }}

          const subParts = [];
          if (state.category === "ALL") {{
            subParts.push(catName(p.cid, p.cl));
          }}
          if (p.dt && p.dt.length > 0) {{
            subParts.push(p.dt.map(dietaryName).join(", "));
          }}
          if (subParts.length > 0) {{
            const subEl = document.createElement("div");
            subEl.className = "row-sub";
            subEl.textContent = subParts.join(" — ");
            row.appendChild(subEl);
          }}

          frag.appendChild(row);
        }});
        el.placesGrid.appendChild(frag);
      }}

      el.langSelect.addEventListener("change", () => {{
        if (own(LOCALES, el.langSelect.value)) {{
          state.lang = el.langSelect.value;
        }}
        renderStaticText();
        renderControls();
        renderGrid();
      }});

      el.themeToggle.addEventListener("click", () => {{
        state.theme = state.theme === "dark" ? "light" : "dark";
        try {{ window.localStorage.setItem("gmaps-atlas-theme", state.theme); }} catch (_) {{}}
        applyTheme();
      }});

      el.categorySelect.addEventListener("change", () => {{
        state.category = el.categorySelect.value;
        renderControls();
        renderGrid();
      }});

      el.searchInput.addEventListener("input", () => {{
        state.query = el.searchInput.value.trim();
        renderGrid();
      }});

      el.cuisineSelect.addEventListener("change", () => {{
        state.cuisine = el.cuisineSelect.value;
        renderGrid();
      }});

      el.continentSelect.addEventListener("change", () => {{
        state.continent = el.continentSelect.value;
        renderGrid();
      }});

      el.dietarySelect.addEventListener("change", () => {{
        state.dietary = el.dietarySelect.value;
        renderGrid();
      }});

      el.toggleOriginal.addEventListener("click", () => {{
        state.onlyOriginal = !state.onlyOriginal;
        renderControls();
        renderGrid();
      }});

      el.toggleReview.addEventListener("click", () => {{
        state.onlyReview = !state.onlyReview;
        renderControls();
        renderGrid();
      }});

      el.resetBtn.addEventListener("click", () => {{
        state.category = "ALL";
        state.continent = "ALL";
        state.cuisine = "ALL";
        state.dietary = "ALL";
        state.onlyOriginal = false;
        state.onlyReview = false;
        state.query = "";
        el.searchInput.value = "";
        renderControls();
        renderGrid();
      }});

      document.addEventListener("keydown", (e) => {{
        if (e.key === "/" && document.activeElement !== el.searchInput && document.activeElement.tagName !== "SELECT") {{
          e.preventDefault();
          el.searchInput.focus();
        }} else if (e.key === "Escape" && document.activeElement === el.searchInput) {{
          state.query = "";
          el.searchInput.value = "";
          renderGrid();
        }}
      }});

      initTheme();
      populateLangSelect();
      renderStaticText();
      renderControls();
      renderGrid();
    }})();
  </script>
</body>
</html>
"""
