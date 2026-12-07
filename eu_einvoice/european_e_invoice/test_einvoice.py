from unittest.mock import patch

import frappe
from drafthorse.models.document import IncludedNote
from erpnext.accounts.doctype.sales_invoice.test_sales_invoice import create_sales_invoice
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days

from eu_einvoice.business_term_hints import ERROR_BLOCK_SEPARATOR, render_validation_html
from eu_einvoice.european_e_invoice.custom.sales_invoice import SalesInvoiceGenerator
from eu_einvoice.european_e_invoice.einvoice import (
	attach_xml_to_pdf,
	get_einvoice,
	get_generator_class,
	validate_doc,
	validate_einvoice,
)
from eu_einvoice.utils import EInvoiceProfile

HOOK_PATH = "eu_einvoice.european_e_invoice.test_einvoice"


def before_einvoice_generation(doc, method=None):
	"""Like doc_events in other apps: change the invoice before it is read."""
	doc.po_no = "PO-FROM-BEFORE-HOOK"


def after_einvoice_generation(doc, method=None, einvoice_doc=None):
	"""Like doc_events in other apps: patch the drafthorse document before it is serialized."""
	note = IncludedNote(subject_code="AAI")
	note.content = f"Added by hook for {doc.name}"
	einvoice_doc.header.notes.add(note)


class TestEInvoiceHooks(IntegrationTestCase):
	def test_doc_events_before_and_after_generation(self):
		invoice = create_sales_invoice(do_not_save=True)
		invoice.einvoice_profile = EInvoiceProfile.EN16931.value
		invoice.insert()

		doc_events = {
			"Sales Invoice": {
				"before_einvoice_generation": [f"{HOOK_PATH}.before_einvoice_generation"],
				"after_einvoice_generation": [f"{HOOK_PATH}.after_einvoice_generation"],
			}
		}
		with patch("frappe.get_doc_hooks", return_value=doc_events):
			xml = get_einvoice(invoice).decode()

		self.assertIn("PO-FROM-BEFORE-HOOK", xml)
		self.assertIn(f"Added by hook for {invoice.name}", xml)


class TestDownloadPdf(IntegrationTestCase):
	def test_download_pdf_without_no_letterhead(self):
		from eu_einvoice.european_e_invoice.einvoice import download_pdf

		invoice = create_sales_invoice()
		frappe.local.response = frappe._dict()
		download_pdf("Sales Invoice", invoice.name, format="Standard")
		self.assertTrue(frappe.local.response.filecontent)


class TestGeneratorRegistry(IntegrationTestCase):
	def test_sales_invoice_is_registered(self):
		self.assertIs(get_generator_class("Sales Invoice"), SalesInvoiceGenerator)

	def test_unregistered_doctype(self):
		self.assertIsNone(get_generator_class("ToDo"))

	def test_last_registered_app_wins(self):
		hooks = {
			"Sales Invoice": [
				"eu_einvoice.european_e_invoice.einvoice.EInvoiceGenerator",
				"eu_einvoice.european_e_invoice.custom.sales_invoice.SalesInvoiceGenerator",
			]
		}
		with patch("frappe.get_hooks", return_value=hooks):
			self.assertIs(get_generator_class("Sales Invoice"), SalesInvoiceGenerator)

	def test_get_einvoice_rejects_unregistered_doctype(self):
		todo = frappe.get_doc({"doctype": "ToDo", "description": "Not an invoice"})
		self.assertRaises(frappe.ValidationError, get_einvoice, todo)

	def test_attach_xml_to_pdf_keeps_pdf_of_unregistered_doctype(self):
		pdf_data = b"%PDF-1.4 not an invoice"
		self.assertIs(attach_xml_to_pdf("TODO-0001", pdf_data, doctype="ToDo"), pdf_data)


class TestValidateDoc(IntegrationTestCase):
	def test_validate_doc_with_empty_profile(self):
		for profile in ("", None):
			with self.subTest(einvoice_profile=profile):
				doc = frappe._dict(
					einvoice_profile=profile,
					taxes=[frappe._dict(idx=1, charge_type="Actual")],
					einvoice_is_correct=1,
					validation_errors="Old error",
					validation_warnings="Old warning",
				)

				validate_doc(doc, "validate")

				self.assertEqual(doc.einvoice_is_correct, 0)
				self.assertEqual(doc.validation_errors, "")
				self.assertEqual(doc.validation_warnings, "")


