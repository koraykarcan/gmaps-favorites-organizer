# Security Policy

## Reporting a Vulnerability

Please report suspected security vulnerabilities privately using **GitHub Private Vulnerability Reporting**:

- https://github.com/koraykarcan/gmaps-favorites-organizer/security/advisories/new

Please do **not** open public GitHub issues for security bugs, and do **not** include personal Google Takeout exports, live tokens, or account list IDs in your report.

## Security Design & Scope

The following properties are treated as security invariants and covered by unit/regression tests:

- **HTML dashboard & static site safety**:
  - Untrusted place titles, notes, addresses, reviews, and URLs are serialized with `allow_nan=False` and `</script>` / `<` / `>` / `&` / U+2028 / U+2029 escaping, rendered via `textContent` only (no `innerHTML`), and looked up via `Object.prototype.hasOwnProperty.call` guards so prototype keys (`constructor`, `toString`, `__proto__`) cannot break rendering.
  - HTML attributes use `html.escape(..., quote=True)` and links require `http`/`https` without control characters.
  - Both generated dashboards (`site/demo.html`) and the landing page (`site/index.html`) ship with a strict Content-Security-Policy meta tag (`default-src 'none'`).
- **CSV & KML output safety**:
  - CSV formula-injection neutralization strips leading ASCII/Unicode whitespace, newlines, BOM, zero-width, and control characters, NFKC-normalizes the first remaining character (covering full-width `＝＋－＠`), and uses `math.isfinite` for `allow_numeric` cells.
  - Per-category CSV filenames avoid path traversal, collisions, leading `-`, and Windows reserved device names.
  - KML exports strip all characters illegal in XML 1.0 (including surrogates, U+FFFE, and U+FFFF), XML-escape text, and omit places with non-finite or out-of-range coordinates.
- **Filesystem & symlink safety**:
  - Directory imports skip symlinks.
  - Output directories, `csv_by_category`, and output file targets refuse symlinks.
  - All JSON, CSV, KML, and HTML outputs are written atomically through uniquely named `0600` temp files in the same directory followed by `os.replace`, and newly created output directories use `0700` on POSIX systems (with Windows-compatible fallbacks).
  - Re-running CSV export deletes only stale per-category CSV files tracked in this tool's manifest, never user-created CSVs.
- **Enricher network & privacy controls**:
  - Optional enrichment only connects over `https://` on port 443 to `www.google.com` or `maps.google.com`, rejecting userinfo and backslashes on initial URLs and redirects, capping responses at 5 MiB, and dropping non-finite or out-of-range coordinates/ratings.
  - Before making enrichment requests, the CLI prints a one-line notice stating that place title, place ID (FTID), and coordinates (if present) are sent to Google Maps, and that personal notes and street addresses are not sent.
- **Optional sync guardrails**:
  - CDP endpoints require `http://` or `ws://` on loopback (`127.0.0.1`, `localhost`, `::1`) with an explicit port, no userinfo, and verification that `webSocketDebuggerUrl` from `/json/version` (with redirects disabled) is also loopback.
  - Browser tab selection requires strict `https://www.google.com/maps` or `https://maps.google.com/maps` (port 443, no userinfo); the tab origin is re-checked immediately before every request and requests are issued to an absolute URL on that validated origin.
  - Only the four endpoints `getlist`, `createitem`, `updateitem`, and `deleteitem` are permitted; no endpoint that shares lists or alters visibility can be called.
  - Runtime tokens live in memory only, are validated against delimiter/whitespace/length constraints, and are redacted (along with query strings) from all `SyncError` and wrapped Playwright error messages.
  - Non-empty live destination notes are never overwritten (reported as skipped); source removal requires post-note-update `getlist` verification confirming both the item and expected note are present (and refuses removal if a live source note is missing from the destination); lists returning `>= limit` items are treated as possibly truncated and writes are refused; duplicate FTIDs are deduplicated or skipped when conflicting.

## Known Limits

- Optional enrichment and sync rely on unofficial Google Maps endpoints that may change or stop working without notice.
- Windows filesystem behavior is implemented with cross-platform APIs (`os.replace`, `tempfile.mkstemp`, reserved-name handling) but has not been manually tested on a Windows host.
- CI GitHub Pages deployment scopes `pages: write` and `id-token: write` to the `deploy` job only and pins GitHub Actions to commit SHAs.
