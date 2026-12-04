"""Map EN 16931 business terms (BT-xx) to ERPNext fields for validation hints.

Schematron messages name BT codes; operators rarely know which Desk field fills them.
``enrich_validation_errors`` appends a short ERPNext hint when a known BT appears.
Hints also carry navigation metadata so Desk can scroll to a field or open a linked doc.
"""

from __future__ import annotations

import re
from typing import NamedTuple
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import get_absolute_url

# BT / BG codes as they appear in Schematron text, e.g. (BT-10) or BT-90.
_BT_OR_BG_RE = re.compile(r"\b(?:BT|BG)-\d+\b", re.IGNORECASE)
# Plain-text hint lines appended by enrich_validation_error (stripped for HTML display).
_HINT_LINE_RE = re.compile(r"^(?:BT|BG)-\d+\s*->", re.IGNORECASE)

# Separate enriched error blocks in stored validation_errors / HTML.
ERROR_BLOCK_SEPARATOR = "\n\n"


class FieldHint(NamedTuple):
	"""One place in Desk that supplies a business term.

	Rendered as a Desk form href via ``get_absolute_url`` (``/app/...`` on v15,
	``/desk/...`` on v16+) when the source **Sales Invoice** is known:
	- ``link_field`` set → linked master with ``#fieldname``, or the link field
	  on the invoice when empty.
	- else → invoice form with ``#fieldname``.
	- ``doctype`` "E Invoice Settings" → that single.
	"""

	doctype: str
	label: str
	fieldname: str
	note: str | None = None
	link_field: str | None = None


