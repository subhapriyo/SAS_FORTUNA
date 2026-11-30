"""Ticket creator's contact details and the Call Closing Date (Fortuna review item #1).

The ticket keeps the raiser's Name / Mobile / E-mail (for the Service Call Report and the
acknowledgement / closure e-mails), and stamps a plain Call Closing Date when it is finished.
Written test-first (TDD).

    bash apps/sas_fortuna/tools/run_unit_tests.sh test_ticket_contact_closing
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from sas_fortuna.support import hd_ticket


def _ticket(**values):
	"""A plain portal-style ticket; raised_by is the creator's e-mail."""
	return frappe.get_doc(
		{
			"doctype": "HD Ticket",
			"subject": "ZZ contact closing",
			"raised_by": "zz.contact@example.com",
			"description": "<p>Test</p>",
			**values,
		}
	).insert(ignore_permissions=True)


def _set(ticket, agent=True, **values):
	"""Save `values` on the ticket the way Helpdesk does (one field at a time, as an agent)."""
	doc = frappe.get_doc("HD Ticket", ticket.name)
	doc.update(values)
	with patch.object(hd_ticket, "is_helpdesk_agent", return_value=agent):
		doc.save(ignore_permissions=True)
	return frappe.get_doc("HD Ticket", ticket.name)


class TestFieldsExist(IntegrationTestCase):
	def test_contact_and_closing_fields_present(self):
		meta = frappe.get_meta("HD Ticket")
		self.assertTrue(meta.has_field("custom_contact_name"))
		self.assertTrue(meta.has_field("custom_contact_email"))
		closing = meta.get_field("custom_call_closing_date")
		self.assertEqual((closing.fieldtype, closing.read_only), ("Date", 1))


class TestContactDetails(IntegrationTestCase):
	def test_email_is_filled_from_the_raiser(self):
		t = _ticket()
		self.assertEqual(t.custom_contact_email, "zz.contact@example.com")

	def test_name_comes_from_a_matching_contact(self):
		# A Contact whose e-mail is the raiser's gives the ticket the creator's name. (Mobile in
		# practice comes from the unit's Customer, via apply_serial_details; the Contact Phone row
		# carries a mandatory Fortuna custom field, so it is not exercised here.)
		if not frappe.db.exists("Contact Email", {"email_id": "zz.named@example.com"}):
			frappe.get_doc(
				{
					"doctype": "Contact",
					"first_name": "Zed",
					"last_name": "Tester",
					"email_ids": [{"email_id": "zz.named@example.com", "is_primary": 1}],
				}
			).insert(ignore_permissions=True)
		t = _ticket(raised_by="zz.named@example.com")
		self.assertEqual(t.custom_contact_name, "Zed Tester")

	def test_unknown_raiser_leaves_the_name_blank(self):
		# We never pass the bare e-mail off as a name.
		t = _ticket()
		self.assertFalse(t.custom_contact_name)

	def test_an_agents_edit_is_kept(self):
		t = _set(_ticket(), custom_contact_name="Hand Typed", custom_contact_mobile="1112223334")
		self.assertEqual(t.custom_contact_name, "Hand Typed")
		self.assertEqual(t.custom_contact_mobile, "1112223334")


class TestCallClosingDate(IntegrationTestCase):
	def test_stamped_when_resolved(self):
		t = _set(_ticket(), status="Resolved", resolution_details="Fixed.")
		self.assertEqual(str(t.custom_call_closing_date), frappe.utils.nowdate())

	def test_stamped_when_closed(self):
		t = _set(_ticket(), status="Closed", resolution_details="Done.")
		self.assertEqual(str(t.custom_call_closing_date), frappe.utils.nowdate())

	def test_cleared_when_reopened(self):
		t = _set(_ticket(), status="Resolved", resolution_details="Fixed.")
		t = _set(t, status="Open")
		self.assertFalse(t.custom_call_closing_date)

	def test_not_stamped_when_a_resolve_is_held_for_its_notes(self):
		# Agent picks Resolved without a resolution: status is put back, so nothing is finished.
		t = _set(_ticket(), status="Resolved")
		self.assertNotEqual(t.status, "Resolved")
		self.assertFalse(t.custom_call_closing_date)
