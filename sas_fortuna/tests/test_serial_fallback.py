"""Serial not-available fallback on a ticket (Fortuna review #3): a Service Basis (Request /
Paid) and a manual Invoice No + Date when the customer's unit has no serial on record. TDD.

    bash apps/sas_fortuna/tools/run_unit_tests.sh test_serial_fallback
"""

import frappe
from frappe.tests import IntegrationTestCase

from sas_fortuna.support import hd_ticket


def _ticket(**values):
	return frappe.get_doc(
		{
			"doctype": "HD Ticket",
			"subject": "ZZ serial fallback",
			"raised_by": "zz.fallback@example.com",
			"description": "<p>No serial on record</p>",
			**values,
		}
	).insert(ignore_permissions=True)


class TestFallbackFields(IntegrationTestCase):
	def test_fields_exist_with_basis_mandatory_when_flagged(self):
		meta = frappe.get_meta("HD Ticket")
		self.assertTrue(meta.has_field("custom_serial_available"))  # the Yes/No driver
		self.assertTrue(meta.has_field("custom_serial_not_available"))  # the internal flag
		self.assertTrue(meta.has_field("custom_manual_invoice_no"))
		self.assertTrue(meta.has_field("custom_manual_invoice_date"))
		basis = meta.get_field("custom_service_basis")
		self.assertEqual(basis.fieldtype, "Select")
		self.assertIn("Request Basis", basis.options)
		self.assertIn("Paid Basis", basis.options)
		# Service Basis is required (and shows) only when the caller says the serial is NOT available.
		self.assertIn("custom_serial_available", basis.mandatory_depends_on)


class TestFallbackBehaviour(IntegrationTestCase):
	def test_basis_is_required_when_the_box_is_ticked(self):
		# Answering "No" to Serial Number Available? flags not-available; without a Service Basis the
		# server (apply_serial_fallback) throws, independent of the form's mandatory rule.
		with self.assertRaises(frappe.ValidationError):
			_ticket(custom_serial_available="No")  # no Service Basis

	def test_ticket_saves_with_a_basis_and_keeps_the_manual_invoice(self):
		t = _ticket(
			custom_serial_available="No",
			custom_service_basis="Paid Basis",
			custom_manual_invoice_no="SI-2023-100",
			custom_manual_invoice_date="2023-04-01",
		)
		self.assertEqual(t.custom_service_basis, "Paid Basis")
		self.assertEqual(t.custom_manual_invoice_no, "SI-2023-100")

	def test_a_real_serial_clears_the_not_available_box(self):
		# Unit-level: the function keeps a serial and the box mutually exclusive, no fixtures needed.
		doc = frappe._dict(custom_serial_no="SN-1", custom_serial_not_available=1)
		hd_ticket.apply_serial_fallback(doc)
		self.assertEqual(doc.custom_serial_not_available, 0)

	def test_no_serial_with_a_basis_leaves_the_box_as_set(self):
		doc = frappe._dict(
			custom_serial_no=None, custom_serial_not_available=1, custom_service_basis="Request Basis"
		)
		hd_ticket.apply_serial_fallback(doc)
		self.assertEqual(doc.custom_serial_not_available, 1)

	def test_the_dropdown_drives_the_flag(self):
		# "Serial Number Available?" = No sets the internal not-available flag; "Yes" clears it.
		doc = frappe._dict(custom_serial_available="No", custom_serial_not_available=0)
		hd_ticket.apply_serial_available(doc)
		self.assertEqual(doc.custom_serial_not_available, 1)
		doc = frappe._dict(custom_serial_available="Yes", custom_serial_not_available=1)
		hd_ticket.apply_serial_available(doc)
		self.assertEqual(doc.custom_serial_not_available, 0)

	def test_a_blank_dropdown_leaves_the_flag_alone(self):
		# Older tickets and a flag set directly (imports, scripts) have no dropdown value: untouched.
		doc = frappe._dict(custom_serial_available=None, custom_serial_not_available=1)
		hd_ticket.apply_serial_available(doc)
		self.assertEqual(doc.custom_serial_not_available, 1)
