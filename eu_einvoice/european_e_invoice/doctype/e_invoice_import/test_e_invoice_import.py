# Copyright (c) 2024, ALYF GmbH and Contributors
# See license.txt

from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import frappe
from drafthorse.models.document import Document
from drafthorse.models.party import TaxRegistration, TradeParty
from drafthorse.models.payment import PaymentMeans
from drafthorse.models.tradelines import LineItem
from facturx import get_xml_from_pdf
from frappe.model.mapper import make_mapped_doc
from frappe.tests import IntegrationTestCase
from lxml.etree import fromstring
from pypdf import PdfWriter

from eu_einvoice.european_e_invoice.doctype.e_invoice_import.e_invoice_import import (
	EInvoiceImport,
	create_purchase_invoice,
	get_create_purchase_invoice_action,
	get_xml_bytes,
	is_ubl_xml,
	payee_differs_from_seller,
)
from eu_einvoice.testing import make_cii_invoice_xml

UBL_INVOICE = b"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
	xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
	<cbc:ID>3360587</cbc:ID>
</Invoice>
"""

UBL_CREDIT_NOTE = b"""<?xml version="1.0" encoding="UTF-8"?>
<CreditNote xmlns="urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
	xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
	<cbc:ID>CN-1</cbc:ID>
</CreditNote>
"""

CII_INVOICE = b"""<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice
	xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100">
	<rsm:ExchangedDocument>
		<ram:ID xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100">1</ram:ID>
	</rsm:ExchangedDocument>
</rsm:CrossIndustryInvoice>
"""

# Present but empty elements: lxml returns None as their text
EMPTY_BUYER = b"""<ram:BuyerTradeParty
	xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100">
	<ram:ID/>
	<ram:Name/>
	<ram:PostalTradeAddress>
		<ram:PostcodeCode/>
		<ram:LineOne/>
		<ram:LineTwo/>
		<ram:CityName/>
		<ram:CountryID/>
	</ram:PostalTradeAddress>
	<ram:URIUniversalCommunication>
		<ram:URIID/>
	</ram:URIUniversalCommunication>
</ram:BuyerTradeParty>
"""

UNSUPPORTED_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<NotAnInvoice>
	<ID>1</ID>
</NotAnInvoice>
"""


