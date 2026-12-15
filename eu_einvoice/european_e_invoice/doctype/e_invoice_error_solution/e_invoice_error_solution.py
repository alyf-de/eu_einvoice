# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class EInvoiceErrorSolution(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		error_code: DF.Data
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		solution: DF.TextEditor
	# end: auto-generated types

	pass
