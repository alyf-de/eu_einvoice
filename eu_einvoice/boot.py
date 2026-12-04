"""Desk bootinfo for European e-Invoice."""

from __future__ import annotations


def boot_session(bootinfo):
	"""Expose DocType lists so Desk JS can gate attachment decoration / protocol icons."""
	from eu_einvoice.european_e_invoice.protocol import PROTOCOL_PARENT_DOCTYPES
	from eu_einvoice.european_e_invoice.viewer import VIEWER_ATTACHMENT_DOCTYPES

	bootinfo.eu_einvoice = {
		# Schematron / protocol status parents (subset of viewer attachment DocTypes).
		"protocol_parent_doctypes": list(PROTOCOL_PARENT_DOCTYPES),
		# Forms that show View e-Invoice on sidebar / Attach fields (incl. Sales Invoice).
		"viewer_attachment_doctypes": list(VIEWER_ATTACHMENT_DOCTYPES),
	}