class TestEInvoiceImport(IntegrationTestCase):
	def test_is_ubl_xml_detects_invoice_and_credit_note(self):
		self.assertTrue(is_ubl_xml(fromstring(UBL_INVOICE)))
		self.assertTrue(is_ubl_xml(fromstring(UBL_CREDIT_NOTE)))

	def test_is_ubl_xml_rejects_cii(self):
		self.assertFalse(is_ubl_xml(fromstring(CII_INVOICE)))

	def test_read_values_from_einvoice_rejects_ubl_with_action(self):
		for xml_bytes in (UBL_INVOICE, UBL_CREDIT_NOTE):
			with self.subTest(xml_bytes=xml_bytes[:80]):
				self._assert_unsupported_einvoice_throw(
					xml_bytes,
					message_snippet="UBL invoices are not supported",
				)

	def test_read_values_from_einvoice_rejects_unsupported_xml_with_action(self):
		self._assert_unsupported_einvoice_throw(
			UNSUPPORTED_XML,
			message_snippet="not a Cross-Industry-Invoice (CII)",
		)

	def test_read_values_from_einvoice_imports_cii(self):
		xml_bytes = make_cii_invoice_xml(
			invoice_id="INV-CII-1",
			seller_name="Seller GmbH",
			buyer_name="Buyer GmbH",
		)
		doc = frappe.new_doc("E Invoice Import")
		with patch.object(EInvoiceImport, "get_xml_bytes", return_value=xml_bytes):
			doc.read_values_from_einvoice()

		self.assertEqual(doc.id, "INV-CII-1")
		self.assertEqual(doc.currency, "EUR")
		self.assertEqual(doc.seller_name, "Seller GmbH")
		self.assertEqual(doc.buyer_name, "Buyer GmbH")
		self.assertIsNone(doc.seller_country)
		self.assertIsNone(doc.buyer_country)
		self.assertEqual(doc.profile, "EN 16931")
		self.assertEqual(str(doc.issue_date), "2024-01-15")

	def test_read_values_from_einvoice_rejects_doctype(self):
		"""EN 16931 invoices do not need a DOCTYPE, so DTDs and entities of third-party files are not processed."""
		doctypes = (
			b"<!DOCTYPE invoice>",
			b'<!DOCTYPE invoice [<!ENTITY seller "Seller GmbH">]>',
			b'<!DOCTYPE invoice SYSTEM "invoice.dtd">',
		)
		for doctype in doctypes:
			with self.subTest(doctype=doctype):
				doc = frappe.new_doc("E Invoice Import")
				with patch.object(
					EInvoiceImport, "get_xml_bytes", return_value=make_cii_invoice_xml_with_prolog(doctype)
				):
					with self.assertRaises(frappe.ValidationError) as cm:
						doc.read_values_from_einvoice()

				self.assertIn("DOCTYPE", str(cm.exception))
				self.assertIsNone(doc.id)

	def test_read_values_from_einvoice_rejects_doctype_in_pdf(self):
		writer = PdfWriter()
		writer.add_blank_page(width=595, height=842)
		writer.add_attachment("factur-x.xml", make_cii_invoice_xml_with_prolog(b"<!DOCTYPE invoice>"))

		with TemporaryDirectory() as directory:
			pdf_path = Path(directory) / "invoice.pdf"
			writer.write(pdf_path)
			_xml_filename, extracted = get_xml_from_pdf(pdf_path.read_bytes(), check_xsd=False)

		self.assertIn(b"DOCTYPE", extracted)
		doc = frappe.new_doc("E Invoice Import")
		with patch.object(EInvoiceImport, "get_xml_bytes", return_value=extracted):
			with self.assertRaises(frappe.ValidationError) as cm:
				doc.read_values_from_einvoice()

		self.assertIn("DOCTYPE", str(cm.exception))

	def test_read_values_from_einvoice_accepts_doctype_in_comment(self):
		doc = frappe.new_doc("E Invoice Import")
		xml_bytes = make_cii_invoice_xml_with_prolog(b"<!-- <!DOCTYPE invoice> -->")
		with patch.object(EInvoiceImport, "get_xml_bytes", return_value=xml_bytes):
			doc.read_values_from_einvoice()

		self.assertEqual(doc.id, "INV-CII-1")

	def test_seller_identifiers_are_stripped(self):
		seller = TradeParty()
		seller.name = "\n  Seller GmbH  \n"
		seller.id = " S-1 "
		seller.tax_registrations.add(TaxRegistration(id=("VA", " DE123456789 ")))

		doc = frappe.new_doc("E Invoice Import")
		doc.parse_seller(seller)

		self.assertEqual(doc.seller_name, "Seller GmbH")
		self.assertEqual(doc.seller_id, "S-1")
		self.assertEqual(doc.seller_tax_id, "DE123456789")

	def test_empty_elements_do_not_become_none_string(self):
		doc = frappe.new_doc("E Invoice Import")
		doc.parse_buyer(TradeParty().from_etree(fromstring(EMPTY_BUYER)))

		line_item = make_line_item()
		line_item.product.name = None
		line_item.product.description = None
		doc.parse_line_item(line_item)

		for fieldname in (
			"buyer_name",
			"buyer_id",
			"buyer_electronic_address",
			"buyer_electronic_address_scheme",
			"buyer_city",
			"buyer_address_line_1",
			"buyer_address_line_2",
			"buyer_postcode",
		):
			with self.subTest(fieldname=fieldname):
				self.assertEqual(doc.get(fieldname), "")
		self.assertIsNone(doc.buyer_country)
		self.assertEqual(doc.items[0].product_name, "")
		self.assertEqual(doc.items[0].product_description, "")

	def _assert_unsupported_einvoice_throw(self, xml_bytes: bytes, message_snippet: str):
		frappe.flags.mute_messages = False
		frappe.clear_messages()
		doc = frappe.new_doc("E Invoice Import")

		with patch.object(EInvoiceImport, "get_xml_bytes", return_value=xml_bytes):
			with self.assertRaises(frappe.ValidationError) as cm:
				doc.read_values_from_einvoice()

		self.assertIn(message_snippet, str(cm.exception))
		message = frappe.get_message_log()[-1]
		self.assertEqual(message.get("title"), "Unsupported e-invoice format")
		self.assertEqual(message.get("primary_action"), get_create_purchase_invoice_action())

	def test_product_ids(self):
		supplier = "_Test Supplier"
		buyer_item = make_item("_Test E Invoice Buyer Item")
		seller_item = make_item(
			"_Test E Invoice Seller Item",
			supplier_items=[{"supplier": supplier, "supplier_part_no": "SUP-ART-2"}],
		)

		doc = frappe.new_doc("E Invoice Import")
		doc.supplier = supplier
		doc.parse_line_item(make_line_item(seller_assigned_id="SUP-ART-1", buyer_assigned_id=buyer_item))
		doc.parse_line_item(make_line_item(seller_assigned_id="SUP-ART-2"))
		doc.parse_line_item(make_line_item())
		doc.guess_item_code()

		self.assertEqual([row.seller_product_id for row in doc.items], ["SUP-ART-1", "SUP-ART-2", None])
		self.assertEqual([row.item for row in doc.items], [buyer_item, seller_item, None])

	def test_create_purchase_invoice_skips_zero_quantity_zero_amount_item(self):
		doc = frappe.get_doc(
			doctype="E Invoice Import",
			supplier="_Test Supplier",
			company="_Test Company",
			currency="EUR",
			items=[
				{"product_name": "Billed", "billed_quantity": 2, "net_rate": 5, "total_amount": 10},
				{"product_name": "Info only", "billed_quantity": 0, "net_rate": 0, "total_amount": 0},
			],
		).insert()

		invoice = create_purchase_invoice(doc.name)

		self.assertEqual([row.qty for row in invoice.items], [2])

		doc.append("items", {"product_name": "Broken", "billed_quantity": 0, "total_amount": 1})
		doc.save()

		with self.assertRaises(frappe.ValidationError) as cm:
			create_purchase_invoice(doc.name)

		self.assertIn("Invoice line 3", str(cm.exception))

	def test_read_values_from_einvoice_reads_type_code(self):
		for type_code in ("380", "381"):
			with self.subTest(type_code=type_code):
				xml_bytes = make_cii_invoice_xml("INV-CII-1", "Seller GmbH", "Buyer GmbH", type_code)
				doc = frappe.new_doc("E Invoice Import")
				with patch.object(EInvoiceImport, "get_xml_bytes", return_value=xml_bytes):
					doc.read_values_from_einvoice()

				self.assertEqual(doc.type_code, type_code)

	def test_create_purchase_invoice_sets_return_direction(self):
		# type code, sign of the amounts in the e-invoice, expected is_return and sign of the Purchase Invoice
		cases = (
			("380", 1, 0, 1),
			("384", 1, 0, 1),
			("384", -1, 1, -1),
			("380", -1, 1, -1),
			("381", 1, 1, -1),
			("261", 1, 1, -1),
			("389", 1, 0, 1),
			(None, 1, 0, 1),  # imported before we stored the type code
		)
		for type_code, sign, is_return, expected_sign in cases:
			with self.subTest(type_code=type_code, sign=sign):
				einvoice = make_import(type_code, sign)
				einvoice.submit()
				einvoice.onload()
				self.assertFalse(einvoice.get_onload("confirm_return_direction"))

				invoice = create_purchase_invoice(einvoice.name)

				self.assertEqual(invoice.is_return, is_return)
				self.assertEqual([row.qty for row in invoice.items], [2 * expected_sign, 1 * expected_sign])
				self.assertEqual([row.rate for row in invoice.items], [40, 20])
				self.assertEqual(invoice.taxes[0].tax_amount, 19 * expected_sign)
				self.assertEqual(
					[row.payment_amount for row in invoice.payment_schedule], [] if is_return else [119]
				)

	def test_negative_credit_note_needs_confirmation(self):
		einvoice = make_import("381", -1)
		einvoice.submit()
		einvoice.onload()
		self.assertTrue(einvoice.get_onload("confirm_return_direction"))

		with self.assertRaises(frappe.ValidationError) as cm:
			create_purchase_invoice(einvoice.name)
		self.assertIn("negative total", str(cm.exception))

		# The form passes the answer through `make_mapped_doc`
		method = f"{create_purchase_invoice.__module__}.{create_purchase_invoice.__name__}"
		self.addCleanup(frappe.flags.pop, "args", None)
		for is_return, expected_sign in ((1, -1), (0, 1)):
			with self.subTest(is_return=is_return):
				invoice = make_mapped_doc(
					method, einvoice.name, args=frappe.as_json({"is_return": is_return})
				)

				self.assertEqual(invoice.is_return, is_return)
				self.assertEqual([row.qty for row in invoice.items], [2 * expected_sign, 1 * expected_sign])
				self.assertEqual(invoice.taxes[0].tax_amount, 19 * expected_sign)
				self.assertEqual(
					[row.payment_amount for row in invoice.payment_schedule], [] if is_return else [119]
				)

	def test_submitted_credit_note_reduces_payable(self):
		for type_code, sign, is_return, grand_total in (
			("380", 1, None, 119),
			("381", 1, None, -119),
			("384", -1, None, -119),
			("381", -1, 1, -119),
		):
			with self.subTest(type_code=type_code, sign=sign):
				invoice = self.submit_purchase_invoice(make_import(type_code, sign), is_return)

				self.assertEqual(invoice.grand_total, grand_total)
				self.assertEqual(invoice.outstanding_amount, grand_total)
				self.assertEqual(get_payable_amount(invoice), grand_total)

	def test_negative_credit_note_reverses_negative_invoice(self):
		"""Peppol BIS Billing 3.0, section 5.6: a negative credit note cancels a negative invoice."""
		negative_invoice = self.submit_purchase_invoice(make_import("380", -1))
		reversal = self.submit_purchase_invoice(make_import("381", -1), is_return=0)

		self.assertEqual(get_payable_amount(negative_invoice), -119)
		self.assertEqual(get_payable_amount(negative_invoice, reversal), 0)

	def submit_purchase_invoice(self, einvoice: EInvoiceImport, is_return: int | None = None):
		self.addCleanup(frappe.flags.pop, "args", None)
		frappe.flags.args = None if is_return is None else frappe._dict(is_return=is_return)
		invoice = create_purchase_invoice(einvoice.name)
		invoice.taxes[0].description = "VAT"  # set by the form when the user picks the account
		invoice.insert()
		invoice.submit()
		return invoice

	def test_guess_supplier(self):
		suffix = frappe.generate_hash(length=6)
		group = frappe.db.get_value("Supplier Group", {"is_group": 0})

		def make_supplier(name, supplier_name, tax_id=None):
			return (
				frappe.get_doc(
					doctype="Supplier", supplier_name=supplier_name, supplier_group=group, tax_id=tax_id
				)
				.insert(set_name=name)
				.name
			)

		def guess(**values):
			doc = frappe.new_doc("E Invoice Import")
			doc.update(values)
			doc.guess_supplier()
			return doc.supplier

		# supplier ID differs from supplier name (naming series)
		by_name = make_supplier(f"SUP-{suffix}-1", f"Name Match {suffix}")
		self.assertEqual(guess(seller_name=f"Name Match {suffix}"), by_name)

		# two suppliers with the same name: do not guess
		make_supplier(f"SUP-{suffix}-2", f"Twin {suffix}")
		make_supplier(f"SUP-{suffix}-3", f"Twin {suffix}")
		self.assertIsNone(guess(seller_name=f"Twin {suffix}"))

		# supplier ID equals seller name, unknown tax ID must not erase the match
		by_id = make_supplier(f"ID Match {suffix}", f"ID Match {suffix}")
		self.assertEqual(guess(seller_name=by_id, seller_tax_id=f"DE{suffix}"), by_id)

		# tax ID wins over an unrelated supplier whose ID equals the seller ID
		by_tax = make_supplier(f"SUP-{suffix}-4", f"Tax Match {suffix}", tax_id=f"DE-{suffix}")
		self.assertEqual(guess(seller_id=by_id, seller_tax_id=f"DE-{suffix}"), by_tax)

		# supplier found via the IBAN of its bank account
		by_iban = make_supplier(f"SUP-{suffix}-5", f"IBAN Match {suffix}")
		bank = frappe.get_doc(doctype="Bank", bank_name=f"Bank {suffix}").insert().name
		bank_account = frappe.get_doc(
			doctype="Bank Account",
			account_name=f"IBAN Match {suffix}",
			bank=bank,
			party_type="Supplier",
			party=by_iban,
			iban="ES9121000418450200051332",
		).insert()
		self.assertEqual(guess(seller_name="Unknown", payee_iban="ES9121000418450200051332"), by_iban)
		self.assertEqual(guess(seller_name="Unknown", payee_iban="ES91 2100 0418 4502 0005 1332"), by_iban)

		# an IBAN-only match must not beat the seller name (payee may differ from seller)
		self.assertEqual(
			guess(seller_name=f"Name Match {suffix}", payee_iban="ES9121000418450200051332"), by_name
		)

		# lowercase IBAN, and a bank account without party does not make the match ambiguous
		frappe.get_doc(
			doctype="Bank Account",
			account_name=f"Orphan {suffix}",
			bank=bank,
			party_type="Supplier",
			iban="ES9121000418450200051332",
		).insert()
		self.assertEqual(guess(seller_name="Unknown", payee_iban="es9121000418450200051332"), by_iban)

		# the IBAN of a payee that differs from the seller is not used
		doc = frappe.new_doc("E Invoice Import")
		doc.update({"seller_name": "Unknown", "payee_iban": "ES9121000418450200051332"})
		doc.flags.payee_differs = True
		doc.guess_supplier()
		self.assertIsNone(doc.supplier)

		# disabled bank accounts are ignored
		bank_account.db_set("disabled", 1)
		self.assertIsNone(guess(seller_name="Unknown", payee_iban="ES9121000418450200051332"))

	def test_payee_differs_from_seller(self):
		def party(name=None, id=None, legal_id=None):
			party = TradeParty()
			party.name = name
			party.id = id
			party.legal_organization.id = ("0002", legal_id) if legal_id else None
			return party

		seller = party("Seller GmbH", "S-1", "FR123")

		self.assertFalse(payee_differs_from_seller(seller, party()))  # no payee
		self.assertFalse(payee_differs_from_seller(seller, party("Seller GmbH")))
		self.assertFalse(payee_differs_from_seller(seller, party("Bank Name", "S-1")))
		self.assertFalse(payee_differs_from_seller(seller, party("Bank Name", legal_id="FR123")))
		self.assertTrue(payee_differs_from_seller(seller, party("Factoring AG", "F-1", "DE999")))
		self.assertTrue(payee_differs_from_seller(party("Seller GmbH"), party("Factoring AG")))

		# surrounding whitespace does not make the payee differ
		self.assertFalse(payee_differs_from_seller(seller, party(" Seller GmbH\n")))
		self.assertFalse(payee_differs_from_seller(seller, party("Bank Name", "S-1 ")))
		self.assertFalse(payee_differs_from_seller(seller, party(" ")))  # blank name is no payee

	def test_default_company_without_buyer_id(self):
		frappe.defaults.set_user_default("company", "_Test Company")
		self.addCleanup(frappe.defaults.clear_user_default, "company")

		doc = frappe.new_doc("E Invoice Import")
		doc.buyer_name = "Unknown Buyer GmbH"

		doc.guess_company()
		doc.guess_company_and_supplier()

		self.assertEqual(doc.company, "_Test Company")

	def test_bank_details_from_payment_means_container(self):
		"""drafthorse >= 2025.2 exposes payment instructions (BG-16) as a container."""
		einvoice = Document()
		without_iban = PaymentMeans()
		without_iban.type_code = "ZZZ"
		einvoice.trade.settlement.payment_means.add(without_iban)
		with_iban = PaymentMeans()
		with_iban.type_code = "58"
		with_iban.payee_account.iban = "DE02120300000000202051"
		with_iban.payee_account.account_name = "Test GmbH"
		with_iban.payee_institution.bic = "BYLADEM1001"
		einvoice.trade.settlement.payment_means.add(with_iban)

		doc = frappe.new_doc("E Invoice Import")
		doc.profile = "EN 16931"
		doc.parse_bank_details(einvoice.trade.settlement.payment_means)

		self.assertEqual(doc.payee_iban, "DE02120300000000202051")
		self.assertEqual(doc.payee_account_name, "Test GmbH")
		self.assertEqual(doc.payee_bic, "BYLADEM1001")

	def test_bank_details_without_payment_means(self):
		doc = frappe.new_doc("E Invoice Import")
		doc.profile = "EN 16931"
		doc.parse_bank_details(Document().trade.settlement.payment_means)

		self.assertIsNone(doc.payee_iban)

	def test_new_import_reads_upload_of_user_with_company_permission(self):
		"""The upload of an unsaved form points to a temporary name, not to a document."""
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": f"{frappe.generate_hash(length=10)}@example.com",
				"first_name": "E Invoice Test",
				"send_welcome_email": 0,
				"roles": [{"role": "Purchase User"}],
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User", user.name, force=True, ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user.name,
				"allow": "Company",
				"for_value": "_Test Company",
			}
		).insert(ignore_permissions=True)

		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(user.name)
		xml_bytes = make_cii_invoice_xml(frappe.generate_hash(), "Seller GmbH", "Buyer GmbH")
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"{frappe.generate_hash()}.xml",
				"content": xml_bytes,
				"is_private": 1,
				"attached_to_doctype": "E Invoice Import",
				"attached_to_name": "new-e-invoice-import-abcdefghij",
				"attached_to_field": "einvoice",
			}
		).insert()

		self.assertEqual(get_xml_bytes(file_doc.file_url), xml_bytes)

	def test_bank_details_cleared_when_file_is_replaced(self):
		"""A replaced file without payment instructions must not keep the previous bank details."""
		doc = frappe.new_doc("E Invoice Import")
		doc.profile = "EN 16931"
		doc.payee_iban = "DE02120300000000202051"
		doc.payee_account_name = "Old Supplier GmbH"
		doc.payee_bic = "BYLADEM1001"

		doc.parse_bank_details(Document().trade.settlement.payment_means)

		self.assertIsNone(doc.payee_iban)
		self.assertIsNone(doc.payee_account_name)
		self.assertIsNone(doc.payee_bic)


