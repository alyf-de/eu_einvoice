# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

from pathlib import Path
from unittest.mock import patch

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase

from eu_einvoice.european_e_invoice import viewer as viewer_module
from eu_einvoice.european_e_invoice.protocol import store_validation_result
from eu_einvoice.european_e_invoice.viewer import (
	_protocol_for_document,
	_protocol_for_file,
	_xml_from_document,
	_xml_from_file_doc,
	files_with_protocol,
	is_viewable_einvoice,
	render_from_file,
)
from eu_einvoice.visualization import EInvoiceFormat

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
		with patch(
			"eu_einvoice.european_e_invoice.protocol.maybe_validate_protocol_on_attach",
			return_value=None,
		):
			file_doc.insert(ignore_permissions=True)
		return file_doc.name

	def _store_valid_protocol(self, file_name: str):
		file_doc = frappe.get_doc("File", file_name)
		store_validation_result(
			file_doc=file_doc,
			xml_bytes=CII_FIXTURE.read_bytes(),
			einvoice_format=EInvoiceFormat.CII.value,
			invoice_profile="EN 16931",
			errors=[],
			warnings=[],
		)

	def test_files_with_protocol_for_readable_file(self):
		file_name = self._make_private_xml_file()
		file_doc = frappe.get_doc("File", file_name)
		frappe.db.set_value(
			"File",
			file_name,
			{
				"attached_to_doctype": "Purchase Invoice",
				"attached_to_name": "PINV-PROTO-SCOPE",
			},
			update_modified=False,
		)
		self._store_valid_protocol(file_name)

		result = files_with_protocol([file_name])
		self.assertEqual(result.get(file_name), "Valid")

		by_url = files_with_protocol(
			[file_doc.file_url],
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-PROTO-SCOPE",
		)
		self.assertEqual(by_url.get(file_name), "Valid")

	def test_files_with_protocol_includes_candidates_without_protocol(self):
		"""Viewer icon must appear before Schematron finishes (no protocol row yet)."""
		file_name = self._make_private_xml_file()
		frappe.db.set_value(
			"File",
			file_name,
			{
				"attached_to_doctype": "Purchase Invoice",
				"attached_to_name": "PINV-NO-PROTO",
			},
			update_modified=False,
		)
		result = files_with_protocol([file_name])
		self.assertIn(file_name, result)
		self.assertIsNone(result[file_name])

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
		with patch(
			"eu_einvoice.european_e_invoice.protocol.maybe_validate_protocol_on_attach",
			return_value=None,
		):
			plain.insert(ignore_permissions=True)
		self.assertFalse(is_viewable_einvoice(plain.name))

	def test_files_with_protocol_scopes_url_to_parent(self):
		"""Shared file_url must not decorate another document's Attach field."""
		first = self._make_private_xml_file()
		first_doc = frappe.get_doc("File", first)
		frappe.db.set_value(
			"File",
			first,
			{"attached_to_doctype": "Purchase Invoice", "attached_to_name": "PINV-A"},
			update_modified=False,
		)
		self._store_valid_protocol(first)

		copy = first_doc.create_attachment_copy("Purchase Invoice", "PINV-B", "supplier_invoice_file")
		# Only PINV-A has a protocol; PINV-B shares the URL but is still viewable.
		scoped_b = files_with_protocol(
			[first_doc.file_url],
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-B",
		)
		self.assertNotIn(first, scoped_b)
		self.assertIn(copy.name, scoped_b)
		self.assertIsNone(scoped_b.get(copy.name))

		scoped_a = files_with_protocol(
			[first_doc.file_url],
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-A",
		)
		self.assertEqual(scoped_a.get(first), "Valid")

	def test_files_with_protocol_hides_unreadable_files(self):
		"""When File get_list returns nothing, no protocol status is leaked."""
		file_name = self._make_private_xml_file()
		self._store_valid_protocol(file_name)

		with patch(
			"eu_einvoice.european_e_invoice.viewer.frappe.get_list",
			return_value=[],
		):
			self.assertEqual(files_with_protocol([file_name]), {})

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

	def _make_import_with_protocol(self, company: str) -> tuple[str, str]:
		"""File with a protocol, attached to a new **E Invoice Import** of this company."""
		import_doc = frappe.get_doc({"doctype": "E Invoice Import", "company": company}).insert(
			ignore_permissions=True
		)
		self.addCleanup(lambda: frappe.delete_doc("E Invoice Import", import_doc.name, force=True))
		file_name = self._make_private_xml_file()
		frappe.db.set_value(
			"File",
			file_name,
			{"attached_to_doctype": "E Invoice Import", "attached_to_name": import_doc.name},
		)
		self._store_valid_protocol(file_name)
		protocol_name = frappe.db.get_value("E Invoice Protocol", {"file": file_name})
		return file_name, protocol_name

	def test_user_without_protocol_read_gets_html_without_protocol(self):
		"""Purchase User reads the import and its file, but not **E Invoice Protocol**."""
		company = frappe.db.get_value("Company", {}, "name")
		file_name, protocol_name = self._make_import_with_protocol(company)
		purchase_user = self._make_user("Purchase User")
		accounts_user = self._make_user("Purchase User", "Accounts User")

		frappe.set_user(purchase_user)
		rendered = render_from_file(file_name)
		self.assertIn("<html", rendered["html"])
		self.assertIsNone(rendered["protocol"])
		self.assertEqual(files_with_protocol([file_name]), {file_name: None})

		frappe.set_user(accounts_user)
		self.assertEqual(render_from_file(file_name)["protocol"], protocol_name)
		self.assertEqual(files_with_protocol([file_name]), {file_name: "Valid"})

	def test_company_user_permission_hides_protocols_of_other_companies(self):
		own_company, other_company = frappe.get_all("Company", pluck="name", limit=2)
		own_file, own_protocol = self._make_import_with_protocol(own_company)
		other_file, _other_protocol = self._make_import_with_protocol(other_company)

		user = self._make_user("Accounts User")
		frappe.get_doc(
			{"doctype": "User Permission", "user": user, "allow": "Company", "for_value": own_company}
		).insert(ignore_permissions=True)

		frappe.set_user(user)
		self.assertEqual(_protocol_for_file(own_file), own_protocol)
		self.assertIsNone(_protocol_for_file(other_file))

	def test_files_with_protocol_caps_identifier_list(self):
		"""Huge identifier lists are truncated before File / Protocol lookups."""
		oversized = [f"FILE-{i}" for i in range(viewer_module._MAX_IDENTIFIERS + 50)]
		seen_limits: list[int] = []

		def capture_get_list(*_args, **kwargs):
			seen_limits.append(kwargs.get("limit"))
			return []

		with patch(
			"eu_einvoice.european_e_invoice.viewer.frappe.get_list",
			side_effect=capture_get_list,
		):
			self.assertEqual(files_with_protocol(oversized), {})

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
		with patch(
			"eu_einvoice.european_e_invoice.protocol.maybe_validate_protocol_on_attach",
			return_value=None,
		):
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

	def test_xml_from_document_denies_unreadable_attach_url(self):
		"""Attach URLs must not be read from disk without File permission."""
		file_name = self._make_private_xml_file()
		file_url = frappe.db.get_value("File", file_name, "file_url")
		doc = frappe._dict(
			doctype="Purchase Invoice",
			name="PINV-VIEWER-TEST",
			supplier_invoice_file=file_url,
		)

		with patch(
			"eu_einvoice.european_e_invoice.viewer.frappe.get_list",
			return_value=[],
		):
			with patch(
				"eu_einvoice.european_e_invoice.viewer.xml_bytes_from_file_doc",
			) as mock_xml_bytes:
				with self.assertRaises(frappe.PermissionError):
					_xml_from_document(doc)
				mock_xml_bytes.assert_not_called()

	def test_xml_from_document_reads_via_file_permission(self):
		"""Readable Attach URLs are resolved through **File** before reading."""
		file_name = self._make_private_xml_file()
		file_doc = frappe.get_doc("File", file_name)
		frappe.db.set_value(
			"File",
			file_name,
			{
				"attached_to_doctype": "Purchase Invoice",
				"attached_to_name": "PINV-VIEWER-TEST",
				"attached_to_field": "supplier_invoice_file",
			},
			update_modified=False,
		)
		doc = frappe._dict(
			doctype="Purchase Invoice",
			name="PINV-VIEWER-TEST",
			supplier_invoice_file=file_doc.file_url,
		)

		xml_bytes = _xml_from_document(doc)
		self.assertEqual(xml_bytes, CII_FIXTURE.read_bytes())

	def test_render_unsupported_format_throws(self):
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "plain.xml",
				"content": b'<?xml version="1.0"?><root/>',
				"is_private": 1,
			}
		)
		with patch(
			"eu_einvoice.european_e_invoice.protocol.maybe_validate_protocol_on_attach",
			return_value=None,
		):
			file_doc.insert(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			render_from_file(file_doc.name)

	def test_protocol_for_document_requires_matching_xml_hash(self):
		"""Generated / different preview XML must not open another attachment's protocol."""
		file_name = self._make_private_xml_file()
		self._store_valid_protocol(file_name)
		frappe.db.set_value(
			"File",
			file_name,
			{"attached_to_doctype": "Sales Invoice", "attached_to_name": "SI-VIEWER-TEST"},
			update_modified=False,
		)

		doc = frappe._dict(doctype="Sales Invoice", name="SI-VIEWER-TEST")
		# Same bytes as the attached protocol → link is fine.
		self.assertEqual(
			_protocol_for_document(doc, CII_FIXTURE.read_bytes()),
			frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name"),
		)
		# Fresh / other XML (typical Sales Invoice generator path) → no unrelated Open Protocol.
		self.assertIsNone(_protocol_for_document(doc, b'<?xml version="1.0"?><other/>'))
