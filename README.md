![Google Maps Favorites Organizer](docs/images/banner.png)

# gmaps-favorites-organizer

Reads your Google Takeout file and sorts hundreds of saved Google Maps places into lists such as noodles, coffee, and museums, each with a short note.

[![CI](https://github.com/koraykarcan/gmaps-favorites-organizer/actions/workflows/ci.yml/badge.svg)](https://github.com/koraykarcan/gmaps-favorites-organizer/actions/workflows/ci.yml)

[Live demo](https://koraykarcan.github.io/gmaps-favorites-organizer/) | [Türkçe](README.tr.md)

- Runs offline on your computer with Python 3.10+ and no extra packages.
- Keeps your own notes untouched and adds short notes only where a place has none.
- Exports a self-contained HTML list, CSV files, and KML in 15 languages (including Arabic RTL).

![Offline dashboard showing 42 sample places](site/assets/demo-screenshot.png)

## Quick start

```bash
git clone https://github.com/koraykarcan/gmaps-favorites-organizer.git
cd gmaps-favorites-organizer
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

gmaps-organizer run examples/sample_takeout.csv -o out --lang en
```

Export your places from [Google Takeout](https://takeout.google.com/) by selecting **Saved** (CSV) or **Maps (your places)** (GeoJSON), then pass that file or folder in place of `examples/sample_takeout.csv`.

See [docs/GUIDE.md](docs/GUIDE.md) for presets, custom lists, optional enrichment, and Google Maps list sync.

Not affiliated with Google. Optional lookups (`--enrich`) and list sync (`sync`) use unofficial Google Maps endpoints; sync previews changes by default and writes only with `--apply`.

MIT — gmaps-favorites-organizer contributors. See [LICENSE](LICENSE).
