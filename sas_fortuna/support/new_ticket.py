"""Helpdesk's New Ticket form, server side: Customer first for agents, no Job Location.

What lives here
	get_template()          Helpdesk's template call, adjusted per viewer (hooks.py routes
	                        helpdesk...hd_ticket_template.api.get_one here)
	new_ticket_defaults()   what picking a Customer narrows: the units sold to them
	serial_product()        the Item Name shown once an agent picks a unit
	search_link()           Frappe's Link search; on Helpdesk pages a Customer gets a short line
	                        (group · mobile) instead of ERPNext's whole address
	job_location_for()      a customer's branch: Ship To (else Bill To) city/state, else Kolkata

How the pieces fit
	- Job Location is nobody's choice on this form. On save it comes from the customer's Ship
	  To address, else Bill To (support/hd_ticket.py apply_job_location), and the team's
	  Assignment Rule gives the ticket to an engineer at that branch
	  (overrides/assignment_rule.py). Agents can correct it on the ticket later.
	- The customer portal uses the same template; there the customer is known from the login,
	  so the Customer row is agents-only (setup/support_desk.py TICKET_FORM_FIELDS).
	- The page side is setup/data/fortuna_new_ticket_form.js.
"""

from urllib.parse import urlparse

import frappe
from frappe import _

from sas_fortuna.sas_fortuna.doctype.job_location.job_location import (
	default_location,
	location_for_customer,
)
from sas_fortuna.support.utils import is_helpdesk_agent

CUSTOMER_FIELD = "custom_erpnext_customer"
SERIAL_FIELD = "custom_serial_no"
ITEM_NAME_FIELD = "custom_product_name"  # labelled "Item Name"; the fieldname predates the label

# On the template for the agent's ticket sidebar, but never asked for when creating a ticket.
NOT_ON_NEW_FORM = {"custom_job_location"}

# The most units offered for one customer; a bigger customer is searched by serial instead.
MAX_SERIALS = 500


def _agents_only(message):
	"""Stop anyone who is not a Helpdesk agent: these calls can see any customer's data."""
	if not is_helpdesk_agent():
		frappe.throw(message, frappe.PermissionError)


# ---------------------------------------------------------------------------
# 1. The form: which fields, and how they behave for agents
# ---------------------------------------------------------------------------
@frappe.whitelist()
def get_template(name):
	"""Helpdesk's template for the New Ticket page, adjusted:

	everyone  no Job Location (set on save from the Ship To address)
	agents    the Customer row reads "Customer" (its field is labelled "ERPNext Customer"), and can
	          be picked: the field is read only on the ticket itself (it comes from the unit or
	          the sender), and Helpdesk 16.2 disables read-only fields on this page
	agents    Serial No is a searchable link. The portal's choice list (url_method) knows only
	          the logged-in customer, so for an agent it would be empty; the page narrows the
	          link to the customer the agent picks instead.
	agents    Item Name is shown, never typed in: the page fills it from the picked unit."""
	from helpdesk.helpdesk.doctype.hd_ticket_template.api import get_one

	template = get_one(name)
	template["fields"] = [f for f in template.get("fields") or [] if f.fieldname not in NOT_ON_NEW_FORM]
	if not is_helpdesk_agent():
		return template

	for field in template["fields"]:
		if field.fieldname == CUSTOMER_FIELD:
			field.label = _("Customer")
			field.read_only = 0  # this form only: the ticket's own field stays read only
		elif field.fieldname == SERIAL_FIELD:
			field.url_method = ""
		elif field.fieldname == ITEM_NAME_FIELD:
			field.disabled = 1
	return template


# ---------------------------------------------------------------------------
# 2. Picking a Customer, then a Serial No
# ---------------------------------------------------------------------------
@frappe.whitelist()
def new_ticket_defaults(customer):
	"""Called when an agent picks the Customer. Returns {"serials": [...], "contact": {...}}:

	serials  the units that belong to that customer, newest first -- matched on the standard
	         Serial No.customer (set when a unit goes out on a Sales Invoice, Delivery Note or
	         replacement) OR on custom_sold_to (opening / legacy records brought forward from
	         earlier years). Review #3.
	contact  the customer's primary Contact (name / mobile / e-mail) to prefill the caller's
	         contact on the form; empty when the customer has none. Ticket_new.docx C1.

	No customer means no units. A blank filter would otherwise match every unit not yet sold,
	i.e. stock that belongs to nobody's ticket."""
	_agents_only(_("Only support agents can look up a customer's details."))
	if not customer:
		return {"serials": [], "contact": {}}
	serials = frappe.get_all(
		"Serial No",
		or_filters={"custom_sold_to": customer, "customer": customer},
		pluck="name",
		order_by="creation desc",
		limit=MAX_SERIALS,
	)
	return {"serials": serials, "contact": customer_contact(customer)}


