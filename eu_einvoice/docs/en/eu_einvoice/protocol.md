---
title: Protocol
order: 36
roles:
  - Accounts User
  - Accounts Manager
  - System Manager
---

**E Invoice Protocol** stores the result of the Schematron validation of a received e-invoice file. Each protocol belongs to one **File**.

There is nothing to configure. The app creates a protocol when an e-invoice **File** is attached to an **E Invoice Import** or a **Purchase Invoice**. Attachments of other DocTypes, for example **Sales Invoice**, get no protocol.

## When validation runs

The validation runs in a background job, not in the request that attaches the file.

1. **Attachment:** The job is queued when a **File** is attached in the sidebar, and when a document is saved with a new value in an _Attach_ / _Attach Image_ field. This includes fields in child tables.
2. **E Invoice Import:** The file in _E Invoice_ (`einvoice`) takes the same route. To save the import does not run Schematron. When the job is done, it copies the result to _E Invoice Is Correct_, _Validation Errors_ and _Validation Warnings_ on the import, and an open form reloads. Until then, these fields are empty.
3. **Same file again:** If a **File** with a protocol is attached again and its content is the same, Schematron does not run again. The app only updates the reference of the protocol.

XRechnung files are validated against the XRechnung rules and the EN 16931 rules.

## Result

| _Result_      | Meaning                                                                                       |
| ------------- | --------------------------------------------------------------------------------------------- |
| "Valid"       | Schematron found no errors.                                                                   |
| "Invalid"     | Schematron found errors, or the XML has a DOCTYPE declaration. See _Validation Errors_.       |
| "Unsupported" | There are no rules for this file: UBL, or CII with a missing or unknown profile.              |
| "Error"       | The validation job failed. The details are in the Error Log. Use **Retry Validation**.        |

The protocol also stores the validator and its version, the profile, the number of errors and warnings, and hashes of the file and of the rules (_Ruleset Hash_).

A file that cannot be validated never blocks the upload or the save of a document.

## In the viewer

On **E Invoice Import** and **Purchase Invoice**, the eye icon of the [viewer](/app/docs/en/eu_einvoice/viewer) has the color of the result: green for "Valid", red for "Invalid", orange for "Error" and gray for "Unsupported". Without a protocol, the icon has no color.

When a file has a protocol, the viewer shows the button **Open Protocol**. On the protocol, **View e-Invoice** opens the viewer for its file.

## Deletion

- When the **File** is deleted, its protocol is deleted.
- A protocol does not block the deletion of its **E Invoice Import** or **Purchase Invoice**. The framework deletes the attached files with the document, and with them their protocols.
- If the content of a **File** changes and is no longer an e-invoice, its protocol is deleted.

## Permissions

**Accounts User** and **Accounts Manager** can read protocols. **System Manager** has full access.

_Company_ is copied from the reference document. Thus, User Permissions for **Company** also restrict the protocols that a user can see.

This is the only restriction:

- Other User Permissions, for example for **Supplier**, do not restrict protocols. A user can see the protocols of all invoices of a permitted company.
- If the reference document has no _Company_, the protocol has none. Then all users with one of the roles above can see it.

A user who can read a file but not its protocol still sees the e-invoice in the viewer, without the color and without **Open Protocol**.
