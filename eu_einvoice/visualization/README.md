# XRechnung Visualization (vendored)

HTML visualization stylesheets from
[itplr-kosit/xrechnung-visualization](https://github.com/itplr-kosit/xrechnung-visualization).
Upstream license: Apache-2.0 (`LICENSE` in this folder).

**Pinned release:** `v2026-10-13` (compatible with XRechnung 3.0)

All files in this folder except this README are byte-identical to the upstream tag. They are excluded from the whitespace, prettier and eslint hooks so that a refresh stays byte-identical.

## Included files

Runtime assets for CII / UBL → intermediate XR XML → HTML, from `src/xsl/` (the PDF/FOP path is not vendored):

- `cii-xr.xsl`, `ubl-invoice-xr.xsl`, `ubl-creditnote-xr.xsl`
- `common-xr.xsl`, `functions.xsl`
- `xrechnung-html.xsl`, `xrechnung-viewer.css`, `xrechnung-viewer.js`, `FileSaver-v2.0.5.js`
- `l10n/de.xml`, `l10n/en.xml`

Sample invoices for tests, from `src/test/instances/`:

- `test_instances/included-notes-bg-1-uncefact.xml` (CII)
- `test_instances/maxRechnung_ubl.xml` (UBL)

## Refresh

1. Check out the desired tag from the KoSIT repository.
2. Copy the files listed above into this directory (keep `l10n/` and `test_instances/`).
3. Update the pinned release in this README.
