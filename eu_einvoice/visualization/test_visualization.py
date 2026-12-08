# Copyright (c) 2026, ALYF GmbH and Contributors
# See license.txt

import tempfile
from pathlib import Path

from frappe.tests.utils import FrappeTestCase
from saxonche import PySaxonProcessor

from eu_einvoice import saxon as saxon_runtime
from eu_einvoice.saxon import UnsafeXMLError
from eu_einvoice.visualization import (
	MAX_XML_LENGTH,
	EInvoiceFormat,
	XMLTooLargeError,
	detect_einvoice_format,
	render_einvoice_html,
	transform_xml,
)
from eu_einvoice.xml_text import decode_xml_bytes

FIXTURES = Path(__file__).parent / "test_instances"


def _cii_with_xxe_note(entity_uri: str, note_text: str = "&xxe;") -> str:
	"""CII fixture with a DOCTYPE entity and one IncludedNote content replaced."""
	base = (FIXTURES / "included-notes-bg-1-uncefact.xml").read_text()
	doctype = f'<!DOCTYPE CrossIndustryInvoice [\n  <!ENTITY xxe SYSTEM "{entity_uri}">\n]>\n'
	# Insert DOCTYPE after the XML declaration.
	decl_end = base.find("?>")
	assert decl_end != -1
	poisoned = base[: decl_end + 2] + "\n" + doctype + base[decl_end + 2 :]
	return poisoned.replace(
		"<ram:Content>Bemerkung 1</ram:Content>", f"<ram:Content>{note_text}</ram:Content>", 1
	)


