# Guide

This guide covers Takeout exports, step-by-step commands, presets, custom lists, languages, optional enrichment, and Google Maps list sync.

Back to [README.md](../README.md) | [README.tr.md](../README.tr.md)

## Getting your Google Takeout file

1. Open [Google Takeout](https://takeout.google.com/) and click **Deselect all**.
2. Select **Saved** (exports CSV files such as `Favourite places.csv` or localized equivalents) and/or **Maps (your places)** (exports GeoJSON `Saved Places.json`).
3. Download and unzip the archive locally.
4. Pass the CSV file, GeoJSON file, or the `Saved/` directory to `gmaps-organizer`.

Takeout CSV headers are detected automatically across languages (and by URL column content if the header language is unrecognized). GeoJSON support follows Takeout's `FeatureCollection` format (`examples/sample_takeout.geojson`).

## Commands

Run everything offline in one command:

```bash
gmaps-organizer run path/to/takeout.csv -o out --lang en
```

Or run each stage separately:

```bash
# 1. Import Takeout CSV, GeoJSON, or folder
gmaps-organizer import path/to/Takeout/Saved/ -o work/imported.json

# 2. (Optional) Fetch public place details from Google Maps
gmaps-organizer enrich work/imported.json -o work/enriched.json --lang en --region US

# 3. Sort into lists and generate short notes where empty
gmaps-organizer classify work/enriched.json -o work/classified.json --lang en --preset global

# 4. Export HTML, KML, and CSV files
gmaps-organizer export work/classified.json -o out --lang en
```

Inspect available options:

```bash
gmaps-organizer list languages
gmaps-organizer list presets
gmaps-organizer list categories --preset global --lang en
gmaps-organizer list categories --preset turkish-24 --lang tr
gmaps-organizer list cuisines --lang en
```

## Presets and custom lists

- **`global` (default)**: 32 lists across food, drink, markets, sights, museums, parks, hotels, shopping, wellness, transport, and `Other / Needs Review`, paired with 26 cuisines across 6 continents.
- **`turkish-24`**: 24 detailed Turkish food and travel lists (Lahmacun, Pide, Köfte, Kebap, Döner, Çorba, Esnaf Lokantası, Börek & Simit, and more) plus `Other / Needs Review`.
- **Custom lists**: Copy [`examples/custom_taxonomy.example.json`](../examples/custom_taxonomy.example.json), edit your categories and keywords, and pass `--taxonomy your_lists.json`. Global cuisines and dietary rules are inherited automatically.

## How sorting and notes work

- **Your notes stay untouched**: Places that already have a note are kept verbatim.
- **Generated notes**: Empty notes receive a short localized `Cuisine or place type | highlight` summary.
- **Unicode-safe matching**: Handles native scripts (Arabic, Devanagari, Cyrillic, Greek, Japanese, Korean, Chinese, Thai), Turkish `İ`/`ı`, diacritics, and strict word boundaries so `bar` does not match `barber`.
- **Evidence-only dietary tags**: `vegan`, `vegetarian`, `halal`, `kosher`, and `gluten_free` are added only when explicit, non-negated text evidence appears.
- **Needs review**: Low-confidence places are routed to `Other / Needs Review` instead of guessing, and show their confidence score in the dashboard.

## Outputs

- **`index.html`**: Single self-contained offline dashboard with search, list sidebar, cuisine/continent/dietary filters, 15-language switcher, Arabic RTL, and light/dark themes. Strict CSP (`default-src 'none'`), zero external requests, and DOM-escaped rendering.
- **`places_organized.kml`**: KML 2.2 file for Google My Maps with XML-escaped text and valid coordinates only.
- **`places_organized.csv` and `csv_by_category/`**: Formula-safe CSVs with cross-platform filenames and `0600` file permissions.

## Supported languages (15)

| Code | Language | Native name | Direction |
| :--- | :--- | :--- | :---: |
| `en` | English (default & fallback) | English | LTR |
| `tr` | Turkish | Türkçe | LTR |
| `es` | Spanish | Español | LTR |
| `pt` | Portuguese | Português | LTR |
| `fr` | French | Français | LTR |
| `de` | German | Deutsch | LTR |
| `it` | Italian | Italiano | LTR |
| `ru` | Russian | Русский | LTR |
| `ar` | Arabic | العربية | RTL |
| `hi` | Hindi | हिन्दी | LTR |
| `id` | Indonesian | Bahasa Indonesia | LTR |
| `ja` | Japanese | 日本語 | LTR |
| `ko` | Korean | 한국어 | LTR |
| `zh-Hans` | Chinese (Simplified) | 简体中文 | LTR |
| `sw` | Swahili | Kiswahili | LTR |

Translations outside English are machine-made; native-speaker fixes are welcome via [CONTRIBUTING.md](../CONTRIBUTING.md).

## Optional enrichment (`--enrich`)

Classification works completely offline from place titles alone. Passing `--enrich` (or running `gmaps-organizer enrich`) fetches public categories, ratings, and short summaries via unofficial Google Maps endpoints for higher accuracy.

Before sending any request, the CLI prints a privacy notice. Only each place's title, place ID (`FTID`), and coordinates (if present) are sent; your personal notes and street addresses are never sent. Unofficial endpoints may change or stop working without notice.

## Optional Google Maps list sync (`sync`)

`sync` writes organized lists back to your Google Maps account through your own logged-in Chrome browser over a local Chrome DevTools Protocol (CDP) port. It uses unofficial Google Maps `entitylist` endpoints that may break or conflict with Google's Terms of Service.

Install the optional Playwright dependency first:

```bash
pip install -e ".[sync]"
```

Run a dry-run preview (the default — writes nothing):

```bash
gmaps-organizer sync work/classified.json --config my_list_ids.json --cdp-url http://127.0.0.1:9222
```

Add `--apply` to write changes, and `--remove-from-source` only if you want verified items removed from the original list.

Built-in safeguards:

- **Preview by default**: `--apply` is required before any write.
- **Localhost CDP only**: Refuses non-localhost CDP URLs and verifies loopback debugger URLs.
- **Strict origin and endpoint allowlist**: Connects only to `https://www.google.com/maps` or `https://maps.google.com/maps` tabs, and allows only `getlist`, `createitem`, `updateitem`, and `deleteitem` (no list sharing or visibility changes).
- **In-memory tokens only**: Runtime tokens are never written to disk and are redacted from error messages.
- **Live-note protection and verified ordering**: Never overwrites a non-empty live note, verifies each addition and note via `getlist` before any source removal, stops on the first error, and refuses writes on truncated lists.

For security details and reporting, see [SECURITY.md](../SECURITY.md).
