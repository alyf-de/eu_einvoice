"""Desk API for KoSIT HTML e-invoice visualization."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import frappe
from facturx import get_xml_from_pdf
from frappe import _
from frappe.utils import parse_json
from pypdf import PdfReader

from eu_einvoice.european_e_invoice.doctype.e_invoice_import.e_invoice_import import (
	file_content_as_bytes,
	xml_bytes_from_file_doc,
)
from eu_einvoice.european_e_invoice.einvoice import get_einvoice
from eu_einvoice.european_e_invoice.protocol import protocol_name_for_file
from eu_einvoice.saxon import UnsafeXMLError
from eu_einvoice.visualization import XMLTooLargeError, detect_einvoice_format, render_einvoice_html

# Bound IN-filter size for File lookups (DoS via huge identifier lists).
_MAX_IDENTIFIERS = 200

# Forms that show the viewer icon on sidebar attachments and Attach fields.
VIEWER_ATTACHMENT_DOCTYPES = ("Sales Invoice", "E Invoice Import", "Purchase Invoice")


def is_einvoice_file(file_doc) -> bool:
	"""True when the **File** is a CII / UBL XML, or a PDF with such an XML embedded."""
	suffix = Path(file_doc.file_name or "").suffix.lower()
	if suffix not in (".xml", ".pdf"):
		return False

	try:
		content = file_content_as_bytes(file_doc)
		if suffix == ".xml":
			xml_bytes = content
		elif _has_embedded_files(content):
			xml_bytes = get_xml_from_pdf(content, check_xsd=False)[1]
		else:
			return False
		return bool(xml_bytes and detect_einvoice_format(xml_bytes))
	except Exception:
		# Never block an upload: a file that cannot be read is not an e-invoice.
		return False


def _has_embedded_files(pdf_bytes: bytes) -> bool:
	"""Most PDFs have no embedded files. Stop there, before facturx logs a warning for each."""
	catalog = PdfReader(BytesIO(pdf_bytes)).trailer["/Root"]
	return "/Names" in catalog and "/EmbeddedFiles" in catalog["/Names"]


def set_is_einvoice(doc, method=None):
	"""Decide *Is E-Invoice* (`is_einvoice`) once, when the **File** is created.

	The value is not updated afterwards. Replacing the content of an existing
	**File** is not supported; upload a new file instead.
	"""
	if not doc.is_folder and is_einvoice_file(doc):
		doc.db_set("is_einvoice", 1, update_modified=False)


@frappe.whitelist(methods=["GET", "POST"])
@frappe.read_only()
def viewable_files(
	identifiers: str | list,
	attached_to_doctype: str | None = None,
	attached_to_name: str | None = None,
) -> list[str]:
	"""Return the names of readable e-invoice **File** documents (*Is E-Invoice*).

	``identifiers`` may be File names and/or ``file_url`` values.
	When ``attached_to_doctype`` / ``attached_to_name`` are set, URL lookups are scoped
	to that parent so attachment copies that share a ``file_url`` do not steal the icon.
	"""
	if isinstance(identifiers, str):
		identifiers = parse_json(identifiers) if identifiers.startswith("[") else [identifiers]
	identifiers = [value for value in (identifiers or []) if value][:_MAX_IDENTIFIERS]
	if not identifiers:
		return []

	# Permission-aware resolution only - never frappe.db.exists / get_all on File
	file_names = set(
		frappe.get_list(
			"File",
			filters={"name": ("in", identifiers), "is_einvoice": 1},
			pluck="name",
			limit=len(identifiers),
		)
	)
	url_filters: dict = {"file_url": ("in", identifiers), "is_einvoice": 1}
	if attached_to_doctype and attached_to_name:
		url_filters["attached_to_doctype"] = attached_to_doctype
		url_filters["attached_to_name"] = attached_to_name
	file_names.update(
		frappe.get_list(
			"File",
			filters=url_filters,
			pluck="name",
			limit=len(identifiers),
		)
	)
	return sorted(file_names)


@frappe.whitelist(methods=["GET", "POST"])
@frappe.read_only()
def render_from_document(doctype: str, name: str, lang: str | None = None) -> dict:
	"""Return the HTML visualization of the e-invoice that is generated from a document.

	This is the XML that *Download eInvoice* produces now. An attached e-invoice
	**File** is opened with ``render_from_file``.
	"""
	xml_bytes = get_einvoice(name, doctype)
	return {"html": _safe_render(xml_bytes, lang)}


@frappe.whitelist(methods=["GET", "POST"])
@frappe.read_only()
def render_from_file(file_name: str, lang: str | None = None) -> dict:
	"""Return the HTML visualization of a **File** document and the name of its protocol."""
	file_doc = frappe.get_doc("File", file_name)
	file_doc.check_permission("read")
	xml_bytes = _xml_from_file_doc(file_doc)
	return {
		"html": _safe_render(xml_bytes, lang),
		"protocol": protocol_name_for_file(file_doc.name),
	}


def _safe_render(xml_bytes: bytes, lang: str | None) -> str:
	try:
		return render_einvoice_html(xml_bytes, lang=_viewer_lang(lang))
	except UnsafeXMLError:
		frappe.throw(_("XML with a DOCTYPE declaration cannot be visualized."))
	except XMLTooLargeError:
		frappe.throw(_("This e-invoice is too large to be visualized."))
	except ValueError:
		frappe.throw(_("Unsupported e-invoice format for visualization."))
	except Exception:
		frappe.log_error(title="E Invoice visualization")
		frappe.throw(_("Could not render e-invoice visualization. See Error Log for details."))


def _viewer_lang(lang: str | None) -> str:
	if lang in ("de", "en"):
		return lang
	user_lang = (frappe.local.lang or "en").split("-")[0].lower()
	return "de" if user_lang == "de" else "en"


def _xml_from_file_doc(file_doc) -> bytes:
	"""Read XML from an already-authorized File, extracting from PDF when needed."""
	if file_doc.is_folder or file_doc.is_remote_file:
		frappe.throw(_("Cannot visualize a folder or remote file."))

	if not file_doc.file_url and not file_doc.get("content"):
		frappe.throw(_("File has no content."))

	# Reuse Import helper which understands .xml and ZUGFeRD/Factur-X PDF.
	# Do not re-resolve by ``file_url`` - MariaDB may return another private File.
	return xml_bytes_from_file_doc(file_doc)
