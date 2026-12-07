---
title: Viewer
order: 35
roles:
  - Accounts User
  - Accounts Manager
  - System Manager
---

The e-invoice viewer shows an e-invoice as a standardized HTML page.

## Preview of a Sales Invoice

Use **View e-Invoice** in the menu of a **Sales Invoice** to see the e-invoice that the app generates from the document now. This is the same XML as **Download eInvoice**. To see an e-invoice file that was attached earlier (for example on submit), use the eye icon on that file.

## File icon on attachments

On **Sales Invoice**, **E Invoice Import** and **Purchase Invoice**, XML and PDF files show a small eye icon. The icon is shown for attachments in the sidebar and for _Attach_ / _Attach Image_ fields. Click the icon to open the viewer for that file.

- A click on an XML file name in the sidebar opens the viewer only when the file is a CII or UBL invoice. Other XML files keep the message "Preview not available for this file type."
- A click on a PDF file name keeps the PDF preview of the framework. Use the icon to see the e-invoice in a ZUGFeRD / Factur-X PDF.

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
