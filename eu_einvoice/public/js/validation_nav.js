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
			prefix: match[1],
			doctype_slug: decodeURIComponent(parts[0]),
			name: decodeURIComponent(parts.slice(1).join("/")),
			scroll_to: url.hash ? decodeURIComponent(url.hash.slice(1)) : "",
			route: url.pathname,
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
	const panel = anchor.closest(".einvoice-validation-nav");
	if (panel) {
		const frm = $(panel).data("frm");
		if (frm && frm.doctype === "Sales Invoice") {
			return frm;
		}
	}
	return eu_einvoice.validation_nav._current_frm();
};

eu_einvoice.validation_nav._when_laid_out = function (el, fn, attempt) {
	attempt = attempt || 0;
	const rect = el && el.getBoundingClientRect && el.getBoundingClientRect();
	if (rect && rect.height > 1 && rect.width > 1) {
		fn();
		return;
	}
	if (attempt > 40) {
		fn();
		return;
	}
	setTimeout(() => eu_einvoice.validation_nav._when_laid_out(el, fn, attempt + 1), 50);
};

eu_einvoice.validation_nav.focus_field = function (frm, fieldname) {
	if (!fieldname || !frm || !frm.scroll_to_field) {
		return false;
	}
	const field = frm.get_field(fieldname);
	if (!field || !field.$wrapper || !field.$wrapper.length) {
		return false;
	}
	if (field.tab && !field.tab.is_active()) {
		field.tab.set_active();
	}
	if (field.section && field.section.is_collapsed && field.section.is_collapsed()) {
		field.section.collapse(false);
	}
	eu_einvoice.validation_nav._when_laid_out(field.$wrapper.get(0), () => {
		frm.scroll_to_field(fieldname, true);
	});
	return true;
};

eu_einvoice.validation_nav.after_dialog_closes = function (callback) {
	const open = frappe.msg_dialog && frappe.msg_dialog.$wrapper && frappe.msg_dialog.$wrapper.is(":visible");
	if (open) {
		frappe.hide_msgprint();
		setTimeout(callback, 450);
	} else {
		callback();
	}
};

eu_einvoice.validation_nav._frm_matches = function (frm, parsed) {
	return (
		frm &&
		parsed &&
		parsed.scroll_to &&
		frappe.router.slug(frm.doctype) === parsed.doctype_slug &&
		(frm.docname === parsed.name || parsed.current_form)
	);
};

eu_einvoice.validation_nav._is_same_doc = function (frm, parsed) {
	return (
		frm &&
		frm.docname &&
		frappe.router.slug(frm.doctype) === parsed.doctype_slug &&
		(frm.docname === parsed.name || parsed.current_form)
	);
};

eu_einvoice.validation_nav._focus_after_route = function (parsed, attempt) {
	attempt = attempt || 0;
	const target_frm = eu_einvoice.validation_nav._current_frm();
	if (eu_einvoice.validation_nav._frm_matches(target_frm, parsed)) {
		// Only stop when the field is actually focused; form may match before render.
		if (eu_einvoice.validation_nav.focus_field(target_frm, parsed.scroll_to)) {
			frappe.show_alert({
				message: __("Jumped to {0}", [__(parsed.scroll_to)]),
				indicator: "green",
			});
			return;
		}
	}
	if (attempt < 40) {
		setTimeout(() => eu_einvoice.validation_nav._focus_after_route(parsed, attempt + 1), 100);
	}
};