def get_payable_amount(*invoices) -> float:
	"""Return what we owe the supplier according to the ledger entries of the submitted invoices."""
	entries = frappe.get_all(
		"GL Entry",
		filters={
			"voucher_no": ("in", [invoice.name for invoice in invoices]),
			"account": invoices[0].credit_to,
			"is_cancelled": 0,
		},
		fields=["debit", "credit"],
	)
	return sum(row.credit - row.debit for row in entries)


def make_import(type_code: str | None, sign: int) -> EInvoiceImport:
	"""Return an import with two items and 19 % VAT, all amounts multiplied by `sign`."""
	return frappe.get_doc(
		doctype="E Invoice Import",
		id=frappe.generate_hash(length=10),
		type_code=type_code,
		issue_date="2026-01-15",
		supplier="_Test Supplier",
		company="_Test Company",
		currency="INR",
		grand_total=119 * sign,
		items=[
			{
				"product_name": "First",
				"item": "_Test Non Stock Item",
				"uom": "_Test UOM",
				"billed_quantity": 2 * sign,
				"net_rate": 40,
				"total_amount": 80 * sign,
			},
			{
				"product_name": "Second",
				"item": "_Test Item",
				"uom": "_Test UOM",
				"billed_quantity": 1 * sign,
				"net_rate": 20,
				"total_amount": 20 * sign,
			},
		],
		taxes=[
			{
				"basis_amount": 100 * sign,
				"rate_applicable_percent": 19,
				"calculated_amount": 19 * sign,
				"tax_account": "_Test Account VAT - _TC",
			}
		],
		payment_terms=[{"due": "2026-02-15", "partial_amount": 119 * sign, "description": "30 days"}],
	).insert()


def make_item(item_code: str, supplier_items=None) -> str:
	item = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": item_code,
			"item_group": "Products",
			"stock_uom": "Nos",
			"supplier_items": supplier_items or [],
		}
	)
	return item.insert().name


def make_line_item(seller_assigned_id=None, buyer_assigned_id=None) -> LineItem:
	li = LineItem()
	li.agreement.net.amount = Decimal("10")
	li.delivery.billed_quantity = (Decimal("1"), "C62")
	if seller_assigned_id:
		li.product.seller_assigned_id = seller_assigned_id
	if buyer_assigned_id:
		li.product.buyer_assigned_id = buyer_assigned_id
	return li


def make_cii_invoice_xml_with_prolog(prolog: bytes) -> bytes:
	"""Return a CII invoice with `prolog` between the XML declaration and the root element."""
	xml_bytes = make_cii_invoice_xml("INV-CII-1", "Seller GmbH", "Buyer GmbH")
	xml_declaration, root = xml_bytes.split(b"?>", 1)
	return xml_declaration + b"?>" + prolog + root