# Curated map for operator-fixable / frequently failing terms on outgoing Sales Invoices.
_BT_HINTS: dict[str, tuple[FieldHint, ...]] = {
	# Document
	"BT-1": (FieldHint("Sales Invoice", "Name", "name"),),
	"BT-2": (FieldHint("Sales Invoice", "Posting Date", "posting_date"),),
	"BT-3": (
		FieldHint("Sales Invoice", "Is Return", "is_return"),
		FieldHint("Sales Invoice", "Return Against", "return_against"),
		FieldHint("Sales Invoice", "Amended From", "amended_from"),
	),
	"BT-5": (FieldHint("Sales Invoice", "Currency", "currency"),),
	"BT-9": (
		FieldHint("Sales Invoice", "Due Date", "due_date"),
		FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),
	),
	"BT-10": (FieldHint("Sales Invoice", "Buyer Reference", "buyer_reference"),),
	"BT-13": (FieldHint("Sales Invoice", "Customer's Purchase Order", "po_no"),),
	# Sales order reference comes from item.sales_order (SellerOrderReferencedDocument).
	"BT-14": (FieldHint("Sales Invoice", "Items", "items"),),
	"BT-20": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BT-22": (FieldHint("Sales Invoice", "Terms and Conditions Details", "terms"),),
	# Seller (Company)
	"BT-27": (FieldHint("Sales Invoice", "Company", "company"),),
	"BT-29": (
		FieldHint(
			"Customer",
			"Supplier Numbers",
			"supplier_numbers",
			note="our supplier number at the customer for this Company",
			link_field="customer",
		),
	),
	"BT-31": (
		FieldHint("Company", "Tax ID", "tax_id", link_field="company"),
		FieldHint("Sales Invoice", "Company Tax ID", "company_tax_id"),
	),
	"BT-32": (
		FieldHint("Company", "Tax ID", "tax_id", link_field="company"),
		FieldHint("Sales Invoice", "Company Tax ID", "company_tax_id"),
	),
	# BT-34 scheme is required by BR-62; Email is an electronic-address fallback.
	"BT-34": (
		FieldHint(
			"Company",
			"Electronic Address",
			"electronic_address",
			link_field="company",
		),
		FieldHint(
			"Company",
			"Electronic Address Scheme",
			"electronic_address_scheme",
			link_field="company",
		),
		FieldHint("Company", "Email", "email", link_field="company"),
	),
	"BT-35": (
		FieldHint(
			"Address",
			"Address Line 1",
			"address_line1",
			note="Company Address",
			link_field="company_address",
		),
	),
	"BT-36": (
		FieldHint(
			"Address",
			"Address Line 2",
			"address_line2",
			note="Company Address",
			link_field="company_address",
		),
	),
	"BT-37": (FieldHint("Address", "City", "city", note="Company Address", link_field="company_address"),),
	"BT-38": (
		FieldHint(
			"Address",
			"Postal Code",
			"pincode",
			note="Company Address",
			link_field="company_address",
		),
	),
	"BT-40": (
		FieldHint("Address", "Country", "country", note="Company Address", link_field="company_address"),
	),
	"BT-41": (
		FieldHint("Sales Invoice", "Company Contact Person", "company_contact_person"),
		FieldHint(
			"Contact",
			"Full Name",
			"full_name",
			link_field="company_contact_person",
		),
	),
	"BT-42": (
		FieldHint(
			"Contact",
			"Phone",
			"phone",
			note="Company Contact Person",
			link_field="company_contact_person",
		),
		FieldHint("Company", "Phone No", "phone_no", link_field="company"),
	),
	# Contact email only; Company Email is a BT-34 electronic-address fallback, not BT-43.
	"BT-43": (
		FieldHint(
			"Contact",
			"Email Address",
			"email_id",
			note="Company Contact Person",
			link_field="company_contact_person",
		),
	),
	# Buyer (Customer)
	"BT-44": (FieldHint("Sales Invoice", "Customer Name", "customer_name"),),
	"BT-46": (FieldHint("Customer", "Name", "name", link_field="customer"),),
	"BT-48": (
		FieldHint("Sales Invoice", "Tax Id", "tax_id"),
		FieldHint("Customer", "Tax ID", "tax_id", link_field="customer"),
	),
	# BT-49 scheme is required by BR-63; Contact Email / Address Email are fallbacks.
	"BT-49": (
		FieldHint(
			"Customer",
			"Electronic Address",
			"electronic_address",
			link_field="customer",
		),
		FieldHint(
			"Customer",
			"Electronic Address Scheme",
			"electronic_address_scheme",
			link_field="customer",
		),
		FieldHint("Sales Invoice", "Contact Email", "contact_email"),
		FieldHint(
			"Address",
			"Email ID",
			"email_id",
			note="Customer Address",
			link_field="customer_address",
		),
	),
	"BT-50": (
		FieldHint(
			"Address",
			"Address Line 1",
			"address_line1",
			note="Customer Address",
			link_field="customer_address",
		),
	),
	"BT-51": (
		FieldHint(
			"Address",
			"Address Line 2",
			"address_line2",
			note="Customer Address",
			link_field="customer_address",
		),
	),
	"BT-52": (FieldHint("Address", "City", "city", note="Customer Address", link_field="customer_address"),),
	"BT-53": (
		FieldHint(
			"Address",
			"Postal Code",
			"pincode",
			note="Customer Address",
			link_field="customer_address",
		),
	),
	"BT-55": (
		FieldHint("Address", "Country", "country", note="Customer Address", link_field="customer_address"),
	),
	"BT-56": (
		FieldHint("Sales Invoice", "Contact Person", "contact_person"),
		FieldHint("Contact", "Full Name", "full_name", link_field="contact_person"),
	),
	"BT-57": (
		FieldHint(
			"Contact",
			"Phone",
			"phone",
			note="Contact Person",
			link_field="contact_person",
		),
	),
	"BT-58": (
		FieldHint(
			"Contact",
			"Email Address",
			"email_id",
			note="Contact Person",
			link_field="contact_person",
		),
	),
	# Delivery
	"BT-70": (
		FieldHint(
			"Address",
			"Address Title",
			"address_title",
			note="Shipping Address",
			link_field="shipping_address_name",
		),
	),
	"BT-71": (FieldHint("Sales Invoice", "Shipping Address Name", "shipping_address_name"),),
	"BT-75": (
		FieldHint(
			"Address",
			"Address Line 1",
			"address_line1",
			note="Shipping Address",
			link_field="shipping_address_name",
		),
	),
	"BT-77": (
		FieldHint("Address", "City", "city", note="Shipping Address", link_field="shipping_address_name"),
	),
	"BT-78": (
		FieldHint(
			"Address",
			"Postal Code",
			"pincode",
			note="Shipping Address",
			link_field="shipping_address_name",
		),
	),
	"BT-80": (
		FieldHint(
			"Address",
			"Country",
			"country",
			note="Shipping Address",
			link_field="shipping_address_name",
		),
	),
	# Payment
	"BT-81": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BT-82": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BT-83": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BT-84": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BT-86": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BT-89": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BT-90": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BT-91": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	# VAT / lines
	"BT-118": (FieldHint("Sales Invoice", "Sales Taxes and Charges", "taxes"),),
	"BT-119": (FieldHint("Sales Invoice", "Sales Taxes and Charges", "taxes"),),
	"BT-120": (
		FieldHint(
			"E Invoice Settings",
			"Default VAT exemption reason",
			"vat_exemption_reason_text",
		),
	),
	"BT-121": (FieldHint("Sales Invoice", "Sales Taxes and Charges", "taxes"),),
	"BT-151": (FieldHint("Sales Invoice", "Items", "items"),),
	"BT-152": (
		FieldHint("Sales Invoice", "Items", "items"),
		FieldHint("Sales Invoice", "Sales Taxes and Charges", "taxes"),
	),
	"BT-153": (FieldHint("Sales Invoice", "Items", "items"),),
	"BT-154": (FieldHint("Sales Invoice", "Items", "items"),),
	"BT-155": (FieldHint("Sales Invoice", "Items", "items"),),
	"BT-156": (FieldHint("Sales Invoice", "Items", "items"),),
	"BT-129": (FieldHint("Sales Invoice", "Items", "items"),),
	"BT-130": (FieldHint("Sales Invoice", "Items", "items"),),
	"BT-146": (FieldHint("Sales Invoice", "Items", "items"),),
	"BT-131": (FieldHint("Sales Invoice", "Items", "items"),),
	# Business groups (EN 16931 aggregates pointing at the same Desk areas as their BTs)
	"BG-3": (
		FieldHint("Sales Invoice", "Return Against", "return_against"),
		FieldHint("Sales Invoice", "Amended From", "amended_from"),
	),
	"BG-4": (
		FieldHint("Sales Invoice", "Company", "company"),
		FieldHint("Sales Invoice", "Company Address", "company_address"),
	),
	"BG-5": (FieldHint("Sales Invoice", "Company Address", "company_address"),),
	"BG-6": (FieldHint("Sales Invoice", "Company Contact Person", "company_contact_person"),),
	"BG-7": (
		FieldHint("Sales Invoice", "Customer", "customer"),
		FieldHint("Sales Invoice", "Customer Address", "customer_address"),
	),
	"BG-8": (FieldHint("Sales Invoice", "Customer Address", "customer_address"),),
	"BG-13": (FieldHint("Sales Invoice", "Shipping Address Name", "shipping_address_name"),),
	"BG-14": (
		FieldHint("Sales Invoice", "From Date", "from_date"),
		FieldHint("Sales Invoice", "To Date", "to_date"),
	),
	"BG-15": (FieldHint("Sales Invoice", "Shipping Address Name", "shipping_address_name"),),
	"BG-16": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BG-17": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BG-18": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BG-19": (FieldHint("Sales Invoice", "Payment Schedule", "payment_schedule"),),
	"BG-21": (FieldHint("Sales Invoice", "Sales Taxes and Charges", "taxes"),),
	"BG-23": (FieldHint("Sales Invoice", "Sales Taxes and Charges", "taxes"),),
	"BG-24": (FieldHint("Sales Invoice", "Embedded Document", "einvoice_embedded_document"),),
	"BG-25": (FieldHint("Sales Invoice", "Items", "items"),),
	"BG-26": (FieldHint("Sales Invoice", "Items", "items"),),
	"BG-27": (FieldHint("Sales Invoice", "Items", "items"),),
	"BG-28": (FieldHint("Sales Invoice", "Items", "items"),),
	"BG-32": (FieldHint("Sales Invoice", "Items", "items"),),
}


