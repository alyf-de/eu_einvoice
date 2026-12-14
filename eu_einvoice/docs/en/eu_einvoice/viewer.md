---
title: Viewer
order: 35
roles:
  - Accounts User
  - Accounts Manager
  - System Manager
---

The e-invoice viewer shows an e-invoice as a standardized HTML page.

## Preview of an invoice

Use **View e-Invoice** in the menu of a **Sales Invoice** or a self-billed **Purchase Invoice** with an _E Invoice Profile_ to see the e-invoice that the app generates from the document now. This is the same XML as **Download eInvoice**. To see an e-invoice file that was attached earlier (for example on submit), use the eye icon on that file.

## Eye icon on attachments

On **Sales Invoice**, **E Invoice Import** and **Purchase Invoice**, e-invoice files show a small eye icon. The icon is shown for attachments in the sidebar and for _Attach_ / _Attach Image_ fields. Click the icon to open the viewer for that file.

A click on the file name does what the framework does for any file: a PDF opens in the PDF preview, an XML file has no preview. Use the icon to see the e-invoice.

### Which files are e-invoices

The app decides this once, when a **File** is created, and stores the answer in _Is E-Invoice_ (`is_einvoice`) on the **File**:

- an `.xml` file is an e-invoice when it is a CII or UBL invoice
- a `.pdf` file is an e-invoice when it has such an XML embedded (ZUGFeRD / Factur-X)

The value does not change afterwards. To replace the content of an existing **File** is not supported: upload a new file.

For files that existed before this field, a patch sets the value for the XML and PDF attachments of the three DocTypes above. Older files that are attached to other documents have no value and show no icon when they are attached to an invoice later.

## Supported formats

The viewer uses the [KoSIT XRechnung visualization](https://github.com/itplr-kosit/xrechnung-visualization) stylesheets (vendored in the app) and the same SaxonC engine as the Schematron validation. It supports:

- CII XML, including XML from a ZUGFeRD / Factur-X PDF
- UBL Invoice / CreditNote XML (viewer only; import and validation remain CII-only)

The viewer does not show:

- XML with a DOCTYPE declaration
- XML with more than 10 MiB of text

The HTML preview is for human readability. It is not a legal archive format; keep the original XML (or the PDF with embedded XML).

## Security

The preview runs in a sandboxed iframe (`allow-scripts`, `allow-downloads`, and `allow-popups` / `allow-popups-to-escape-sandbox` for links to supporting documents, but not `allow-same-origin`). The invoice HTML cannot access Desk. A Content-Security-Policy meta tag also restricts network and script sources in the iframe.
