"""Remove Job Location completely (Fortuna, 7 Dec 2026).

Tickets are no longer routed by branch: every new ticket is assigned to the coordinator
(amc@fortunaindia.com), who assigns the engineer by hand. So, once per site:

  - the Job Location field and its values on HD Ticket and HD Agent (Custom Field + column)
  - the Job Location column of Fortuna Support Settings > Team Routing, and its rows that
    named a location (the type's own row, without a location, stays)
  - the Job Location row on Helpdesk's ticket template
  - every Job Location record, its permissions and the DocType itself (table dropped)
  - the setup flags that seeded locations
  - the "Location" cell of the Service Call Report print format becomes "Team"

Runs after the model sync, so Fortuna Team Route no longer has the field. Safe to re-run.
Teams made per location earlier (e.g. Hardware Support - Kolkata) are kept: tickets may point
at them, and an admin can disable or delete them in Helpdesk.
"""

import frappe

DOCTYPE = "Job Location"
FIELD = "custom_job_location"
FLAGS = (
	"sas_fortuna_fortuna_impex_job_locations_v1",
	"sas_fortuna_fortuna_impex_job_location_backfill_v1",
	"sas_fortuna_fortuna_impex_staff_location_synced",
)
OLD_CELL = '<td class="ff-k">{{ _("Location") }}</td><td>{{ doc.custom_job_location or "-" }}</td>'
NEW_CELL = '<td class="ff-k">{{ _("Team") }}</td><td>{{ doc.agent_group or "-" }}</td>'


def execute():
	_team_routing()
	_template_rows()
	for doctype in ("HD Ticket", "HD Agent"):
		_drop_custom_field(doctype, FIELD)
	_print_formats()
	_doctype()
	for key in FLAGS:
		frappe.db.delete("DefaultValue", {"parent": "__default", "defkey": key})
	frappe.clear_cache()


def _team_routing():
	"""One row per ticket type stays (a row without a location first); then the column goes.
	The New Ticket form lists the ticket types from these rows, so none may be lost."""
	table = "Fortuna Team Route"
	if not frappe.db.table_exists(table) or not frappe.db.has_column(table, "job_location"):
		return
	seen = set()
	for name, ticket_type in frappe.db.sql(
		"select name, ticket_type from `tabFortuna Team Route`"
		" order by ifnull(job_location, '') != '', idx"
	):
		if ticket_type in seen:
			frappe.db.delete(table, name)
		else:
			seen.add(ticket_type)
	frappe.db.sql_ddl("alter table `tabFortuna Team Route` drop column `job_location`")
	frappe.clear_document_cache("Fortuna Support Settings", "Fortuna Support Settings")


def _template_rows():
	if frappe.db.table_exists("HD Ticket Template Field"):
		frappe.db.delete("HD Ticket Template Field", {"fieldname": FIELD})


def _drop_custom_field(doctype, fieldname):
	"""The Custom Field (with its property setters) and the column with its values."""
	for name in frappe.get_all("Custom Field", filters={"dt": doctype, "fieldname": fieldname}, pluck="name"):
		frappe.delete_doc("Custom Field", name, ignore_permissions=True, force=True)
	if frappe.db.table_exists(doctype) and frappe.db.has_column(doctype, fieldname):
		frappe.db.sql_ddl(f"alter table `tab{doctype}` drop column `{fieldname}`")
	frappe.clear_cache(doctype=doctype)


def _print_formats():
	for name in frappe.get_all("Print Format", filters={"html": ["like", "%custom_job_location%"]}, pluck="name"):
		html = frappe.db.get_value("Print Format", name, "html") or ""
		frappe.db.set_value("Print Format", name, "html", html.replace(OLD_CELL, NEW_CELL), update_modified=False)


def _doctype():
	"""Every record, its permissions and the DocType; the table is dropped."""
	frappe.db.delete("Custom DocPerm", {"parent": DOCTYPE})
	frappe.db.delete("Property Setter", {"doc_type": DOCTYPE})
	frappe.db.delete("Custom Field", {"dt": DOCTYPE})
	if frappe.db.exists("DocType", DOCTYPE):
		frappe.delete_doc("DocType", DOCTYPE, ignore_permissions=True, force=True, ignore_missing=True)
	frappe.db.sql_ddl(f"drop table if exists `tab{DOCTYPE}`")
