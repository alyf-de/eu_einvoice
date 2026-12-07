---
title: Viewer and Protocol
order: 35
roles:
  - Accounts User
  - Accounts Manager
  - System Manager
---

## E-invoice viewer

Use **View e-Invoice** in the menu of a **Sales Invoice** to open a standardized HTML preview of the e-invoice that the app generates from the document now. This is the same XML as **Download eInvoice**. To see an e-invoice file that was attached earlier (for example on submit), use the file icon described below.

On **Sales Invoice**, **E Invoice Import**, and **Purchase Invoice**, XML/PDF attachments (sidebar) and *Attach* / *Attach Image* fields show a small file icon as soon as the **File** is readable - you do not need a protocol row to open the preview. The icon uses protocol *Result* when present (`file` while pending / Unsupported, green `file-check` when Valid, red `file-x` when Invalid, orange when Error). Clicking the icon opens the viewer for that file. Clicking an XML file name in the sidebar opens the viewer only when the file is CII/UBL (same detection as the renderer); other XML keeps Frappe's "Preview not available for this file type." PDF file names keep Frappe's PDF preview; use the icon for ZUGFeRD / Factur-X. When a protocol exists, the viewer dialog offers **Open Protocol**.

Attach-time Schematron / **E Invoice Protocol** still runs only for **E Invoice Import** and **Purchase Invoice**, not for **Sales Invoice** attachments.

The viewer uses the [KoSIT XRechnung visualization](https://github.com/itplr-kosit/xrechnung-visualization) stylesheets (vendored in the app) and the same SaxonC engine as Schematron validation. It supports:

- CII XML (including XML extracted from ZUGFeRD / Factur-X PDF)
- UBL Invoice / CreditNote XML (viewer only; import and validation remain CII-only)

The HTML preview is for human readability. It is not a legal archive format; keep the original XML (or PDF with embedded XML).

The preview runs in a sandboxed iframe (`allow-scripts`, `allow-downloads`, and `allow-popups` / `allow-popups-to-escape-sandbox` for KoSIT supporting-document links - not `allow-same-origin`) so invoice HTML cannot access Desk. A Content-Security-Policy meta tag further restricts network and script sources inside the iframe.

## Protocol

**E Invoice Protocol** stores an audit trail for e-invoice files (1:1 with **File**). Deleting the linked **File** deletes the protocol. A protocol does not block deletion of its reference document (**E Invoice Import**, **Purchase Invoice**; `ignore_links_on_delete`). Frappe deletes the attached files together with the document, so their protocols are deleted too.

There is no settings table for protocol: attach-time Schematron runs only when a **File** is attached to **E Invoice Import** or **Purchase Invoice** (hard-coded). Each **File** gets its own protocol row; results are not copied between files.

### Permissions

**Accounts User** and **Accounts Manager** may read **E Invoice Protocol**; **System Manager** has full access. *Company* (`company`) is copied from the reference document when that DocType has a *Company* field (e.g. **Purchase Invoice**, **E Invoice Import**) so User Permissions on **Company** scope the Desk list.

### When validation runs

1. **Attach (validation):** When a **File** is attached to **E Invoice Import** or **Purchase Invoice**, Schematron is queued (short queue) via `get_validation_errors`. This covers **File** saves (sidebar attach) and parent document saves that set an *Attach* / *Attach Image* field on the parent or in a child table (e.g. **Purchase Invoice** *Supplier Invoice File*): selecting an existing File Manager upload attaches the owned orphan without File events, so validation also runs from the parent `on_change` path (after Frappe's `attach_files_to_document`).
2. **E Invoice Import:** The file in *E Invoice* (`einvoice`) takes the same route: saving the import queues Schematron and does not run it in the request. When the job is done, it copies the result to *E Invoice Is Correct*, *Validation Errors* and *Validation Warnings* on the import; an open form reloads. Until then these fields are empty. XRechnung files also run EN 16931, matching outbound validation.
3. **Existing protocol:** Once a protocol row exists for a **File**, Schematron is not re-run on re-attach; the protocol's reference fields are updated if needed.

Each protocol stores validator, version, profile, *Ruleset Hash* (`ruleset_hash`), error/warning counts, error list, and result ("Valid" / "Invalid" / "Unsupported" / "Error"). Non-CII formats (e.g. UBL) are marked "Unsupported" because Schematron validation is CII-only for now. The same applies to CII files with a missing or unrecognized guideline (e.g. MINIMUM, BASIC WL): no ruleset is applied that the file does not declare. XML with a DOCTYPE is stored as "Invalid" with that reason (Saxon refuses DTD / entity expansion). If the background validation job itself fails, the protocol is stored as "Error" with the failure reason so Accounts can see that a check was attempted; use **Retry Validation** on the protocol form to queue Schematron again.

Protocol File hooks never raise into the upload/save path: unexpected failures are logged and recorded on the protocol so a bad XML file cannot block **File** insert.
