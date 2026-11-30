"""Coordinator copy on new tickets, and the closure e-mail to customer + coordinator + HOD
(Fortuna review #2). The recipients/CC logic is unit-tested with a patched sendmail and plain
dict tickets, so it stays fast and needs no mail server.

    bash apps/sas_fortuna/tools/run_unit_tests.sh test_ticket_emails
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from sas_fortuna.support import ticket_emails as te


def _doc(**values):
	"""A minimal stand-in for an HD Ticket (only the fields these functions read)."""
	doc = frappe._dict(name="ZZ-TICKET-1", subject="No power", description="x")
	doc.update(values)
	return doc


class TestCoordinatorAddress(IntegrationTestCase):
	def test_falls_back_to_the_fortuna_address(self):
		# With no amc@ Email Account in the test DB, the fixed fallback is used.
		self.assertIn("@", te.coordinator_email())


class TestNewTicketCopy(IntegrationTestCase):
	def test_coordinator_is_copied_for_a_customer_ticket(self):
		with patch("frappe.sendmail") as send:
			te.notify_coordinator_new_ticket(_doc(custom_erpnext_customer="CUST-X"))
		self.assertTrue(send.called)
		kwargs = send.call_args.kwargs
		self.assertEqual(kwargs["recipients"], [te.coordinator_email()])
		self.assertIn("ZZ-TICKET-1", kwargs["subject"])

	def test_no_copy_for_an_internal_ticket_without_a_customer(self):
		with patch("frappe.sendmail") as send:
			te.notify_coordinator_new_ticket(_doc())
		self.assertFalse(send.called)


class TestClosureEmail(IntegrationTestCase):
	def test_customer_with_coordinator_and_hod_in_cc(self):
		doc = _doc(
			raised_by="cust@example.com",
			agent_group="Software Support",
			custom_resolution_history=[frappe._dict(resolution="Replaced the board.")],
		)
		with patch("frappe.sendmail") as send, patch.object(
			te, "coordinator_email", return_value="coord@fortuna.com"
		), patch.object(te, "hod_email", return_value="hod@fortuna.com"):
			te.send_closure_email(doc)
		kwargs = send.call_args.kwargs
		self.assertEqual(kwargs["recipients"], ["cust@example.com"])
		self.assertEqual(kwargs["cc"], ["coord@fortuna.com", "hod@fortuna.com"])
		self.assertIn("Replaced the board.", kwargs["message"])

	def test_missing_hod_still_copies_the_coordinator(self):
		doc = _doc(raised_by="cust@example.com", agent_group="Software Support")
		with patch("frappe.sendmail") as send, patch.object(
			te, "coordinator_email", return_value="coord@fortuna.com"
		), patch.object(te, "hod_email", return_value=None):
			te.send_closure_email(doc)
		self.assertEqual(send.call_args.kwargs["cc"], ["coord@fortuna.com"])

	def test_no_email_without_a_customer_address(self):
		with patch("frappe.sendmail") as send:
			te.send_closure_email(_doc())
		self.assertFalse(send.called)


class TestHodField(IntegrationTestCase):
	def test_hod_email_field_exists_on_hd_team(self):
		self.assertTrue(frappe.get_meta("HD Team").has_field("custom_hod_email"))
