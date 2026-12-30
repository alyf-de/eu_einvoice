from eu_einvoice.european_e_invoice.error_solutions import seed_default_error_solutions


def execute():
	"""Seed built-in e-invoice error solutions without overwriting custom rows."""
	seed_default_error_solutions()
