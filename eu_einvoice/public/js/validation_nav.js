/*! Close msgprint and handle e-invoice Desk hint links (/app on v15, /desk on v16+). */
frappe.provide("eu_einvoice.validation_nav");

eu_einvoice.validation_nav._parse_desk_href = function (href) {
	try {
		const url = new URL(href, window.location.origin);
		const match = url.pathname.match(/^\/(app|desk)\/(.+)$/);
		if (!match) {
			return null;
		}
		const parts = match[2].split("/").filter(Boolean);
		if (parts.length < 2) {
			return null;
		}
		return {
			doctype_slug: decodeURIComponent(parts[0]),
			name: decodeURIComponent(parts.slice(1).join("/")),
			scroll_to: url.hash ? decodeURIComponent(url.hash.slice(1)) : "",
			current_form: url.searchParams.get("einvoice_current") === "1",
		};
	} catch (e) {
		return null;
	}
};

eu_einvoice.validation_nav._is_hint_anchor = function (anchor) {
	if (!anchor) {
		return false;
	}
	if (anchor.classList && anchor.classList.contains("einvoice-field-nav")) {
		return true;
	}
	const href = anchor.getAttribute("href") || "";
	return href.includes("einvoice_hint=");
};

eu_einvoice.validation_nav._current_frm = function () {
	return frappe.container && frappe.container.page ? frappe.container.page.frm : null;
};

eu_einvoice.validation_nav._frm_for_panel = function (anchor) {
	const panel = anchor.closest(".einvoice-validation-nav, .einvoice-error-solutions");
	if (panel) {
		const frm = $(panel).data("frm");
		if (frm && frm.doctype === "Sales Invoice") {
			return frm;
		}
	}
	return eu_einvoice.validation_nav._current_frm();
};

eu_einvoice.validation_nav.focus_field = function (frm, fieldname) {
	if (!fieldname || !frm || !frm.scroll_to_field) {
		return false;
	}
	frm.scroll_to_field(fieldname);
	return true;
};

eu_einvoice.validation_nav._is_same_doc = function (frm, parsed) {
	return (
		frm &&
		frm.docname &&
		frappe.router.slug(frm.doctype) === parsed.doctype_slug &&
		(frm.docname === parsed.name || parsed.current_form)
	);
};

eu_einvoice.validation_nav._on_desk_link_click = function (e) {
	const anchor = e.target && e.target.closest && e.target.closest("a[href*='/app/'], a[href*='/desk/']");
	if (!eu_einvoice.validation_nav._is_hint_anchor(anchor)) {
		return;
	}
	if (
		!anchor.closest(".msgprint") &&
		!anchor.closest(".einvoice-validation-nav") &&
		!anchor.closest(".einvoice-error-solutions")
	) {
		return;
	}

	// Let the browser open a new tab / window.
	if (e.ctrlKey || e.metaKey || e.shiftKey || (typeof e.button === "number" && e.button !== 0)) {
		return;
	}

	const parsed = eu_einvoice.validation_nav._parse_desk_href(anchor.getAttribute("href"));
	if (!parsed) {
		return;
	}

	const frm = eu_einvoice.validation_nav._frm_for_panel(anchor);
	const same_doc = eu_einvoice.validation_nav._is_same_doc(frm, parsed);

	// Same document: close dialog and scroll. Other documents: plain link navigation
	// (scroll-to-field is optional; Desk may mangle #field?query).
	if (!(same_doc && parsed.scroll_to)) {
		if (frappe.msg_dialog && frappe.msg_dialog.$wrapper && frappe.msg_dialog.$wrapper.is(":visible")) {
			frappe.hide_msgprint();
		}
		return;
	}

	e.preventDefault();
	e.stopPropagation();
	if (e.stopImmediatePropagation) {
		e.stopImmediatePropagation();
	}

	if (frappe.msg_dialog && frappe.msg_dialog.$wrapper && frappe.msg_dialog.$wrapper.is(":visible")) {
		frappe.hide_msgprint();
	}
	eu_einvoice.validation_nav.focus_field(frm, parsed.scroll_to);
};

