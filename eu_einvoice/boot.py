"""Desk bootinfo for European e-Invoice."""

from __future__ import annotations


def boot_session(bootinfo):
	"""Expose the DocType list so Desk JS can gate attachment decoration."""
	from eu_einvoice.european_e_invoice.protocol import PROTOCOL_PARENT_DOCTYPES
	from eu_einvoice.european_e_invoice.viewer import VIEWER_ATTACHMENT_DOCTYPES

	bootinfo.eu_einvoice = {
		# Forms that show View e-Invoice on sidebar / Attach fields (incl. Sales Invoice).
		"viewer_attachment_doctypes": list(VIEWER_ATTACHMENT_DOCTYPES),
		# Forms whose attachments get an **E Invoice Protocol**; the icon shows its result.
		"protocol_doctypes": list(PROTOCOL_PARENT_DOCTYPES),
	}