def get_hints_for_code(code: str) -> tuple[FieldHint, ...]:
	"""Return hints for a code like ``BT-10`` or ``bt-10`` (case-insensitive)."""
	return _BT_HINTS.get(code.upper(), ())


def extract_business_term_codes(message: str) -> list[str]:
	"""Return unique BT-/BG- codes found in a Schematron message, in order of appearance."""
	seen: set[str] = set()
	codes: list[str] = []
	for match in _BT_OR_BG_RE.finditer(message or ""):
		full = match.group(0).upper()
		if full not in seen:
			seen.add(full)
			codes.append(full)
	return codes


def _hint_strings_for_extraction():
	"""Literals used only as FieldHint values (not DocType labels elsewhere).

	Call sites use ``_(hint.note)`` at runtime; this tuple exists so
	``bench generate-pot-file`` can extract the English msgids.
	"""
	return (
		# Translators: clarification under BT-29 Seller identifier (Customer > Supplier Numbers)
		_("our supplier number at the customer for this Company"),
	)


def format_field_hint(hint: FieldHint, *, translate: bool = False) -> str:
	"""Single ERPNext location as plain text (safe for Text fields).

	``FieldHint`` stores English msgids (DocType / field labels). Keep English in
	stored ``validation_errors`` (``translate=False``); translate only when
	rendering Desk HTML so language follows the session without baking DE into DB.
	"""
	doctype = _(hint.doctype) if translate else hint.doctype
	label = _(hint.label) if translate else hint.label
	note = _(hint.note) if translate and hint.note else hint.note
	# Format shells stay as English literals when not translating so stored text
	# stays stable across languages; HTML path translates the shells too.
	if translate:
		text = _("{0}: {1} ({2})").format(doctype, label, hint.fieldname)
		if note:
			text = _("{0} - {1}").format(text, note)
		return text
	text = f"{doctype}: {label} ({hint.fieldname})"
	if note:
		text = f"{text} - {note}"
	return text


