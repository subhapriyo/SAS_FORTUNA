"""Customer rating via Helpdesk's native feedback (Fortuna review #9): enable it once per site.

    bash apps/sas_fortuna/tools/run_unit_tests.sh test_ticket_feedback
"""

import frappe
from frappe.tests import IntegrationTestCase

from sas_fortuna.setup import ticketing


class TestTicketFeedback(IntegrationTestCase):
	def setUp(self):
		frappe.db.set_default(ticketing.FEEDBACK_FLAG, "")  # let the enabler run in each test

	def test_native_rating_field_is_on_hd_ticket(self):
		self.assertTrue(frappe.get_meta("HD Ticket").has_field("feedback_rating"))

	def test_enable_turns_on_email_feedback_then_does_nothing(self):
		settings = frappe.get_single("HD Settings")
		settings.enable_email_ticket_feedback = 0
		settings.send_email_feedback_on_status = None
		settings.save(ignore_permissions=True)

		done = ticketing.enable_ticket_feedback()
		settings = frappe.get_single("HD Settings")
		self.assertTrue(settings.enable_email_ticket_feedback)
		self.assertTrue(settings.send_email_feedback_on_status)
		self.assertTrue(done)  # it reported what it changed

		# Once-style: a second run is a no-op (the flag is set), so an admin's later change stands.
		self.assertEqual(ticketing.enable_ticket_feedback(), [])
