import frappe

from eu_einvoice.european_e_invoice.error_solutions import get_default_solutions


def execute():
	"""Seed built-in e-invoice error solutions without overwriting custom rows."""
	settings = frappe.get_single("E Invoice Settings")
	existing_codes = {row.error_code for row in settings.e_invoice_error_solutions}

	for solution in get_default_solutions():
		if solution["error_code"] in existing_codes:
			continue
		settings.append("e_invoice_error_solutions", solution)

	settings.flags.ignore_mandatory = True
	settings.flags.ignore_validate = True
	settings.save(ignore_permissions=True)
