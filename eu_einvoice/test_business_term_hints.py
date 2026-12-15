import unittest

from frappe.utils import get_absolute_url
from frappe.utils.html_utils import clean_html

from eu_einvoice.business_term_hints import (
	FieldHint,
	build_validation_html,
	extract_business_term_codes,
	format_field_hint,
	get_hints_for_code,
	hint_href,
)


def _form_url(doctype: str, name: str) -> str:
	return get_absolute_url(doctype, name)


class TestBusinessTermHints(unittest.TestCase):
	def test_extract_bt_codes_from_en16931_message(self):
		msg = (
			"[BR-50]-A Payment account identifier (BT-84) shall be present if "
			"Credit transfer (BG-16) information is provided in the Invoice."
		)
		self.assertEqual(extract_business_term_codes(msg), ["BT-84", "BG-16"])

	def test_extract_bt_codes_from_xrechnung_german_message(self):
		msg = '[BR-DE-15] Das Element "Buyer reference" (BT-10) muss übermittelt werden.'
		self.assertEqual(extract_business_term_codes(msg), ["BT-10"])

	def test_extract_deduplicates_preserving_order(self):
		msg = "BT-31 and again BT-31 then BT-29"
		self.assertEqual(extract_business_term_codes(msg), ["BT-31", "BT-29"])

	def test_bt_29_maps_to_customer_supplier_numbers(self):
		hints = get_hints_for_code("BT-29")
		self.assertEqual(len(hints), 1)
		self.assertEqual(hints[0].doctype, "Customer")
		self.assertEqual(hints[0].fieldname, "supplier_numbers")
		self.assertEqual(hints[0].link_field, "customer")

	def test_bt_10_stays_on_sales_invoice(self):
		hints = get_hints_for_code("BT-10")
		self.assertEqual(hints[0].doctype, "Sales Invoice")
		self.assertEqual(hints[0].fieldname, "buyer_reference")
		self.assertIsNone(hints[0].link_field)

	def test_bt_14_maps_to_items_sales_order(self):
		hints = get_hints_for_code("BT-14")
		self.assertEqual(hints[0].doctype, "Sales Invoice")
		self.assertEqual(hints[0].fieldname, "items")

	def test_seller_address_lines_and_electronic_scheme(self):
		bt35 = get_hints_for_code("BT-35")
		self.assertEqual(bt35[0].fieldname, "address_line1")
		self.assertEqual(bt35[0].link_field, "company_address")
		bt36 = get_hints_for_code("BT-36")
		self.assertEqual(bt36[0].fieldname, "address_line2")
		self.assertEqual(bt36[0].link_field, "company_address")
		bt34_fields = {h.fieldname for h in get_hints_for_code("BT-34")}
		self.assertIn("electronic_address", bt34_fields)
		self.assertIn("electronic_address_scheme", bt34_fields)

	def test_bt_43_is_contact_email_only(self):
		hints = get_hints_for_code("BT-43")
		self.assertEqual(len(hints), 1)
		self.assertEqual(hints[0].doctype, "Contact")
		self.assertEqual(hints[0].fieldname, "email_ids")
		self.assertEqual(hints[0].link_field, "company_contact_person")

	def test_contact_hints_target_editable_fields(self):
		bt41 = {h.fieldname for h in get_hints_for_code("BT-41")}
		self.assertIn("first_name", bt41)
		self.assertIn("last_name", bt41)
		self.assertNotIn("full_name", bt41)
		self.assertEqual(get_hints_for_code("BT-42")[0].fieldname, "phone_nos")
		self.assertEqual(get_hints_for_code("BT-57")[0].fieldname, "phone_nos")
		self.assertEqual(get_hints_for_code("BT-58")[0].fieldname, "email_ids")
		bt56 = {h.fieldname for h in get_hints_for_code("BT-56")}
		self.assertIn("first_name", bt56)
		self.assertIn("last_name", bt56)

	def test_bg_24_maps_to_einvoice_attachments(self):
		hints = get_hints_for_code("BG-24")
		self.assertEqual(len(hints), 1)
		self.assertEqual(hints[0].doctype, "Sales Invoice")
		self.assertEqual(hints[0].fieldname, "einvoice_attachments")

	def test_buyer_address_lines_and_electronic_scheme(self):
		bt50 = get_hints_for_code("BT-50")
		self.assertEqual(bt50[0].fieldname, "address_line1")
		self.assertEqual(bt50[0].link_field, "customer_address")
		bt51 = get_hints_for_code("BT-51")
		self.assertEqual(bt51[0].fieldname, "address_line2")
		self.assertEqual(bt51[0].link_field, "customer_address")
		bt49_fields = {h.fieldname for h in get_hints_for_code("BT-49")}
		self.assertIn("electronic_address", bt49_fields)
		self.assertIn("electronic_address_scheme", bt49_fields)

	def test_format_field_hint_includes_fieldname(self):
		hint = FieldHint("Sales Invoice", "Buyer Reference", "buyer_reference")
		self.assertIn("buyer_reference", format_field_hint(hint))

	def test_hint_href_same_document_field(self):
		hint = FieldHint("Sales Invoice", "Buyer Reference", "buyer_reference")
		href = hint_href(
			hint,
			invoice_doctype="Sales Invoice",
			invoice_name="ACC-SINV-1",
		)
		self.assertEqual(
			href,
			f"{_form_url('Sales Invoice', 'ACC-SINV-1')}?einvoice_hint=1#buyer_reference",
		)

	def test_hint_href_linked_doc(self):
		hint = FieldHint(
			"Customer",
			"Supplier Numbers",
			"supplier_numbers",
			link_field="customer",
		)
		href = hint_href(
			hint,
			invoice_doctype="Sales Invoice",
			invoice_name="ACC-SINV-1",
			link_values={"customer": "Customer 1"},
		)
		self.assertEqual(
			href,
			f"{_form_url('Customer', 'Customer 1')}?einvoice_hint=1#supplier_numbers",
		)

	def test_hint_href_empty_link_scrolls_to_link_field(self):
		hint = FieldHint(
			"Customer",
			"Supplier Numbers",
			"supplier_numbers",
			link_field="customer",
		)
		href = hint_href(
			hint,
			invoice_doctype="Sales Invoice",
			invoice_name="ACC-SINV-1",
			link_values={},
		)
		self.assertEqual(
			href,
			f"{_form_url('Sales Invoice', 'ACC-SINV-1')}?einvoice_hint=1#customer",
		)

	def test_hint_href_current_form_marker(self):
		hint = FieldHint("Sales Invoice", "Buyer Reference", "buyer_reference")
		href = hint_href(
			hint,
			invoice_doctype="Sales Invoice",
			invoice_name="ACC-SINV-1",
			current_form=True,
		)
		self.assertEqual(
			href,
			f"{_form_url('Sales Invoice', 'ACC-SINV-1')}?einvoice_hint=1&einvoice_current=1#buyer_reference",
		)

	def test_build_validation_html_uses_passed_link_values(self):
		html = build_validation_html(
			"[BR-CO-26] Seller identifier (BT-29) is required.",
			source_doctype="Sales Invoice",
			source_name="new-unsaved",
			link_values={"customer": "Customer From Memory"},
		)
		self.assertIn(
			f"{_form_url('Customer', 'Customer From Memory')}?einvoice_hint=1#supplier_numbers",
			html,
		)

	def test_build_validation_html_marks_current_form_for_same_doc(self):
		html = build_validation_html(
			"[BR-10]-Buyer postal address (BG-8).",
			source_doctype="Sales Invoice",
			source_name="new-unsaved",
			link_values={},
		)
		self.assertIn("einvoice_current=1", html)
		self.assertIn("customer_address", html)

	def test_build_validation_html_has_desk_href(self):
		text = '[BR-DE-15] Das Element "Buyer reference" (BT-10) muss übermittelt werden.'
		html = build_validation_html(
			text,
			source_doctype="Sales Invoice",
			source_name="ACC-SINV-1",
		)
		# Non-existent name in unit tests → current_form marker on same-doc links.
		self.assertIn(
			f'href="{_form_url("Sales Invoice", "ACC-SINV-1")}?einvoice_hint=1&amp;einvoice_current=1#buyer_reference"',
			html,
		)
		self.assertIn('class="einvoice-field-nav"', html)
		self.assertNotIn("javascript:", html)
		self.assertIn("Buyer reference", html)

	def test_build_validation_html_survives_clean_html(self):
		text = "[BR-10]-Buyer postal address (BG-8)."
		html = build_validation_html(
			text,
			source_doctype="Sales Invoice",
			source_name="ACC-SINV-1",
		)
		href = (
			f"{_form_url('Sales Invoice', 'ACC-SINV-1')}"
			"?einvoice_hint=1&amp;einvoice_current=1#customer_address"
		)
		self.assertIn(f'href="{href}"', html)
		cleaned = clean_html(html)
		self.assertIn("BG-8", cleaned)
		if f'href="{href}"' in clean_html(f'<a href="{href}">x</a>'):
			self.assertIn(f'href="{href}"', cleaned)
			self.assertIn("einvoice_hint=1", cleaned)

	def test_build_validation_html_newline_blocks(self):
		text = "[BR-10]-Buyer postal address (BG-8).\n[BR-DE-15] Buyer reference (BT-10) missing."
		html = build_validation_html(
			text,
			source_doctype="Sales Invoice",
			source_name="ACC-SINV-1",
		)
		self.assertIn("customer_address", html)
		self.assertIn("buyer_reference", html)
		self.assertIn("<br><br>", html)

	def test_build_validation_html_ignores_legacy_hint_lines(self):
		text = (
			'[BR-DE-15] Das Element "Buyer reference" (BT-10) muss übermittelt werden.\n'
			"BT-10 -> Sales Invoice: Buyer Reference (buyer_reference)"
		)
		html = build_validation_html(
			text,
			source_doctype="Sales Invoice",
			source_name="ACC-SINV-1",
		)
		self.assertIn("Buyer reference", html)
		self.assertNotIn("BT-10 -&gt;", html)
		self.assertNotIn("BT-10 ->", html)
		self.assertIn("einvoice_hint=1&amp;einvoice_current=1#buyer_reference", html)

	def test_build_validation_html_ignores_non_sales_invoice_source(self):
		html = build_validation_html(
			"[BR-10]-Buyer postal address (BG-8).",
			source_doctype="Customer",
			source_name="Customer 1",
		)
		self.assertNotIn("einvoice_hint=", html)
		self.assertIn("BG-8", html)

	def test_bt_31_prefers_company_master(self):
		hints = get_hints_for_code("BT-31")
		self.assertEqual(hints[0].doctype, "Company")
		self.assertEqual(hints[0].link_field, "company")
		self.assertEqual(hints[0].fieldname, "tax_id")

	def test_bg_8_maps_to_customer_address(self):
		hints = get_hints_for_code("BG-8")
		self.assertEqual(hints[0].doctype, "Sales Invoice")
		self.assertEqual(hints[0].fieldname, "customer_address")

	def test_build_validation_html_bg_only_message(self):
		html = build_validation_html(
			"[BR-10]-An Invoice shall contain the Buyer postal address (BG-8).",
			source_doctype="Sales Invoice",
			source_name="ACC-SINV-1",
		)
		self.assertIn("BG-8", html)
		self.assertIn("customer_address", html)

	def test_build_validation_html_escapes_markup(self):
		text = "<script>alert(1)</script><img onerror=alert(1) src=x> (BT-10)"
		html = build_validation_html(
			text,
			source_doctype="Sales Invoice",
			source_name="ACC-SINV-1",
		)
		self.assertNotIn("<script>", html)
		self.assertNotIn("<img", html)
		self.assertIn("&lt;script&gt;", html)
		self.assertIn("&lt;img", html)
		self.assertIn("einvoice_hint=1&amp;einvoice_current=1#buyer_reference", html)

	def test_bg_10_is_unmapped(self):
		self.assertEqual(get_hints_for_code("BG-10"), ())