eu_einvoice.validation_nav._on_desk_link_click = function (e) {
	const anchor = e.target && e.target.closest && e.target.closest("a[href*='/app/'], a[href*='/desk/']");
	if (!eu_einvoice.validation_nav._is_hint_anchor(anchor)) {
		return;
	}
	if (!anchor.closest(".msgprint") && !anchor.closest(".einvoice-validation-nav")) {
		return;
	}

	// Let the browser open a new tab / window (same as Frappe's router click handler).
	if (e.ctrlKey || e.metaKey || e.shiftKey || (typeof e.button === "number" && e.button !== 0)) {
		return;
	}

	const parsed = eu_einvoice.validation_nav._parse_desk_href(anchor.getAttribute("href"));
	if (!parsed) {
		return;
	}

	e.preventDefault();
	e.stopPropagation();
	if (e.stopImmediatePropagation) {
		e.stopImmediatePropagation();
	}

	const frm = eu_einvoice.validation_nav._frm_for_panel(anchor);
	const same_doc = eu_einvoice.validation_nav._is_same_doc(frm, parsed);

	eu_einvoice.validation_nav.after_dialog_closes(() => {
		if (same_doc && parsed.scroll_to) {
			if (eu_einvoice.validation_nav.focus_field(frm, parsed.scroll_to)) {
				frappe.show_alert({
					message: __("Jumped to {0}", [__(parsed.scroll_to)]),
					indicator: "green",
				});
			}
			return;
		}

		// Version split (same JS for v15 + v16+):
		// - v15 form.js treats route_options.scroll_to as a data-* selector object
		//   and set_route does not put route_options into the query string → use #hash.
		// - v16+ treats scroll_to as a fieldname and serializes route_options into
		//   ?scroll_to=; combining that with route_hash yields path#hash?query (broken).
		if (parsed.scroll_to) {
			if (parsed.prefix === "desk") {
				frappe.route_options = { scroll_to: parsed.scroll_to };
			} else {
				frappe.route_hash = "#" + parsed.scroll_to;
			}
		}
		const maybe_promise = frappe.set_route(parsed.route);
		const after = () => {
			if (frappe.after_ajax) {
				frappe.after_ajax(() => eu_einvoice.validation_nav._focus_after_route(parsed, 0));
			} else {
				eu_einvoice.validation_nav._focus_after_route(parsed, 0);
			}
		};
		if (maybe_promise && typeof maybe_promise.then === "function") {
			maybe_promise.then(after);
		} else {
			setTimeout(after, 500);
		}
	});
};

eu_einvoice.validation_nav.bind_clicks = function () {
	if (eu_einvoice.validation_nav._bound) {
		return;
	}
	document.addEventListener("click", eu_einvoice.validation_nav._on_desk_link_click, true);
	eu_einvoice.validation_nav._bound = true;
};

eu_einvoice.validation_nav.enhance_field = function (frm, fieldname) {
	eu_einvoice.validation_nav.bind_clicks();

	const field = frm.get_field(fieldname);
	if (!field || !field.$wrapper) {
		return;
	}

	const text = frm.doc[fieldname] || "";
	const docname = frm.docname || "";
	// Include modified so a save that only changes link targets (Customer/Company/Address)
	// re-renders hrefs even when validation text is unchanged.
	const cache_key = "_einvoice_nav_" + fieldname;
	const cache_val = docname + "\n" + (frm.doc.modified || "") + "\n" + text;
	if (frm[cache_key] === cache_val && field.$wrapper.find(".einvoice-validation-nav").length) {
		return;
	}
	frm[cache_key] = cache_val;

	field.$wrapper.find(".einvoice-validation-nav").remove();
	if (!text) {
		return;
	}

	const request_docname = docname;
	const request_text = text;

	frappe.call({
		method: "eu_einvoice.business_term_hints.render_validation_html",
		args: {
			text,
			source_doctype: frm.doctype,
			source_name: frm.docname,
		},
		callback: (r) => {
			// Form is reused across documents; drop stale responses.
			if (
				!r.message ||
				frm.docname !== request_docname ||
				(frm.doc[fieldname] || "") !== request_text
			) {
				return;
			}
			const f = frm.get_field(fieldname);
			if (!f || !f.$wrapper) {
				return;
			}
			f.$wrapper.find(".einvoice-validation-nav").remove();
			const $panel = $(
				`<div class="einvoice-validation-nav border rounded p-2 mt-2" style="line-height: 1.7;"></div>`
			);
			$panel.data("frm", frm);
			$panel.html(r.message);
			f.$wrapper.append($panel);
			f.$wrapper.find(".control-value, textarea").css({
				maxHeight: "4.5em",
				overflow: "auto",
			});
		},
	});
};

$(function () {
	eu_einvoice.validation_nav.bind_clicks();
});
