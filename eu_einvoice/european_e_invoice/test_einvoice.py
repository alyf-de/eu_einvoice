from unittest.mock import patch
from xml.etree import ElementTree as ET

import frappe
from drafthorse.models.document import IncludedNote
from erpnext.accounts.doctype.sales_invoice.test_sales_invoice import create_sales_invoice
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days

from eu_einvoice.european_e_invoice.custom.sales_invoice import SalesInvoiceGenerator
from eu_einvoice.european_e_invoice.einvoice import (
	attach_xml_to_pdf,
	get_einvoice,
	get_generator_class,
	validate_doc,
)
from eu_einvoice.utils import EInvoiceProfile

HOOK_PATH = "eu_einvoice.european_e_invoice.test_einvoice"
NAMESPACES = {"ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"}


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


class TestLegalRegistration(IntegrationTestCase):
	def _get_legal_organization(self, legal_registration):
		get_seller = SalesInvoiceGenerator.get_seller

		def get_seller_with_legal_registration(generator):
			seller = get_seller(generator)
			seller.legal_registration = legal_registration
			return seller

		invoice = create_sales_invoice(do_not_save=True)
		invoice.einvoice_profile = EInvoiceProfile.EN16931.value
		invoice.insert()
		with patch.object(SalesInvoiceGenerator, "get_seller", get_seller_with_legal_registration):
			root = ET.fromstring(get_einvoice(invoice))

		return root.find(".//ram:SellerTradeParty/ram:SpecifiedLegalOrganization", NAMESPACES)

	def test_legal_registration_without_scheme(self):
		legal_organization = self._get_legal_organization(("", "HRB 12345, Amtsgericht Köln"))
		legal_id = legal_organization.find("ram:ID", NAMESPACES)
		self.assertEqual(legal_id.text, "HRB 12345, Amtsgericht Köln")
		self.assertNotIn("schemeID", legal_id.attrib)

	def test_legal_registration_with_scheme(self):
		legal_organization = self._get_legal_organization(("0088", "4000001000005"))
		legal_id = legal_organization.find("ram:ID", NAMESPACES)
		self.assertEqual(legal_id.text, "4000001000005")
		self.assertEqual(legal_id.attrib["schemeID"], "0088")

	def test_no_legal_registration(self):
		self.assertIsNone(self._get_legal_organization(None))
