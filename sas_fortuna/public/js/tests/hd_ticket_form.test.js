// HD Ticket Desk form (public/js/hd_ticket.js): the Resolution pop-up on picking Resolved.
//   node --test apps/sas_fortuna/sas_fortuna/public/js/tests/*.test.js
// Frappe's form API is stood in for: frappe.ui.form.on collects the handlers, frappe.ui.Dialog
// records the pop-up, frm.set_value / frm.save are recorded.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const SOURCE = fs.readFileSync(path.join(__dirname, "..", "hd_ticket.js"), "utf8");
const NEED = /^Please add a resolution message\.$/; // the exact error text

// The Issue Subject choices per Ticket Type (ticket_subjects stand-in), "Others" last.
const SUBJECTS = { Hardware: ["Device not powering on", "Others"] };

function form(doc, { contacts = {}, isNew = false, meta = null } = {}) {
	const handlers = {};
	const seen = { dialogs: [], values: [], saved: 0, alerts: [], df: [] };
	class Dialog {
		constructor(options) {
			this.options = options;
			this.value = "";
			seen.dialogs.push(this);
		}
		show() {}
		hide() {
			if (this.options.onhide) this.options.onhide();
		}
		get_value() {
			return this.value;
		}
	}
	const frappe = {
		ui: { form: { on: (_dt, h) => Object.assign(handlers, h) }, Dialog },
		show_alert: (a) => seen.alerts.push(typeof a === "string" ? a : a.message),
		utils: { escape_html: (s) => s.replace(/</g, "&lt;").replace(/>/g, "&gt;") },
		// new_ticket_defaults stand-in: answers with the contact set up for this customer.
		// A customer mapped to "ERROR" makes the lookup fail, to exercise the error path.
		call: ({ method, args, callback, error }) => {
			if (method === "sas_fortuna.support.portal.ticket_subjects") {
				const message = SUBJECTS[args.ticket_type] || ["Others"];
				if (callback) callback({ message });
				return Promise.resolve({ message });
			}
			if (method === "frappe.client.get_single_value") {
				if (callback) callback({ message: "Open" }); // HD Settings default_ticket_status
				return Promise.resolve({ message: "Open" });
			}
			const answer = contacts[args.customer];
			if (answer === "ERROR") {
				if (error) error({ message: "denied" });
				return Promise.resolve(); // Frappe swallows it via the error handler; no unhandled reject
			}
			const contact = answer || {};
			if (callback) callback({ message: { contact } });
			return Promise.resolve({ message: { contact } });
		},
	};
	// __() like Frappe's: no translation here, but {0}, {1} filled from the list.
	const __ = (s, args = []) => s.replace(/\{(\d+)\}/g, (_m, i) => args[i]);
	new Function("frappe", "__", SOURCE)(frappe, __);
	const frm = {
		doc: { name: "0011", status: "Open", ...doc },
		meta,
		is_new: () => isNew,
		set_query: () => {},
		add_custom_button: () => {},
		set_df_property(field, prop, value) {
			seen.df.push([field, prop, value]);
		},
		set_value(field, value) {
			seen.values.push([field, value]);
			this.doc[field] = value;
			return Promise.resolve();
		},
		save() {
			seen.saved += 1;
			return Promise.resolve();
		},
	};
	handlers.refresh(frm); // remembers the saved status, sets the Customer field's read_only
	const pick = (status) => {
		frm.doc.status = status;
		handlers.status(frm);
		return seen.dialogs[seen.dialogs.length - 1];
	};
	const pickCustomer = (customer) => {
		frm.doc.custom_erpnext_customer = customer;
		handlers.custom_erpnext_customer(frm);
	};
	const pickAvailability = (value) => {
		frm.doc.custom_serial_available = value;
		if (handlers.custom_serial_available) handlers.custom_serial_available(frm);
	};
	// Desk runs a field's handler when its value changes, set_value included.
	const realSetValue = frm.set_value;
	frm.set_value = function (field, value) {
		const changed = this.doc[field] !== value;
		const out = realSetValue.call(this, field, value);
		if (changed && handlers[field] && field !== "status") handlers[field](this);
		return out;
	};
	const pickType = (value) => {
		frm.doc.ticket_type = value;
		handlers.ticket_type(frm);
	};
	const pickIssue = (value) => {
		frm.doc.custom_issue_subject = value;
		handlers.custom_issue_subject(frm);
	};
	return { frm, seen, pick, pickCustomer, pickAvailability, pickType, pickIssue, handlers };
}

test("picking Resolved without a resolution opens the pop-up", () => {
	const { seen, pick } = form();
	pick("Resolved");
	assert.equal(seen.dialogs.length, 1);
	const field = seen.dialogs[0].options.fields[0];
	assert.equal(field.fieldname, "resolution");
	assert.match(field.label, /Resolution/);
});

