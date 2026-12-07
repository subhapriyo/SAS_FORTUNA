"""Which Helpdesk ticket page a request comes from (/helpdesk/tickets/<name>, read from the
request's Referer). support/hd_ticket.py uses it to let the Helpdesk page's own Resolution
pop-up ask for a resolution instead of a Desk message.

The Assignee list is not narrowed any more: the coordinator (amc@fortunaindia.com) assigns every
ticket by hand and may pick any agent.
"""

import re
from urllib.parse import unquote, urlparse

import frappe

TICKET_PAGE = re.compile(r"^/helpdesk/tickets/([^/?#]+)")


def ticket_from_request():
	"""The name of the Helpdesk ticket whose page this request comes from, else None."""
	request = getattr(frappe.local, "request", None)
	referer = request.headers.get("Referer") if request is not None else None
	match = TICKET_PAGE.match(urlparse(referer or "").path)
	if not match:
		return None
	name = unquote(match.group(1))
	return name if frappe.db.exists("HD Ticket", name) else None