def _iter_hints(codes: list[str]):
	"""Yield ``(code, hints)`` for known codes. Keep duplicates across codes so each
	mentioned BT/BG still shows a line (e.g. BT-84 and BG-16 both name payment)."""
	for code in codes:
		hints = get_hints_for_code(code)
		if hints:
			yield code, hints


def format_hints_for_codes(codes: list[str]) -> str | None:
	"""Join hints for all known codes; None if nothing to add.

	Always English - written into ``validation_errors`` / warnings Text fields.
	"""
	lines: list[str] = []
	for code, hints in _iter_hints(codes):
		formatted = [format_field_hint(hint) for hint in hints]
		lines.append(f"{code} -> {'; '.join(formatted)}")
	if not lines:
		return None
	return "\n".join(lines)


def _link_fieldnames() -> list[str]:
	names = {hint.link_field for hints in _BT_HINTS.values() for hint in hints if hint.link_field}
	return sorted(names)


def link_values_from_doc(doc) -> dict:
	"""Link field values from an in-memory **Sales Invoice** (pre-save validation)."""
	if not doc or getattr(doc, "doctype", None) != "Sales Invoice":
		return {}
	return {fieldname: doc.get(fieldname) for fieldname in _link_fieldnames() if doc.get(fieldname)}


def _link_values_for_source(source_doctype: str | None, source_name: str | None) -> dict:
	"""Read Sales Invoice link fields used by hints (permission-checked when the doc exists)."""
	if source_doctype != "Sales Invoice" or not source_name:
		return {}
	if not frappe.db.exists(source_doctype, source_name):
		return {}
	if not frappe.has_permission(source_doctype, "read", source_name):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	fields = _link_fieldnames()
	if not fields:
		return {}
	row = frappe.db.get_value(source_doctype, source_name, fields, as_dict=True)
	return row or {}


def _desk_form_path(doctype: str, name: str) -> str:
	return get_absolute_url(doctype, name)


def _mark_hint_href(path: str, fieldname: str | None = None, *, current_form: bool = False) -> str:
	"""Add ``einvoice_hint=1`` so Desk JS can ignore unrelated msgprint links.

	Query params survive msgprint ``clean_html`` (class/data-* do not on v16+).
	``einvoice_current=1`` marks same-invoice targets when the name is not yet
	persisted (first save rejected after naming), so Desk focuses the open form.
	"""
	sep = "&" if "?" in path else "?"
	href = f"{path}{sep}einvoice_hint=1"
	if current_form:
		href = f"{href}&einvoice_current=1"
	if fieldname:
		href = f"{href}#{quote(fieldname, safe='')}"
	return href


def hint_href(
	hint: FieldHint,
	*,
	invoice_doctype: str | None,
	invoice_name: str | None,
	link_values: dict | None = None,
	current_form: bool = False,
) -> str | None:
	"""Desk form path for a hint (``/app`` or ``/desk`` via ``get_absolute_url``).

	Field targets use ``#fieldname`` (not ``?scroll_to=``) so Frappe v15 and v16+
	both scroll via ``scroll_to_field`` on hash. Real paths survive msgprint
	``clean_html`` on v16+; v15 msgprint does not strip ``<a href>``.
	"""
	link_values = link_values or {}

	if hint.doctype == "E Invoice Settings":
		path = _desk_form_path("E Invoice Settings", "E Invoice Settings")
		return _mark_hint_href(path, hint.fieldname)

	if hint.link_field:
		linked_name = link_values.get(hint.link_field)
		if linked_name:
			path = _desk_form_path(hint.doctype, linked_name)
			return _mark_hint_href(path, hint.fieldname)
		if invoice_doctype and invoice_name:
			# Link empty on the invoice: jump to the link field first.
			return _mark_hint_href(
				_desk_form_path(invoice_doctype, invoice_name),
				hint.link_field,
				current_form=current_form,
			)
		return None

	if invoice_doctype and invoice_name and hint.fieldname:
		return _mark_hint_href(
			_desk_form_path(invoice_doctype, invoice_name),
			hint.fieldname,
			current_form=current_form,
		)
	return None


