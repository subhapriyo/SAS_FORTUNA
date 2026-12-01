"""Unit tests for setup/employee_advance_notify.py: the Employee Advance e-mail goes to the
applicant's HOD + Accounts, not the whole "HR Manager" role.

Written test-first (TDD). ZZ-named records and patched module constants, so nothing real on the
site is touched; IntegrationTestCase rolls the rest back. The two fetch fields created here are
the app's own fields (idempotent with production), so they are left in place.

    bash apps/sas_fortuna/tools/run_unit_tests.sh test_employee_advance_notify
"""

from unittest.mock import MagicMock, patch

import frappe
from frappe.tests import IntegrationTestCase

from sas_fortuna.setup import employee_advance_notify as adv


# ---------------------------------------------------------------------------
# The two fetch fields (config)
# ---------------------------------------------------------------------------
class TestFetchFields(IntegrationTestCase):
	def test_fetch_paths_are_correct(self):
		# HOD e-mail flows: Employee.reports_to.company_email -> Employee -> Employee Advance.
		self.assertEqual(adv.HOD_EMAIL_FIELDS["Employee"][0]["fetch_from"], "reports_to.company_email")
		self.assertEqual(
			adv.HOD_EMAIL_FIELDS["Employee Advance"][0]["fetch_from"], "employee.custom_hod_email"
		)
		for dt in ("Employee", "Employee Advance"):
			field = adv.HOD_EMAIL_FIELDS[dt][0]
			self.assertEqual(field["fieldname"], "custom_hod_email")
			self.assertTrue(field["read_only"], "HOD Email must be read only (it is fetched)")

	def test_ensure_creates_only_the_missing_field(self):
		made = {}

		def fake_create(fieldmap, update=False):
			made["map"] = fieldmap

		def fake_exists(doctype, name=None, **kwargs):
			if doctype == "Custom Field":
				# pretend Employee already has it, Employee Advance does not
				return name.get("dt") == "Employee"
			return True  # every DocType exists

		with (
			patch("frappe.custom.doctype.custom_field.custom_field.create_custom_fields", fake_create),
			patch.object(frappe.db, "exists", fake_exists),
		):
			done = adv.ensure_hod_email_fields()

		self.assertIn("Employee Advance", made.get("map", {}))
		self.assertNotIn("Employee", made.get("map", {}))
		self.assertTrue(any("Employee Advance" in line for line in done))

	def test_ensure_does_nothing_when_both_present(self):
		with (
			patch("frappe.custom.doctype.custom_field.custom_field.create_custom_fields") as create,
			patch.object(frappe.db, "exists", return_value=True),
		):
			self.assertEqual(adv.ensure_hod_email_fields(), [])
			create.assert_not_called()


# ---------------------------------------------------------------------------
# One-time back-fill of existing employees
# ---------------------------------------------------------------------------
class TestBackfill(IntegrationTestCase):
	def test_fills_from_the_managers_email(self):
		saved = []

		def get_value(doctype, filters, fieldname=None, **kwargs):
			return "mgr@example.com" if filters == "ZZ-MGR" else None

		with (
			patch.object(adv, "_flag_set", return_value=None),
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(
				frappe,
				"get_all",
				return_value=[frappe._dict(name="ZZ-EMP", reports_to="ZZ-MGR")],
			),
			patch.object(frappe.db, "get_value", side_effect=get_value),
			patch.object(
				frappe.db, "set_value", side_effect=lambda dt, n, fn, v, **k: saved.append((dt, n, fn, v))
			),
			patch.object(frappe.db, "set_default"),
		):
			adv.backfill_hod_email()

		self.assertIn(("Employee", "ZZ-EMP", "custom_hod_email", "mgr@example.com"), saved)

	def test_flag_short_circuits(self):
		with (
			patch.object(adv, "_flag_set", return_value="1"),
			patch.object(frappe.db, "exists", return_value=True),
		):
			self.assertEqual(adv.backfill_hod_email(), [])


# ---------------------------------------------------------------------------
# The notification recipients
# ---------------------------------------------------------------------------
class TestNotification(IntegrationTestCase):
	def setUp(self):
		# the recipient field must exist for the notification to save (idempotent with prod)
		adv.ensure_hod_email_fields()
		frappe.clear_cache(doctype="Employee Advance")

	def _delete(self, name):
		if frappe.db.exists("Notification", name):
			frappe.delete_doc("Notification", name, force=1, ignore_permissions=True)

	def test_role_recipient_is_replaced_with_hod_and_accounts(self):
		name = "ZZ Advance Notify"
		self._delete(name)
		frappe.get_doc(
			{
				"doctype": "Notification",
				"name": name,
				"subject": "x",
				"document_type": "Employee Advance",
				"event": "Submit",
				"channel": "Email",
				"is_standard": 0,
				"message": "x",
				"recipients": [{"receiver_by_role": "HR Manager"}],
			}
		).insert(ignore_permissions=True)
		try:
			with (
				patch.object(adv, "NOTIFICATION", name),
				patch.object(adv, "_flag_set", return_value=None),
			):
				adv.ensure_advance_notification()
			doc = frappe.get_doc("Notification", name)
			self.assertEqual(len(doc.recipients), 1)
			row = doc.recipients[0]
			self.assertEqual(row.receiver_by_document_field, "custom_hod_email")
			self.assertEqual(row.cc, adv.ACCOUNTS_CC)
			self.assertFalse(row.receiver_by_role, "the broad HR Manager role must be gone")
		finally:
			self._delete(name)

	def test_notification_is_created_when_missing(self):
		name = "ZZ Advance Notify New"
		self._delete(name)
		try:
			with (
				patch.object(adv, "NOTIFICATION", name),
				patch.object(adv, "_flag_set", return_value=None),
			):
				adv.ensure_advance_notification()
			self.assertTrue(frappe.db.exists("Notification", name))
			doc = frappe.get_doc("Notification", name)
			self.assertEqual(doc.document_type, "Employee Advance")
			self.assertEqual(doc.event, "Submit")
			self.assertEqual(doc.recipients[0].receiver_by_document_field, "custom_hod_email")
			self.assertEqual(doc.recipients[0].cc, adv.ACCOUNTS_CC)
		finally:
			self._delete(name)

	def test_flag_short_circuits(self):
		with patch.object(adv, "_flag_set", return_value="1"):
			self.assertEqual(adv.ensure_advance_notification(), [])