class TestVisualization(FrappeTestCase):
	def test_detect_cii_and_ubl(self):
		cii = (FIXTURES / "included-notes-bg-1-uncefact.xml").read_bytes()
		ubl = (FIXTURES / "maxRechnung_ubl.xml").read_bytes()
		self.assertEqual(detect_einvoice_format(cii), EInvoiceFormat.CII)
		self.assertEqual(detect_einvoice_format(ubl), EInvoiceFormat.UBL_INVOICE)

	def test_detect_cii_requires_root_and_namespace(self):
		# Root alone must not be treated as CII (empty docs would pass EN 16931).
		self.assertIsNone(detect_einvoice_format(b"<CrossIndustryInvoice/>"))
		self.assertIsNone(detect_einvoice_format(b'<CrossIndustryInvoice xmlns="urn:example:not-cii"/>'))
		self.assertIsNone(
			detect_einvoice_format(
				b'<Other xmlns="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"/>'
			)
		)
		self.assertEqual(
			detect_einvoice_format(
				b'<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"/>'
			),
			EInvoiceFormat.CII,
		)

	def test_detect_malformed_xml_returns_none(self):
		self.assertIsNone(detect_einvoice_format(b"not xml <<<"))
		self.assertIsNone(detect_einvoice_format("<root>unclosed"))

	def test_render_cii_html(self):
		xml = (FIXTURES / "included-notes-bg-1-uncefact.xml").read_text()
		html = render_einvoice_html(xml, lang="en")
		self.assertIn("<html", html)
		self.assertIn('lang="en"', html)
		self.assertIn("XRechnung", html)
		self.assertIn("eu-einvoice-viewer-override", html)
		self.assertIn("Content-Security-Policy", html)

	def test_language_switch_keeps_the_compiled_stylesheets(self):
		xml = (FIXTURES / "included-notes-bg-1-uncefact.xml").read_text()
		for lang in ("en", "de", "en"):
			self.assertIn(f'lang="{lang}"', render_einvoice_html(xml, lang=lang))

		html_stylesheets = [
			key for key in saxon_runtime._executables if key[0].endswith("xrechnung-html.xsl")
		]
		self.assertEqual(len(html_stylesheets), 2)

	def test_render_ubl_html(self):
		xml = (FIXTURES / "maxRechnung_ubl.xml").read_text()
		html = render_einvoice_html(xml, lang="de")
		self.assertIn("<html", html)
		self.assertIn("XRechnung", html)

	def test_render_keeps_tab_onclick_handlers(self):
		xml = (FIXTURES / "included-notes-bg-1-uncefact.xml").read_text()
		html = render_einvoice_html(xml, lang="en")
		self.assertIn('id="menueDetails"', html)
		self.assertRegex(html, r'id="menueDetails"[^>]*onclick="show\(this\);?"')
		self.assertRegex(html, r'id="menueAnlagen"[^>]*onclick="show\(this\);?"')

	def test_render_preserves_invoice_text_that_looks_like_attributes(self):
		"""Regression: regex sanitiser used to rewrite note text such as src='x'."""
		xml = (FIXTURES / "included-notes-bg-1-uncefact.xml").read_text()
		xml = xml.replace(
			"<ram:Content>Bemerkung 1</ram:Content>",
			"<ram:Content>Lieferung online=ja, Tarif only=5 src='x'</ram:Content>",
			1,
		)
		html = render_einvoice_html(xml, lang="en")
		self.assertIn("Lieferung online=ja, Tarif only=5 src='x'", html)
		self.assertIn("Content-Security-Policy", html)

	def _local_file_uri(self, marker: str) -> str:
		"""file:// URI of a temporary file that an XXE entity could read."""
		directory = tempfile.TemporaryDirectory()
		self.addCleanup(directory.cleanup)
		path = Path(directory.name) / "local.txt"
		path.write_text(marker)
		return path.resolve().as_uri()

	def test_xxe_file_entity_rejected_by_saxon(self):
		"""Regression: DOCTYPE XXE must be rejected via Saxon DISALLOW_DOCTYPE."""
		marker = "xxe-marker-4f1c9a"
		poisoned = _cii_with_xxe_note(self._local_file_uri(marker))

		# Without DISALLOW_DOCTYPE, Saxon still expands (documents engine behaviour).
		with PySaxonProcessor(license=False) as proc:
			raw = proc.parse_xml(xml_text=poisoned)
			self.assertIn(marker, raw.to_string())

		with self.assertRaises(UnsafeXMLError):
			render_einvoice_html(poisoned, lang="en")

	def test_xxe_file_entity_rejected_in_transform(self):
		poisoned = _cii_with_xxe_note(self._local_file_uri("xxe-marker-4f1c9a"))
		with self.assertRaises(UnsafeXMLError):
			transform_xml(poisoned, "cii-xr.xsl")

	def test_render_rejects_harmless_doctype(self):
		base = (FIXTURES / "included-notes-bg-1-uncefact.xml").read_text()
		decl_end = base.find("?>")
		with_doctype = base[: decl_end + 2] + "\n<!DOCTYPE CrossIndustryInvoice>\n" + base[decl_end + 2 :]
		with self.assertRaises(UnsafeXMLError):
			render_einvoice_html(with_doctype, lang="en")

	def test_ssrf_doctype_system_uri_rejected(self):
		"""Network SYSTEM entities must never reach a DOCTYPE-enabled parse."""
		poisoned = _cii_with_xxe_note("http://127.0.0.1:9/should-not-connect")
		with self.assertRaises(UnsafeXMLError):
			render_einvoice_html(poisoned, lang="en")

	def test_oversized_xml_is_rejected_by_the_viewer(self):
		xml = (FIXTURES / "included-notes-bg-1-uncefact.xml").read_text()
		comment = "<!-- padding -->"
		oversized = xml + comment * (MAX_XML_LENGTH // len(comment) + 1)
		with self.assertRaises(XMLTooLargeError):
			render_einvoice_html(oversized, lang="en")

	def test_render_decodes_iso_8859_1_bytes(self):
		"""Regression: raw File bytes may be ISO-8859-1; UTF-8 decode must not run first."""
		payload = (
			b'<?xml version="1.0" encoding="ISO-8859-1"?>'
			b'<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100">'
			b"<rsm:ExchangedDocument>"
			b'<ram:ID xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100">'
			b"\xe4"
			b"</ram:ID></rsm:ExchangedDocument></rsm:CrossIndustryInvoice>"
		)
		self.assertIn("\xe4", decode_xml_bytes(payload))
		try:
			render_einvoice_html(payload, lang="en")
		except UnicodeDecodeError:
			self.fail("ISO-8859-1 invoice bytes must not be decoded as UTF-8")
		except Exception:
			# Incomplete CII may fail XSLT; the bug under test is the decode step only.
			pass

	def test_render_utf16_cii_fixture(self):
		"""Detect format on original bytes before decode (UTF-16 declaration stays intact)."""
		text = (FIXTURES / "included-notes-bg-1-uncefact.xml").read_text(encoding="utf-8")
		text = text.replace('encoding="UTF-8"', 'encoding="UTF-16"', 1)
		payload = text.encode("utf-16")  # BOM + UTF-16 code units
		self.assertEqual(detect_einvoice_format(payload), EInvoiceFormat.CII)
		html = render_einvoice_html(payload, lang="en")
		self.assertIn("<html", html)
		self.assertIn("XRechnung", html)
