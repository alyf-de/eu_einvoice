import unittest
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from eu_einvoice.european_e_invoice.error_solutions import (
	error_code_occurs_in,
	field_hints_html_for_errors,
	get_default_solutions,
	get_error_solutions,
	onload,
	seed_default_error_solutions,
	translate_solution,
)


class TestErrorCodeMatching(unittest.TestCase):
	def test_whole_token_match(self):
		text = "[BR-DE-15] Buyer reference missing."
		self.assertTrue(error_code_occurs_in("BR-DE-15", text))
		self.assertFalse(error_code_occurs_in("BR-DE-1", text))

	def test_fragment_match(self):
		text = '[BR-DE-15] Das Element "Buyer reference" (BT-10) muss übermittelt werden.'
		self.assertTrue(error_code_occurs_in("Buyer reference", text))

	def test_translate_solution_strips_quill_wrapper(self):
		raw = '<div class="ql-editor read-mode"><p>Set Buyer Reference</p></div>'
		with patch(
			"eu_einvoice.european_e_invoice.error_solutions._",
			side_effect=lambda s: "Leitweg-ID setzen" if s == "<p>Set Buyer Reference</p>" else s,
		):
			self.assertEqual(translate_solution(raw), "Leitweg-ID setzen")

	def test_default_solutions_have_unique_codes(self):
		defaults = get_default_solutions()
		codes = [row["error_code"] for row in defaults]
		self.assertEqual(len(codes), len(set(codes)))
		self.assertIn("BR-DE-15", codes)
		self.assertIn("BR-CO-26", codes)
		self.assertTrue(all(row["solution"] for row in defaults))


class TestErrorSolutionsIntegration(IntegrationTestCase):
	def tearDown(self):
		settings = frappe.get_single("E Invoice Settings")
		settings.set("e_invoice_error_solutions", [])
		settings.save()
		super().tearDown()

	def test_get_error_solutions_dedupes_identical_text(self):
		settings = frappe.get_single("E Invoice Settings")
		settings.set(
			"e_invoice_error_solutions",
			[
				{"error_code": "BR-DE-15", "solution": "<p>Set Buyer Reference</p>"},
				{"error_code": "BT-10", "solution": "<p>Set Buyer Reference</p>"},
				{"error_code": "BR-DE-1", "solution": "<p>Add payment means</p>"},
			],
		)
		settings.save()

		text = (
			'[BR-DE-15] Das Element "Buyer reference" (BT-10) muss übermittelt werden.\n'
			"[BR-DE-1] PAYMENT INSTRUCTIONS missing."
		)
		solutions = get_error_solutions(text)
		self.assertEqual(len(solutions), 2)
		combined = next(s for s in solutions if "Set Buyer Reference" in s["solution"])
		self.assertEqual(set(combined["error_codes"]), {"BR-DE-15", "BT-10"})
		self.assertIn("field_hints_html", combined)
		self.assertIn("buyer_reference", combined["field_hints_html"])

	def test_onload_sets_html_and_solutions(self):
		settings = frappe.get_single("E Invoice Settings")
		settings.append(
			"e_invoice_error_solutions",
			{"error_code": "BR-DE-15", "solution": "<p>Set Buyer Reference on the invoice</p>"},
		)
		settings.save()

		doc = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"name": "TEST-SINV-HINTS",
				"customer": "_Test Customer",
				"validation_errors": (
					'[BR-DE-15] Das Element "Buyer reference" (BT-10) muss übermittelt werden.'
				),
			}
		)
		# Avoid DB reads for a fake name: pass through onload with mocked link values.
		with patch(
			"eu_einvoice.european_e_invoice.error_solutions.link_values_from_doc",
			return_value={},
		):
			onload(doc)

		html = doc.get_onload("einvoice_validation_errors_html")
		self.assertIn("BT-10", html)
		self.assertIn("buyer_reference", html)
		solutions = doc.get_onload("e_invoice_error_solutions")
		self.assertEqual(len(solutions), 1)
		self.assertEqual(solutions[0]["error_codes"], ["BR-DE-15"])
		self.assertIn("buyer_reference", solutions[0]["field_hints_html"])
		self.assertIn("buyer_reference", doc.get_onload("einvoice_validation_field_hints_html"))

	def test_field_hints_html_for_errors_without_solution(self):
		html = field_hints_html_for_errors(
			"[BR-CO-26] Seller identifier (BT-29) is required.",
			source_doctype="Sales Invoice",
			source_name="TEST-SINV-HINTS",
			link_values={"customer": "_Test Customer"},
		)
		self.assertIn("BT-29", html)
		self.assertIn("supplier_numbers", html)

	def test_seed_default_error_solutions_is_idempotent(self):
		seed_default_error_solutions()
		settings = frappe.get_single("E Invoice Settings")
		codes_after_first = [row.error_code for row in settings.e_invoice_error_solutions]
		self.assertIn("BR-DE-15", codes_after_first)
		count_after_first = len(codes_after_first)

		self.assertEqual(seed_default_error_solutions(), 0)
		settings.reload()
		codes_after_second = [row.error_code for row in settings.e_invoice_error_solutions]
		self.assertEqual(len(codes_after_second), count_after_first)
		self.assertEqual(len(codes_after_second), len(set(codes_after_second)))

	def test_seed_preserves_custom_and_adds_missing(self):
		custom = "<p>Site-specific help for BR-DE-15</p>"
		settings = frappe.get_single("E Invoice Settings")
		settings.append(
			"e_invoice_error_solutions",
			{"error_code": "BR-DE-15", "solution": custom},
		)
		settings.save()

		added = seed_default_error_solutions()
		self.assertGreater(added, 0)

		settings.reload()
		by_code = {row.error_code: row.solution for row in settings.e_invoice_error_solutions}
		self.assertEqual(by_code["BR-DE-15"], custom)
		self.assertIn("BR-CO-26", by_code)
		self.assertEqual(len(by_code), len(get_default_solutions()))
