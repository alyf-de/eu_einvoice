import frappe

from eu_einvoice.european_e_invoice.viewer import VIEWER_ATTACHMENT_DOCTYPES, is_einvoice_file


def execute():
	"""Set *Is E-Invoice* for existing XML and PDF files of the DocTypes that show the viewer."""
	file_names = frappe.get_all(
		"File",
		filters={"attached_to_doctype": ("in", VIEWER_ATTACHMENT_DOCTYPES), "is_folder": 0},
		or_filters=[["file_name", "like", "%.xml"], ["file_name", "like", "%.pdf"]],
		pluck="name",
	)
	for file_name in file_names:
		if is_einvoice_file(frappe.get_doc("File", file_name)):
			frappe.db.set_value("File", file_name, "is_einvoice", 1, update_modified=False)