test("no pop-up for other statuses, or with a resolution already typed", () => {
	const { seen, pick } = form({ resolution_details: "<p>Reset the device</p>" });
	pick("Paused");
	pick("Resolved");
	assert.equal(seen.dialogs.length, 0);
});

test("Save with an empty box: error, pop-up stays, nothing saved", () => {
	const { seen, pick } = form();
	const dialog = pick("Resolved");
	dialog.value = "  ";
	dialog.options.primary_action();
	assert.match(seen.alerts[0], NEED);
	assert.equal(seen.saved, 0);
});

test("Save with a resolution: fills Resolution Details and saves as Resolved", () => {
	const { frm, seen, pick } = form();
	const dialog = pick("Resolved");
	dialog.value = "Replaced the <sensor>";
	dialog.options.primary_action();
	assert.match(frm.doc.resolution_details, /Replaced the &lt;sensor&gt;/);
	assert.equal(frm.doc.status, "Resolved");
	assert.equal(seen.saved, 1);
});

test("picking Closed without a resolution opens the pop-up too", () => {
	const { frm, seen, pick } = form();
	const dialog = pick("Closed");
	assert.equal(seen.dialogs.length, 1);
	dialog.value = "Customer confirmed.";
	dialog.options.primary_action();
	assert.equal(frm.doc.status, "Closed");
	assert.equal(seen.saved, 1);
});

test("Resolved -> Closed asks nothing (the ticket already has its resolution)", () => {
	const { seen, pick } = form({ status: "Resolved" });
	pick("Closed");
	assert.equal(seen.dialogs.length, 0);
});

test("Closed shows the same error text", () => {
	const { seen, pick } = form();
	pick("Closed").hide();
	assert.match(seen.alerts[0], NEED);
});

test("closing the pop-up without a resolution: error, status goes back", () => {
	const { frm, seen, pick } = form();
	pick("Resolved").hide();
	assert.equal(frm.doc.status, "Open");
	assert.match(seen.alerts[0], NEED);
});

// Ticket_new.docx: the Desk form behaves like the Helpdesk portal New Ticket.
const df = (seen, field, prop) => seen.df.filter((d) => d[0] === field && d[1] === prop).at(-1);

test("a new ticket lets the agent pick the Customer", () => {
	const { seen } = form({}, { isNew: true });
	assert.deepEqual(df(seen, "custom_erpnext_customer", "read_only"), [
		"custom_erpnext_customer",
		"read_only",
		0,
	]);
});

test("a saved ticket locks the Customer", () => {
	const { seen } = form(); // isNew defaults to false
	assert.deepEqual(df(seen, "custom_erpnext_customer", "read_only"), [
		"custom_erpnext_customer",
		"read_only",
		1,
	]);
});

test("picking the Customer fills the caller's contact from the customer's primary Contact", () => {
	const { frm, pickCustomer } = form(
		{},
		{
			isNew: true,
			contacts: {
				ACME: {
					custom_contact_name: "Asha Rao",
					custom_contact_mobile: "+91 90000 00001",
					custom_contact_email: "asha@acme.test",
				},
			},
		},
	);
	pickCustomer("ACME");
	assert.equal(frm.doc.custom_contact_name, "Asha Rao");
	assert.equal(frm.doc.custom_contact_mobile, "+91 90000 00001");
	assert.equal(frm.doc.custom_contact_email, "asha@acme.test");
	assert.equal(frm.doc.custom_serial_no, null); // the unit belongs to one customer
});

test("clearing the Customer clears the contact fields", () => {
	const { frm, pickCustomer } = form({}, { isNew: true });
	frm.doc.custom_contact_name = "Old Name";
	pickCustomer("");
	assert.equal(frm.doc.custom_contact_name, null);
	assert.equal(frm.doc.custom_contact_mobile, null);
	assert.equal(frm.doc.custom_contact_email, null);
});

test("a failed contact lookup leaves what's typed and raises no error popup", () => {
	const { frm, pickCustomer } = form({}, { isNew: true, contacts: { BAD: "ERROR" } });
	frm.doc.custom_contact_name = "Typed By Agent";
	pickCustomer("BAD"); // the lookup rejects; the handler must swallow it
	assert.equal(frm.doc.custom_contact_name, "Typed By Agent");
});