class TestBusinessTermHintEnrichment(IntegrationTestCase):
	def test_validate_einvoice_stores_field_hints(self):
		invoice = create_sales_invoice(do_not_save=True)
		invoice.einvoice_profile = EInvoiceProfile.EN16931.value
		invoice.insert()

		fake_errors = [
			'[BR-DE-15] Das Element "Buyer reference" (BT-10) muss übermittelt werden.',
			"[BR-CO-26] Seller identifier (BT-29) or Seller VAT (BT-31) is required.",
		]
		with (
			patch(
				"eu_einvoice.european_e_invoice.einvoice.get_einvoice",
				return_value=b"<Invoice/>",
			),
			patch(
				"eu_einvoice.european_e_invoice.einvoice.get_validation_errors",
				return_value=(fake_errors, []),
			),
		):
			validate_einvoice(invoice)

		self.assertEqual(invoice.einvoice_is_correct, 0)
		self.assertIn("BT-10 ->", invoice.validation_errors)
		self.assertIn("buyer_reference", invoice.validation_errors)
		self.assertIn("BT-29 ->", invoice.validation_errors)
		self.assertIn("supplier_numbers", invoice.validation_errors)
		self.assertIn(ERROR_BLOCK_SEPARATOR, invoice.validation_errors)

	def test_render_validation_html_resolves_customer_link(self):
		from frappe.utils import get_absolute_url

		invoice = create_sales_invoice(do_not_save=True)
		invoice.einvoice_profile = EInvoiceProfile.EN16931.value
		invoice.insert()

		html = render_validation_html(
			"[BR-CO-26] Seller identifier (BT-29) is required.",
			source_doctype=invoice.doctype,
			source_name=invoice.name,
		)
		self.assertIn(
			f"{get_absolute_url('Customer', invoice.customer)}?einvoice_hint=1#supplier_numbers",
			html,
		)

	def test_render_validation_html_same_document_field(self):
		from frappe.utils import get_absolute_url

		invoice = create_sales_invoice(do_not_save=True)
		invoice.einvoice_profile = EInvoiceProfile.EN16931.value
		invoice.insert()

		html = render_validation_html(
			"[BR-10]-An Invoice shall contain the Buyer postal address (BG-8).",
			source_doctype=invoice.doctype,
			source_name=invoice.name,
		)
		self.assertIn(
			f"{get_absolute_url(invoice.doctype, invoice.name)}?einvoice_hint=1#customer_address",
			html,
		)


class TestSkontoTerms(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.template = "_Test Skonto 14 Days 2 Percent"
		if frappe.db.exists("Payment Terms Template", cls.template):
			return

		frappe.get_doc(
			doctype="Payment Term",
			payment_term_name=cls.template,
			invoice_portion=100,
			due_date_based_on="Day(s) after invoice date",
			credit_days=30,
			discount_type="Percentage",
			discount=2,
			discount_validity_based_on="Day(s) after invoice date",
			discount_validity=14,
		).insert()
		frappe.get_doc(
			doctype="Payment Terms Template",
			template_name=cls.template,
			terms=[{"payment_term": cls.template, "invoice_portion": 100}],
		).insert()

	def _get_xml(self, payment_terms_template=None, discount_date_offset=None) -> str:
		invoice = create_sales_invoice(do_not_save=True)
		invoice.einvoice_profile = EInvoiceProfile.XRECHNUNG.value
		invoice.payment_terms_template = payment_terms_template
		invoice.insert()
		if discount_date_offset is not None:
			invoice.payment_schedule[0].discount_date = add_days(invoice.posting_date, discount_date_offset)

		return get_einvoice(invoice).decode()

	def test_skonto_line_for_discount_after_posting_date(self):
		self.assertIn("#SKONTO#TAGE=14#PROZENT=2.00#", self._get_xml(self.template))

	def test_skonto_line_for_discount_on_posting_date(self):
		self.assertIn("#SKONTO#TAGE=0#PROZENT=2.00#", self._get_xml(self.template, discount_date_offset=0))

	def test_no_skonto_line_for_discount_before_posting_date(self):
		self.assertNotIn("#SKONTO#", self._get_xml(self.template, discount_date_offset=-1))

	def test_no_skonto_line_without_discount(self):
		self.assertNotIn("#SKONTO#", self._get_xml())
