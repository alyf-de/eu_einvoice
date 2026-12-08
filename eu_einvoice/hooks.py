app_name = "eu_einvoice"
app_title = "European e-Invoice"
app_publisher = "ALYF GmbH"
app_description = "Create and import european e-invoices with ERPNext"
app_email = "hallo@alyf.de"
app_license = "gpl-3.0"

# Apps
# ------------------

required_apps = ["frappe/erpnext"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "eu_einvoice",
# 		"logo": "/assets/eu_einvoice/logo.png",
# 		"title": "European e-Invoice",
# 		"route": "/eu_einvoice",
# 		"has_permission": "eu_einvoice.api.permission.has_app_permission"
# 	}
# ]

develop_version = "17.x.x-develop"

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = "/assets/eu_einvoice/css/eu_einvoice.css"
app_include_js = [
	"/assets/eu_einvoice/js/utils.js",
	"/assets/eu_einvoice/js/queries.js",
	"/assets/eu_einvoice/js/viewer.js",
]

# Desk boot: DocTypes whose forms show the e-invoice viewer icon and the protocol result
extend_bootinfo = "eu_einvoice.boot.boot_session"

# include js, css files in header of web template
# web_include_css = "/assets/eu_einvoice/css/eu_einvoice.css"
# web_include_js = "/assets/eu_einvoice/js/eu_einvoice.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "eu_einvoice/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	"Purchase Order": "european_e_invoice/custom/purchase_order.js",
	"Sales Invoice": "european_e_invoice/custom/sales_invoice.js",
	"Company": "european_e_invoice/custom/company.js",
	"Customer": "european_e_invoice/custom/customer.js",
	"Supplier": "european_e_invoice/custom/supplier.js",
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "eu_einvoice/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
jinja = {
	"methods": [
		"eu_einvoice.jinja.get_einvoice_logo",
	],
}

# Installation
# ------------

# before_install = "eu_einvoice.install.before_install"
after_install = "eu_einvoice.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "eu_einvoice.uninstall.before_uninstall"
# after_uninstall = "eu_einvoice.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "eu_einvoice.utils.before_app_install"
# after_app_install = "eu_einvoice.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "eu_einvoice.utils.before_app_uninstall"
# after_app_uninstall = "eu_einvoice.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "eu_einvoice.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"File": {
		"after_insert": "eu_einvoice.european_e_invoice.viewer.set_is_einvoice",
		"on_update": "eu_einvoice.european_e_invoice.protocol.maybe_validate_protocol_on_attach",
		"on_trash": "eu_einvoice.european_e_invoice.protocol.delete_protocol_for_file",
	},
	# After Frappe's on_update "*" attach_files_to_document (owned orphans via db.set_value).
	# DocType-specific on_update runs before that wildcard, so use on_change instead.
	"E Invoice Import": {
		"on_change": "eu_einvoice.european_e_invoice.protocol.maybe_validate_protocol_on_parent_attach",
	},
	"Purchase Invoice": {
		"on_change": "eu_einvoice.european_e_invoice.protocol.maybe_validate_protocol_on_parent_attach",
	},
	"Sales Invoice": {
		"validate": "eu_einvoice.european_e_invoice.einvoice.validate_doc",
		"on_submit": "eu_einvoice.european_e_invoice.einvoice.attach_xml_on_submit",
	},
}

# E-invoice generator per doctype. Other apps can register their own doctypes here.
einvoice_generators = {
	"Sales Invoice": "eu_einvoice.european_e_invoice.custom.sales_invoice.SalesInvoiceGenerator",
}

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"eu_einvoice.tasks.all"
# 	],
# 	"daily": [
# 		"eu_einvoice.tasks.daily"
# 	],
# 	"hourly": [
# 		"eu_einvoice.tasks.hourly"
# 	],
# 	"weekly": [
# 		"eu_einvoice.tasks.weekly"
# 	],
# 	"monthly": [
# 		"eu_einvoice.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "eu_einvoice.install.before_tests"

# Overriding Methods
# ------------------------------
override_whitelisted_methods = {
	"frappe.utils.print_format.download_pdf": "eu_einvoice.european_e_invoice.einvoice.download_pdf",
}

# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "eu_einvoice.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# A Protocol's reference link must not block deletion of the invoice / import.
# Frappe deletes the attached Files with the document, and each File takes its
# protocol with it (delete_protocol_for_file).
ignore_links_on_delete = ["E Invoice Protocol"]

# Request Events
# ----------------
# before_request = ["eu_einvoice.utils.before_request"]
# after_request = ["eu_einvoice.utils.after_request"]

# Job Events
# ----------
# before_job = ["eu_einvoice.utils.before_job"]
# after_job = ["eu_einvoice.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"eu_einvoice.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
ignore_translatable_strings_from = ["frappe", "erpnext"]
