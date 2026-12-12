# Contributing to gmaps-favorites-organizer

Contributions are warmly welcomed — especially native-speaker translation improvements, regional dishes and cuisines from underrepresented regions, and bug reports.

> **Privacy rule:** Never commit or attach personal Google Takeout exports, real saved-place URLs, list IDs, XSRF tokens, Chrome profiles, or home directory paths. All test fixtures and examples must use invented places and synthetic IDs.

## Development Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# Run full test suite and linter
pytest -v
ruff check src tests
```

## Adding or Improving a Language

All UI strings, category names, cuisine names, continent names, dietary labels, and note templates live in one JSON file per locale under:

```
src/gmaps_organizer/data/locales/<lang>.json
```

### Improving an existing translation

1. Edit `src/gmaps_organizer/data/locales/<code>.json`.
2. Keep every key and `{placeholder}` identical to `en.json`.
3. Run `pytest tests/test_locales.py` to verify exact key and placeholder parity.

### Adding a new language

1. Copy `src/gmaps_organizer/data/locales/en.json` to `src/gmaps_organizer/data/locales/<bcp47-code>.json`.
2. Update `meta` (`code`, `name`, `native_name`, and `"dir": "rtl"` for right-to-left languages).
3. Translate all string values while keeping `{placeholders}` intact.
4. Add the new code to `SUPPORTED_LOCALES` in `src/gmaps_organizer/i18n.py`.
5. Run `pytest tests/test_locales.py`.

## Adding a Cuisine, Dish, or Category

Food taxonomy is data-driven under `src/gmaps_organizer/data/taxonomy/`:

- `cuisines.json`: global cuisines mapped to continents (`africa`, `asia`, `europe`, `north_america`, `south_america`, `oceania`).
- `default.json`: the default 30-list global preset.
- `turkish_24.json`: the detailed 24-list Turkish preset.
- `dietary.json`: strictly evidence-based dietary keywords and negation phrases.

When adding keywords:
1. Include both **native script** and **common Latin transliterations** where applicable.
2. Avoid overly generic single words that cause false positives (e.g., `"bar"` vs `"barber"`). Add `exclude_keywords` when a compound phrase could collide.
3. Add positive and negative test cases to `tests/test_classifier_world.py`.
4. If adding a brand-new cuisine or category ID, add its label to every locale JSON in `src/gmaps_organizer/data/locales/` and run `pytest tests/test_locales.py`.
