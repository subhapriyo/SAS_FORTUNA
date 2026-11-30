"""Ticket -> ERPNext Task + Timesheet (Fortuna review #7). TDD.

    bash apps/sas_fortuna/tools/run_unit_tests.sh test_ticket_task
"""

import frappe
from frappe.tests import IntegrationTestCase

from sas_fortuna.support import ticket_task


def _ticket(**values):
	return frappe.get_doc(
		{
			"doctype": "HD Ticket",
			"subject": "ZZ task from ticket",
			"raised_by": "zz.task@example.com",
			"description": "<p>Device needs a site visit</p>",
			**values,
		}
	).insert(ignore_permissions=True)


class TestTaskField(IntegrationTestCase):
	def test_task_link_field_exists(self):
		field = frappe.get_meta("HD Ticket").get_field("custom_task")
		self.assertEqual((field.fieldtype, field.options), ("Link", "Task"))


class TestCreateTask(IntegrationTestCase):
	def test_creates_and_links_a_task_with_the_ticket_subject(self):
		t = _ticket()
		name = ticket_task.create_task_from_ticket(t.name)
		self.assertTrue(frappe.db.exists("Task", name))
		self.assertEqual(frappe.db.get_value("HD Ticket", t.name, "custom_task"), name)
		self.assertEqual(frappe.db.get_value("Task", name, "subject"), t.subject)

	def test_pressing_create_twice_returns_the_same_task(self):
		t = _ticket()
		self.assertEqual(
			ticket_task.create_task_from_ticket(t.name), ticket_task.create_task_from_ticket(t.name)
		)

	def test_time_logged_is_zero_before_any_timesheet(self):
		t = _ticket()
		ticket_task.create_task_from_ticket(t.name)
		self.assertEqual(ticket_task.ticket_time_logged(t.name), 0.0)