eu_einvoice.validation_nav.bind_clicks = function () {
	if (eu_einvoice.validation_nav._bound) {
		return;
	}
	document.addEventListener("click", eu_einvoice.validation_nav._on_desk_link_click, true);
	eu_einvoice.validation_nav._bound = true;
};

eu_einvoice.validation_nav._onload_html_key = function (fieldname) {
	if (fieldname === "validation_errors") {
		return "einvoice_validation_errors_html";
	}
	if (fieldname === "validation_warnings") {
		return "einvoice_validation_warnings_html";
	}
	return null;
};

eu_einvoice.validation_nav.enhance_field = function (frm, fieldname) {
	eu_einvoice.validation_nav.bind_clicks();

	const field = frm.get_field(fieldname);
	if (!field || !field.$wrapper) {
		return;
	}

	field.$wrapper.find(".einvoice-validation-nav").remove();

	const onload_key = eu_einvoice.validation_nav._onload_html_key(fieldname);
	const html =
		onload_key && frm.doc.__onload && frm.doc.__onload[onload_key] ? frm.doc.__onload[onload_key] : "";
	if (!html) {
		return;
	}

	const $panel = $(
		`<div class="einvoice-validation-nav border rounded p-2 mt-2" style="line-height: 1.7;"></div>`
	);
	$panel.data("frm", frm);
	$panel.html(html);
	field.$wrapper.append($panel);
	field.$wrapper.find(".control-value, textarea").css({
		maxHeight: "4.5em",
		overflow: "auto",
	});
};

eu_einvoice.validation_nav.render_solutions = function (frm) {
	const field = frm.get_field("validation_errors");
	if (!field || !field.$wrapper) {
		return;
	}

	field.$wrapper.find(".einvoice-error-solutions").remove();

	const error_lines = (frm.doc.validation_errors || "").split("\n").filter((line) => line.trim());
	if (!error_lines.length) {
		return;
	}

	const solutions =
		frm.doc.__onload && frm.doc.__onload.e_invoice_error_solutions
			? frm.doc.__onload.e_invoice_error_solutions
			: [];
	const all_hints =
		frm.doc.__onload && frm.doc.__onload.einvoice_validation_field_hints_html
			? frm.doc.__onload.einvoice_validation_field_hints_html
			: "";

	const items = solutions
		.map((row) => {
			const codes = (row.error_codes || []).map((code) => frappe.utils.escape_html(code)).join(", ");
			const body = frappe.dom.remove_script_and_style(row.solution || "");
			const hints = row.field_hints_html
				? `<div class="mt-2" style="line-height: 1.7;">${frappe.dom.remove_script_and_style(
						row.field_hints_html
				  )}</div>`
				: "";
			return `<li class="mb-2"><b>${codes}</b>:<div>${body}</div>${hints}</li>`;
		})
		.join("");
	const solutions_html = items ? `<ul class="mb-0 pl-4">${items}</ul>` : "";

	// When no configured solution matched, still show BT/BG field links in the box.
	const hints_html =
		!solutions.length && all_hints
			? `<div class="mt-2" style="line-height: 1.7;">${frappe.dom.remove_script_and_style(
					all_hints
			  )}</div>`
			: "";

	const github_link =
		'<a href="https://github.com/alyf-de/eu_einvoice" target="_blank" rel="noopener noreferrer">GitHub</a>';
	const follow_up_note = `<div class="mt-2 text-muted">${__(
		"Some of these errors might be follow-up errors of others. If you are unsure, fix the first error, save the invoice and check how the errors have changed. If an error is not listed, ask your system administrator to contribute to the project and extend the error library on {0}.",
		[github_link]
	)}</div>`;

	const $panel = $(`
		<div class="einvoice-error-solutions form-message blue mb-2">
			<div class="mb-2"><b>${__("How to fix the validation errors")}</b></div>
			${solutions_html}
			${hints_html}
			${follow_up_note}
		</div>
	`);
	$panel.data("frm", frm);
	field.$wrapper.prepend($panel);
};

$(function () {
	eu_einvoice.validation_nav.bind_clicks();
});
