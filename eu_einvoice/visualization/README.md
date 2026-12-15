# XRechnung Visualization (vendored)

HTML visualization stylesheets from
[itplr-kosit/xrechnung-visualization](https://github.com/itplr-kosit/xrechnung-visualization).
Upstream license: Apache-2.0 (`LICENSE` in this folder).

**Pinned release:** `v2026-10-13` (compatible with XRechnung 3.0)

The upstream files in this folder are byte-identical to the upstream tag. They are excluded from the whitespace, prettier and eslint hooks so that a refresh stays byte-identical.

## Included files

Runtime assets for CII / UBL → intermediate XR XML → HTML, from `src/xsl/` (the PDF/FOP path is not vendored):

- `cii-xr.xsl`, `ubl-invoice-xr.xsl`, `ubl-creditnote-xr.xsl`
- `common-xr.xsl`, `functions.xsl`
- `xrechnung-html.xsl`, `xrechnung-viewer.css`, `xrechnung-viewer.js`, `FileSaver-v2.0.5.js`
- `l10n/de.xml`, `l10n/en.xml`

Sample invoices for tests, from `src/test/instances/`:

- `test_instances/included-notes-bg-1-uncefact.xml` (CII)
- `test_instances/maxRechnung_ubl.xml` (UBL)

## App-owned files

These files are not from KoSIT:

- `__init__.py`: renders an e-invoice to HTML with the stylesheets (`render_einvoice_html`).
- `frappe-viewer-override.css`: is added after the render to style the tab bar like Desk form tabs.
- `test_visualization.py`
- this README

## Refresh

1. Check out the desired tag from the KoSIT repository.
2. Copy the files listed above into this directory (keep `l10n/` and `test_instances/`).
3. Update the pinned release in this README.
4. Run the tests in `test_visualization.py`.
