# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

from datetime import date
from decimal import Decimal

from drafthorse.models.document import Document


def make_cii_invoice_xml(invoice_id: str, seller_name: str, buyer_name: str, type_code: str = "380") -> bytes:
	einvoice = Document()
	einvoice.context.guideline_parameter.id = "urn:cen.eu:en16931:2017"
	einvoice.header.id = invoice_id
	einvoice.header.type_code = type_code
	einvoice.header.issue_date_time = date(2024, 1, 15)
	einvoice.trade.agreement.seller.name = seller_name
	einvoice.trade.agreement.buyer.name = buyer_name
	einvoice.trade.settlement.currency_code = "EUR"
	summation = einvoice.trade.settlement.monetary_summation
	summation.line_total = Decimal("100.00")
	summation.tax_basis_total = Decimal("100.00")
	summation.tax_total = (Decimal("19.00"), "EUR")
	summation.grand_total = Decimal("119.00")
	summation.due_amount = Decimal("119.00")
	return einvoice.serialize(schema=None)
