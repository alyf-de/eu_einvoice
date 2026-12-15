frappe.ui.form.on("Sales Invoice", {
	refresh: function (frm) {
		frm.trigger("add_einvoice_button");
		frm.trigger("render_einvoice_validation_nav");

		if (!frm.is_dirty() && !frm.doc.einvoice_is_correct && frm.doc.einvoice_profile) {
			frm.dashboard.set_headline_alert(__("Please note the validation errors of the e-invoice."));
		}
	},
	add_einvoice_button: function (frm) {
		if (frm.is_new() || !frm.doc.einvoice_profile) {
			return;
		}

		frm.page.add_menu_item(__("Download eInvoice"), () => {
			window.open(
				`/api/method/eu_einvoice.european_e_invoice.custom.sales_invoice.download_xrechnung?invoice_id=${encodeURIComponent(
					frm.doc.name
				)}`,
				"_blank"
			);
		});
	},
	render_einvoice_validation_nav: function (frm) {
		if (!(eu_einvoice && eu_einvoice.validation_nav)) {
			return;
		}
		if (eu_einvoice.validation_nav.enhance_field) {
			eu_einvoice.validation_nav.enhance_field(frm, "validation_errors");
			eu_einvoice.validation_nav.enhance_field(frm, "validation_warnings");
		}
		if (eu_einvoice.validation_nav.render_solutions) {
			eu_einvoice.validation_nav.render_solutions(frm);
		}
	},
});
