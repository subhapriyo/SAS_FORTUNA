"""Coordinator routing and external service providers (Fortuna review #6).

Three things the review asks for:
  * every new customer ticket is put in front of the Fortuna coordinator for triage, while the
    team's round-robin assignment still runs as a fallback so nothing is ever stuck;
  * a ticket can be handed to an outside dealer / service provider, modelled as a Supplier;
  * a Purchase Order can be raised to that Supplier, linked back to the ticket.

Wired from support/hd_ticket.after_insert (coordinator) and called from the ticket page
(assign_external / create_service_po).
"""

import frappe
from frappe import _


# ---------------------------------------------------------------------------
# Coordinator inbox (keep the team auto-assignment as a fallback)
# ---------------------------------------------------------------------------
def coordinator_users():
	"""The coordinator user(s) a new ticket is shown to: the User at the support mailbox address
	(amc@fortunaindia.com) when one exists, else active agents who hold the AMC Team role. Empty
	when none is found -- the team's assignment rule then stands on its own."""
	from sas_fortuna.support.ticket_emails import coordinator_email

	email = coordinator_email()
	if email and frappe.db.exists("User", email):
		return [email]
	with_role = frappe.get_all("Has Role", filters={"role": "AMC Team", "parenttype": "User"}, pluck="parent")
	return frappe.get_all(
		"HD Agent", filters={"is_active": 1, "name": ["in", with_role or [""]]}, pluck="name"
	)


def assign_to_coordinator(doc):
	"""Put a new customer ticket in the coordinator's inbox (a ToDo), for triage and reassignment.
	The team's round-robin assignment still runs, so the ticket is never stuck if the coordinator
	is away. Internal tickets with no customer are left alone."""
	if not (doc.get("customer") or doc.get("custom_erpnext_customer")):
		return
	users = coordinator_users()
	if not users:
		return
	from frappe.desk.form.assign_to import add

	try:
		add(
			{
				"assign_to": users,
				"doctype": "HD Ticket",
				"name": doc.name,
				"description": _("New ticket for coordinator review"),
			}
		)
	except Exception:
		# A duplicate assignment or a mail hiccup must never block the ticket.
		frappe.log_error(title=f"sas_fortuna: coordinator assignment for {doc.name} failed")


# ---------------------------------------------------------------------------
# External service provider (a Supplier) + Purchase Order
# ---------------------------------------------------------------------------
@frappe.whitelist()
def assign_external(ticket, supplier):
	"""Mark a ticket as handled by an external service provider (a Supplier)."""
	frappe.has_permission("HD Ticket", "write", ticket, throw=True)
	if not frappe.db.exists("Supplier", supplier):
		frappe.throw(_("Supplier {0} not found.").format(supplier))
	frappe.db.set_value(
		"HD Ticket", ticket, {"custom_external_support": 1, "custom_service_provider": supplier}
	)
	return supplier


@frappe.whitelist()
def create_service_po(ticket):
	"""Raise a draft Purchase Order to the ticket's external service provider, linked back to the
	ticket. Returns the PO name; if one was already raised, returns that one (press-twice safe)."""
	frappe.has_permission("HD Ticket", "write", ticket, throw=True)
	doc = frappe.get_doc("HD Ticket", ticket)
	if doc.get("custom_service_po"):
		return doc.custom_service_po

	supplier = doc.get("custom_service_provider")
	if not supplier:
		frappe.throw(_("Set the external service provider (Supplier) on the ticket first."))
	settings = frappe.get_cached_doc("Fortuna Support Settings")
	item_code = settings.get("service_charge_item")
	if not item_code:
		frappe.throw(_("Set a Service Charge Item in Fortuna Support Settings first."))

	today = frappe.utils.today()
	po = frappe.get_doc(
		{
			"doctype": "Purchase Order",
			"supplier": supplier,
			"company": settings.get("company") or frappe.defaults.get_user_default("Company"),
			"schedule_date": today,
			"custom_hd_ticket": doc.name,
			"items": [
				{
					"item_code": item_code,
					"qty": 1,
					"schedule_date": today,
					"description": _("External service for Helpdesk ticket {0}").format(doc.name),
				}
			],
		}
	)
	po.insert(ignore_permissions=True)  # draft: the buyer reviews rate / taxes before submitting
	frappe.db.set_value("HD Ticket", doc.name, "custom_service_po", po.name)
	return po.name
