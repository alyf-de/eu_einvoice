"""Actionable help for e-invoice validation errors.

The solutions are maintained in **E Invoice Settings** (*Error Solutions*). Each
row contains an error code (e.g. "BR-DE-15") or a text fragment of the validation
error, plus a solution. Matching rows are shown on the **Sales Invoice** above
the validation errors.

Defaults are stored in English (``lang="en"``) and translated when displayed.
Using ``_()`` on the default strings makes them part of the app's translation
files. Once a text is changed in **E Invoice Settings**, it is shown as written
(untranslated).

Formatting conventions for solution HTML: ``<strong>`` for DocTypes, ``<em>``
for field, section and tab labels. Only use HTML the Text Editor supports
(``<p>``, ``<ul>``/``<li>``, ``<strong>``, ``<em>``).
"""

from __future__ import annotations

import re

import frappe
from frappe import _

from eu_einvoice.business_term_hints import (
	build_validation_html,
	extract_business_term_codes,
	format_hints_html_for_codes,
	link_values_from_doc,
)

SETTINGS_DOCTYPE = "E Invoice Settings"
SETTINGS_TABLE_FIELD = "e_invoice_error_solutions"


def get_default_solutions() -> list[dict]:
	"""Built-in solutions seeded on install and migrate; English msgids for .po extraction."""
	return [
		{
			"error_code": "BR-DE-15",
			"solution": _(
				"<p>The <em>Buyer Reference</em> is missing.</p>"
				"<ul>"
				"<li>Enter the <em>Buyer Reference</em> in this <strong>Sales Invoice</strong>. Public authorities provide their Leitweg-ID for this; other customers can provide e.g. an order number or the name of their contact person.</li>"
				"<li>Tip: press Ctrl+J to jump to a field by its label.</li>"
				"<li>Also enter it in the tab <em>E Invoicing</em> of the <strong>Customer</strong>, so it is copied into new invoices automatically.</li>"
				"</ul>",
				lang="en",
			),
		},
		{
			"error_code": "BR-CO-26",
			"solution": _(
				"<p>The buyer needs at least one seller identifier: Seller identifier (BT-29), Seller legal registration identifier (BT-30), and/or Seller VAT identifier (BT-31).</p>"
				"<ul>"
				"<li>Set <em>Company Tax ID</em> on this <strong>Sales Invoice</strong> (or on the <strong>Company</strong>) so the Seller VAT identifier (BT-31) is present.</li>"
				'<li>If BT-31 is omitted (for example VAT category "O"), add a <em>Supplier Number</em> for this <strong>Company</strong> on the <strong>Customer</strong>, so the Seller identifier (BT-29) is present.</li>'
				"</ul>",
				lang="en",
			),
		},
		{
			"error_code": "BR-DE-5",
			"solution": _(
				"<p>The seller contact is missing. Select a <em>Company Contact Person</em> in the section <em>Company Address</em> of this <strong>Sales Invoice</strong>. The <strong>Contact</strong> needs a full name and an email address.</p>"
				"<p>Tip: set a <em>Default Sales Contact</em> in the <strong>Company</strong>, so new invoices get it automatically.</p>",
				lang="en",
			),
		},
		{
			"error_code": "BR-DE-7",
			"solution": _(
				"<p>The seller contact email address is missing. Add a primary email address to the <strong>Contact</strong> selected as <em>Company Contact Person</em>, or select another <strong>Contact</strong> that has one.</p>",
				lang="en",
			),
		},
		{
			"error_code": "BR-DE-28",
			"solution": _(
				"<p>The email address of the <em>Company Contact Person</em> is missing or invalid. It must contain exactly one @ sign, no spaces, and at least two characters before and after the @.</p>",
				lang="en",
			),
		},
		{
			"error_code": "Buyer electronic address",
			"solution": _(
				"<p>The buyer's electronic address is missing. In the tab <em>E Invoicing</em> of the <strong>Customer</strong>, set <em>Electronic Address Scheme</em> to 'EM' (Electronic mail) and <em>Electronic Address</em> to the email address where the customer receives invoices. For public authorities, use the Leitweg-ID and the scheme they provide.</p>"
				"<p>Alternatively, select a <em>Contact Person</em> with an email address in this <strong>Sales Invoice</strong>.</p>",
				lang="en",
			),
		},
	]


def seed_default_error_solutions() -> int:
	"""Insert missing built-in solutions; never overwrite existing rows by error code.

	Used from ``after_install`` (fresh sites skip patches) and from the migrate
	patch (existing sites). Rows already present for an ``error_code`` — whether
	user-edited or previously shipped — are left unchanged. New built-ins with
	new codes are appended.
	"""
	settings = frappe.get_single(SETTINGS_DOCTYPE)
	existing_codes = {row.error_code for row in settings.e_invoice_error_solutions}
	added = 0

	for solution in get_default_solutions():
		if solution["error_code"] in existing_codes:
			continue
		settings.append(SETTINGS_TABLE_FIELD, solution)
		existing_codes.add(solution["error_code"])
		added += 1

	if not added:
		return 0

	settings.flags.ignore_mandatory = True
	settings.flags.ignore_validate = True
	settings.save(ignore_permissions=True)
	return added


