"""Service Call Report + Installation Certificate print formats (Fortuna review #8). TDD.

    bash apps/sas_fortuna/tools/run_unit_tests.sh test_service_print_formats
"""

import frappe
from frappe.tests import IntegrationTestCase

from sas_fortuna.support import print_formats as pf

SCR = "Fortuna Service Call Report"
CERT = "Fortuna Installation Certificate"


class TestFormatsCreated(IntegrationTestCase):
	def test_both_formats_are_created_for_the_right_doctype(self):
		# commit=False: keep the inserts inside the test's transaction so they roll back.
		pf.create_print_formats(commit=False)
		scr = frappe.get_doc("Print Format", SCR)
		self.assertEqual(
			(scr.doc_type, scr.print_format_type, scr.custom_format), ("HD Ticket", "Jinja", 1)
		)
		cert = frappe.get_doc("Print Format", CERT)
		self.assertEqual(
			(cert.doc_type, cert.print_format_type, cert.custom_format), ("Serial No", "Jinja", 1)
		)

	def test_rerun_creates_nothing_new(self):
		pf.create_print_formats(commit=False)
		again = pf.create_print_formats(commit=False)
		self.assertNotIn(f"created {SCR}", again)
		self.assertNotIn(f"created {CERT}", again)


class TestServiceCallReportRenders(IntegrationTestCase):
	"""Render the report against a real ticket, so a Jinja mistake fails the test, not a print."""

	def test_renders_with_the_ticket_number_and_title(self):
		pf.create_print_formats(commit=False)
		ticket = frappe.get_doc(
			{
				"doctype": "HD Ticket",
				"subject": "ZZ print service report",
				"raised_by": "zz.scr@example.com",
				"description": "<p>No power</p>",
			}
		).insert(ignore_permissions=True)
		html = frappe.get_print("HD Ticket", ticket.name, print_format=SCR)
		self.assertIn("Service Call Report", html)
		self.assertIn(ticket.name, html)
