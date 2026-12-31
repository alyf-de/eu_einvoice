from pathlib import Path

from lxml import objectify

from eu_einvoice.saxon import transform_to_string
from eu_einvoice.utils import EInvoiceProfile

SCHEMATRON_DIR = Path(__file__).parent

PROFILE_TO_XSL = {
	EInvoiceProfile.BASIC: "FACTUR-X_BASIC.xsl",
	EInvoiceProfile.EN16931: "EN16931-CII-validation-preprocessed.xsl",
	EInvoiceProfile.EXTENDED: "FACTUR-X_EXTENDED.xsl",
	EInvoiceProfile.XRECHNUNG: "XRechnung-CII-validation.xsl",
}


def get_validation_errors(xml_string: str, profile: EInvoiceProfile):
	return get_errors_from_stylesheet(xml_string, PROFILE_TO_XSL[profile])


def get_errors_from_stylesheet(xml_string: str, stylesheet: str):
	stylesheet_path = SCHEMATRON_DIR / stylesheet
	report = get_validation_report(xml_string, str(stylesheet_path))
	return extract_failed_asserts(report)


def extract_failed_asserts(xml: bytes) -> tuple[list[str], list[str]]:
	root = objectify.fromstring(xml)
	# Asserts with flag "warning" or "information" do not make the invoice invalid.
	failed_asserts = root.xpath(
		"//svrl:failed-assert[not(@flag = 'warning' or @flag = 'information')]/svrl:text",
		namespaces={"svrl": "http://purl.oclc.org/dsdl/svrl"},
	)
	warnings = root.xpath(
		"//svrl:failed-assert[@flag = 'warning' or @flag = 'information']/svrl:text"
		" | //svrl:successful-report/svrl:text",
		namespaces={"svrl": "http://purl.oclc.org/dsdl/svrl"},
	)
	errors = [failed_assert.text.strip() for failed_assert in failed_asserts if failed_assert.text]
	warnings = [warning.text.strip() for warning in warnings if warning.text]
	return errors, warnings


def get_validation_report(xml_string: str, stylesheet_file: str) -> bytes:
	# DOCTYPE / DTD rejected by shared Saxon DISALLOW_DOCTYPE (see eu_einvoice.saxon).
	return transform_to_string(xml_string, stylesheet_file).encode("utf-8")
