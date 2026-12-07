"""Desk API for KoSIT HTML e-invoice visualization."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import parse_json

from eu_einvoice.european_e_invoice.doctype.e_invoice_import.e_invoice_import import xml_bytes_from_file_doc
from eu_einvoice.european_e_invoice.einvoice import get_einvoice
from eu_einvoice.european_e_invoice.protocol import attachment_candidate_kind
from eu_einvoice.saxon import UnsafeXMLError
from eu_einvoice.visualization import XMLTooLargeError, detect_einvoice_format, render_einvoice_html

# Bound IN-filter size for File / Protocol lookups (DoS via huge identifier lists).
_MAX_IDENTIFIERS = 200

# Sidebar / Attach-field viewer decoration (not Schematron). Protocol validation stays on
# PROTOCOL_PARENT_DOCTYPES only (**E Invoice Import**, **Purchase Invoice**).
VIEWER_ATTACHMENT_DOCTYPES = ("Sales Invoice", "E Invoice Import", "Purchase Invoice")


@frappe.whitelist(methods=["GET", "POST"])
@frappe.read_only()
def files_with_protocol(
	identifiers: str | list,
	attached_to_doctype: str | None = None,
	attached_to_name: str | None = None,
) -> dict[str, str | None]:
	"""Return ``{file_name: result|None}`` for readable XML/PDF attachment candidates.

	Includes files that can be opened in the viewer even when no protocol exists yet
	(``result`` is then ``None``). Protocol *Result* is filled when the caller may
	read **E Invoice Protocol** and a row exists.

	``identifiers`` may be File names and/or ``file_url`` values.
	When ``attached_to_doctype`` / ``attached_to_name`` are set, URL lookups are scoped
	to that parent so attachment copies that share a ``file_url`` do not steal the icon.
	"""
	if isinstance(identifiers, str):
		identifiers = parse_json(identifiers) if identifiers.startswith("[") else [identifiers]
	identifiers = [value for value in (identifiers or []) if value][:_MAX_IDENTIFIERS]
	if not identifiers:
		return {}

	# Permission-aware resolution only - never frappe.db.exists / get_all on File
	file_names = set(
		frappe.get_list(
			"File",
			filters={"name": ("in", identifiers)},
			pluck="name",
			limit=len(identifiers),
		)
	)
	url_filters: dict = {"file_url": ("in", identifiers)}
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
	if not file_names:
		return {}

	file_rows = frappe.get_list(
		"File",
		filters={"name": ("in", list(file_names))},
		fields=["name", "file_name", "file_type"],
		limit=len(file_names),
	)
	candidates = [
		row.name
		for row in file_rows
		if attachment_candidate_kind(frappe._dict(file_name=row.file_name, content_type=row.file_type or ""))
	]
	if not candidates:
		return {}

	result_by_file = {
		row.file: row.result
		for row in _get_protocol_list(
			filters={"file": ("in", candidates)},
			fields=["file", "result"],
			limit=len(candidates),
		)
		if row.file and row.result
	}
	return {name: result_by_file.get(name) for name in candidates}


@frappe.whitelist(methods=["GET", "POST"])
@frappe.read_only()
def is_viewable_einvoice(file_name: str) -> bool:
	"""True when the **File** contains CII/UBL that the KoSIT viewer can render.

	Reuses ``detect_einvoice_format`` and the same XML extraction as ``render_from_file``.
	Used by the sidebar so non-invoice XML keeps Frappe's built-in preview message.
	"""
	file_doc = frappe.get_doc("File", file_name)
	file_doc.check_permission("read")
	try:
		return bool(detect_einvoice_format(_xml_from_file_doc(file_doc)))
	except Exception:
		return False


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
	"""Return HTML visualization and related protocol for a **File** document."""
	file_doc = frappe.get_doc("File", file_name)
	file_doc.check_permission("read")
	xml_bytes = _xml_from_file_doc(file_doc)
	return {
		"html": _safe_render(xml_bytes, lang),
		"protocol": _protocol_for_file(file_doc.name),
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


def _get_protocol_list(**kwargs):
	"""``frappe.get_list`` on **E Invoice Protocol**, or ``[]`` without read access.

	Protocol is optional enrichment for the viewer and attachment decoration.
	Callers that can read **E Invoice Import** / **File** but not Protocol
	(e.g. Purchase User) must still get HTML / empty maps instead of PermissionError.
	"""
	if not frappe.has_permission("E Invoice Protocol", "read"):
		return []
	return frappe.get_list("E Invoice Protocol", **kwargs)


def _protocol_for_file(file_name: str | None) -> str | None:
	"""Return protocol name only if the caller may read **E Invoice Protocol**."""
	if not file_name:
		return None
	names = _get_protocol_list(
		filters={"file": file_name},
		pluck="name",
		limit=1,
	)
	return names[0] if names else None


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
