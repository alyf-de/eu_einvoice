import frappe

LEGACY_FIELD = "einvoice_embedded_document"


def execute():
	"""Move the single *Embedded Document* of each Sales Invoice into the *Embedded Documents* table.

	The legacy Custom Field is deleted afterwards. Its column and values stay in the database.
	"""
	if not frappe.db.has_column("Sales Invoice", LEGACY_FIELD):
		return

	sales_invoice = frappe.qb.DocType("Sales Invoice")
	invoices_with_legacy_file = (
		frappe.qb.from_(sales_invoice)
		.select(sales_invoice.name, sales_invoice[LEGACY_FIELD])
		.where(sales_invoice[LEGACY_FIELD].isnotnull() & (sales_invoice[LEGACY_FIELD] != ""))
		.run()
	)

	skipped = []
	for invoice_name, file_url in invoices_with_legacy_file:
		file = get_file_of_invoice(invoice_name, file_url)
		if not file:
			skipped.append(f"{invoice_name}: {file_url}")
			continue

		add_attachment_row(invoice_name, file)

	if skipped:
		frappe.log_error(
			title="Embedded documents without an accessible File record were not migrated",
			message="\n".join(skipped),
		)

	frappe.delete_doc_if_exists("Custom Field", f"Sales Invoice-{LEGACY_FIELD}")
	# Sites that used the former opt-in setting can have the table hidden.
	frappe.db.set_value("Custom Field", "Sales Invoice-einvoice_attachments", {"hidden": 0, "read_only": 0})
	frappe.clear_cache(doctype="Sales Invoice")


def get_file_of_invoice(invoice_name: str, file_url: str):
	"""Return the File with `file_url` that is attached to the invoice, preferably via the legacy field.

	The former code embedded any File with this URL. If none is attached to the invoice,
	attach a new File record for the same URL, as Frappe does for a value in an Attach field.
	Only a public file is attached this way. A private file of another document stays
	unreadable for users of the invoice, and the invoice is skipped.
	"""
	files = frappe.get_all(
		"File",
		filters={
			"file_url": file_url,
			"attached_to_doctype": "Sales Invoice",
			"attached_to_name": invoice_name,
		},
		fields=["name", "file_name", "attached_to_field"],
		order_by="creation asc",
	)
	files_of_legacy_field = [file for file in files if file.attached_to_field == LEGACY_FIELD]
	candidates = files_of_legacy_field or files
	if candidates:
		return candidates[0]

	if not frappe.db.exists("File", {"file_url": file_url, "is_private": 0}):
		return None

	file = frappe.new_doc("File")
	file.file_url = file_url
	file.attached_to_doctype = "Sales Invoice"
	file.attached_to_name = invoice_name
	file.folder = "Home/Attachments"
	file.insert(ignore_permissions=True)
	return file


def add_attachment_row(invoice_name: str, file) -> None:
	"""Insert the table row directly, because submitted and cancelled invoices cannot be saved."""
	parent_filters = {
		"parent": invoice_name,
		"parenttype": "Sales Invoice",
		"parentfield": "einvoice_attachments",
	}
	# The filename is unique per invoice. A row with this filename means the patch ran before.
	if frappe.db.exists("E Invoice Attachment Row", {**parent_filters, "file_name": file.file_name}):
		return

	row = frappe.new_doc("E Invoice Attachment Row")
	row.update(parent_filters)
	row.idx = frappe.db.count("E Invoice Attachment Row", parent_filters) + 1
	row.file = file.name
	row.file_name = file.file_name
	row.db_insert()
