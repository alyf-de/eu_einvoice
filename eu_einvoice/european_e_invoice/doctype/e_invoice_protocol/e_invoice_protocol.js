// Copyright (c) 2026, ALYF GmbH and contributors
// For license information, please see license.txt

frappe.ui.form.on("E Invoice Protocol", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}

		if (frm.doc.file) {
			frm.add_custom_button(__("View e-Invoice"), () => {
				eu_einvoice.viewer.open({ file_name: frm.doc.file });
			});
		}

		if (frm.doc.result === "Error" && frm.doc.file) {
			frm.add_custom_button(__("Retry Validation"), () => {
				frappe.call({
					method: "eu_einvoice.european_e_invoice.protocol.retry_protocol_validation",
					args: { protocol_name: frm.doc.name },
					freeze: true,
					freeze_message: __("Queueing validation…"),
					callback: (r) => {
						if (!r.message) {
							return;
						}
						frappe.show_alert({
							message: __("Validation queued."),
							indicator: "blue",
						});
						frm.reload_doc();
					},
				});
			});
		}
	},
});