def onload(doc, event=None):
	"""Provide validation HTML and matching solutions via ``__onload``."""
	link_values = link_values_from_doc(doc)
	doc.set_onload(
		"einvoice_validation_errors_html",
		build_validation_html(
			doc.get("validation_errors"),
			source_doctype=doc.doctype,
			source_name=doc.name,
			link_values=link_values,
		),
	)
	doc.set_onload(
		"einvoice_validation_warnings_html",
		build_validation_html(
			doc.get("validation_warnings"),
			source_doctype=doc.doctype,
			source_name=doc.name,
			link_values=link_values,
		),
	)
	doc.set_onload(
		"einvoice_validation_field_hints_html",
		field_hints_html_for_errors(
			doc.get("validation_errors"),
			source_doctype=doc.doctype,
			source_name=doc.name,
			link_values=link_values,
		),
	)
	doc.set_onload(
		"e_invoice_error_solutions",
		get_error_solutions(
			doc.get("validation_errors"),
			source_doctype=doc.doctype,
			source_name=doc.name,
			link_values=link_values,
		),
	)


def _sales_invoice_hint_context(
	source_doctype: str | None,
	source_name: str | None,
) -> tuple[str | None, str | None, bool]:
	"""Restrict hint links to **Sales Invoice**; mark unsaved docs as current form."""
	if source_doctype and source_doctype != "Sales Invoice":
		return None, None, False

	current_form = bool(
		source_doctype == "Sales Invoice"
		and source_name
		and not frappe.db.exists(source_doctype, source_name)
	)
	return source_doctype, source_name, current_form


def field_hints_html_for_errors(
	validation_errors: str | None,
	*,
	source_doctype: str | None = None,
	source_name: str | None = None,
	link_values: dict | None = None,
) -> str:
	"""Desk field links for all BT/BG codes mentioned in ``validation_errors``."""
	if not validation_errors:
		return ""

	source_doctype, source_name, current_form = _sales_invoice_hint_context(source_doctype, source_name)
	return (
		format_hints_html_for_codes(
			extract_business_term_codes(validation_errors),
			invoice_doctype=source_doctype,
			invoice_name=source_name,
			link_values=link_values,
			current_form=current_form,
		)
		or ""
	)


def get_error_solutions(
	validation_errors: str | None,
	*,
	source_doctype: str | None = None,
	source_name: str | None = None,
	link_values: dict | None = None,
) -> list[dict]:
	"""Return configured solutions whose error code occurs in ``validation_errors``.

	The order of the settings table is kept. Identical solutions (e.g. for related
	error codes) are only returned once, with all matching codes combined.
	When matching Schematron lines name BT/BG codes, attach Desk field links.
	"""
	if not validation_errors:
		return []

	source_doctype, source_name, current_form = _sales_invoice_hint_context(source_doctype, source_name)

	solutions: dict[str, dict] = {}
	for row in get_configured_solutions():
		if not row.error_code or not row.solution:
			continue
		if not error_code_occurs_in(row.error_code, validation_errors):
			continue

		solution = translate_solution(row.solution)
		term_codes = business_term_codes_for_error(row.error_code, validation_errors)
		if solution in solutions:
			solutions[solution]["error_codes"].append(row.error_code)
			for code in term_codes:
				if code not in solutions[solution]["business_term_codes"]:
					solutions[solution]["business_term_codes"].append(code)
		else:
			solutions[solution] = {
				"error_codes": [row.error_code],
				"solution": solution,
				"business_term_codes": term_codes,
			}

	result: list[dict] = []
	for entry in solutions.values():
		field_hints_html = format_hints_html_for_codes(
			entry.pop("business_term_codes"),
			invoice_doctype=source_doctype,
			invoice_name=source_name,
			link_values=link_values,
			current_form=current_form,
		)
		if field_hints_html:
			entry["field_hints_html"] = field_hints_html
		result.append(entry)
	return result


def business_term_codes_for_error(error_code: str, validation_errors: str) -> list[str]:
	"""BT/BG codes from Schematron lines that mention ``error_code``."""
	seen: set[str] = set()
	codes: list[str] = []
	for line in validation_errors.split("\n"):
		if not line.strip() or not error_code_occurs_in(error_code, line):
			continue
		for code in extract_business_term_codes(line):
			if code not in seen:
				seen.add(code)
				codes.append(code)
	return codes


def translate_solution(solution: str) -> str:
	"""Translate a solution, ignoring the HTML wrapper added by the Text Editor.

	Returns the original value if no translation exists.
	"""
	text = solution.strip()
	text = re.sub(r'^<div class="ql-editor[^"]*">(.*)</div>$', r"\1", text, flags=re.DOTALL).strip()

	translated = _(text)
	return translated if translated != text else solution


def get_configured_solutions() -> list:
	return frappe.get_all(
		"E Invoice Error Solution",
		filters={"parenttype": SETTINGS_DOCTYPE, "parentfield": SETTINGS_TABLE_FIELD},
		fields=["error_code", "solution"],
		order_by="idx asc",
	)


def error_code_occurs_in(error_code: str, validation_errors: str) -> bool:
	"""Check whether ``error_code`` occurs in the text as a whole token.

	Avoids false positives like "BR-DE-1" matching "[BR-DE-15]".
	"""
	pattern = r"(?<![\w-])" + re.escape(error_code.strip()) + r"(?![\w-])"
	return re.search(pattern, validation_errors, flags=re.IGNORECASE) is not None
