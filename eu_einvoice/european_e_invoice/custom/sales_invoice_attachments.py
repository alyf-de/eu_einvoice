# Copyright (c) 2026, ALYF GmbH and contributors
# For license information, please see license.txt

from __future__ import annotations

import mimetypes
from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

import frappe
from frappe import _
from frappe.core.doctype.file.file import URL_PREFIXES
from frappe.utils import cstr

if TYPE_CHECKING:
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import SalesInvoice

# BR-CL-24: the only MIME codes EN 16931 allows for an attached document
ALLOWED_EMBED_MIME_TYPES = {
	"application/pdf",
	"image/png",
	"image/jpeg",
	"text/csv",
	"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
	"application/vnd.oasis.opendocument.spreadsheet",
}


@dataclass(frozen=True)
class EmbedAttachment:
	"""One embedded document resolved for CII ARD 916."""

	file: str
	file_name: str


def _first_duplicate_embed_filename(rows) -> tuple | None:
	"""Return the first pair of rows that share a normalized embed filename.

	Normalization matches typical MariaDB ``utf8mb4_unicode_ci`` unique-index behaviour,
	which is case-insensitive.
	"""
	seen_filenames: dict[str, object] = {}
	for row in rows:
		normalized_filename = cstr(row.file_name).lower()
		if normalized_filename in seen_filenames:
			return seen_filenames[normalized_filename], row
		seen_filenames[normalized_filename] = row
	return None


def _format_duplicate_embed_filename_message(first_row, duplicate_row) -> str:
	"""Build the user-facing message for one duplicate embed filename pair."""
	filename = first_row.file_name
	row_refs = ", ".join(_("row #{0}").format(row.idx) for row in (first_row, duplicate_row))
	return _("Embedded Documents {0} use the same filename. Each annex must have a unique filename.").format(
		f"{row_refs} ({filename})"
	)


def _raise_duplicate_embed_filename(first_row, duplicate_row) -> None:
	"""Raise the shared duplicate embed filename validation error."""
	frappe.throw(
		_format_duplicate_embed_filename_message(first_row, duplicate_row),
		title=_("Duplicate attachment filename"),
	)


def _validate_duplicate_embed_filenames(rows) -> None:
	"""Raise on the first duplicate embed filename in *rows*, if any."""
	duplicates = _first_duplicate_embed_filename(rows)
	if duplicates:
		_raise_duplicate_embed_filename(*duplicates)


def _raise_invalid_embed_file(display_name: str, file_id: str) -> None:
	"""Raise when a table annex **File** row is missing or not on *invoice*."""
	frappe.throw(
		_(
			"Could not embed attachment: no File record found for '{0}' (ID {1}). "
			"Check that the file exists and is attached to this document."
		).format(display_name, file_id),
		title=_("Invalid attachment file"),
	)


def _validate_embed_file_attached_to_invoice(invoice: SalesInvoice, file_id: str, display_name: str) -> None:
	"""Raise when *file_id* is missing or not attached to *invoice*."""
	attached_to = frappe.db.get_value(
		"File",
		file_id,
		("attached_to_doctype", "attached_to_name"),
	)
	if not attached_to:
		_raise_invalid_embed_file(display_name, file_id)

	attached_to_doctype, attached_to_name = attached_to
	if attached_to_doctype != invoice.doctype or attached_to_name != invoice.name:
		_raise_invalid_embed_file(display_name, file_id)


def _validate_embed_file_type(row) -> None:
	"""Raise when the local **File** of *row* has a MIME type that BR-CL-24 does not allow.

	Remote files are referenced by URL and have no MIME code.
	"""
	file_url = frappe.db.get_value("File", row.file, "file_url")
	if cstr(file_url).startswith(URL_PREFIXES):
		return

	if mimetypes.guess_type(cstr(row.file_name))[0] not in ALLOWED_EMBED_MIME_TYPES:
		frappe.throw(
			_(
				"Embedded Documents row #{0} ({1}): this file type is not allowed in an e-invoice. "
				"Allowed file types: {2}"
			).format(row.idx, row.file_name, "PDF, PNG, JPEG, CSV, XLSX, ODS"),
			title=_("Unsupported attachment file type"),
		)


def get_embed_attachments(invoice: SalesInvoice) -> list[EmbedAttachment]:
	"""Return the embedded documents from the ``einvoice_attachments`` child table.

	Validates duplicate filenames (BR-DE-22) and that each **File** is attached to
	*invoice* before returning.

	Args:
		invoice (SalesInvoice): Source invoice. A DocType without the table has no annexes.

	Returns:
		list[EmbedAttachment]: Attachments in child-table row order.

	Raises:
		frappe.ValidationError: When embed filenames are not unique, a **File** row
			does not exist, or the **File** is not attached to *invoice*.
	"""
	rows = invoice.get("einvoice_attachments") or []
	_validate_duplicate_embed_filenames(rows)

	attachments = []
	for row in rows:
		_validate_embed_file_attached_to_invoice(invoice, row.file, row.file_name)
		attachments.append(EmbedAttachment(file=row.file, file_name=row.file_name))
	return attachments


def validate_einvoice_attachment_rows(invoice: SalesInvoice) -> None:
	"""Validate **Embedded Documents** rows for duplicate filenames, attachment ownership, and content.

	Duplicate embed filenames (BR-DE-22) are detected case-insensitively
	(``str.lower()``), matching the DB unique index collation, and always block
	save regardless of **E Invoice Settings** error-action configuration.

	Each row's **File** must be attached to *invoice* (``attached_to_doctype`` /
	``attached_to_name``). This mirrors the Desk Link query and blocks API/import
	paths that reference arbitrary **File** ids.

	Duplicate ``content_hash`` values always produce an orange ``msgprint`` hint.

	Args:
		invoice (SalesInvoice): Invoice whose ``einvoice_attachments`` are checked.
	"""
	rows = invoice.get("einvoice_attachments")
	if not rows:
		return

	_validate_duplicate_embed_filenames(rows)

	for row in rows:
		_validate_embed_file_attached_to_invoice(invoice, row.file, row.file_name)
		_validate_embed_file_type(row)

	# Check for duplicate content hashes
	hash_groups: dict[str, list] = defaultdict(list)

	for row in rows:
		content_hash = frappe.db.get_value("File", row.file, "content_hash")
		if content_hash:
			hash_groups[content_hash].append(row)

	for dup_rows in hash_groups.values():
		if len(dup_rows) > 1:
			row_labels = []
			for row in dup_rows:
				row_labels.append(_("row #{0} ({1})").format(row.idx, row.file_name))
			frappe.msgprint(
				_(
					"Embedded Documents {0} contain identical file content. Consider removing duplicate rows."
				).format(", ".join(row_labels)),
				alert=True,
				indicator="orange",
			)
