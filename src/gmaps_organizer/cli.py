"""Command-line interface for gmaps-favorites-organizer."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from gmaps_organizer import __version__
from gmaps_organizer.classifier import classify_places
from gmaps_organizer.enricher import ENRICH_DISCLOSURE_LINE, enrich_places
from gmaps_organizer.exporters import export_csv, export_html_dashboard, export_kml
from gmaps_organizer.fs_safe import ensure_safe_output_dir
from gmaps_organizer.i18n import list_locales, load_locale
from gmaps_organizer.importer import import_takeout, load_places_json, save_places_json
from gmaps_organizer.sync import (
    PlaywrightCDPAdapter,
    RuntimeTokens,
    SyncConfig,
    SyncError,
    default_chrome_profile_dir,
    execute_sync,
    validate_cdp_url,
)
from gmaps_organizer.taxonomy import list_presets, load_taxonomy


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gmaps-organizer",
        description=(
            "Organize Google Takeout Saved Places into emoji-named global food & travel lists, "
            "generate concise notes without touching existing user notes, and export CSV/KML/HTML."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    # 1. import
    p_imp = sub.add_parser("import", help="Import Google Takeout CSV, GeoJSON, or directory of files.")
    p_imp.add_argument("input", help="Path to Takeout CSV, GeoJSON ('Saved Places.json'), or directory.")
    p_imp.add_argument("-o", "--output", default="places_imported.json", help="Output JSON path.")
    p_imp.add_argument("--no-deduplicate", action="store_true", help="Keep duplicate FTIDs/URLs.")

    # 2. enrich
    p_enr = sub.add_parser(
        "enrich",
        help="Optional: fetch public metadata via Google's undocumented preview endpoint.",
    )
    p_enr.add_argument("input", help="Path to imported places JSON.")
    p_enr.add_argument("-o", "--output", default="places_enriched.json", help="Output enriched JSON path.")
    p_enr.add_argument("--lang", default="en", help="Language code for metadata (default: en).")
    p_enr.add_argument("--region", default="US", help="Region code for metadata (default: US).")
    p_enr.add_argument("--workers", type=int, default=4, help="Concurrent workers (default: 4).")
    p_enr.add_argument("--rate-limit", type=float, default=0.35, help="Min seconds between requests (default: 0.35).")
    p_enr.add_argument("--timeout", type=float, default=12.0, help="Per-request timeout in seconds.")
    p_enr.add_argument("--retries", type=int, default=3, help="Retry attempts with exponential backoff.")
    p_enr.add_argument("--force", action="store_true", help="Re-fetch places that were already enriched.")

    # 3. classify
    p_cls = sub.add_parser("classify", help="Classify places into category lists, cuisines, and dietary tags.")
    p_cls.add_argument("input", help="Path to imported or enriched places JSON.")
    p_cls.add_argument("-o", "--output", default="places_classified.json", help="Output classified JSON path.")
    p_cls.add_argument("--lang", default="en", help="Output language for list names and generated notes (default: en).")
    p_cls.add_argument("--preset", default="global", help="Taxonomy preset: 'global' (default) or 'turkish-24'.")
    p_cls.add_argument("--taxonomy", default=None, help="Path to a custom taxonomy JSON file.")
    p_cls.add_argument("--min-confidence", type=float, default=0.35, help="Minimum confidence threshold (0-1).")

    # 4. export
    p_exp = sub.add_parser("export", help="Export classified places to CSV, KML, and offline HTML dashboard.")
    p_exp.add_argument("input", help="Path to classified places JSON.")
    p_exp.add_argument("-o", "--out-dir", default="out", help="Output directory (default: out).")
    p_exp.add_argument("--lang", default="en", help="Default dashboard and KML language (default: en).")
    p_exp.add_argument(
        "--formats",
        default="all",
        help="Comma-separated formats: csv,kml,html or 'all' (default: all).",
    )
    p_exp.add_argument("--title", default=None, help="Custom title for HTML dashboard and KML document.")

    # 5. run (end-to-end convenience pipeline)
    p_run = sub.add_parser("run", help="Run import -> [optional enrich] -> classify -> export in one step.")
    p_run.add_argument("input", help="Path to Takeout CSV, GeoJSON, or directory.")
    p_run.add_argument("-o", "--out-dir", default="out", help="Output directory (default: out).")
    p_run.add_argument("--lang", default="en", help="Language code (default: en).")
    p_run.add_argument("--region", default="US", help="Region code for enrichment (default: US).")
    p_run.add_argument("--preset", default="global", help="Taxonomy preset ('global' or 'turkish-24').")
    p_run.add_argument("--taxonomy", default=None, help="Path to a custom taxonomy JSON file.")
    p_run.add_argument("--enrich", action="store_true", help="Also call public enrichment endpoint (off by default).")
    p_run.add_argument("--rate-limit", type=float, default=0.35, help="Min seconds between enrichment requests.")
    p_run.add_argument("--formats", default="all", help="Export formats: csv,kml,html or 'all'.")
    p_run.add_argument("--title", default=None, help="Custom dashboard/KML title.")

    # 6. sync (optional)
    p_syn = sub.add_parser(
        "sync",
        help="Optional: sync classified places to Google Maps lists over localhost Chrome CDP (preview/dry-run by default; --apply writes).",
    )
    p_syn.add_argument("input", help="Path to classified places JSON.")
    p_syn.add_argument("--config", required=True, help="Path to user's list IDs JSON config.")
    p_syn.add_argument("--cdp-url", default="http://127.0.0.1:9222", help="Localhost Chrome CDP URL.")
    p_syn.add_argument(
        "--profile-dir",
        default=str(default_chrome_profile_dir()),
        help="Dedicated Chrome profile directory (outside the repository).",
    )
    p_syn.add_argument("--lang", default="en", help="Language code (default: en).")
    p_syn.add_argument("--region", default="US", help="Region code (default: US).")
    p_syn.add_argument("--apply", action="store_true", help="Actually write changes (default is dry-run).")
    p_syn.add_argument(
        "--remove-from-source",
        action="store_true",
        help="Also remove verified places from source_list_id (requires --apply).",
    )

    # 7. list
    p_lst = sub.add_parser("list", help="List supported languages, taxonomy presets, categories, or cuisines.")
    p_lst.add_argument(
        "resource",
        choices=["languages", "presets", "categories", "cuisines"],
        help="What to list.",
    )
    p_lst.add_argument("--lang", default="en", help="Language for category/cuisine labels (default: en).")
    p_lst.add_argument("--preset", default="global", help="Preset for 'categories' listing (default: global).")
    p_lst.add_argument("--taxonomy", default=None, help="Custom taxonomy JSON file.")

    return parser


def _cmd_import(args: argparse.Namespace) -> int:
    places = import_takeout(args.input, deduplicate=not args.no_deduplicate)
    save_places_json(places, args.output)
    print(f"Imported {len(places)} places -> {args.output}")
    return 0


def _cmd_enrich(args: argparse.Namespace) -> int:
    places = load_places_json(args.input)
    print(ENRICH_DISCLOSURE_LINE)

    def _progress(done: int, total: int, ok: int) -> None:
        if done % 25 == 0 or done == total:
            print(f"Enriched {done}/{total} (ok: {ok})")

    enriched = enrich_places(
        places,
        lang=args.lang,
        region=args.region,
        workers=args.workers,
        rate_limit=args.rate_limit,
        timeout=args.timeout,
        retries=args.retries,
        checkpoint_path=args.output,
        force=args.force,
        progress_callback=_progress,
    )
    ok_cnt = sum(1 for p in enriched if p.enrich_status == "ok")
    print(f"Saved {len(enriched)} places (ok: {ok_cnt}) -> {args.output}")
    return 0


def _cmd_classify(args: argparse.Namespace) -> int:
    places = load_places_json(args.input)
    classified = classify_places(
        places,
        preset=args.preset,
        custom_taxonomy=args.taxonomy,
        lang=args.lang,
        min_confidence=args.min_confidence,
    )
    save_places_json(classified, args.output)
    review_cnt = sum(1 for p in classified if p.needs_review)
    preserved_cnt = sum(1 for p in classified if p.note_preserved)
    print(
        f"Classified {len(classified)} places -> {args.output} "
        f"(preserved notes: {preserved_cnt}, needs review: {review_cnt})"
    )
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    places = load_places_json(args.input)
    out_dir = ensure_safe_output_dir(Path(args.out_dir))
    formats = {f.strip().lower() for f in args.formats.split(",") if f.strip()}
    if "all" in formats:
        formats = {"csv", "kml", "html"}

    written: list[str] = []
    if "csv" in formats:
        master_csv, cat_dir = export_csv(places, out_dir)
        written.append(f"CSV: {master_csv} + {cat_dir}")
    if "kml" in formats:
        kml_path = export_kml(places, out_dir / "places_organized.kml", lang=args.lang, title=args.title)
        written.append(f"KML: {kml_path}")
    if "html" in formats:
        html_path = export_html_dashboard(places, out_dir / "index.html", lang=args.lang, title=args.title)
        written.append(f"HTML: {html_path}")

    for line in written:
        print(line)
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    out_dir = ensure_safe_output_dir(Path(args.out_dir))

    places = import_takeout(args.input)
    save_places_json(places, out_dir / "places_imported.json")
    print(f"[1/4] Imported {len(places)} places")

    if args.enrich:
        print(ENRICH_DISCLOSURE_LINE)
        places = enrich_places(
            places,
            lang=args.lang,
            region=args.region,
            rate_limit=args.rate_limit,
            checkpoint_path=out_dir / "places_enriched.json",
        )
        ok_cnt = sum(1 for p in places if p.enrich_status == "ok")
        print(f"[2/4] Enriched {ok_cnt}/{len(places)} places")
    else:
        print("[2/4] Skipping online enrichment (title-only mode; pass --enrich to fetch public metadata)")

    places = classify_places(
        places,
        preset=args.preset,
        custom_taxonomy=args.taxonomy,
        lang=args.lang,
    )
    classified_path = out_dir / "places_classified.json"
    save_places_json(places, classified_path)
    review_cnt = sum(1 for p in places if p.needs_review)
    print(f"[3/4] Classified {len(places)} places (needs review: {review_cnt})")

    formats = {f.strip().lower() for f in args.formats.split(",") if f.strip()}
    if "all" in formats:
        formats = {"csv", "kml", "html"}
    if "csv" in formats:
        export_csv(places, out_dir)
    if "kml" in formats:
        export_kml(places, out_dir / "places_organized.kml", lang=args.lang, title=args.title)
    if "html" in formats:
        export_html_dashboard(places, out_dir / "index.html", lang=args.lang, title=args.title)
    print(f"[4/4] Exported ({', '.join(sorted(formats))}) -> {out_dir}")
    return 0


def _cmd_sync(args: argparse.Namespace) -> int:
    validate_cdp_url(args.cdp_url)
    if args.remove_from_source and not args.apply:
        print("Notice: --remove-from-source is shown in dry-run plan only until --apply is also passed.")

    places = load_places_json(args.input)
    cfg = SyncConfig.from_file(args.config)
    cfg.lang = args.lang
    cfg.region = args.region

    print("Notice: Google Maps sync is optional and uses unofficial endpoints.")
    print(f"Mode: {'APPLY (writes enabled)' if args.apply else 'DRY-RUN (no writes)'}")
    print(f"Recommended dedicated Chrome profile dir: {args.profile_dir}")

    with PlaywrightCDPAdapter(args.cdp_url) as adapter:
        tokens = None
        if args.apply:
            candidates = adapter.extract_candidate_tokens()
            if not candidates:
                raise SyncError("Could not locate runtime tokens in the open Google Maps tab.")
            # Tokens remain strictly in memory (never written or logged).
            tokens = RuntimeTokens(add=candidates[0], upd=candidates[0], delete=candidates[0])
        report = execute_sync(
            places,
            cfg,
            adapter,
            tokens=tokens,
            apply=args.apply,
            remove_from_source=args.remove_from_source,
        )

    print(
        f"Sync {'completed' if args.apply else 'dry-run plan'}: "
        f"planned={len(report.planned)}, added={report.added}, "
        f"notes_updated={report.notes_updated}, removed={report.removed_from_source}, "
        f"skipped_no_ftid={report.skipped_no_ftid}, skipped_unmapped={report.skipped_unmapped_category}, "
        f"skipped_existing_note={report.skipped_existing_note}, "
        f"skipped_source_note_unverified={report.skipped_source_note_unverified}, "
        f"skipped_duplicate_ftid={report.skipped_duplicate_ftid}"
    )
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    if args.resource == "languages":
        for loc in list_locales():
            print(f"{loc['code']:8s}  {loc['dir']:3s}  {loc['name']:22s}  {loc['native_name']}")
        return 0

    if args.resource == "presets":
        for pr in list_presets():
            print(f"{pr['id']:12s}  ({pr['category_count']:2d} lists)  {pr['name']} — {pr['description']}")
        return 0

    tax = load_taxonomy(preset=args.preset, custom_path=args.taxonomy)
    loc = load_locale(args.lang)

    if args.resource == "categories":
        for rule in tax.categories:
            label = loc.category_label(rule.id, rule.emoji, rule.default_name)
            print(f"{rule.id:22s}  {label}")
        return 0

    if args.resource == "cuisines":
        for rule in tax.cuisines:
            cname = loc.cuisine_label(rule.id, rule.default_name)
            cont = loc.continent_label(rule.continent)
            print(f"{rule.id:28s}  [{cont}]  {cname}")
        return 0

    return 1


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "import":
            return _cmd_import(args)
        if args.command == "enrich":
            return _cmd_enrich(args)
        if args.command == "classify":
            return _cmd_classify(args)
        if args.command == "export":
            return _cmd_export(args)
        if args.command == "run":
            return _cmd_run(args)
        if args.command == "sync":
            return _cmd_sync(args)
        if args.command == "list":
            return _cmd_list(args)
        parser.print_help()
        return 2
    except (FileNotFoundError, OSError, ValueError, csv.Error, RecursionError, UnicodeDecodeError, SyncError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