def customer_contact(customer):
	"""The customer's primary Contact as {custom_contact_name, custom_contact_mobile,
	custom_contact_email}, each part left out when blank; an empty dict when the customer has no
	primary Contact. The caller may still correct any of these on the form (Ticket_new.docx C1)."""
	name = customer and frappe.db.get_value("Customer", customer, "customer_primary_contact")
	if not name:
		return {}
	row = frappe.db.get_value(
		"Contact", name, ["first_name", "last_name", "mobile_no", "email_id"], as_dict=True
	)
	if not row:
		return {}
	full = " ".join(p for p in (row.first_name, row.last_name) if p)
	out = {}
	if full:
		out["custom_contact_name"] = full
	if row.mobile_no:
		out["custom_contact_mobile"] = row.mobile_no
	if row.email_id:
		out["custom_contact_email"] = row.email_id
	return out


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def customer_units(doctype, txt, searchfield, start, page_len, filters):
	"""Serial No link query for the Desk ticket form: only the chosen customer's units -- sold
	through a Sales Invoice, Delivery or replacement (Serial No.customer) or brought forward as an
	opening / legacy record (custom_sold_to) -- narrowed to the product model when one is set, and
	to what the agent has typed. Review #3. With no customer it keeps Desk's older behaviour (the
	model filter alone), so a unit can still be searched by model."""
	from frappe.utils import cint

	filters = filters or {}
	customer = filters.get("customer")
	item_code = filters.get("item_code")
	conds = [["name", "like", f"%{txt or ''}%"]]
	if item_code:
		conds.append(["item_code", "=", item_code])
	return frappe.get_all(
		"Serial No",
		filters=conds,
		or_filters=({"customer": customer, "custom_sold_to": customer} if customer else None),
		fields=["name", "item_name"],
		order_by="creation desc",
		limit_start=cint(start),
		limit_page_length=cint(page_len),
		as_list=True,
	)


@frappe.whitelist()
def serial_product(serial):
	"""The Item Name of a unit (its Item Code when the item has no name), None when there is no
	such unit. Agents only, like the searchable Serial No it goes with."""
	_agents_only(_("Only support agents can look up a unit."))
	if not serial:
		return None  # never let a blank name fall through to "any Serial No"
	row = frappe.db.get_value("Serial No", serial, ["item_name", "item_code"], as_dict=True)
	return (row.item_name or row.item_code) if row else None


# ---------------------------------------------------------------------------
# 3. The Customer dropdown: a short line under each name
# ---------------------------------------------------------------------------
# ERPNext's Customer search lists the whole primary address under each name (several lines,
# raw <br> tags, GSTIN): unreadable in Helpdesk's dropdown. On Helpdesk pages each customer
# gets one short line of basic information instead, like the Serial No dropdown:
# "Dealer · +91 93113 30707" (customer group, then mobile number). No address. Desk's own
# searches, and every other doctype, are passed through untouched.
# hooks.py: override_whitelisted_methods["frappe.desk.search.search_link"] (support/wiring.py).
HELPDESK_PATH = "/helpdesk"


@frappe.whitelist()
def search_link(*args, **kwargs):
	"""Frappe's Link-field search, with short Customer lines on Helpdesk pages.

	Arguments are handed to Frappe's search the way Frappe itself would (frappe.call keeps only
	the ones it accepts), so a new or extra request parameter never breaks Desk's searches."""
	from frappe.desk import search

	kwargs.pop("cmd", None)  # the request's own method name, not an argument
	results = frappe.call(search.search_link, *args, **kwargs)
	doctype = kwargs.get("doctype") or (args[0] if args else None)
	if doctype != "Customer" or not from_helpdesk_page():
		return results
	return [dict(row, description=customer_line(row.get("value"))) for row in results]


def from_helpdesk_page():
	"""True when the request comes from a Helpdesk page (/helpdesk/...), not from Desk."""
	try:
		referer = frappe.get_request_header("Referer") or ""
	except Exception:
		return False  # no web request (console, tests, background jobs)
	return urlparse(referer).path.startswith(HELPDESK_PATH)


def customer_line(customer):
	""" "<customer group> · <mobile>": the basics an agent needs to tell customers apart.
	Either part is left out when blank."""
	row = frappe.db.get_value("Customer", customer, ["customer_group", "mobile_no"], as_dict=True)
	if not row:
		return ""
	return " · ".join(p for p in (row.customer_group, row.mobile_no) if p)


# ---------------------------------------------------------------------------
# 4. Which branch serves the customer
# ---------------------------------------------------------------------------
def job_location_for(customer):
	"""The Job Location serving the customer's Ship To address (else Bill To): its city, else its
	state; the default location (Kolkata) when none does, or when there is no customer or address."""
	return (customer and location_for_customer(customer)) or default_location()
