frappe.provide("eu_einvoice");

eu_einvoice.viewer = {
	/**
	 * Open a Dialog with the KoSIT HTML visualization of an e-invoice.
	 *
	 * @param {Object} opts
	 * @param {string} [opts.doctype]
	 * @param {string} [opts.name]
	 * @param {string} [opts.file_name] File document name
	 */
	open: function (opts) {
		const method = opts.file_name
			? "eu_einvoice.european_e_invoice.viewer.render_from_file"
			: "eu_einvoice.european_e_invoice.viewer.render_from_document";
		const args = opts.file_name
			? { file_name: opts.file_name }
			: { doctype: opts.doctype, name: opts.name };

		frappe.call({
			method: method,
			args: args,
			freeze: true,
			freeze_message: __("Rendering e-invoice…"),
			callback: (r) => {
				if (!r.message) {
					return;
				}
				eu_einvoice.viewer._show_dialog(r.message.html, r.message.protocol);
			},
		});
	},

	_show_dialog: function (html, protocol) {
		const dialog = new frappe.ui.Dialog({
			title: __("E-Invoice Viewer"),
			size: "extra-large",
		});
		// Drop the iframe (it holds the full HTML) once the dialog is closed.
		dialog.on("hidden", () => dialog.$wrapper.remove());
		if (protocol) {
			dialog.set_primary_action(__("Open Protocol"), () => {
				dialog.hide();
				frappe.set_route("Form", "E Invoice Protocol", protocol);
			});
		}
		const iframe = document.createElement("iframe");
		// No allow-same-origin: srcdoc would share Desk origin and enable parent XSS.
		// allow-scripts: KoSIT tab UI. allow-downloads: embedded attachment save.
		// allow-popups (+ escape): KoSIT External_document_location uses target="_blank";
		// without this, supporting-document links do nothing. Escape so the new tab is a
		// normal browser window (inherited sandbox would break external pages).
		iframe.setAttribute(
			"sandbox",
			"allow-scripts allow-downloads allow-popups allow-popups-to-escape-sandbox"
		);
		iframe.setAttribute("referrerpolicy", "no-referrer");
		iframe.style.width = "100%";
		iframe.style.height = "70vh";
		iframe.style.border = "0";
		dialog.$body.empty().append(iframe);
		dialog.show();
		iframe.srcdoc = html;
	},

	/**
	 * DocTypes that may show View e-Invoice on sidebar / Attach fields.
	 */
	_viewer_attachment_doctypes: function () {
		return frappe.boot?.eu_einvoice?.viewer_attachment_doctypes || [];
	},

	_should_decorate: function (frm) {
		if (!frm || frm.is_new() || !frm.$wrapper || !frm.doctype) {
			return false;
		}
		return eu_einvoice.viewer._viewer_attachment_doctypes().includes(frm.doctype);
	},

	/**
	 * Add a viewer icon next to XML/PDF attachments.
	 * Gated via bootinfo (not every Desk form).
	 */
	decorate_form: function (frm) {
		if (!eu_einvoice.viewer._should_decorate(frm)) {
			return;
		}
		eu_einvoice.viewer._decorate_sidebar_attachments(frm);
		eu_einvoice.viewer._decorate_attach_fields(frm);
	},

	/**
	 * Results of the E Invoice Protocols of these files: {file_name: result}.
	 * A file without a protocol (or a user without permission) has no entry.
	 */
	_protocol_results: async function (frm, file_names) {
		const protocol_doctypes = frappe.boot?.eu_einvoice?.protocol_doctypes || [];
		if (!protocol_doctypes.includes(frm.doctype)) {
			return {};
		}
		return frappe.xcall("eu_einvoice.european_e_invoice.protocol.protocol_results", {
			file_names: file_names,
		});
	},

	_eye_button: function (file_name, result) {
		// span (not <a>/<button>): sidebar pills are already <button> elements
		const label = frappe.utils.escape_html(__("View e-Invoice"));
		// The icon has the color of the protocol result. No protocol: no color.
		const status_class =
			{
				Valid: "is-valid",
				Invalid: "is-invalid",
				Unsupported: "is-unsupported",
				Error: "is-error",
			}[result] || "";
		const $btn =
			$(`<span class="eu-einvoice-view-btn ${status_class}" role="button" tabindex="0" title="${label}" aria-label="${label}">
			${frappe.utils.icon("eye", "sm")}
		</span>`);
		const open = (event) => {
			event.preventDefault();
			event.stopPropagation();
			eu_einvoice.viewer.open({ file_name });
		};
		$btn.on("click", open);
		$btn.on("keydown", (event) => {
			if (event.key === "Enter" || event.key === " ") {
				open(event);
			}
		});
		return $btn;
	},

	_decorate_sidebar_attachments: async function (frm) {
		const attachments = frm.get_docinfo()?.attachments || [];
		if (!attachments.length || !frm.attachments?.parent) {
			return;
		}

		frm.attachments.parent.find(".eu-einvoice-view-btn").remove();
		frm.attachments.parent.find(".eu-einvoice-has-viewer").removeClass("eu-einvoice-has-viewer");

		const docname = frm.doc.name;
		const file_names = attachments.map((row) => row.name).filter(Boolean);
		const viewable = await frappe.xcall("eu_einvoice.european_e_invoice.viewer.viewable_files", {
			identifiers: file_names,
			attached_to_doctype: frm.doctype,
			attached_to_name: docname,
		});
		if (!viewable?.length) {
			return;
		}
		const results = await eu_einvoice.viewer._protocol_results(frm, viewable);
		// The form can show another document by now
		if (frm.doc.name !== docname) {
			return;
		}

		attachments.forEach((attachment) => {
			if (!viewable.includes(attachment.name)) {
				return;
			}
			const $row = frm.attachments.parent
				.find(`.attachment-row a.attachment-icon[href$="/file/${attachment.name}"]`)
				.closest(".attachment-row");
			if (!$row.length || $row.find(".eu-einvoice-view-btn").length) {
				return;
			}
			// Sibling of the truncated label flex, immediately left of the remove (X) control
			$row.addClass("eu-einvoice-has-viewer");
			const $pill = $row.find(".data-pill");
			const $btn = eu_einvoice.viewer._eye_button(attachment.name, results[attachment.name]);
			const $remove = $pill.children(".remove-btn");
			if ($remove.length) {
				$remove.before($btn);
			} else {
				$pill.append($btn);
			}
		});
	},

	_decorate_attach_fields: async function (frm) {
		const attach_fields = (frm.meta?.fields || []).filter((df) =>
			["Attach", "Attach Image"].includes(df.fieldtype)
		);
		if (!attach_fields.length) {
			return;
		}

		const urls = [];
		attach_fields.forEach((df) => {
			const value = frm.doc[df.fieldname];
			if (value) {
				urls.push(value);
			}
			const $field = frm.$wrapper.find(`[data-fieldname="${df.fieldname}"]`);
			$field.find(".eu-einvoice-view-btn").remove();
			$field.find(".eu-einvoice-has-viewer").removeClass("eu-einvoice-has-viewer");
		});
		if (!urls.length) {
			return;
		}

		const docname = frm.doc.name;
		const file_names = await frappe.xcall("eu_einvoice.european_e_invoice.viewer.viewable_files", {
			identifiers: urls,
			attached_to_doctype: frm.doctype,
			attached_to_name: docname,
		});
		if (!file_names?.length) {
			return;
		}
		const results = await eu_einvoice.viewer._protocol_results(frm, file_names);
		// The form can show another document by now
		if (frm.doc.name !== docname) {
			return;
		}

		const url_to_name = {};
		(frm.get_docinfo()?.attachments || []).forEach((attachment) => {
			if (file_names.includes(attachment.name)) {
				url_to_name[attachment.file_url] = attachment.name;
			}
		});

		attach_fields.forEach((df) => {
			const value = frm.doc[df.fieldname];
			const file_name = url_to_name[value];
			if (!file_name) {
				return;
			}
			const field = frm.get_field(df.fieldname);
			// A read-only field hides its input and shows a plain link in the display area
			const is_read_only = $(field.input_area).hasClass("hide");
			const $link = is_read_only
				? $(field.disp_area).find("a")
				: field.$value?.find(".attached-file-link");
			if (!$link?.length || $link.siblings(".eu-einvoice-view-btn").length) {
				return;
			}
			$link.closest(".attached-file").addClass("eu-einvoice-has-viewer");
			$link.after(eu_einvoice.viewer._eye_button(file_name, results[file_name]));
		});
	},
};

$(document)
	.off("form-refresh.eu_einvoice")
	.on("form-refresh.eu_einvoice", (_event, frm) => {
		if (!eu_einvoice.viewer._should_decorate(frm)) {
			return;
		}
		frm.$wrapper.off("attachments_change.eu_einvoice").on("attachments_change.eu_einvoice", () => {
			eu_einvoice.viewer.decorate_form(frm);
		});
		eu_einvoice.viewer.decorate_form(frm);
	});