def format_hints_html_for_codes(
	codes: list[str],
	*,
	invoice_doctype: str | None = None,
	invoice_name: str | None = None,
	link_values: dict | None = None,
	current_form: bool = False,
) -> str | None:
	"""HTML hint lines with Desk form anchors (version-aware paths)."""
	blocks: list[str] = []
	for code, hints in _iter_hints(codes):
		parts: list[str] = []
		for hint in hints:
			label = frappe.utils.escape_html(format_field_hint(hint, translate=True))
			href = hint_href(
				hint,
				invoice_doctype=invoice_doctype,
				invoice_name=invoice_name,
				link_values=link_values,
				current_form=current_form,
			)
			if href:
				# class helps the form panel; msgprint clean_html may strip it.
				parts.append(
					f'<a class="einvoice-field-nav" href="{frappe.utils.escape_html(href)}">{label}</a>'
				)
			else:
				parts.append(label)
		blocks.append(f"<strong>{frappe.utils.escape_html(code)}</strong> &rarr; {'; '.join(parts)}")
	if not blocks:
		return None
	return "<br>".join(blocks)


def enrich_validation_error(message: str) -> str:
	"""Append ERPNext field hints for BT/BG codes mentioned in one Schematron message."""
	if not message:
		return message
	hint_block = format_hints_for_codes(extract_business_term_codes(message))
	if not hint_block:
		return message
	return f"{message}\n{hint_block}"


def enrich_validation_errors(messages: list[str] | tuple[str, ...]) -> list[str]:
	"""Enrich each Schematron error/warning string with ERPNext field hints where known."""
	return [enrich_validation_error(msg) for msg in messages]


def _schematron_text_from_block(block: str) -> str:
	"""Schematron body for display: drop stored plain-text hint lines, keep the rest."""
	lines = [line for line in block.split("\n") if not _HINT_LINE_RE.match(line.strip())]
	return "\n".join(lines).strip()


def _split_error_blocks(text: str) -> list[str]:
	"""Split stored errors into blocks.

	New sales-invoice storage uses blank lines (``ERROR_BLOCK_SEPARATOR``) between
	enriched messages. Legacy rows and **E Invoice Import** still use a single
	newline per Schematron message without blank-line separators.
	"""
	if ERROR_BLOCK_SEPARATOR in text:
		return [b.strip() for b in text.split(ERROR_BLOCK_SEPARATOR) if b.strip()]
	# Legacy: one message per line (skip already-stored plain-text hint lines).
	return [
		line.strip() for line in text.split("\n") if line.strip() and not _HINT_LINE_RE.match(line.strip())
	]


def build_validation_html(
	text: str | None = None,
	*,
	source_doctype: str | None = None,
	source_name: str | None = None,
	link_values: dict | None = None,
) -> str:
	"""Turn validation text into HTML with Desk links.

	Pass ``link_values`` from the in-memory invoice during validate (before DB
	write). Omit it to load link fields from the database (browser whitelist).
	"""
	if not text:
		return ""

	if source_doctype and source_doctype != "Sales Invoice":
		source_doctype = None
		source_name = None

	if link_values is None:
		link_values = _link_values_for_source(source_doctype, source_name)

	# Named but not yet inserted (first save rejected after naming): Desk still
	# shows the temporary form identity, so mark same-invoice links as current.
	current_form = bool(
		source_doctype == "Sales Invoice"
		and source_name
		and not frappe.db.exists(source_doctype, source_name)
	)

	blocks = _split_error_blocks(text)
	html_parts: list[str] = []
	for block in blocks:
		rule_text = _schematron_text_from_block(block) or block
		escaped_rule = frappe.utils.escape_html(rule_text).replace("\n", "<br>")
		hint_html = format_hints_html_for_codes(
			extract_business_term_codes(block),
			invoice_doctype=source_doctype,
			invoice_name=source_name,
			link_values=link_values,
			current_form=current_form,
		)
		if hint_html:
			html_parts.append(f"{escaped_rule}<br>{hint_html}")
		else:
			html_parts.append(escaped_rule)
	return "<br><br>".join(html_parts)


@frappe.whitelist(methods=["GET", "POST"])
@frappe.read_only()
def render_validation_html(
	text: str | None = None,
	source_doctype: str | None = None,
	source_name: str | None = None,
) -> str:
	"""Whitelisted HTML renderer; link values come from a permission-checked DB read."""
	return build_validation_html(
		text,
		source_doctype=source_doctype,
		source_name=source_name,
	)