test("Serial Number Available defaults to Yes and switching paths is mutually exclusive", () => {
	const { frm, seen, pickAvailability } = form({
		custom_serial_available: "",
		custom_service_basis: "Paid Basis",
	});
	assert.equal(frm.doc.custom_serial_available, "Yes");
	assert.deepEqual(df(seen, "custom_serial_no", "hidden"), ["custom_serial_no", "hidden", 0]);
	assert.equal(frm.doc.custom_service_basis, "");

	pickAvailability("No");
	assert.equal(frm.doc.custom_serial_not_available, 1);
	assert.equal(frm.doc.custom_serial_no, null);
	assert.deepEqual(df(seen, "custom_service_basis", "hidden"), [
		"custom_service_basis",
		"hidden",
		0,
	]);

	pickAvailability("Yes");
	assert.equal(frm.doc.custom_serial_not_available, 0);
	assert.equal(frm.doc.custom_manual_invoice_no, null);
	assert.equal(frm.doc.custom_manual_invoice_date, null);
	assert.deepEqual(df(seen, "custom_serial_no", "hidden"), ["custom_serial_no", "hidden", 0]);
});

// The Desk New Ticket laid out like Helpdesk's New Ticket page (setup/support_desk.py
// DESK_TICKET_LAYOUT gives the order; the form script shows only those rows while new).
const TABS_META = {
	fields: [
		{ fieldname: "custom_product_tab", fieldtype: "Tab Break" },
		{ fieldname: "sla_tab", fieldtype: "Tab Break" },
		{ fieldname: "reference_tab", fieldtype: "Tab Break" },
	],
};
const SECTIONS = ["custom_nt_coverage", "custom_links_section", "subject_section", "sb_details"];

test("a new ticket shows only the Helpdesk rows: other sections and tabs are hidden", () => {
	const { seen } = form({}, { isNew: true, meta: TABS_META });
	for (const f of [...SECTIONS, "sla_tab", "reference_tab"]) {
		assert.deepEqual(df(seen, f, "hidden"), [f, "hidden", 1], f);
	}
	assert.equal(df(seen, "custom_product_tab", "hidden"), undefined); // the first tab stays
	assert.deepEqual(df(seen, "custom_erpnext_customer", "label"), [
		"custom_erpnext_customer",
		"label",
		"Customer",
	]);
	for (const f of ["ticket_type", "custom_issue_subject", "description"]) {
		assert.deepEqual(df(seen, f, "reqd"), [f, "reqd", 1], f);
	}
});

test("a saved ticket shows every section and tab again, nothing extra required", () => {
	const { seen } = form({}, { meta: TABS_META });
	for (const f of [...SECTIONS, "sla_tab", "reference_tab"]) {
		assert.deepEqual(df(seen, f, "hidden"), [f, "hidden", 0], f);
	}
	assert.deepEqual(df(seen, "custom_issue_subject", "reqd"), ["custom_issue_subject", "reqd", 0]);
	assert.deepEqual(df(seen, "subject", "hidden"), ["subject", "hidden", 0]); // Subject shows
});

test("a new ticket gets Helpdesk's default status, since Status is hidden but required", () => {
	const { frm } = form({ status: "" }, { isNew: true });
	assert.equal(frm.doc.status, "Open");
});

test("Issue Subject choices follow the Ticket Type, Others last", () => {
	const { seen, pickType } = form({}, { isNew: true });
	pickType("Hardware");
	assert.deepEqual(df(seen, "custom_issue_subject", "options"), [
		"custom_issue_subject",
		"options",
		"\nDevice not powering on\nOthers",
	]);
});

test("picking an Issue Subject fills Subject and keeps its box hidden", () => {
	const { frm, seen, pickType, pickIssue } = form({}, { isNew: true });
	assert.deepEqual(df(seen, "subject", "hidden"), ["subject", "hidden", 1]);
	pickType("Hardware");
	pickIssue("Device not powering on");
	assert.equal(frm.doc.subject, "Device not powering on");
	assert.deepEqual(df(seen, "subject", "hidden"), ["subject", "hidden", 1]);
});

test("Others empties Subject and shows it as 'Describe your issue'", () => {
	const { frm, seen, pickType, pickIssue } = form({}, { isNew: true });
	pickType("Hardware");
	pickIssue("Device not powering on");
	pickIssue("Others");
	assert.equal(frm.doc.subject, "");
	assert.deepEqual(df(seen, "subject", "hidden"), ["subject", "hidden", 0]);
	assert.deepEqual(df(seen, "subject", "label"), ["subject", "label", "Describe your issue"]);
});

test("changing the Ticket Type on a new ticket starts the subject again", () => {
	const { frm, pickType, pickIssue } = form({}, { isNew: true });
	pickType("Hardware");
	pickIssue("Device not powering on");
	pickType("Software");
	assert.equal(frm.doc.custom_issue_subject, "");
	assert.equal(frm.doc.subject, "");
});

test("a saved ticket keeps its subject when its Issue Subject is no longer listed", () => {
	const { seen } = form({ ticket_type: "Hardware", custom_issue_subject: "Old wording" });
	assert.deepEqual(df(seen, "custom_issue_subject", "options"), [
		"custom_issue_subject",
		"options",
		"\nOld wording\nDevice not powering on\nOthers",
	]);
});
