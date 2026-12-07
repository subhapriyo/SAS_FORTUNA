"""The customer's star rating of a finished ticket (Fortuna, 7 Dec 2026).

Once a ticket is Resolved or Closed, the customer who may see it gives 1-5 stars and an optional
comment, once. Shown at the end of both customer pages of a ticket:
  /tickets/<name>              sas_fortuna's portal page (www/ticket.html)
  /helpdesk/my-tickets/<name>  Helpdesk's customer page, through the HD Form Script
                               "Fortuna Ticket Rating" (setup/data/fortuna_ticket_rating.js)

Stored in Helpdesk's own fields, so agents see it where Helpdesk shows ratings (Home > Recent
feedback, the contact's feedback list, the customer page's sidebar): feedback_rating (stars / 5,
as Helpdesk's Rating field keeps it) and feedback_extra (the comment). It is also posted as an
internal comment on the ticket, so the agent sees it on the ticket page itself.

Helpdesk refuses customer edits to a closed ticket, so the rating is written here after its own
checks: who may rate (the same people who may open the ticket's customer page), that the ticket
is finished, and that it has not been rated yet (a rating is final, as in Helpdesk).
"""

import frappe
from frappe import _

MAX_STARS = 5
MAX_COMMENT = 2000


def is_finished(doc):
	"""Resolved or Closed: any status in Helpdesk's "Resolved" category."""
	status = doc.get("status")
	if not status:
		return False
	return frappe.get_cached_value("HD Ticket Status", status, "category") == "Resolved" or status in (
		"Resolved",
		"Closed",
	)


def stars_of(doc):
	"""The ticket's rating in stars (1-5), or None when it has none."""
	value = doc.get("feedback_rating")
	return round(float(value) * MAX_STARS) if value else None


def may_rate(doc, user=None):
	"""The customer side only: whoever may open this ticket's customer pages, not agents."""
	from sas_fortuna.support.utils import is_helpdesk_agent

	user = user or frappe.session.user
	if user == "Guest" or is_helpdesk_agent(user):
		return False
	from sas_fortuna.support.portal_tickets import ticket_filters

	own = ticket_filters(user)
	if own and all(doc.get(field) == value for field, value in own.items()):
		return True
	from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import has_permission as helpdesk_can_open

	return bool(helpdesk_can_open(doc, user=user))


def state(doc):
	"""What the customer pages show: {"can_rate", "stars", "comment"}."""
	stars = stars_of(doc)
	return frappe._dict(
		can_rate=bool(is_finished(doc) and not stars and may_rate(doc)),
		stars=stars,
		comment=doc.get("feedback_extra") or "",
	)


@frappe.whitelist()
def rating_state(ticket):
	"""For Helpdesk's customer page: may this user rate the ticket, and its rating if any.
	Never an error (the page would show one to an agent looking at it): someone who may not rate
	gets can_rate False, and the rating only when they may read the ticket."""
	nothing = frappe._dict(can_rate=False, stars=None, comment="")
	if not ticket or not frappe.db.exists("HD Ticket", ticket):
		return nothing
	doc = frappe.get_doc("HD Ticket", ticket)
	if may_rate(doc):
		return state(doc)
	if frappe.has_permission("HD Ticket", "read", doc=doc):
		return frappe._dict(state(doc), can_rate=False)
	return nothing


@frappe.whitelist(methods=["POST"])
def submit_rating(ticket, stars, comment=None):
	"""Save the customer's rating (1-5 stars, optional comment). Final once given."""
	doc = _ticket(ticket)
	if not may_rate(doc):
		frappe.throw(_("You are not allowed to rate this ticket."), frappe.PermissionError)
	if not is_finished(doc):
		frappe.throw(_("A ticket can be rated once it is resolved or closed."))
	if stars_of(doc):
		frappe.throw(_("This ticket has already been rated. Thank you!"))
	try:
		stars = int(stars)
	except (TypeError, ValueError):
		stars = 0
	if not 1 <= stars <= MAX_STARS:
		frappe.throw(_("Please choose from 1 to 5 stars."))
	comment = (comment or "").strip()[:MAX_COMMENT]

	# Field writes only: Helpdesk's save path refuses customer edits to a closed ticket.
	frappe.db.set_value(
		"HD Ticket",
		doc.name,
		{"feedback_rating": stars / MAX_STARS, "feedback_extra": comment or None},
	)
	_comment_for_agents(doc.name, stars, comment)
	return state(frappe.get_doc("HD Ticket", doc.name))


def _ticket(name):
	if not name or not frappe.db.exists("HD Ticket", name):
		raise frappe.DoesNotExistError(_("Ticket {0} not found").format(name))
	return frappe.get_doc("HD Ticket", name)


def _comment_for_agents(ticket, stars, comment):
	"""An internal ticket comment, so the agent sees the rating on the ticket page."""
	if not frappe.db.exists("DocType", "HD Ticket Comment"):
		return
	shown = "★" * stars + "☆" * (MAX_STARS - stars)
	body = f"<p><b>{_('Customer rating')}</b>: {shown} ({stars}/{MAX_STARS})</p>"
	if comment:
		body += "<p>" + frappe.utils.escape_html(comment).replace("\n", "<br>") + "</p>"
	frappe.get_doc(
		{
			"doctype": "HD Ticket Comment",
			"reference_ticket": ticket,
			"commented_by": frappe.session.user,
			"content": body,
		}
	).insert(ignore_permissions=True)
