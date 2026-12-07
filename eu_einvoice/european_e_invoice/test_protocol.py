# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from pypdf import PdfWriter

from eu_einvoice.european_e_invoice.doctype.e_invoice_import.e_invoice_import import (
	EInvoiceImport,
	file_content_as_bytes,
	get_xml_bytes,
)
from eu_einvoice.european_e_invoice.protocol import (
	_changed_attach_urls,
	_company_from_reference,
	_flush_import_protocol_payload,
	_protocol_matches_file_content,
	_read_xml_bytes_quiet,
	_sync_protocol_company,
	maybe_validate_protocol_on_attach,
	maybe_validate_protocol_on_parent_attach,
	retry_protocol_validation,
	store_validation_from_import,
	store_validation_result,
	validate_protocol_for_file,
)
from eu_einvoice.saxon import get_saxon_version
from eu_einvoice.schematron import (
	_ruleset_hash_for_profile_key,
	codedb_files_for_profile,
	get_ruleset_hash,
	get_validation_errors,
	get_validator_version,
)
from eu_einvoice.testing import make_cii_invoice_xml
from eu_einvoice.utils import PROFILE_TO_GUIDELINE, EInvoiceProfile
from eu_einvoice.visualization import EInvoiceFormat

FIXTURES = Path(__file__).resolve().parents[1] / "visualization" / "test_instances"
CII_FIXTURE = FIXTURES / "included-notes-bg-1-uncefact.xml"
UBL_FIXTURE = FIXTURES / "maxRechnung_ubl.xml"

