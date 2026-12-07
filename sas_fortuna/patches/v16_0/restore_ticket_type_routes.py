"""Put the ticket types back in Fortuna Support Settings > Team Routing.

The first remove_job_location patch deleted every routing row that named a location. On sites
where all rows did, the table was left empty, so the New Ticket form offered no Ticket Type.
This adds the default rows again when the table is empty. Safe to re-run.
"""

import frappe


def execute():
	from sas_fortuna.setup.ticketing import TEAM_ROUTES, _insert_route, _routes

	if not frappe.db.table_exists("Fortuna Team Route") or _routes():
		return
	for idx, (ticket_type, team) in enumerate(TEAM_ROUTES.items(), 1):
		if frappe.db.exists("HD Ticket Type", ticket_type):
			_insert_route(ticket_type, team, idx)
	frappe.clear_document_cache("Fortuna Support Settings", "Fortuna Support Settings")
