"""after_migrate (Fortuna Impex only): tell the applicant's HOD + Accounts when an Employee
Advance is submitted, instead of the whole "HR Manager" role.

Background (Dec 2026): the "Employee Advance Submitted" notification had its recipient set to
Receiver by Role = "HR Manager", so every user holding that role was e-mailed on every advance
(the role was being used as a mailing list). Fortuna wants only the applicant's HOD and Accounts
to hear about it.

The HOD's address is not on the Employee Advance, so two read-only fetch fields carry it there
(configuration, no run-time code):

    Employee.custom_hod_email          <- reports_to.company_email   (the manager's e-mail)
    Employee Advance.custom_hod_email  <- employee.custom_hod_email  (onto the advance)

The notification then sends to Employee Advance.custom_hod_email, with Accounts on CC.

Wired from setup/fortuna_impex.py (STEPS), so it runs on Fortuna Impex sites only and is rolled
back + logged on error like every other step. Each step is idempotent; the two "once" steps use a
frappe default flag, so a later Desk edit is never overwritten.

TO CONFIRM: a separate "approver" was also asked for, but Employee Advance has no approver field
or workflow, so only the HOD is targeted for now. When Fortuna says where the approver is stored,
add it as another recipient here.

Tests: sas_fortuna/tests/test_employee_advance_notify.py
"""

import frappe

NOTIFICATION = "Employee Advance Submitted"
HOD_EMAIL_FIELD = "custom_hod_email"
ACCOUNTS_CC = "accounts@fortunaindia.com"

NOTIFY_FLAG = "sas_fortuna_fortuna_impex_advance_notify_v1"
BACKFILL_FLAG = "sas_fortuna_fortuna_impex_hod_email_backfill_v1"

# The two read-only fetch fields that carry the HOD's e-mail onto the advance.
HOD_EMAIL_FIELDS = {
	"Employee": [
		{
			"fieldname": HOD_EMAIL_FIELD,
			"label": "HOD Email",
			"fieldtype": "Data",
			"options": "Email",
			"fetch_from": "reports_to.company_email",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "reports_to",
			"description": "Reporting manager's company e-mail, used to notify the HOD.",
		}
	],
	"Employee Advance": [
		{
			"fieldname": HOD_EMAIL_FIELD,
			"label": "HOD Email",
			"fieldtype": "Data",
			"options": "Email",
			"fetch_from": "employee.custom_hod_email",
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "employee",
			"description": "The applicant's HOD e-mail; filled from the Employee.",
		}
	],
}

# Used only when the notification has to be created from scratch (a brand-new site). On Fortuna's
# existing sites the notification is already there, so only its recipient is corrected.
MESSAGE = (
	"<p>Dear HOD,</p>"
	"<p>An Employee Advance has been submitted and needs your attention.</p>"
	"<p><b>Advance:</b> {{ doc.name }}<br>"
	"<b>Employee:</b> {{ doc.employee_name }}<br>"
	"<b>Amount:</b> {{ doc.get_formatted('advance_amount') }}<br>"
	"<b>Purpose:</b> {{ doc.purpose }}</p>"
	"<p>Regards,<br>Fortuna ERP</p>"
)


def _flag_set(key):
	"""A once-per-site flag, read from the table (not the defaults cache) so a second call in the
	same migrate sees the first."""
	return frappe.db.get_value("DefaultValue", {"parent": "__default", "defkey": key}, "defvalue")


def ensure_hod_email_fields():
	"""Create the two read-only fetch fields, only where they are missing."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	to_make = {
		dt: fields
		for dt, fields in HOD_EMAIL_FIELDS.items()
		if frappe.db.exists("DocType", dt)
		and not frappe.db.exists("Custom Field", {"dt": dt, "fieldname": HOD_EMAIL_FIELD})
	}
	if not to_make:
		return []
	create_custom_fields(to_make, update=False)
	return [f"{dt}: HOD Email field" for dt in to_make]


def backfill_hod_email():
	"""Once per site: fill Employee.custom_hod_email for staff who already report to a manager.
	fetch_from only fills on save, so rows that existed before the field need this one pass; new or
	edited employees fill themselves."""
	if not frappe.db.exists("DocType", "Employee") or _flag_set(BACKFILL_FLAG):
		return []
	if not frappe.db.exists("Custom Field", {"dt": "Employee", "fieldname": HOD_EMAIL_FIELD}):
		return []  # field not in yet; next migrate
	filled = 0
	for row in frappe.get_all(
		"Employee", filters={"reports_to": ["is", "set"]}, fields=["name", "reports_to"]
	):
		email = frappe.db.get_value("Employee", row.reports_to, "company_email")
		if email and frappe.db.get_value("Employee", row.name, HOD_EMAIL_FIELD) != email:
			frappe.db.set_value("Employee", row.name, HOD_EMAIL_FIELD, email, update_modified=False)
			filled += 1
	frappe.db.set_default(BACKFILL_FLAG, "1")
	return [f"Employee: HOD Email filled on {filled} record(s)"] if filled else []


def ensure_advance_notification():
	"""Point "Employee Advance Submitted" at the applicant's HOD (+ Accounts on CC), not the whole
	HR Manager role. Runs once; any later Desk edit to the notification is left alone."""
	if _flag_set(NOTIFY_FLAG) or not frappe.db.exists("DocType", "Employee Advance"):
		return []
	if not frappe.db.exists("Custom Field", {"dt": "Employee Advance", "fieldname": HOD_EMAIL_FIELD}):
		return []  # the recipient field must exist first; next migrate
	recipient = {"receiver_by_document_field": HOD_EMAIL_FIELD, "cc": ACCOUNTS_CC}
	done = []
	if frappe.db.exists("Notification", NOTIFICATION):
		doc = frappe.get_doc("Notification", NOTIFICATION)
		if any(r.receiver_by_document_field == HOD_EMAIL_FIELD for r in doc.recipients):
			frappe.db.set_default(NOTIFY_FLAG, "1")  # already correct (maybe we set it before)
			return []
		doc.set("recipients", [recipient])
		doc.save(ignore_permissions=True)
		done.append(f"Notification {NOTIFICATION}: recipient -> HOD, CC {ACCOUNTS_CC}")
	else:
		frappe.get_doc(
			{
				"doctype": "Notification",
				"name": NOTIFICATION,
				"subject": "Employee Advance Submitted - {{ doc.name }}",
				"document_type": "Employee Advance",
				"event": "Submit",
				"channel": "Email",
				"enabled": 1,
				"is_standard": 0,
				"message": MESSAGE,
				"recipients": [recipient],
			}
		).insert(ignore_permissions=True)
		done.append(f"Notification {NOTIFICATION}: created (HOD, CC {ACCOUNTS_CC})")
	frappe.db.set_default(NOTIFY_FLAG, "1")
	return done


# Registered into setup/fortuna_impex.py STEPS; order matters (fields -> backfill -> notification).
STEPS = (ensure_hod_email_fields, backfill_hod_email, ensure_advance_notification)