UNSUPPORTED_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<NotAnInvoice><ID>1</ID></NotAnInvoice>
"""


class TestEInvoiceProtocol(IntegrationTestCase):
	def _make_file(
		self,
		*,
		content: bytes,
		file_name: str = "test-einvoice.xml",
		attached_to_doctype: str | None = None,
		attached_to_name: str | None = None,
		is_private: int = 1,
	) -> str:
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": file_name,
				"content": content,
				"is_private": is_private,
				"attached_to_doctype": attached_to_doctype,
				"attached_to_name": attached_to_name,
			}
		)
		with patch(
			"eu_einvoice.european_e_invoice.protocol.maybe_validate_protocol_on_attach",
			return_value=None,
		):
			file_doc.insert(ignore_permissions=True)
		return file_doc.name

	def _make_xml_file(self, **kwargs) -> str:
		return self._make_file(content=CII_FIXTURE.read_bytes(), **kwargs)

	def test_read_xml_bytes_quiet_reads_public_file(self):
		file_name = self._make_xml_file(is_private=0, file_name="public-protocol.xml")
		file_doc = frappe.get_doc("File", file_name)
		self.assertTrue(file_doc.file_url.startswith("/files/"))
		self.assertEqual(_read_xml_bytes_quiet(file_doc), CII_FIXTURE.read_bytes())

	def test_read_xml_bytes_quiet_propagates_storage_errors(self):
		file_name = self._make_xml_file(
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-MISSING-BLOB",
		)
		file_doc = frappe.get_doc("File", file_name)
		with patch(
			"eu_einvoice.european_e_invoice.protocol.file_content_as_bytes",
			side_effect=FileNotFoundError("missing blob"),
		):
			with self.assertRaises(FileNotFoundError):
				_read_xml_bytes_quiet(file_doc)

	def test_storage_read_failure_records_error_protocol(self):
		file_name = self._make_xml_file(
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-READ-FAIL",
		)
		with patch(
			"eu_einvoice.european_e_invoice.protocol.file_content_as_bytes",
			side_effect=FileNotFoundError("missing blob"),
		):
			validate_protocol_for_file(file_name)

		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.result, "Error")
		self.assertNotIn("missing blob", protocol.validation_errors)

	def test_get_xml_bytes_reads_public_file(self):
		file_name = self._make_xml_file(is_private=0, file_name="public-import.xml")
		file_doc = frappe.get_doc("File", file_name)
		self.assertEqual(get_xml_bytes(file_doc.file_url), CII_FIXTURE.read_bytes())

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

	def _make_unique_xml_file(self) -> tuple[str, str, bytes]:
		content = CII_FIXTURE.read_bytes() + f"<!-- {frappe.generate_hash()} -->".encode()
		file_name = self._make_file(content=content, file_name=f"{frappe.generate_hash()}.xml")
		return file_name, frappe.db.get_value("File", file_name, "file_url"), content

	def test_get_xml_bytes_requires_file_read_permission(self):
		"""A private File of another user must not be readable through its URL."""
		user = self._make_user("Purchase User")
		foreign_file, file_url, content = self._make_unique_xml_file()

		frappe.set_user(user)
		self.addCleanup(frappe.set_user, "Administrator")
		self.assertRaises(frappe.ValidationError, get_xml_bytes, file_url)

		# Same URL, but now one of the File rows belongs to the caller.
		frappe.db.set_value("File", foreign_file, "owner", user)
		self.assertEqual(get_xml_bytes(file_url), content)

	def test_get_xml_bytes_checks_the_attached_document(self):
		"""Read on the attached DocType is not enough: the document itself must be readable."""
		user = self._make_user("Purchase User")
		foreign_file, file_url, _content = self._make_unique_xml_file()
		frappe.db.set_value(
			"File",
			foreign_file,
			{"attached_to_doctype": "Purchase Invoice", "attached_to_name": frappe.generate_hash()},
		)

		frappe.set_user(user)
		self.addCleanup(frappe.set_user, "Administrator")
		# The list query only looks at the DocType, so it still returns the row.
		self.assertTrue(frappe.get_list("File", filters={"file_url": file_url}))
		self.assertRaises(frappe.ValidationError, get_xml_bytes, file_url)

	def test_get_xml_bytes_reads_file_shared_with_user(self):
		user = self._make_user("Purchase User")
		foreign_file, file_url, content = self._make_unique_xml_file()
		frappe.share.add("File", foreign_file, user, read=1)

		frappe.set_user(user)
		self.addCleanup(frappe.set_user, "Administrator")
		self.assertTrue(frappe.get_list("File", filters={"file_url": file_url}))
		self.assertEqual(get_xml_bytes(file_url), content)

	def test_colleague_can_save_import_with_file_of_another_user(self):
		"""The uploader's private File is readable for a colleague through the import."""
		uploader = self._make_user("Purchase User")
		colleague = self._make_user("Purchase User")
		content = make_cii_invoice_xml(frappe.generate_hash(), "Seller GmbH", "Buyer GmbH")
		self.addCleanup(frappe.set_user, "Administrator")

		frappe.set_user(uploader)
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"{frappe.generate_hash()}.xml",
				"content": content,
				"is_private": 1,
			}
		).insert()
		import_doc = frappe.get_doc({"doctype": "E Invoice Import", "einvoice": file_doc.file_url}).insert()
		self.addCleanup(frappe.delete_doc, "E Invoice Import", import_doc.name, force=True)

		file_doc.reload()
		self.assertEqual(file_doc.owner, uploader)
		self.assertEqual(file_doc.attached_to_name, import_doc.name)

		frappe.set_user(colleague)
		import_doc = frappe.get_doc("E Invoice Import", import_doc.name)
		self.assertEqual(import_doc.get_xml_bytes(), content)
		import_doc.save()

	def test_get_xml_bytes_uses_exact_case_file_url(self):
		"""Case-insensitive DB match must not read a different private invoice blob."""
		wanted = self._make_file(
			content=CII_FIXTURE.read_bytes(),
			file_name="case-wanted.xml",
			is_private=1,
		)
		other = self._make_file(
			content=UNSUPPORTED_XML,
			file_name="case-other.xml",
			is_private=1,
		)
		wanted_url = "/private/files/Invoice.xml"
		other_url = "/private/files/invoice.xml"
		# Older colliding row first - naive get_value would pick the wrong File.
		colliding_rows = [
			frappe._dict(name=other, file_url=other_url),
			frappe._dict(name=wanted, file_url=wanted_url),
		]

		with patch(
			"eu_einvoice.european_e_invoice.doctype.e_invoice_import.e_invoice_import.frappe.get_list",
			return_value=colliding_rows,
		):
			self.assertEqual(get_xml_bytes(wanted_url), CII_FIXTURE.read_bytes())
			self.assertEqual(get_xml_bytes(other_url), UNSUPPORTED_XML)

	def test_file_content_as_bytes_preserves_bom_and_declared_charset(self):
		"""Regression: default File.get_content() re-decodes text and rewrites bytes as UTF-8."""
		# UTF-8 BOM must stay so file_hash matches the stored blob.
		with_bom = b"\xef\xbb\xbf<?xml version='1.0' encoding='UTF-8'?><root/>"
		# Latin-1 ä (0xe4); re-encoding as UTF-8 would become c3 a4 and garble the invoice.
		latin1 = b'<?xml version="1.0" encoding="ISO-8859-1"?><root>\xe4</root>'
		for payload, name in ((with_bom, "bom.xml"), (latin1, "latin1.xml")):
			with self.subTest(file_name=name):
				file_name = self._make_file(content=payload, file_name=name, is_private=0)
				file_doc = frappe.get_doc("File", file_name)
				# Force a disk read (clear in-memory content left from insert).
				file_doc.content = None
				self.assertEqual(file_content_as_bytes(file_doc), payload)

	def test_store_validation_persists_schematron_messages(self):
		file_name = self._make_xml_file()
		file_doc = frappe.get_doc("File", file_name)
		xml_bytes = CII_FIXTURE.read_bytes()
		errors, warnings = get_validation_errors(xml_bytes.decode("utf-8"), EInvoiceProfile.EN16931)
		store_validation_result(
			file_doc=file_doc,
			xml_bytes=xml_bytes,
			einvoice_format=EInvoiceFormat.CII.value,
			invoice_profile=EInvoiceProfile.EN16931.value,
			errors=errors,
			warnings=warnings,
			reference_doctype="Purchase Invoice",
			reference_name="PINV-TEST",
		)
		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.error_count, len(errors))
		self.assertEqual(protocol.warning_count, len(warnings))
		self.assertEqual(protocol.message_count, len(errors) + len(warnings))
		# The fixture passes the EN 16931 rules.
		self.assertEqual(errors, [])
		self.assertEqual(protocol.result, "Valid")
		self.assertEqual(protocol.validation_errors or "", "\n".join(errors))
		self.assertEqual(protocol.validation_warnings or "", "\n".join(warnings))
		self.assertIn("EN16931-CII-validation-preprocessed.xsl", protocol.validator_version or "")
		self.assertIn(get_saxon_version().split()[0], protocol.validator_version or "")
		self.assertEqual(protocol.validator_version, get_validator_version(EInvoiceProfile.EN16931))

	def test_each_file_gets_own_protocol(self):
		"""Two Files with the same XML each get their own protocol row (no reuse)."""
		first = self._make_xml_file(attached_to_doctype="Purchase Invoice", attached_to_name="PINV-A")
		second = self._make_xml_file(attached_to_doctype="Purchase Invoice", attached_to_name="PINV-B")
		validate_protocol_for_file(first)
		validate_protocol_for_file(second)
		first_protocol = frappe.db.get_value("E Invoice Protocol", {"file": first}, "name")
		second_protocol = frappe.db.get_value("E Invoice Protocol", {"file": second}, "name")
		self.assertTrue(first_protocol)
		self.assertTrue(second_protocol)
		self.assertNotEqual(first_protocol, second_protocol)

	def test_protocol_file_field_is_unique(self):
		file_name = self._make_xml_file(attached_to_doctype="Purchase Invoice", attached_to_name="PINV-1")
		validate_protocol_for_file(file_name)
		validate_protocol_for_file(file_name)
		self.assertEqual(frappe.db.count("E Invoice Protocol", {"file": file_name}), 1)

	def test_deleting_file_deletes_protocol(self):
		file_name = self._make_xml_file(attached_to_doctype="Purchase Invoice", attached_to_name="PINV-1")
		validate_protocol_for_file(file_name)
		self.assertTrue(frappe.db.exists("E Invoice Protocol", {"file": file_name}))
		frappe.delete_doc("File", file_name, ignore_permissions=True)
		self.assertFalse(frappe.db.exists("E Invoice Protocol", {"file": file_name}))

	def test_deleting_reference_document_deletes_file_and_protocol(self):
		"""Frappe deletes attached Files with the document; the protocol goes with its File.

		The protocol's reference link must not block the delete (``ignore_links_on_delete``).
		"""
		company = frappe.db.get_value("Company", {}, "name")
		import_doc = frappe.get_doc({"doctype": "E Invoice Import", "company": company}).insert(
			ignore_permissions=True
		)
		file_name = self._make_xml_file(
			attached_to_doctype="E Invoice Import",
			attached_to_name=import_doc.name,
		)
		validate_protocol_for_file(file_name)
		protocol_name = frappe.db.get_value(
			"E Invoice Protocol",
			{"file": file_name, "reference_doctype": "E Invoice Import", "reference_name": import_doc.name},
			"name",
		)
		self.assertTrue(protocol_name)

		frappe.delete_doc("E Invoice Import", import_doc.name)

		self.assertFalse(frappe.db.exists("E Invoice Import", import_doc.name))
		self.assertFalse(frappe.db.exists("File", file_name))
		self.assertFalse(frappe.db.exists("E Invoice Protocol", protocol_name))

	def test_malformed_xml_creates_no_protocol(self):
		file_name = self._make_file(
			content=b"not-xml",
			file_name="broken.xml",
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-1",
		)
		validate_protocol_for_file(file_name)
		self.assertFalse(frappe.db.exists("E Invoice Protocol", {"file": file_name}))

	def test_non_einvoice_xml_creates_no_protocol(self):
		file_name = self._make_file(
			content=UNSUPPORTED_XML,
			file_name="other.xml",
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-1",
		)
		validate_protocol_for_file(file_name)
		self.assertFalse(frappe.db.exists("E Invoice Protocol", {"file": file_name}))

	def test_protocol_is_deleted_when_content_is_no_longer_an_einvoice(self):
		# Unique bytes: this test rewrites the stored file, which must not be a shared blob.
		unique = frappe.generate_hash(length=10)
		file_name = self._make_file(
			content=CII_FIXTURE.read_bytes() + f"<!-- {unique} -->".encode(),
			file_name=f"replaced-content-{unique}.xml",
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-REPLACED",
		)
		validate_protocol_for_file(file_name)
		self.assertTrue(frappe.db.exists("E Invoice Protocol", {"file": file_name}))

		# Same File name, content replaced by something that is not an e-invoice.
		file_doc = frappe.get_doc("File", file_name)
		Path(file_doc.get_full_path()).write_bytes(UNSUPPORTED_XML)
		frappe.db.set_value("File", file_name, "content_hash", "deadbeef" * 8, update_modified=False)

		validate_protocol_for_file(file_name)
		self.assertFalse(frappe.db.exists("E Invoice Protocol", {"file": file_name}))

	def test_ubl_is_unsupported(self):
		file_name = self._make_file(
			content=UBL_FIXTURE.read_bytes(),
			file_name="ubl.xml",
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-UBL",
		)
		validate_protocol_for_file(file_name)
		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.result, "Unsupported")
		self.assertEqual(protocol.einvoice_format, EInvoiceFormat.UBL_INVOICE.value)

	def test_doctype_records_invalid_protocol(self):
		"""DOCTYPE XML is detected as CII but Schematron rejects it; persist Invalid + reason."""
		base = CII_FIXTURE.read_bytes()
		decl_end = base.find(b"?>")
		self.assertNotEqual(decl_end, -1)
		content = base[: decl_end + 2] + b"\n<!DOCTYPE CrossIndustryInvoice>\n" + base[decl_end + 2 :]
		file_name = self._make_file(
			content=content,
			file_name="doctype-invoice.xml",
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-DOCTYPE",
		)
		validate_protocol_for_file(file_name)
		protocol_name = frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		self.assertTrue(protocol_name)
		protocol = frappe.get_doc("E Invoice Protocol", protocol_name)
		self.assertEqual(protocol.result, "Invalid")
		self.assertIn("DOCTYPE", protocol.validation_errors or "")
		self.assertEqual(protocol.error_count, 1)

	def test_folder_and_remote_file_hooks_noop(self):
		folder = frappe.get_doc({"doctype": "File", "file_name": "Folder", "is_folder": 1})
		remote = frappe.get_doc(
			{"doctype": "File", "file_name": "remote.xml", "file_url": "https://example.com/a.xml"}
		)
		# is_remote_file is a read-only property derived from file_url
		self.assertTrue(remote.is_remote_file)
		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_attach(folder)
			maybe_validate_protocol_on_attach(remote)
			enqueue.assert_not_called()

	def test_attach_hook_skips_unlisted_doctype(self):
		file_doc = frappe.get_doc(
			"File",
			self._make_xml_file(attached_to_doctype="Sales Invoice", attached_to_name="SI-TEST"),
		)
		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_attach(file_doc)
			enqueue.assert_not_called()

	def test_attach_hook_skips_import_einvoice_field(self):
		file_name = self._make_xml_file(attached_to_doctype="E Invoice Import", attached_to_name="EII-1")
		frappe.db.set_value("File", file_name, "attached_to_field", "einvoice", update_modified=False)
		file_doc = frappe.get_doc("File", file_name)
		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_attach(file_doc)
			enqueue.assert_not_called()

	def test_attach_hook_enqueues_sidebar_file_on_e_invoice_import(self):
		file_name = self._make_xml_file(attached_to_doctype="E Invoice Import", attached_to_name="EII-SIDE")
		file_doc = frappe.get_doc("File", file_name)
		self.assertFalse(file_doc.attached_to_field)
		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_attach(file_doc)
			enqueue.assert_called_once()
			self.assertIn("validate_protocol_for_file", enqueue.call_args.args[0])

	def test_attach_hook_enqueues_validation_for_purchase_invoice(self):
		file_doc = frappe.get_doc(
			"File",
			self._make_xml_file(attached_to_doctype="Purchase Invoice", attached_to_name="PINV-1"),
		)
		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_attach(file_doc)
			enqueue.assert_called_once()
			self.assertIn("validate_protocol_for_file", enqueue.call_args.args[0])
			self.assertTrue(enqueue.call_args.kwargs["deduplicate"])
			self.assertEqual(
				enqueue.call_args.kwargs["job_id"],
				f"einvoice-protocol-validate-{file_doc.name}",
			)

	def _make_draft_purchase_invoice(self):
		"""Minimal draft **Purchase Invoice** using site test masters (no ERPNext test import)."""
		company = "_Test Company"
		expense_account = frappe.db.get_value(
			"Account", {"company": company, "root_type": "Expense", "is_group": 0}, "name"
		)
		cost_center = frappe.db.get_value("Cost Center", {"company": company, "is_group": 0}, "name")
		self.assertTrue(expense_account and cost_center)
		pi = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"company": company,
				"supplier": "_Test Supplier",
				"currency": frappe.db.get_value("Company", company, "default_currency") or "INR",
				"items": [
					{
						"item_code": "_Test Item",
						"qty": 1,
						"rate": 1,
						"expense_account": expense_account,
						"cost_center": cost_center,
					}
				],
			}
		)
		return pi

	def test_parent_attach_hook_validates_orphan_owned_via_set_value(self):
		"""Real Purchase Invoice save: unattached File is linked, then on_change queues validation.

		Regression for barredterra P1: DocType on_update runs before Frappe's ``*``
		``attach_files_to_document``, so the parent handler must run on ``on_change``.

		Use unique bytes (not the shared CII fixture): develop File storage dedupes by
		``content_hash`` / ``file_url``, so a leftover orphan with the same URL can be
		adopted instead of this row and leave ``attached_to_doctype`` unset here.
		"""
		frappe.set_user("Administrator")
		unique = frappe.generate_hash(length=10)
		file_name = self._make_file(
			content=f'<?xml version="1.0"?><OrphanAttach id="{unique}"/>'.encode(),
			file_name=f"orphan-attach-{unique}.xml",
		)
		file_doc = frappe.get_doc("File", file_name)
		self.assertFalse(file_doc.attached_to_doctype)
		self.assertEqual(file_doc.owner, frappe.session.user)

		pi = self._make_draft_purchase_invoice()
		pi.supplier_invoice_file = file_doc.file_url

		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			pi.insert(ignore_permissions=True)
			self.addCleanup(lambda: frappe.delete_doc("Purchase Invoice", pi.name, force=True))

			file_doc.reload()
			self.assertEqual(file_doc.attached_to_doctype, "Purchase Invoice")
			self.assertEqual(file_doc.attached_to_name, pi.name)
			self.assertEqual(file_doc.attached_to_field, "supplier_invoice_file")

			enqueue.assert_called_once()
			self.assertIn("validate_protocol_for_file", enqueue.call_args.args[0])
			self.assertEqual(enqueue.call_args.kwargs.get("file_name"), file_name)

	def _attach_and_run_job(self, pi_name: str, file_name: str, content: bytes):
		"""Attach a file in the sidebar of a **Purchase Invoice** and run the queued job.

		The File hooks run as registered; only the queue is replaced by a direct call.
		"""

		def run_now(method, **kwargs):
			frappe.get_attr(method)(file_name=kwargs["file_name"])

		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue", side_effect=run_now) as enqueue:
			file_doc = frappe.get_doc(
				{
					"doctype": "File",
					"file_name": file_name,
					"content": content,
					"is_private": 1,
					"attached_to_doctype": "Purchase Invoice",
					"attached_to_name": pi_name,
				}
			).insert(ignore_permissions=True)
			enqueue.assert_called_once()

		return frappe.get_doc("E Invoice Protocol", {"file": file_doc.name})

	def test_xml_attached_to_purchase_invoice_gets_valid_protocol(self):
		pi = self._make_draft_purchase_invoice().insert(ignore_permissions=True)
		self.addCleanup(lambda: frappe.delete_doc("Purchase Invoice", pi.name, force=True))

		protocol = self._attach_and_run_job(pi.name, "attached-einvoice.xml", CII_FIXTURE.read_bytes())

		self.assertEqual(protocol.result, "Valid")
		self.assertEqual(protocol.error_count, 0)
		self.assertEqual(protocol.einvoice_format, EInvoiceFormat.CII.value)
		self.assertEqual(protocol.invoice_profile, EInvoiceProfile.XRECHNUNG.value)
		self.assertEqual(protocol.reference_doctype, "Purchase Invoice")
		self.assertEqual(protocol.reference_name, pi.name)
		self.assertEqual(protocol.company, pi.company)

	def test_pdf_with_embedded_xml_gets_valid_protocol(self):
		pi = self._make_draft_purchase_invoice().insert(ignore_permissions=True)
		self.addCleanup(lambda: frappe.delete_doc("Purchase Invoice", pi.name, force=True))

		writer = PdfWriter()
		writer.add_blank_page(width=200, height=200)
		writer.add_attachment("factur-x.xml", CII_FIXTURE.read_bytes())
		pdf = BytesIO()
		writer.write(pdf)

		protocol = self._attach_and_run_job(pi.name, "attached-einvoice.pdf", pdf.getvalue())

		self.assertEqual(protocol.result, "Valid")
		self.assertEqual(protocol.invoice_profile, EInvoiceProfile.XRECHNUNG.value)
		self.assertEqual(protocol.reference_name, pi.name)

	def test_pdf_without_embedded_xml_gets_no_protocol(self):
		pi = self._make_draft_purchase_invoice().insert(ignore_permissions=True)
		self.addCleanup(lambda: frappe.delete_doc("Purchase Invoice", pi.name, force=True))

		writer = PdfWriter()
		writer.add_blank_page(width=200, height=200)
		pdf = BytesIO()
		writer.write(pdf)

		with self.assertRaises(frappe.DoesNotExistError):
			self._attach_and_run_job(pi.name, "plain.pdf", pdf.getvalue())

	def test_parent_attach_hook_skips_when_attach_unchanged(self):
		file_name = self._make_xml_file()
		file_doc = frappe.get_doc("File", file_name)
		frappe.db.set_value(
			"File",
			file_name,
			{
				"attached_to_name": "PINV-ORPHAN-2",
				"attached_to_doctype": "Purchase Invoice",
				"attached_to_field": "supplier_invoice_file",
			},
		)
		parent = frappe.new_doc("Purchase Invoice")
		parent.name = "PINV-ORPHAN-2"
		parent.supplier_invoice_file = file_doc.file_url
		parent._doc_before_save = frappe.new_doc("Purchase Invoice")
		parent._doc_before_save.supplier_invoice_file = file_doc.file_url

		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_parent_attach(parent)
			enqueue.assert_not_called()

	def test_parent_attach_hook_skips_while_parent_is_deleted(self):
		"""delete_doc runs on_change without a before-save copy, so every Attach looks changed."""
		unique = frappe.generate_hash(length=10)
		file_name = self._make_file(
			content=CII_FIXTURE.read_bytes() + f"<!-- {unique} -->".encode(),
			file_name=f"in-delete-{unique}.xml",
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-IN-DELETE",
		)
		parent = frappe.new_doc("Purchase Invoice")
		parent.name = "PINV-IN-DELETE"
		parent.supplier_invoice_file = frappe.db.get_value("File", file_name, "file_url")
		parent.flags.in_delete = True

		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_parent_attach(parent)
			enqueue.assert_not_called()

	def test_unrelated_doctype_parent_hook_is_noop(self):
		"""Regression: no \"*\" hook - Error Log / ToDo must not touch protocol."""
		todo = frappe.new_doc("ToDo")
		todo.description = "no protocol"
		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_parent_attach(todo)
			enqueue.assert_not_called()

	def test_changed_attach_urls_includes_child_table_fields(self):
		parent = frappe.new_doc("Purchase Invoice")
		row = parent.append("items", {})
		row.image = "/private/files/child-einvoice.xml"
		self.assertIn("/private/files/child-einvoice.xml", _changed_attach_urls(parent))

	def test_attach_hook_updates_reference_when_already_settled(self):
		file_name = self._make_xml_file()
		validate_protocol_for_file(file_name)
		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.result, "Valid")
		self.assertFalse(protocol.company)

		company = frappe.db.get_value("Company", {}, "name")
		import_doc = frappe.get_doc({"doctype": "E Invoice Import", "company": company}).insert(
			ignore_permissions=True
		)
		self.addCleanup(lambda: frappe.delete_doc("E Invoice Import", import_doc.name, force=True))

		file_doc = frappe.get_doc("File", file_name)
		file_doc.db_set(
			{
				"attached_to_doctype": "E Invoice Import",
				"attached_to_name": import_doc.name,
			},
			update_modified=False,
		)
		file_doc.reload()

		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_attach(file_doc)
			enqueue.assert_not_called()

		protocol.reload()
		self.assertEqual(protocol.reference_doctype, "E Invoice Import")
		self.assertEqual(protocol.reference_name, import_doc.name)
		self.assertEqual(protocol.company, company)

	def test_company_from_reference_reads_company_field(self):
		self.assertIsNone(_company_from_reference(None, None))
		self.assertIsNone(_company_from_reference("File", "x"))
		company = frappe.db.get_value("Company", {}, "name")
		self.assertTrue(company)
		import_doc = frappe.get_doc({"doctype": "E Invoice Import", "company": company}).insert(
			ignore_permissions=True
		)
		self.addCleanup(lambda: frappe.delete_doc("E Invoice Import", import_doc.name, force=True))
		self.assertEqual(_company_from_reference("E Invoice Import", import_doc.name), company)

	def test_validate_stores_company_from_attached_document(self):
		company = frappe.db.get_value("Company", {}, "name")
		import_doc = frappe.get_doc({"doctype": "E Invoice Import", "company": company}).insert(
			ignore_permissions=True
		)
		self.addCleanup(lambda: frappe.delete_doc("E Invoice Import", import_doc.name, force=True))
		file_name = self._make_xml_file(
			attached_to_doctype="E Invoice Import",
			attached_to_name=import_doc.name,
		)
		validate_protocol_for_file(file_name)
		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.company, company)
		self.assertEqual(protocol.reference_doctype, "E Invoice Import")
		self.assertEqual(protocol.reference_name, import_doc.name)

	def _attach_file_to_import(self, file_name: str, import_name: str, fieldname: str = "einvoice"):
		frappe.db.set_value(
			"File",
			file_name,
			{
				"attached_to_doctype": "E Invoice Import",
				"attached_to_name": import_name,
				"attached_to_field": fieldname,
			},
			update_modified=False,
		)

	def test_store_validation_from_import(self):
		file_name = self._make_xml_file()
		file_doc = frappe.get_doc("File", file_name)
		xml_bytes = CII_FIXTURE.read_bytes()
		import_name = "EII-STORE-1"
		self._attach_file_to_import(file_name, import_name)
		import_doc = frappe._dict(
			doctype="E Invoice Import",
			name=import_name,
			einvoice=file_doc.file_url,
			profile=EInvoiceProfile.EN16931.value,
		)
		store_validation_from_import(import_doc, xml_bytes, ["BR-1: error"], ["BR-2: warn"])
		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.result, "Invalid")
		self.assertEqual(protocol.validation_errors, "BR-1: error")
		self.assertEqual(protocol.validation_warnings, "BR-2: warn")
		self.assertEqual(protocol.reference_doctype, "E Invoice Import")
		self.assertEqual(protocol.reference_name, import_name)

	def test_store_validation_from_import_uses_this_imports_file(self):
		xml_bytes = CII_FIXTURE.read_bytes()
		import_name = "EII-URL-COPY"
		import_file_name = self._make_xml_file()
		self._attach_file_to_import(import_file_name, import_name)
		file_url = frappe.db.get_value("File", import_file_name, "file_url")

		other = frappe.get_doc("File", import_file_name).create_attachment_copy(
			"E Invoice Import",
			"EII-OTHER",
			"einvoice",
		)

		import_doc = frappe._dict(
			doctype="E Invoice Import",
			name=import_name,
			einvoice=file_url,
			profile=EInvoiceProfile.EN16931.value,
		)
		store_validation_from_import(import_doc, xml_bytes, ["only-import"], [])
		import_protocol = frappe.get_doc(
			"E Invoice Protocol",
			frappe.db.get_value("E Invoice Protocol", {"file": import_file_name}, "name"),
		)
		self.assertEqual(import_protocol.validation_errors, "only-import")
		self.assertEqual(import_protocol.reference_name, import_name)
		self.assertFalse(frappe.db.exists("E Invoice Protocol", {"file": other.name}))

	def test_import_protocol_store_waits_until_file_attached(self):
		"""Deferred payload is flushed on Import on_change after attach_files."""
		company = frappe.db.get_value("Company", {}, "name")
		import_doc = frappe.get_doc({"doctype": "E Invoice Import", "company": company}).insert(
			ignore_permissions=True
		)
		self.addCleanup(lambda: frappe.delete_doc("E Invoice Import", import_doc.name, force=True))

		file_name = self._make_xml_file()
		file_doc = frappe.get_doc("File", file_name)
		import_doc.einvoice = file_doc.file_url
		import_doc.profile = EInvoiceProfile.EN16931.value
		import_doc.flags.einvoice_protocol_payload = {
			"xml_bytes": CII_FIXTURE.read_bytes(),
			"errors": ["deferred"],
			"warnings": [],
		}
		# Simulate attach_files linking the orphan before flush
		self._attach_file_to_import(file_name, import_doc.name)
		_flush_import_protocol_payload(import_doc)

		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.validation_errors, "deferred")
		self.assertEqual(protocol.file, file_name)
		self.assertFalse(import_doc.flags.einvoice_protocol_payload)

	def test_unrecognised_cii_profile_is_unsupported(self):
		"""MINIMUM / BASIC WL and unknown guidelines must not be judged by EN 16931 rules."""
		minimum_guideline = "urn:factur-x.eu:1p0:minimum"
		content = CII_FIXTURE.read_bytes().replace(
			PROFILE_TO_GUIDELINE[EInvoiceProfile.XRECHNUNG].encode(), minimum_guideline.encode()
		)
		self.assertIn(minimum_guideline.encode(), content)
		file_name = self._make_file(
			content=content,
			file_name="minimum-profile.xml",
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-MINIMUM",
		)
		with patch("eu_einvoice.european_e_invoice.protocol.get_validation_errors") as mock_validate:
			validate_protocol_for_file(file_name)
			mock_validate.assert_not_called()

		protocol = frappe.get_doc("E Invoice Protocol", {"file": file_name})
		self.assertEqual(protocol.result, "Unsupported")
		self.assertEqual(protocol.invoice_profile, minimum_guideline)

	def test_unsupported_result_replaces_stale_profile(self):
		# Unique bytes: this test rewrites the stored file, which must not be a shared blob.
		unique = frappe.generate_hash(length=10)
		file_name = self._make_file(
			content=CII_FIXTURE.read_bytes() + f"<!-- {unique} -->".encode(),
			file_name=f"stale-profile-{unique}.xml",
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-STALE-PROFILE",
		)
		validate_protocol_for_file(file_name)
		protocol = frappe.get_doc("E Invoice Protocol", {"file": file_name})
		self.assertEqual(protocol.invoice_profile, EInvoiceProfile.XRECHNUNG.value)

		# Same File name, content replaced by a UBL invoice.
		file_doc = frappe.get_doc("File", file_name)
		Path(file_doc.get_full_path()).write_bytes(UBL_FIXTURE.read_bytes())
		frappe.db.set_value("File", file_name, "content_hash", "deadbeef" * 8, update_modified=False)

		validate_protocol_for_file(file_name)
		protocol.reload()
		self.assertEqual(protocol.result, "Unsupported")
		self.assertNotEqual(protocol.invoice_profile, EInvoiceProfile.XRECHNUNG.value)

	def test_import_xrechnung_runs_en16931_as_well(self):
		file_name = self._make_xml_file()
		file_doc = frappe.get_doc("File", file_name)
		xml_bytes = CII_FIXTURE.read_bytes()
		import_doc = frappe.get_doc({"doctype": "E Invoice Import"}).insert(ignore_permissions=True)
		self.addCleanup(lambda: frappe.delete_doc("E Invoice Import", import_doc.name, force=True))
		self._attach_file_to_import(file_name, import_doc.name)
		import_doc.einvoice = file_doc.file_url
		import_doc.profile = EInvoiceProfile.XRECHNUNG.value

		with patch(
			"eu_einvoice.european_e_invoice.doctype.e_invoice_import.e_invoice_import.get_validation_errors",
		) as mock_validate:
			mock_validate.side_effect = [
				(["xr-err"], ["xr-warn"]),
				(["en-err"], ["en-warn"]),
			]
			EInvoiceImport._validate_schematron(import_doc, xml_bytes)

		self.assertEqual(mock_validate.call_count, 2)
		self.assertEqual(mock_validate.call_args_list[0].args[1], EInvoiceProfile.XRECHNUNG)
		self.assertEqual(mock_validate.call_args_list[1].args[1], EInvoiceProfile.EN16931)
		payload = import_doc.flags.einvoice_protocol_payload
		self.assertEqual(payload["errors"], ["xr-err", "en-err"])
		self.assertEqual(payload["warnings"], ["xr-warn", "en-warn"])

		store_validation_from_import(
			import_doc,
			payload["xml_bytes"],
			payload["errors"],
			payload["warnings"],
		)
		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertIn("xr-err", protocol.validation_errors)
		self.assertIn("en-err", protocol.validation_errors)

	def test_import_schematron_failure_records_error_protocol(self):
		file_name = self._make_xml_file()
		file_doc = frappe.get_doc("File", file_name)
		import_doc = frappe.get_doc({"doctype": "E Invoice Import"}).insert(ignore_permissions=True)
		self.addCleanup(lambda: frappe.delete_doc("E Invoice Import", import_doc.name, force=True))
		self._attach_file_to_import(file_name, import_doc.name)
		import_doc.einvoice = file_doc.file_url
		import_doc.profile = EInvoiceProfile.EN16931.value

		with patch(
			"eu_einvoice.european_e_invoice.doctype.e_invoice_import.e_invoice_import.get_validation_errors",
			side_effect=RuntimeError("saxon blew up"),
		):
			EInvoiceImport._validate_schematron(import_doc, CII_FIXTURE.read_bytes())
		_flush_import_protocol_payload(import_doc)

		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.result, "Error")
		self.assertEqual(protocol.reference_name, import_doc.name)
		self.assertNotIn("saxon blew up", protocol.validation_errors)

	def test_sync_protocol_company_when_parent_company_changes(self):
		companies = frappe.get_all("Company", pluck="name", limit=2)
		self.assertGreaterEqual(len(companies), 1)
		company_a = companies[0]
		company_b = companies[1] if len(companies) > 1 else None

		import_doc = frappe.get_doc({"doctype": "E Invoice Import", "company": company_a}).insert(
			ignore_permissions=True
		)
		self.addCleanup(lambda: frappe.delete_doc("E Invoice Import", import_doc.name, force=True))
		file_name = self._make_xml_file(
			attached_to_doctype="E Invoice Import",
			attached_to_name=import_doc.name,
		)
		validate_protocol_for_file(file_name)
		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.company, company_a)

		if not company_b:
			# Single-company site: still exercise the sync path with a cleared company.
			import_doc._doc_before_save = frappe.get_doc("E Invoice Import", import_doc.name)
			import_doc.company = None
			_sync_protocol_company(import_doc)
			protocol.reload()
			self.assertFalse(protocol.company)
			return

		import_doc._doc_before_save = frappe.get_doc("E Invoice Import", import_doc.name)
		import_doc.company = company_b
		# No attach change - only company sync.
		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_parent_attach(import_doc)
			enqueue.assert_not_called()
		protocol.reload()
		self.assertEqual(protocol.company, company_b)

	def test_content_hash_mismatch_reenqueues_validation(self):
		file_name = self._make_xml_file(
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-HASH",
		)
		validate_protocol_for_file(file_name)
		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		file_doc = frappe.get_doc("File", file_name)
		self.assertTrue(_protocol_matches_file_content(protocol, file_doc))

		# Same File name, rewritten blob (e.g. PDF optimization).
		frappe.db.set_value("File", file_name, "content_hash", "deadbeef" * 8, update_modified=False)
		file_doc.reload()
		self.assertFalse(_protocol_matches_file_content(protocol, file_doc))

		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_attach(file_doc)
			enqueue.assert_called_once()

	def test_worker_skips_schematron_when_content_hash_matches(self):
		file_name = self._make_xml_file(
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-HASH-SKIP",
		)
		validate_protocol_for_file(file_name)
		with patch("eu_einvoice.european_e_invoice.protocol.get_validation_errors") as mock_validate:
			validate_protocol_for_file(file_name)
			mock_validate.assert_not_called()

	def test_ruleset_hash_includes_facturx_codedb(self):
		import hashlib

		from eu_einvoice.schematron import PROFILE_TO_XSL, SCHEMATRON_DIR

		_ruleset_hash_for_profile_key.cache_clear()
		basic = get_ruleset_hash(EInvoiceProfile.BASIC)
		extended = get_ruleset_hash(EInvoiceProfile.EXTENDED)
		en16931 = get_ruleset_hash(EInvoiceProfile.EN16931)
		self.assertEqual(codedb_files_for_profile(EInvoiceProfile.BASIC), ("FACTUR-X_BASIC_codedb.xml",))
		self.assertEqual(
			codedb_files_for_profile(EInvoiceProfile.EXTENDED), ("FACTUR-X_EXTENDED_codedb.xml",)
		)
		self.assertEqual(codedb_files_for_profile(EInvoiceProfile.EN16931), ())
		self.assertTrue(basic)
		self.assertTrue(extended)
		self.assertNotEqual(basic, en16931)
		self.assertNotEqual(extended, en16931)
		# Hash must change if codedb bytes are omitted from the digest.
		xsl_only = hashlib.sha256(
			(SCHEMATRON_DIR / PROFILE_TO_XSL[EInvoiceProfile.BASIC]).read_bytes()
		).hexdigest()
		self.assertNotEqual(basic, xsl_only)

	def test_validation_job_failure_records_error_protocol(self):
		file_name = self._make_xml_file(
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-JOB-ERR",
		)
		with patch(
			"eu_einvoice.european_e_invoice.protocol.get_validation_errors",
			side_effect=RuntimeError("/srv/app/rules/validation.xsl: saxon blew up"),
		):
			validate_protocol_for_file(file_name)

		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.result, "Error")
		# Exception text can hold server paths; it belongs in the Error Log only.
		self.assertTrue(protocol.validation_errors)
		self.assertNotIn("/srv/app", protocol.validation_errors)
		self.assertNotIn("saxon blew up", protocol.validation_errors)
		self.assertEqual(protocol.error_count, 1)

	def test_error_protocol_refreshes_reference_and_company_on_retry(self):
		"""Existing Error rows must follow the File when it moves to another invoice."""
		companies = frappe.get_all("Company", pluck="name", limit=2)
		self.assertGreaterEqual(len(companies), 1)
		company_a = companies[0]
		company_b = companies[1] if len(companies) > 1 else company_a

		import_a = frappe.get_doc({"doctype": "E Invoice Import", "company": company_a}).insert(
			ignore_permissions=True
		)
		import_b = frappe.get_doc({"doctype": "E Invoice Import", "company": company_b}).insert(
			ignore_permissions=True
		)
		self.addCleanup(lambda: frappe.delete_doc("E Invoice Import", import_a.name, force=True))
		self.addCleanup(lambda: frappe.delete_doc("E Invoice Import", import_b.name, force=True))

		file_name = self._make_xml_file(
			attached_to_doctype="E Invoice Import",
			attached_to_name=import_a.name,
		)
		# Sidebar file (not *E Invoice* field) so job-error recording applies.
		with patch(
			"eu_einvoice.european_e_invoice.protocol.get_validation_errors",
			side_effect=RuntimeError("first fail"),
		):
			validate_protocol_for_file(file_name)

		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.result, "Error")
		self.assertEqual(protocol.reference_name, import_a.name)
		self.assertEqual(protocol.company, company_a)

		frappe.db.set_value(
			"File",
			file_name,
			{
				"attached_to_doctype": "E Invoice Import",
				"attached_to_name": import_b.name,
			},
			update_modified=False,
		)
		with patch(
			"eu_einvoice.european_e_invoice.protocol.get_validation_errors",
			side_effect=RuntimeError("second fail"),
		):
			validate_protocol_for_file(file_name)

		protocol.reload()
		self.assertEqual(protocol.result, "Error")
		self.assertEqual(protocol.reference_doctype, "E Invoice Import")
		self.assertEqual(protocol.reference_name, import_b.name)
		self.assertEqual(protocol.company, company_b)

	def test_error_result_reenqueues_on_reattach(self):
		file_name = self._make_xml_file(
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-ERR-RETRY",
		)
		with patch(
			"eu_einvoice.european_e_invoice.protocol.get_validation_errors",
			side_effect=RuntimeError("boom"),
		):
			validate_protocol_for_file(file_name)
		file_doc = frappe.get_doc("File", file_name)
		protocol = frappe.get_doc(
			"E Invoice Protocol", frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")
		)
		self.assertEqual(protocol.result, "Error")
		self.assertFalse(_protocol_matches_file_content(protocol, file_doc))

		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			maybe_validate_protocol_on_attach(file_doc)
			enqueue.assert_called_once()

	def test_retry_protocol_validation_enqueues_job(self):
		file_name = self._make_xml_file(
			attached_to_doctype="Purchase Invoice",
			attached_to_name="PINV-RETRY-BTN",
		)
		with patch(
			"eu_einvoice.european_e_invoice.protocol.get_validation_errors",
			side_effect=RuntimeError("boom"),
		):
			validate_protocol_for_file(file_name)
		protocol_name = frappe.db.get_value("E Invoice Protocol", {"file": file_name}, "name")

		with patch("eu_einvoice.european_e_invoice.protocol.frappe.enqueue") as enqueue:
			out = retry_protocol_validation(protocol_name)
			enqueue.assert_called_once()
			self.assertEqual(out["file"], file_name)
			self.assertEqual(out["queued"], 1)
