---
title: Sales Invoice
order: 20
roles:
  - Accounts User
  - Accounts Manager
  - System Manager
---

To create an outgoing eInvoice, create a **Sales Invoice** and select the _E Invoice Profile_ you want to use.

## Fields used in the eInvoice

The following fields of the **Sales Invoice** are currently considered for the eInvoice:

- Invoice type (credit note, corrected invoice, commercial invoice)
- Invoice number
- Invoice date
- Due date
- From date
- To date
- Language
- Currency
- Company
    - Phone No
    - Email
    - Fax
    - Electronic Address Scheme
    - Electronic Address
- Company Name
- Company Address
    - Address Line 1
    - Address Line 2
    - Postcode
    - City
    - Country
- Company Contact Person
    - Full Name
    - Email Address (takes precedence over Company > Email)
    - Phone (takes precedence over Company > Phone No)
    - Department
- Company Tax ID (omitted as Seller VAT identifier BT-31 when a line uses VAT category "O"; non-VAT values are still written as BT-32)
- Customer
    - Electronic Address Scheme
    - Electronic Address
    - Supplier Numbers (Seller identifier BT-29; required for BR-CO-26 when BT-31 is omitted)
- Customer Name
- Buyer Reference (fetched from **Sales Order** or **Customer**)
- Customer Address
    - Address Line 1
    - Address Line 2
    - Postcode
    - City
    - Country
    - Email ID (only if Contact Email is not set)
- Contact Email
- Contact Person
    - Full Name
    - Phone (takes precedence over Mobile No)
    - Email Address
    - Mobile No
    - Department
- Shipping Address
    - Address Title (falls back to _Customer Name_)
    - Address Line 1
    - Address Line 2
    - Postcode
    - City
    - Country
- Customer's Purchase Order
- Customer's Purchase Order Date
- Customer's Tax ID (omitted as Buyer VAT identifier BT-48 when a line uses VAT category "O")
- Items:
    - Item Name
    - Description
    - Company's Item Code
    - Customer's Item Code
    - Delivery Note number and date
    - Sales Order number and date (added on document level, only if there is exactly one Sales Order)
    - Quantity + Unit
    - Rate
    - Net Amount
    - Amount
- Terms and Conditions Details (converted to markdown)
- Incoterm and named place
- Payment Schedule
    - Mode of Payment -> Account -> Bank Account
        - IBAN
        - Bank
            - SWIFT Number
    - Description
    - Due date
    - Amount
    - Discount Type (must be "Percentage")
    - Discount
    - Discount Date
- Sales Taxes and Charges
    - The _Charge Type_ "Actual" is used as logistics or service charges. It is only supported by the eInvoice profiles "EXTENDED" and "XRECHNUNG". If you want to add VAT for the service charge, add a _Charge Type_ "On Previous Row Amount" or "On Previous Row Total" immediately after the service charge.
    - For _Charge Type_ "On Net Total", the taxable amount is calculated as `tax_amount / rate * 100`, if the rate is available in the tax row or in the corresponding Account [1].
    - The _Charge Type_ "On Item Quantity" is not supported.
- Total
- Net Total
- Total Taxes and Charges
- Grand Total
- Total Advance
- Outstanding Amount
- Embedded Document
    This attachment field can be used to embed an additional supporting document into the e-invoice (XML-)file. For example, a time report in PDF format.

[1] The correct taxable amount is only available starting from ERPNext v16. For earlier versions the app currently has to approximate it, which comes with a small error margin.

The actual delivery date is set to the latest posting date of the linked **Delivery Notes**, if available. Otherwise, it is set to the invoice's _To Date_ or _Posting Date_ (in that order of priority).

ERPNext will not accept negative quantities, and the e-invoice rules (BR-27) will not accept negative prices. To work around this, the app flips the signs: a line that would have had a negative price and positive quantity is instead sent with a positive price and a negative quantity.

Document-level discounts are currently not supported, because the e invoice standard requires much more information than just the discount amount (for example the reason and applicable VAT rate).

During validation of the **Sales Invoice**, the potential eInvoice is created and validated against the schematron rules for the selected _E Invoice Profile_, so that you can see any potential problems before submitting it.

