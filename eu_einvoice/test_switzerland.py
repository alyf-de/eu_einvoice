from frappe.tests import IntegrationTestCase

from eu_einvoice.switzerland import is_valid_swiss_vat_id, normalize_swiss_vat_id


class TestSwitzerland(IntegrationTestCase):
	def test_validate_swiss_vat(self):
		self.assertTrue(is_valid_swiss_vat_id("CHE-116.281.710 MWST"))  # True (Nestlé)
		self.assertTrue(is_valid_swiss_vat_id("CHE-101.654.423 TVA"))  # True (Swisscom)
		self.assertFalse(is_valid_swiss_vat_id("CHE123456789"))  # False (Invalid checksum)

	def test_validate_swiss_vat_suffixes(self):
		self.assertTrue(is_valid_swiss_vat_id("CHE-116.281.710 IVA"))
		self.assertTrue(is_valid_swiss_vat_id("che116281710mwst"))
		self.assertTrue(is_valid_swiss_vat_id("CHE116281710"))

	def test_reject_extra_characters(self):
		# Valid UID followed by a stray digit or other characters must not pass
		self.assertFalse(is_valid_swiss_vat_id("CHE-116.281.7105"))
		self.assertFalse(is_valid_swiss_vat_id("CHE-116.281.710-1 MWST"))
		self.assertFalse(is_valid_swiss_vat_id("CHE116281710XYZ"))

	def test_normalize_swiss_vat_id(self):
		self.assertEqual(normalize_swiss_vat_id("CHE-116.281.710 MWST"), "CHE116281710")
		self.assertEqual(normalize_swiss_vat_id("CHE-101.654.423 TVA"), "CHE101654423")
		self.assertEqual(normalize_swiss_vat_id("CHE-116.281.7105"), "CHE1162817105")

	def test_suffix_on_its_own_line(self):
		# Pasted from a letterhead: number and suffix on separate lines
		self.assertTrue(is_valid_swiss_vat_id("CHE-116.281.710\nMWST"))
		self.assertEqual(normalize_swiss_vat_id("CHE-116.281.710\nMWST"), "CHE116281710")

	def test_reject_non_ascii_digits(self):
		self.assertFalse(
			is_valid_swiss_vat_id("CHE-\u0661\u0661\u0666.\u0662\u0668\u0661.\u0667\u0661\u0660 MWST")
		)
