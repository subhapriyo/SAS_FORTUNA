// HD Ticket in the DESK view (/desk/.../hd-ticket/<id>).
// The Helpdesk agent app (/helpdesk) is a separate Vue UI and does not run Desk scripts: its
// buttons and Resolution pop-up come from setup/data/fortuna_ticket_actions.js.
// Tests: public/js/tests/hd_ticket_form.test.js
// Wrapped in its own scope: Desk loads form scripts into one page, so names here must not clash.
(() => {
	// The finished statuses (category "Resolved" in Helpdesk): both need a resolution.
	const FINISHED = ["Resolved", "Closed"];
	const NEED_RESOLUTION = __("Please add a resolution message."); // same text as the server's
	const hasText = (html) => Boolean((html || "").replace(/<[^>]*>|&nbsp;/g, "").trim());

	const CONTACT_FIELDS = [
		"custom_contact_name",
		"custom_contact_mobile",
		"custom_contact_email",
	];

	// C1 (Ticket_new.docx): on the Desk form, picking the customer fills the caller's contact
	// from the customer's primary Contact (support/new_ticket.new_ticket_defaults). Clearing the
	// customer clears the three fields. The agent may still correct any of them.
	function fillContact(frm) {
		const customer = frm.doc.custom_erpnext_customer;
		if (!customer) {
			CONTACT_FIELDS.forEach((f) => frm.set_value(f, null));
			return;
		}
		frappe.call({
			method: "sas_fortuna.support.new_ticket.new_ticket_defaults",
			args: { customer },
			callback(r) {
				// Ignore a late answer for a customer the agent has since changed.
				if (!r || !r.message || frm.doc.custom_erpnext_customer !== customer) return;
				const c = r.message.contact || {};
				frm.set_value("custom_contact_name", c.custom_contact_name || null);
				frm.set_value("custom_contact_mobile", c.custom_contact_mobile || null);
				frm.set_value("custom_contact_email", c.custom_contact_email || null);
			},
			// A lookup failure (permissions, offline) must not throw an error pop-up: the agent
			// can still type the contact in. Leave whatever is already there.
			error() {},
		});
	}

	// C3: picking Resolved or Closed (from an open status) without a resolution opens a pop-up
	// with a required Resolution box. Save fills Resolution Details and saves the ticket with the
	// picked status (the server then adds it to the Resolution History). An empty box, or closing
	// the pop-up, shows the error and puts the status back. The server enforces the same rule.
	function askResolution(frm) {
		const before = frm._fortuna_saved_status; // the status the ticket was saved with
		const target = frm.doc.status; // Resolved or Closed
		const verb = target === "Closed" ? __("Close") : __("Resolve");
		let resolved = false;
		const dialog = new frappe.ui.Dialog({
			title: __("{0} ticket", [verb]),
			fields: [
				{
					fieldname: "resolution",
					fieldtype: "Small Text",
					label: __("Resolution"),
					description: __("Required: what was done for this ticket."),
				},
			],
			primary_action_label: __("Save & {0}", [verb]),
			primary_action() {
				const text = (dialog.get_value("resolution") || "").trim();
				if (!text) {
					frappe.show_alert({ message: NEED_RESOLUTION, indicator: "red" });
					return; // the pop-up stays open
				}
				const html = text
					.split("\n")
					.map((line) => `<p>${frappe.utils.escape_html(line)}</p>`)
					.join("");
				frm.doc.resolution_details = html;
				frm.set_value("resolution_details", html);
				frm.doc.status = target;
				resolved = true;
				dialog.hide();
				frm.save();
			},
			onhide() {
				if (resolved) return;
				frappe.show_alert({ message: NEED_RESOLUTION, indicator: "red" });
				frm.set_value("status", before);
			},
		});
		dialog.show();
	}

	const SERIAL_AVAILABLE = "custom_serial_available";
	const SERIAL_FIELDS = ["custom_serial_no", "custom_product_name"];
	const FALLBACK_FIELDS = [
		"custom_service_basis",
		"custom_manual_invoice_no",
		"custom_manual_invoice_date",
	];

	function syncSerialAvailability(frm) {
		if (!frm.doc[SERIAL_AVAILABLE]) {
			frm.doc[SERIAL_AVAILABLE] = "Yes";
			frm.set_value(SERIAL_AVAILABLE, "Yes");
		}

		const available = frm.doc[SERIAL_AVAILABLE] === "Yes";
		SERIAL_FIELDS.forEach((field) => frm.set_df_property(field, "hidden", available ? 0 : 1));
		FALLBACK_FIELDS.forEach((field) =>
			frm.set_df_property(field, "hidden", available ? 1 : 0),
		);
		frm.doc.custom_serial_not_available = available ? 0 : 1;

		if (available) {
			FALLBACK_FIELDS.forEach((field) =>
				frm.set_value(field, field === "custom_service_basis" ? "" : null),
			);
		} else {
			SERIAL_FIELDS.forEach((field) => frm.set_value(field, null));
		}
	}

	frappe.ui.form.on("HD Ticket", {
		// N4 / review #3: offer only the chosen customer's units -- sold through an invoice,
		// delivery or replacement (Serial No.customer) or brought forward as an opening / legacy
		// record (custom_sold_to) -- narrowed to the product model when one is set.
		setup(frm) {
			frm.set_query("custom_serial_no", () => ({
				query: "sas_fortuna.support.new_ticket.customer_units",
				filters: {
					customer: frm.doc.custom_erpnext_customer || undefined,
					item_code: frm.doc.custom_product_model || undefined,
				},
			}));
		},

		custom_erpnext_customer(frm) {
			frm.set_value("custom_serial_no", null); // a unit belongs to one customer
			fillContact(frm); // C1 (Ticket_new.docx): fill the caller's contact from the customer
		},

		custom_product_model(frm) {
			frm.set_value("custom_serial_no", null);
		},

		custom_serial_available(frm) {
			syncSerialAvailability(frm);
		},

		refresh(frm) {
			syncSerialAvailability(frm);
			frm._fortuna_saved_status = frm.doc.status; // for the Resolution pop-up's Cancel
			// N4 (Ticket_new.docx): the ERPNext Customer field is read-only on a saved ticket
			// (it comes from the unit or the sender), but pickable while the ticket is new so an
			// agent can start customer-first, like the Helpdesk portal New Ticket form.
			frm.set_df_property("custom_erpnext_customer", "read_only", frm.is_new() ? 0 : 1);
			// Ticket_new.docx: Job Location is nobody's choice when raising a ticket -- the server
			// sets it on save from the customer's Ship To address (support/hd_ticket.apply_job_location),
			// exactly as the Helpdesk portal New Ticket form does (it drops the field entirely). So the
			// field is hidden on a new ticket and shown on a saved one, where an agent may correct it.
			frm.set_df_property("custom_job_location", "hidden", frm.is_new() ? 1 : 0);
			// D1: open a new Repair Order pre-linked to this ticket.
			if (frm.is_new() || frm.doc.custom_repair_order) return;
			frm.add_custom_button(
				__("Repair Order"),
				() => {
					frappe.new_doc("Repair Order", { helpdesk_ticket: frm.doc.name });
				},
				__("Create"),
			);
		},

		status(frm) {
			// Only into a finished status from an open one: Resolved -> Closed asks nothing.
			const finishing =
				FINISHED.includes(frm.doc.status) && !FINISHED.includes(frm._fortuna_saved_status);
			if (finishing && !hasText(frm.doc.resolution_details)) askResolution(frm);
		},
	});
})();
