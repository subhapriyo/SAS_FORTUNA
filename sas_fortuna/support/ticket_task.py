"""Turn a Helpdesk ticket into an ERPNext Task, so time can be tracked (Fortuna review #7).

A "Create Task" action on the ticket makes an ERPNext Task and links it back on the ticket
(HD Ticket.custom_task). The engineer then logs service time against that Task with an ordinary
ERPNext Timesheet (Task > Create > Timesheet) -- no extra doctype, native reporting.
"""

import frappe
from frappe import _


@frappe.whitelist()
def create_task_from_ticket(ticket):
	"""Create (once) an ERPNext Task for this ticket and link it on the ticket.

	Returns the Task name. If the ticket already has a Task, that one is returned, so the button
	is safe to press twice."""
	frappe.has_permission("HD Ticket", "write", ticket, throw=True)
	doc = frappe.get_doc("HD Ticket", ticket)
	if doc.get("custom_task"):
		return doc.custom_task

	description = _("From Helpdesk ticket {0}.").format(doc.name)
	if doc.description:
		description += f"<br>{doc.description}"
	task = frappe.get_doc(
		{
			"doctype": "Task",
			"subject": doc.subject or _("Ticket {0}").format(doc.name),
			"description": description,
			"status": "Open",
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value("HD Ticket", doc.name, "custom_task", task.name)
	return task.name


def ticket_time_logged(ticket):
	"""Total hours logged against this ticket's Task across all Timesheets, for the reports.
	Zero when there is no Task yet or no time has been booked."""
	task = frappe.db.get_value("HD Ticket", ticket, "custom_task")
	if not task:
		return 0.0
	total = frappe.db.sql("select coalesce(sum(hours), 0) from `tabTimesheet Detail` where task = %s", task)
	return float(total[0][0]) if total else 0.0
