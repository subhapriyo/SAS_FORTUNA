"""Unit tests: the customer's star rating of a finished ticket (support/ticket_rating.py).

  - only once the ticket is Resolved or Closed, 1-5 stars, final once given
  - only the customer side may rate (never an agent)
  - kept in Helpdesk's own fields (feedback_rating = stars / 5, feedback_extra) and posted as an
    internal comment for the agent
  - both customer pages: /tickets/<name> (www/ticket.py) and Helpdesk's page (HD Form Script)

ZZ-named records only; IntegrationTestCase rolls them back.

    bash apps/sas_fortuna/tools/run_unit_tests.sh test_ticket_rating
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from sas_fortuna.support import ticket_rating as tr


def _ticket(status="Open"):
	doc = frappe.get_doc(
		{
			"doctype": "HD Ticket",
			"subject": "ZZ rating ticket",
			"description": "<p>ZZ rating</p>",
			"raised_by": "Administrator",
		}
	).insert(ignore_permissions=True)
	if status != "Open":
		frappe.db.set_value("HD Ticket", doc.name, "status", status)
	return frappe.get_doc("HD Ticket", doc.name)


class TestRating(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		patcher = patch.object(tr, "may_rate", return_value=True)  # the customer
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_finished_means_resolved_or_closed(self):
		self.assertTrue(tr.is_finished(frappe._dict(status="Resolved")))
		self.assertTrue(tr.is_finished(frappe._dict(status="Closed")))
		self.assertFalse(tr.is_finished(frappe._dict(status="Open")))
		self.assertFalse(tr.is_finished(frappe._dict(status=None)))

	def test_stars_from_helpdesks_fraction(self):
		self.assertEqual(tr.stars_of(frappe._dict(feedback_rating=0.8)), 4)
		self.assertIsNone(tr.stars_of(frappe._dict(feedback_rating=0)))

	def test_an_open_ticket_cannot_be_rated(self):
		doc = _ticket()
		self.assertFalse(tr.state(doc).can_rate)
		with self.assertRaises(frappe.ValidationError):
			tr.submit_rating(doc.name, 5)

	def test_rating_a_resolved_ticket(self):
		doc = _ticket("Resolved")
		self.assertTrue(tr.state(doc).can_rate)
		got = tr.submit_rating(doc.name, 4, "  Quick and polite  ")
		self.assertEqual((got.stars, got.comment, got.can_rate), (4, "Quick and polite", False))
		self.assertAlmostEqual(frappe.db.get_value("HD Ticket", doc.name, "feedback_rating"), 0.8)
		comment = frappe.get_all(
			"HD Ticket Comment", filters={"reference_ticket": doc.name}, pluck="content"
		)
		self.assertTrue(any("4/5" in c and "Quick and polite" in c for c in comment))

	def test_a_closed_ticket_can_be_rated_too(self):
		doc = _ticket("Closed")
		self.assertEqual(tr.submit_rating(doc.name, 5).stars, 5)

	def test_a_rating_is_final(self):
		doc = _ticket("Resolved")
		tr.submit_rating(doc.name, 3)
		with self.assertRaises(frappe.ValidationError):
			tr.submit_rating(doc.name, 5)
		self.assertAlmostEqual(frappe.db.get_value("HD Ticket", doc.name, "feedback_rating"), 0.6)

	def test_only_one_to_five_stars(self):
		doc = _ticket("Resolved")
		for bad in (0, 6, "x", None):
			with self.assertRaises(frappe.ValidationError, msg=str(bad)):
				tr.submit_rating(doc.name, bad)

	def test_the_comment_is_escaped_for_agents(self):
		doc = _ticket("Resolved")
		tr.submit_rating(doc.name, 2, "<b>slow</b>")
		content = frappe.get_all("HD Ticket Comment", filters={"reference_ticket": doc.name}, pluck="content")
		self.assertTrue(any("&lt;b&gt;slow&lt;/b&gt;" in c for c in content))


class TestWhoMayRate(IntegrationTestCase):
	def test_agents_never_rate(self):
		doc = _ticket("Resolved")
		self.assertFalse(tr.may_rate(doc, user="Administrator"))  # an agent here
		with self.assertRaises(frappe.PermissionError):
			tr.submit_rating(doc.name, 5)

	def test_guests_never_rate(self):
		self.assertFalse(tr.may_rate(frappe._dict(), user="Guest"))

	def test_state_never_errors_for_a_viewer_who_may_not_rate(self):
		doc = _ticket("Resolved")
		got = tr.rating_state(doc.name)  # Administrator: may read, may not rate
		self.assertFalse(got.can_rate)
		self.assertFalse(tr.rating_state("ZZ-NO-SUCH-TICKET").can_rate)


class TestWiring(IntegrationTestCase):
	def test_portal_script_ships_and_is_set_up_for_customers(self):
		from sas_fortuna.setup import fortuna_impex as fi

		self.assertIn(fi.ensure_ticket_rating_script, fi.STEPS)
		self.assertIn("rating_state", fi._read(fi.TICKET_RATING_FILE))
		with patch.object(fi, "_sync_form_script", return_value=[]) as sync:
			fi.ensure_ticket_rating_script()
		self.assertEqual(sync.call_args.kwargs["customer_portal"], 1)
