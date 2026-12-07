"""Fortuna ticket e-mails (review #2).

Two standard notifications the review asks for:
  * when a customer raises a ticket  -> copy the Helpdesk coordinator (amc@fortunaindia.com);
  * when a ticket is closed          -> e-mail the customer the closing remarks, copied to the
                                        coordinator and the handling team's HOD.

Plain frappe.sendmail, so it works the same on every site. A mail problem is logged and never
blocks the ticket. Wired from support/hd_ticket.py (after_insert / on_update).
"""

import frappe
from frappe import _

# Used only when the amc@fortunaindia.com Email Account has not been created yet.
COORDINATOR_FALLBACK = "amc@fortunaindia.com"
# The review's trigger is "when a ticket is closed" (not every Resolved).
CLOSED = "Closed"


def coordinator_email():
	"""The Fortuna Helpdesk coordinator's address: the support mailbox that collects HD Tickets
	(amc@fortunaindia.com, setup/fortuna_impex.py), else the fixed fallback."""
	mailbox = frappe.db.get_value("Email Account", {"append_to": "HD Ticket"}, "email_id")
	return mailbox or COORDINATOR_FALLBACK


def hod_email(team):
	"""The HOD e-mail set on the handling team (HD Team.custom_hod_email), or None when unset."""
	return frappe.db.get_value("HD Team", team, "custom_hod_email") if team else None


def _customer_email(doc):
	"""Where the customer's copy goes: whoever raised the ticket."""
	return doc.get("raised_by") or doc.get("custom_contact_email")


# ---------------------------------------------------------------------------
# New ticket -> copy the coordinator
# ---------------------------------------------------------------------------
def notify_coordinator_new_ticket(doc):
	"""Copy the coordinator when a customer raises a ticket. Skipped for internal tickets with
	no customer, so the coordinator is not copied on staff-only notes."""
	if not (doc.get("customer") or doc.get("custom_erpnext_customer")):
		return
	to = coordinator_email()
	if to:
		_send([to], _("New ticket {0}: {1}").format(doc.name, doc.subject or ""), _new_ticket_body(doc), doc)


# ---------------------------------------------------------------------------
# Ticket closed -> customer, copied to coordinator + HOD
# ---------------------------------------------------------------------------
def send_closure_email(doc):
	"""E-mail the customer that the ticket is closed, with the closing remarks, and copy the
	coordinator and the handling team's HOD. Does nothing when there is no customer address."""
	to = _customer_email(doc)
	if not to:
		return
	cc = [address for address in (coordinator_email(), hod_email(doc.get("agent_group"))) if address]
	_send([to], _("Ticket {0} closed").format(doc.name), _closure_body(doc), doc, cc=cc)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _send(recipients, subject, body, doc, cc=None):
	"""One guarded send: a mail failure is logged, the ticket save is never held back."""
	try:
		frappe.sendmail(
			recipients=recipients,
			cc=cc or None,
			subject=subject,
			message=body,
			reference_doctype="HD Ticket",
			reference_name=doc.name,
		)
	except Exception:
		frappe.log_error(title=f"sas_fortuna: ticket e-mail for {doc.name} not sent")


def _closing_remarks(doc):
	"""The resolution shown in the closure e-mail: the latest history row, else the notes field."""
	history = doc.get("custom_resolution_history")
	if history:
		return history[-1].resolution
	return frappe.utils.strip_html(doc.get("resolution_details") or doc.get("custom_resolution_notes") or "").strip()


def _new_ticket_body(doc):
	customer = frappe.db.get_value("Customer", doc.get("custom_erpnext_customer"), "customer_name") or ""
	return _("<p>A new ticket has been logged.</p>") + (
		f"<p><b>{_('Ticket')}:</b> {doc.name}<br>"
		f"<b>{_('Customer')}:</b> {frappe.utils.escape_html(customer)}<br>"
		f"<b>{_('Subject')}:</b> {frappe.utils.escape_html(doc.subject or '')}</p>"
	)


def _closure_body(doc):
	remarks = _closing_remarks(doc)
	note = ""
	if remarks:
		safe = frappe.utils.escape_html(remarks).replace("\n", "<br>")
		note = f"<p><b>{_('Closing remarks')}:</b><br>{safe}</p>"
	return (
		f"<p>{_('Dear Customer,')}</p>"
		f"<p>{_('Your support ticket {0} has been closed.').format('<b>' + doc.name + '</b>')}</p>"
		f"{note}"
		f"{_rating_request(doc)}"
		f"<p>{_('If the issue persists, reply to this e-mail to reopen the ticket.')}</p>"
		f"<p>{_('Thank you,')}<br>{_('Fortuna Support')}</p>"
	)


def _rating_request(doc):
	"""Ask for the 1-5 star rating (and a comment) unless the customer has given it already.
	The link is Helpdesk's own rating form: no login needed (setup/ticketing.py)."""
	if doc.get("feedback_rating") or not doc.get("key"):
		return ""
	url = f"{frappe.utils.get_url()}/ticket-feedback/new?key={doc.key}"
	return (
		f"<p><b>{_('How did we do?')}</b> {_('Please rate us from 1 to 5 stars and tell us more:')}"
		f'<br><a href="{url}">{_("Rate this ticket")}</a></p>'
	)
