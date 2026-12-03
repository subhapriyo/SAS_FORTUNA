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

function form(doc, { contacts = {}, isNew = false } = {}) {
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
		call: ({ args, callback, error }) => {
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
	return { frm, seen, pick, pickCustomer, pickAvailability, handlers };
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

test("a new ticket lets the agent pick the Customer and hides Job Location", () => {
	const { seen } = form({}, { isNew: true });
	assert.deepEqual(df(seen, "custom_erpnext_customer", "read_only"), [
		"custom_erpnext_customer",
		"read_only",
		0,
	]);
	assert.deepEqual(df(seen, "custom_job_location", "hidden"), [
		"custom_job_location",
		"hidden",
		1,
	]);
});

test("a saved ticket locks the Customer and shows Job Location in the sidebar", () => {
	const { seen } = form(); // isNew defaults to false
	assert.deepEqual(df(seen, "custom_erpnext_customer", "read_only"), [
		"custom_erpnext_customer",
		"read_only",
		1,
	]);
	assert.deepEqual(df(seen, "custom_job_location", "hidden"), [
		"custom_job_location",
		"hidden",
		0,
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
