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


class TestFinishedTicketMails(IntegrationTestCase):
	"""Resolved -> the "Ticket Resolved - Rate Us" Notification; Closed -> the closure e-mail.
	Both ask for the rating through Helpdesk's own form unless the ticket is rated already."""

	def test_resolved_notification_is_configuration_and_kept(self):
		frappe.db.delete("Notification", {"name": ticketing.RESOLVED_NOTIFICATION})
		self.assertTrue(ticketing.ensure_resolved_notification())
		n = frappe.get_doc("Notification", ticketing.RESOLVED_NOTIFICATION)
		self.assertEqual((n.document_type, n.event, n.value_changed), ("HD Ticket", "Value Change", "status"))
		self.assertIn('doc.status == "Resolved"', n.condition)
		self.assertIn("not doc.feedback_rating", n.condition)
		self.assertEqual(n.recipients[0].receiver_by_document_field, "raised_by")
		self.assertIn("/ticket-feedback/new?key={{ doc.key }}", n.message)
		# An admin's edit stays: a second run creates nothing and changes nothing.
		frappe.db.set_value("Notification", n.name, "enabled", 0)
		self.assertEqual(ticketing.ensure_resolved_notification(), [])
		self.assertEqual(frappe.db.get_value("Notification", n.name, "enabled"), 0)

	def test_notification_renders_the_status_and_link(self):
		message = frappe.render_template(
			ticketing.RESOLVED_MESSAGE,
			{"doc": frappe._dict(name="0042", subject="Unit off", key="K42", resolution_details="<p>Fixed</p>")},
		)
		self.assertIn("<b>resolved</b>", message)
		self.assertIn("/ticket-feedback/new?key=K42", message)
		self.assertIn("<p>Fixed</p>", message)

	def test_helpdesk_feedback_mail_switched_off_once(self):
		frappe.db.set_default(ticketing.FEEDBACK_OFF_FLAG, "")
		self.addCleanup(frappe.db.set_default, ticketing.FEEDBACK_OFF_FLAG, "1")
		frappe.db.set_single_value("HD Settings", "enable_email_ticket_feedback", 1)
		self.assertTrue(ticketing.native_feedback_email_off())
		self.assertFalse(frappe.db.get_single_value("HD Settings", "enable_email_ticket_feedback"))
		frappe.db.set_single_value("HD Settings", "enable_email_ticket_feedback", 1)  # an admin turns it on
		self.assertEqual(ticketing.native_feedback_email_off(), [])
		self.assertTrue(frappe.db.get_single_value("HD Settings", "enable_email_ticket_feedback"))

	def test_closure_mail_asks_for_the_rating_until_given(self):
		from sas_fortuna.support import ticket_emails

		doc = frappe._dict(name="0042", key="K42", feedback_rating=0, custom_resolution_history=[])
		self.assertIn("/ticket-feedback/new?key=K42", ticket_emails._closure_body(doc))
		doc.feedback_rating = 0.8
		self.assertNotIn("ticket-feedback", ticket_emails._closure_body(doc))
