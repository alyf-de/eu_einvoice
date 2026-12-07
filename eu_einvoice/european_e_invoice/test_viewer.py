# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

from pathlib import Path
from unittest.mock import patch

import frappe
from erpnext.accounts.doctype.sales_invoice.test_sales_invoice import create_sales_invoice
from frappe import _
from frappe.tests import IntegrationTestCase

from eu_einvoice.european_e_invoice import viewer as viewer_module
from eu_einvoice.european_e_invoice.viewer import (
	_xml_from_file_doc,
	is_viewable_einvoice,
	render_from_document,
	render_from_file,
	viewable_files,
)

EXTRA_TEST_RECORD_DEPENDENCIES = ["Company", "Sales Invoice"]

CII_FIXTURE = (
	Path(__file__).resolve().parents[1]
	/ "visualization"
	/ "test_instances"
	/ "included-notes-bg-1-uncefact.xml"
)


class TestEInvoiceViewer(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		super().tearDown()

	def _make_private_xml_file(self) -> str:
		content = CII_FIXTURE.read_bytes()
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "viewer-test-einvoice.xml",
				"content": content,
				"is_private": 1,
			}
		)
		file_doc.insert(ignore_permissions=True)
		return file_doc.name

	def test_viewable_files_by_name_and_by_url(self):
		file_name = self._make_private_xml_file()
		file_doc = frappe.get_doc("File", file_name)
		frappe.db.set_value(
			"File",
			file_name,
			{"attached_to_doctype": "Purchase Invoice", "attached_to_name": "PINV-VIEWER-SCOPE"},
			update_modified=False,
		)

		self.assertEqual(viewable_files([file_name]), [file_name])
		by_url = viewable_files(
			[file_doc.file_url],
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-VIEWER-SCOPE",
		)
		self.assertEqual(by_url, [file_name])

	def test_viewable_files_skips_other_file_types(self):
		text_file = frappe.get_doc(
			{"doctype": "File", "file_name": "notes.txt", "content": b"notes", "is_private": 1}
		).insert(ignore_permissions=True)

		self.assertEqual(viewable_files([text_file.name]), [])

	def test_is_viewable_einvoice_detects_cii_and_rejects_plain_xml(self):
		cii = self._make_private_xml_file()
		self.assertTrue(is_viewable_einvoice(cii))

		plain = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "plain.xml",
				"content": b'<?xml version="1.0"?><root><id>1</id></root>',
				"is_private": 1,
			}
		)
		plain.insert(ignore_permissions=True)
		self.assertFalse(is_viewable_einvoice(plain.name))

	def test_viewable_files_scopes_url_to_parent(self):
		"""Shared file_url must not decorate another document's Attach field."""
		first = self._make_private_xml_file()
		first_doc = frappe.get_doc("File", first)
		frappe.db.set_value(
			"File",
			first,
			{"attached_to_doctype": "Purchase Invoice", "attached_to_name": "PINV-A"},
			update_modified=False,
		)
		copy = first_doc.create_attachment_copy("Purchase Invoice", "PINV-B", "supplier_invoice_file")

		scoped_b = viewable_files(
			[first_doc.file_url],
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-B",
		)
		self.assertEqual(scoped_b, [copy.name])

		scoped_a = viewable_files(
			[first_doc.file_url],
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-A",
		)
		self.assertEqual(scoped_a, [first])

	def test_viewable_files_hides_unreadable_files(self):
		file_name = self._make_private_xml_file()

		with patch(
			"eu_einvoice.european_e_invoice.viewer.frappe.get_list",
			return_value=[],
		):
			self.assertEqual(viewable_files([file_name]), [])

	def _make_user(self, *roles: str) -> str:
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": f"{frappe.generate_hash(length=10)}@example.com",
				"first_name": "E Invoice Test",
				"send_welcome_email": 0,
				"roles": [{"role": role} for role in roles],
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "User", user.name, force=True, ignore_permissions=True)
		return user.name

	def test_user_who_reads_the_import_can_render_its_file(self):
		import_doc = frappe.get_doc({"doctype": "E Invoice Import", "company": "_Test Company"}).insert(
			ignore_permissions=True
		)
		self.addCleanup(lambda: frappe.delete_doc("E Invoice Import", import_doc.name, force=True))
		file_name = self._make_private_xml_file()
		frappe.db.set_value(
			"File",
			file_name,
			{"attached_to_doctype": "E Invoice Import", "attached_to_name": import_doc.name},
		)
		purchase_user = self._make_user("Purchase User")
		other_user = self._make_user("Sales User")

		frappe.set_user(purchase_user)
		self.assertIn("<html", render_from_file(file_name)["html"])
		self.assertEqual(viewable_files([file_name]), [file_name])

		frappe.set_user(other_user)
		self.assertEqual(viewable_files([file_name]), [])
		with self.assertRaises(frappe.PermissionError):
			render_from_file(file_name)

	def test_viewable_files_caps_identifier_list(self):
		"""Huge identifier lists are truncated before File lookups."""
		oversized = [f"FILE-{i}" for i in range(viewer_module._MAX_IDENTIFIERS + 50)]
		seen_limits: list[int] = []

		def capture_get_list(*_args, **kwargs):
			seen_limits.append(kwargs.get("limit"))
			return []

		with patch(
			"eu_einvoice.european_e_invoice.viewer.frappe.get_list",
			side_effect=capture_get_list,
		):
			self.assertEqual(viewable_files(oversized), [])

		self.assertTrue(seen_limits)
		self.assertTrue(all(limit == viewer_module._MAX_IDENTIFIERS for limit in seen_limits))

	def test_render_from_file_permission_denied(self):
		file_name = self._make_private_xml_file()

		def deny_read(*_args, **_kwargs):
			frappe.throw(_("No"), frappe.PermissionError)

		with patch.object(frappe.model.document.Document, "check_permission", side_effect=deny_read):
			with self.assertRaises(frappe.PermissionError):
				render_from_file(file_name)

	def test_xml_from_file_doc_reads_authorized_file_not_url_lookup(self):
		"""After permission checks, content must come from that File - not a URL rematch."""
		authorized = self._make_private_xml_file()
		authorized_doc = frappe.get_doc("File", authorized)
		other = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "other-collision.xml",
				"content": b'<?xml version="1.0"?><other/>',
				"is_private": 1,
			}
		)
		other.insert(ignore_permissions=True)

		# Same case-insensitive URL as the authorized file; different bytes.
		frappe.db.set_value(
			"File",
			other.name,
			"file_url",
			authorized_doc.file_url,
			update_modified=False,
		)
		# Make the colliding row older so a naive get_value would prefer it.
		frappe.db.set_value("File", other.name, "creation", "2000-01-01 00:00:00", update_modified=False)
		authorized_doc.reload()

		with patch(
			"eu_einvoice.european_e_invoice.viewer.xml_bytes_from_file_doc",
			wraps=viewer_module.xml_bytes_from_file_doc,
		) as mock_xml:
			xml_bytes = _xml_from_file_doc(authorized_doc)
			self.assertEqual(xml_bytes, CII_FIXTURE.read_bytes())
			self.assertEqual(mock_xml.call_args.args[0].name, authorized)

	def test_render_unsupported_format_throws(self):
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "plain.xml",
				"content": b'<?xml version="1.0"?><root/>',
				"is_private": 1,
			}
		)
		file_doc.insert(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			render_from_file(file_doc.name)

	def test_render_from_document_shows_the_generated_einvoice(self):
		invoice = create_sales_invoice(do_not_save=True)
		invoice.einvoice_profile = "EN 16931"
		invoice.insert()

		rendered = render_from_document("Sales Invoice", invoice.name)

		self.assertIn("<html", rendered["html"])
		self.assertIn(invoice.name, rendered["html"])
