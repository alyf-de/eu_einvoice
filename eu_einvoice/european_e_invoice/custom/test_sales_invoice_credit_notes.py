from copy import deepcopy
from decimal import Decimal
from unittest.mock import patch

import frappe
from erpnext.accounts.doctype.sales_invoice.test_sales_invoice import create_sales_invoice
from erpnext.controllers.sales_and_purchase_return import make_return_doc
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate
from lxml import etree

from eu_einvoice.european_e_invoice.custom.sales_invoice import SalesInvoiceGenerator
from eu_einvoice.european_e_invoice.einvoice import TradeParty, get_einvoice
from eu_einvoice.schematron import get_validation_errors
from eu_einvoice.utils import EInvoiceProfile

NS = {
	"rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
	"ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
	"udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}
TOTALS = ".//ram:SpecifiedTradeSettlementHeaderMonetarySummation/ram:"


class TestReturnDirection(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.original = create_sales_invoice()

	def _invoice(self, lines=((-1, 100),), *, is_return=True):
		"""Build ERPNext-shaped amounts without posting an accounting transaction."""
		net_total = round(sum(qty * rate for qty, rate in lines), 2)
		vat = round(net_total * 0.24, 2)
		grand_total = round(net_total + vat, 2)
		return frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"name": "TEST-CREDIT" if is_return else "TEST-INVOICE",
				"is_return": is_return,
				"return_against": self.original.name if is_return else None,
				"company": "_Test Company",
				"customer": "_Test Customer",
				"posting_date": getdate(),
				"due_date": getdate(),
				"currency": "EUR",
				"conversion_rate": 1,
				"buyer_reference": "TEST-ORDER",
				"einvoice_profile": EInvoiceProfile.EN16931.value,
				"net_total": net_total,
				"grand_total": grand_total,
				"total_advance": 0,
				"outstanding_amount": grand_total,
				"items": [
					{
						"item_name": f"Test service {index}",
						"description": "Synthetic test service",
						"qty": qty,
						"uom": "Nos",
						"rate": rate,
						"net_rate": rate,
						"net_amount": round(qty * rate, 2),
					}
					for index, (qty, rate) in enumerate(lines, start=1)
				],
				"taxes": [
					{
						"charge_type": "On Net Total",
						"rate": 24,
						"tax_amount": vat,
						"net_amount": net_total,
						"total": grand_total,
					}
				],
				"payment_schedule": [{"due_date": getdate(), "payment_amount": grand_total}],
			}
		)

	def _xml(self, invoice, profile=EInvoiceProfile.EN16931):
		invoice.einvoice_profile = profile.value
		address = frappe._dict(
			address_line1="Test Street 1", city="Tallinn", pincode="10111", country="Estonia"
		)
		seller = TradeParty(
			name="Test Seller",
			tax_registration=("VA", "EE100000001"),
			address=address,
			person_name="Test Accounts",
			email="seller@example.test",
			phone="+3720000000",
			electronic_address=("EM", "seller@example.test"),
		)
		buyer = TradeParty(
			name="Test Buyer",
			tax_registration=("VA", "EE100000002"),
			address=address,
			electronic_address=("EM", "buyer@example.test"),
		)
		with (
			patch.object(SalesInvoiceGenerator, "get_seller", return_value=seller),
			patch.object(SalesInvoiceGenerator, "get_buyer", return_value=buyer),
		):
			return etree.fromstring(get_einvoice(invoice))

	def _amount(self, root, path):
		return Decimal(root.findtext(path, namespaces=NS))

	def _assert_valid(self, root, profile):
		errors, warnings = get_validation_errors(etree.tostring(root).decode(), profile)
		self.assertEqual(errors, [])
		self.assertEqual(warnings, [])

	def test_credit_of_positive_invoice_in_all_profiles(self):
		invoice = self._invoice()
		for profile in EInvoiceProfile:
			with self.subTest(profile=profile):
				invoice.einvoice_profile = profile.value
				before = deepcopy(invoice.as_dict())
				root = self._xml(invoice, profile)
				self.assertEqual(root.findtext("rsm:ExchangedDocument/ram:TypeCode", namespaces=NS), "380")
				self.assertEqual(self._amount(root, TOTALS + "GrandTotalAmount"), Decimal("-124"))
				self.assertEqual(self._amount(root, TOTALS + "TaxBasisTotalAmount"), Decimal("-100"))
				self.assertEqual(self._amount(root, TOTALS + "TaxTotalAmount"), Decimal("-24"))
				self.assertEqual(self._amount(root, ".//ram:BilledQuantity"), Decimal("-1"))
				self.assertEqual(
					root.findtext(".//ram:InvoiceReferencedDocument/ram:IssuerAssignedID", namespaces=NS),
					self.original.name,
				)
				self._assert_valid(root, profile)
				self.assertEqual(invoice.as_dict(), before)

	def test_partial_credit(self):
		root = self._xml(self._invoice(lines=((-0.5, 100),)))
		self.assertEqual(self._amount(root, TOTALS + "GrandTotalAmount"), Decimal("-62"))
		self.assertEqual(self._amount(root, ".//ram:BilledQuantity"), Decimal("-0.5"))

	def test_return_without_payment_schedule_needs_no_invented_terms(self):
		for due_date in (getdate(), None):
			for profile in EInvoiceProfile:
				with self.subTest(due_date=due_date, profile=profile):
					invoice = self._invoice()
					invoice.set("payment_schedule", [])
					invoice.due_date = due_date
					invoice.einvoice_profile = profile.value
					before = deepcopy(invoice.as_dict())
					root = self._xml(invoice, profile)
					self.assertIsNone(root.find(".//ram:SpecifiedTradePaymentTerms", NS))
					self.assertEqual(self._amount(root, TOTALS + "DuePayableAmount"), Decimal("-124"))
					self._assert_valid(root, profile)
					self.assertEqual(invoice.as_dict(), before)

	def test_linked_return_settled_against_original_has_no_amount_due(self):
		invoice = make_return_doc("Sales Invoice", self.original.name)
		invoice.update_outstanding_for_self = 0
		invoice.insert()
		self.assertEqual(invoice.outstanding_amount, 0)
		self.assertFalse(invoice.payment_schedule)

		root = self._xml(invoice)
		self.assertIsNone(root.find(".//ram:SpecifiedTradePaymentTerms", NS))
		self.assertEqual(self._amount(root, TOTALS + "DuePayableAmount"), 0)
		self.assertEqual(self._amount(root, TOTALS + "TotalPrepaidAmount"), Decimal(str(invoice.grand_total)))

	def test_mixed_sign_lines_keep_their_relative_direction(self):
		root = self._xml(self._invoice(lines=((-1, 100), (1, 20))))
		self.assertEqual([Decimal(n.text) for n in root.findall(".//ram:BilledQuantity", NS)], [-1, 1])
		self.assertEqual(
			[
				Decimal(n.text)
				for n in root.findall(
					".//ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount", NS
				)
			],
			[-100, 20],
		)
		self.assertEqual(self._amount(root, TOTALS + "GrandTotalAmount"), Decimal("-99.2"))

	def test_return_of_negative_rate_line_preserves_positive_amount(self):
		for profile in EInvoiceProfile:
			with self.subTest(profile=profile):
				invoice = self._invoice(lines=((-1, -100),))
				scheduled_date = add_days(invoice.due_date, 21)
				invoice.payment_schedule[0].due_date = scheduled_date
				invoice.einvoice_profile = profile.value
				before = deepcopy(invoice.as_dict())
				root = self._xml(invoice, profile)
				self.assertEqual(root.findtext("rsm:ExchangedDocument/ram:TypeCode", namespaces=NS), "380")
				self.assertEqual(self._amount(root, TOTALS + "GrandTotalAmount"), Decimal("124"))
				self.assertEqual(self._amount(root, ".//ram:BilledQuantity"), Decimal("1"))
				self.assertEqual(
					self._amount(root, ".//ram:NetPriceProductTradePrice/ram:ChargeAmount"), Decimal("100")
				)
				self.assertEqual(
					[n.text for n in root.findall(".//ram:DueDateDateTime/udt:DateTimeString", NS)],
					[scheduled_date.strftime("%Y%m%d")],
				)
				self._assert_valid(root, profile)
				self.assertEqual(invoice.as_dict(), before)

	def test_positive_return_without_schedule_uses_only_existing_due_date(self):
		for due_date in (add_days(getdate(), 14), None):
			for profile in EInvoiceProfile:
				with self.subTest(due_date=due_date, profile=profile):
					invoice = self._invoice(lines=((-1, -100),))
					invoice.update_outstanding_for_self = 1
					invoice.set("payment_schedule", [])
					invoice.due_date = due_date
					invoice.einvoice_profile = profile.value
					before = deepcopy(invoice.as_dict())
					root = self._xml(invoice, profile)
					self.assertEqual(self._amount(root, TOTALS + "DuePayableAmount"), Decimal("124"))
					self.assertEqual(
						root.findtext(".//ram:DueDateDateTime/udt:DateTimeString", namespaces=NS),
						due_date.strftime("%Y%m%d") if due_date else None,
					)
					if due_date:
						self._assert_valid(root, profile)
					else:
						self.assertIsNone(root.find(".//ram:SpecifiedTradePaymentTerms", NS))
						if profile == EInvoiceProfile.EXTENDED:
							errors, _ = get_validation_errors(etree.tostring(root).decode(), profile)
							self.assertTrue(any("BR-CO-25" in error for error in errors), errors)
					self.assertEqual(etree.tostring(self._xml(invoice, profile)), etree.tostring(root))
					self.assertEqual(invoice.as_dict(), before)

	def test_unlinked_and_amended_returns_use_invoice_type(self):
		for return_against, amended_from in ((None, None), (self.original.name, "EARLIER-RETURN")):
			with self.subTest(return_against=return_against, amended_from=amended_from):
				invoice = self._invoice()
				invoice.return_against = return_against
				invoice.amended_from = amended_from
				root = self._xml(invoice)
				self.assertEqual(root.findtext("rsm:ExchangedDocument/ram:TypeCode", namespaces=NS), "380")
				self.assertEqual(
					root.findtext(".//ram:InvoiceReferencedDocument/ram:IssuerAssignedID", namespaces=NS),
					return_against,
				)

	def test_ordinary_and_amended_invoices_keep_their_type_and_amount(self):
		for amended_from, type_code in ((None, "380"), (self.original.name, "384")):
			with self.subTest(amended_from=amended_from):
				invoice = self._invoice(lines=((1, 100),), is_return=False)
				invoice.amended_from = amended_from
				root = self._xml(invoice)
				self.assertEqual(
					root.findtext("rsm:ExchangedDocument/ram:TypeCode", namespaces=NS), type_code
				)
				self.assertEqual(self._amount(root, TOTALS + "GrandTotalAmount"), Decimal("124"))

	def test_regular_negative_invoice_is_not_reversed(self):
		invoice = self._invoice(lines=((1, -100),), is_return=False)
		before = deepcopy(invoice.as_dict())
		root = self._xml(invoice)
		self.assertEqual(root.findtext("rsm:ExchangedDocument/ram:TypeCode", namespaces=NS), "380")
		self.assertEqual(self._amount(root, TOTALS + "GrandTotalAmount"), Decimal("-124"))
		self.assertEqual(self._amount(root, ".//ram:NetPriceProductTradePrice/ram:ChargeAmount"), 100)
		self.assertEqual(self._amount(root, ".//ram:BilledQuantity"), -1)
		self.assertEqual(
			self._amount(root, ".//ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount"),
			-100,
		)
		self._assert_valid(root, EInvoiceProfile.EN16931)
		self.assertEqual(invoice.as_dict(), before)

	def test_charge_and_previous_row_vat_follow_credit_direction(self):
		invoice = self._invoice()
		invoice.append(
			"taxes", {"charge_type": "Actual", "tax_amount": -10, "total": -134, "description": "Freight"}
		)
		invoice.append(
			"taxes",
			{"charge_type": "On Previous Row Amount", "rate": 24, "tax_amount": -2.4, "total": -136.4},
		)
		invoice.grand_total = invoice.outstanding_amount = -136.4
		root = self._xml(invoice, EInvoiceProfile.EXTENDED)
		self.assertEqual(
			self._amount(root, ".//ram:SpecifiedLogisticsServiceCharge/ram:AppliedAmount"), Decimal("-10")
		)
		self.assertEqual(self._amount(root, TOTALS + "ChargeTotalAmount"), Decimal("-10"))
		self.assertEqual(self._amount(root, TOTALS + "TaxTotalAmount"), Decimal("-26.4"))
		self.assertEqual(self._amount(root, TOTALS + "GrandTotalAmount"), Decimal("-136.4"))

	def test_settlement_and_payment_terms_do_not_change_source(self):
		invoice = self._invoice()
		invoice.total_advance = -50
		invoice.outstanding_amount = -74
		invoice.set("payment_schedule", [])
		for discount_type, discount in (("Percentage", 2), ("Amount", 3)):
			invoice.append(
				"payment_schedule",
				{
					"due_date": getdate(),
					"payment_amount": -62,
					"discount_type": discount_type,
					"discount": discount,
					"discount_date": add_days(getdate(), 14),
				},
			)
		invoice.einvoice_profile = EInvoiceProfile.EXTENDED.value
		before = deepcopy(invoice.as_dict())
		root = self._xml(invoice, EInvoiceProfile.EXTENDED)
		self.assertEqual(self._amount(root, TOTALS + "TotalPrepaidAmount"), Decimal("-50"))
		self.assertEqual(self._amount(root, TOTALS + "DuePayableAmount"), Decimal("-74"))
		self.assertEqual(
			[
				Decimal(n.text)
				for n in root.findall(".//ram:SpecifiedTradePaymentTerms/ram:PartialPaymentAmount", NS)
			],
			[-62, -62],
		)
		self.assertEqual(
			[
				Decimal(n.text)
				for n in root.findall(".//ram:ApplicableTradePaymentDiscountTerms/ram:BasisAmount", NS)
			],
			[-62, -62],
		)
		self.assertEqual(self._amount(root, ".//ram:CalculationPercent"), Decimal("2"))
		self.assertEqual(self._amount(root, ".//ram:ActualDiscountAmount"), Decimal("3"))
		self.assertEqual(etree.tostring(self._xml(invoice, EInvoiceProfile.EXTENDED)), etree.tostring(root))
		self.assertEqual(invoice.as_dict(), before)