Schematron messages that name an EN 16931 business term (BT/BG) get a short hint with the matching Desk field when the app knows one (for example BT-29 → **Customer** _Supplier Numbers_). On **Sales Invoice**, those hints are rendered as clickable links under *Validation Errors* / *Validation Warnings* (and in the validation msgprint). The stored text fields keep the raw Schematron messages only.

Optional rule explanations can be configured in **E Invoice Settings** → *Error Solutions* (for example "BR-DE-15" → how to set *Buyer Reference*). When *Validation Errors* are present, a "How to fix the validation errors" panel appears above them. Matching solutions are listed there; when a Schematron line names a known BT/BG, field links are shown under that solution (or in the panel if no solution matches). A note explains that later messages can be follow-ups, and that missing explanations can be contributed via [GitHub](https://github.com/alyf-de/eu_einvoice) (ask your system administrator).

## Export Sales Invoice as XML (XRechnung) or PDF+XML (ZUGFeRD)

To download the XML file (XRechnung), open a **Sales Invoice** and click on "..." > "Download eInvoice".

When you open the print preview of the **Sales Invoice** and click on "PDF", the generated PDF file will have the e-invoice XML embedded. An exception is the _E Invoice Profile_ "XRECHNUNG", which is intended to be a plain XML file. In this case, the PDF will not have the XML embedded.

> [!TIP]
> You can test both XML and PDF+XML files by re-importing them, using the **E Invoice Import** DocType.

## PDF/A-3 conversion

The app will automatically attempt to convert the PDF to PDF/A-3 format before embedding the XML. This ensures maximum compatibility with document management systems and long-term archival requirements.

This conversion is done using [Ghostscript](https://www.ghostscript.com/), a free, open-source interpreter for the PostScript language and for PDF files.

The conversion requires:

1. Ghostscript to be installed globally on your system/server
2. The ICC profile `srgb.icc` to be available in Ghostscript's search paths

If Ghostscript is installed and the conversion fails, the app will fall back to embedding the XML in a regular PDF file and log an error message.

## Embedding the Factur-X logo

If you like, you can embed one of the official Factur-X logos in your invoice PDF. This way, a human can easily identify the invoice as a Factur-X eInvoice.

To do this, use the `get_einvoice_logo` method in your jinja **Print Format**. This method returns a base64-encoded data URL, which can be used in an `<img>` tag.

```jinja
<img src="{{ get_einvoice_logo(doc.einvoice_profile) }}" alt="{{ doc.einvoice_profile }} e-invoice logo" />
```

The following logos are available:

BASIC | EN 16931 | EXTENDED
--- | --- | ---
![BASIC](assets/sales-invoice/fx-basic.png) | ![EN 16931](assets/sales-invoice/fx-en16931.png) | ![EXTENDED](assets/sales-invoice/fx-extended.png)

## External validation

You can upload an XML invoice file to https://www.itb.ec.europa.eu/invoice/upload and validate it as "CII Invoice CML". Use the _E Invoice Profile_ "EN 16931" for generating your invoice.

E-invoices according to the "XRECHNUNG" profile can be validated at https://erechnungsvalidator.service-bw.de.

### EXTENDED invoices and EN 16931 validation errors

The "EXTENDED" profile adds data that is not part of the EN 16931 core. For example, the dates of the purchase order, the **Sales Order** and the **Delivery Notes**. For this reason, the invoice declares itself as `urn:cen.eu:en16931:2017#conformant#urn:factur-x.eu:1p0:extended`. In EN 16931, "conformant" means "core plus extension". "compliant" means "restricted subset of the core" (for example XRechnung).

Some receiving systems validate EXTENDED invoices against the EN 16931 core rules and reject them. Typical messages are:

- `[CII-DT-027] - FormattedIssueDateTime should not be present`
- `[CII-SR-175] - DeliveryNoteReferencedDocument should not be present`

These messages do not show an error in the invoice. They only show that the invoice contains extension data. The correct check for this profile is the Factur-X EXTENDED schematron, and the app already validates against it.

If a customer cannot accept EXTENDED invoices, set the _E Invoice Profile_ of the **Customer** to "EN 16931". New **Sales Invoices** for this customer then use this profile and leave out the extension data. For existing draft **Sales Invoices**, change the _E Invoice Profile_ on the invoice. You cannot change the _E Invoice Profile_ of a submitted **Sales Invoice**. To send it again with a different profile, create a credit note for the submitted invoice. Then create a new **Sales Invoice** with the correct _E Invoice Profile_.
