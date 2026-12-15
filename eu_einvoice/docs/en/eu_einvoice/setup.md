---
title: Setup
order: 10
roles:
  - Accounts User
  - Accounts Manager
  - System Manager
---

## Code Lists

E-invoices use common codes to describe the content of the invoice. For example, "C62" is the UOM "One" and "ZZZ" is a mutually agreed mode of payment.

Common codes belong to a code list. Import the code lists and map the codes you need to the corresponding ERPNext entities. Use the "Import Genericode" button in **Code List**, download the linked XML file first, then upload it from your computer. Importing Genericode directly from a remote URL no longer works in recent ERPNext versions.

Code List | Mapped DocType | Default Value
----------|----------------|--------------
[UNTDID 4461 Payment means code](https://www.xrepository.de/api/xrepository/urn:xoev-de:xrechnung:codeliste:untdid.4461_3:technischerBestandteilGenericode) | Payment Terms Template, Mode of Payment | ZZZ
[Codes for Units of Measure Used in International Trade](https://www.xrepository.de/api/xrepository/urn:xoev-de:kosit:codeliste:rec20_3:technischerBestandteilGenericode) | UOM | C62
[Codes for Passengers, Types of Cargo, Packages and Packaging Materials](https://www.xrepository.de/api/xrepository/urn:xoev-de:kosit:codeliste:rec21_3:technischerBestandteilGenericode) (optional) | UOM | C62
[Codes for Duty Tax and Fee Categories](https://www.xrepository.de/api/xrepository/urn:xoev-de:kosit:codeliste:untdid.5305_3:technischerBestandteilGenericode) | Item Tax Template, Account, Tax Category, Sales Taxes and Charges Template | S
[VAT exemption reason code list](https://www.xrepository.de/api/xrepository/urn:xoev-de:kosit:codeliste:vatex_1:technischerBestandteilGenericode) | Item Tax Template, Account, Tax Category, Sales Taxes and Charges Template | vatex-eu-ae
[Electronic Address Scheme](https://www.xrepository.de/api/xrepository/urn:xoev-de:kosit:codeliste:eas_5:technischerBestandteilGenericode) (Mapping: _as Title_: scheme-name, _as Code_: aesc, _as Description_: remark) | N/A | EM

For example, your standard **Payment Terms Template** is "Bank Transfer, 30 days". Find the suitable **Common Code** for bank transfers in the **Code List** "UNTDID.4461". In this case, the code is "58". Add a row to the _Applies To_ table, select "Payment Terms Template" as the _Link Document Type_ and "Bank Transfer, 30 days" as the _Link Name_. If you now create an Invoice with this **Payment Terms Template**, the eInvoice contains the code "58" for the payment means, signalling that the payment should be done via bank transfer.

The retrieval of codes goes from the most specific to the most general. For example, for the VAT type of a line item, the app first looks for a code using the item's _Item Tax Template_ and _Income Account_, then falls back to the code for the invoice's _Tax Category_ or _Sales Taxes and Charges Template_.

### VAT category "O" (Not subject to VAT)

Map **Common Code** "O" (and VATEX "vatex-eu-o") when the supply is outside the scope of VAT.

For these invoices, the app omits the Seller VAT identifier (BT-31) and Buyer VAT identifier (BT-48) even if _Company Tax ID_ / _Tax Id_ are set on the **Sales Invoice**. Other invoices keep emitting those VAT IDs as usual. A non-VAT tax registration (scheme "FC", BT-32) is still written when _Company Tax ID_ is not a VAT ID.

EN 16931 still requires a seller identification (BR-CO-26). Without BT-31, set a _Supplier Number_ on the **Customer** so the eInvoice contains the Seller identifier (BT-29).

## Buyer Reference (German: Leitweg-ID)

If you work with government customers or similar large organizations, you might need to specify their _Buyer Reference_ in the eInvoice. Set the _Buyer Reference_ field in the **Sales Invoice**. You can already fill this field in the **Customer** master data or the **Sales Order**.

The national terms for this field are:

- Germany: _Leitweg-ID_
- France: _Code Service_

## Electronic Address

If you send your invoice via PEPPOL, you might need to specify your and your customer's electronic addresses. Set the _Electronic Address Scheme_ and _Electronic Address_ fields in the **Company**, **Customer** and **Supplier** master data.

Import the **Electronic Address Scheme** code list first.

If not specified, email addresses are used as electronic addresses for outgoing invoices. For the Customer, the app uses the _Contact Email_ or _Buyer Address_ > _Email ID_. For the Company, the app uses the _Seller Contact_ > _Email ID_ or _Company_ > _Email_.

## Bank Details

If you want your eInvoice to contain bank details, set up a **Mode of Payment** of type "Bank", link the company's corresponding **Account** and create a **Bank Account** for the same account. Select this **Mode of Payment** in your **Payment Terms Template** under _Payment Terms_ -> _Mode of Payment_.

Then map a **Common Code** from **Code List** "UNTDID.4461", for example "Credit Transfer" (30) or "SEPA Credit Transfer" (58), to the **Mode of Payment**.

The eInvoice standard only supports one payment means per invoice, so do not specify multiple **Modes of Payment** in the same invoice.

## E Invoice Settings

eInvoice validation can be time-consuming. Use **E Invoice Settings** to configure when validation occurs and how errors are handled:

- **Validate Invoice on Save/Submit**: Enable or disable validation at these stages, for Sales Invoices and self-billed Purchase Invoices.
- **Action on Validation Error**: Choose how to handle validation errors:
  - *Empty* (default): No action taken
  - *Warning Message*: Show errors but allow save/submit
  - *Error Message*: Block save/submit and show errors

If you use a separate field for the invoice number, configure the field name in **E Invoice Settings** -> _Invoice Number Field_. It applies to every invoice type that has this field, for example also to self-billed **Purchase Invoices** with a custom field of the same name. Otherwise the document name is used.

### Error Solutions

Under **E Invoice Settings** → *Error Solutions*, add rows for frequent Schematron rules. Each row has:

- *Error Code*: a whole-token match in *Validation Errors* (for example "BR-DE-15" or "Buyer reference"). "BR-DE-1" does not match "[BR-DE-15]".
- *Solution*: help text shown on the **Sales Invoice** when that token appears. Default texts are stored in English and translated via `.po` or **Translation**; after you edit a row in settings, that row is shown as written.

Identical solution texts for related codes are shown once, with all matching codes listed together. A few common rules (for example "BR-DE-15", "BR-CO-26", "BR-DE-5") are seeded on install and on migrate. Existing rows for the same *Error Code* (including your own edits) are left unchanged; later app releases only append solutions for new codes.
