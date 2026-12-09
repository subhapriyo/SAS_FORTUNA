"""Frappe's app update pop-ups ("Updated To A New Version" and "New updates are available")
show to the main Administrator only (support/update_notices.py)."""

from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from sas_fortuna.support import update_notices as notices
from sas_fortuna.support import wiring

CHANGE_LOG = [{"title": "Frappe Framework", "version": "16.0.0", "change_log": [["16.0.0", "notes"]]}]


class TestUpdateNotices(UnitTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")

	def test_only_administrator_is_the_main_administrator(self):
		frappe.set_user("Administrator")
		self.assertTrue(notices.is_main_administrator())

		frappe.set_user("Guest")
		self.assertFalse(notices.is_main_administrator())

	def test_other_users_get_no_whats_new_popup(self):
		frappe.set_user("Guest")
		bootinfo = frappe._dict(change_log=CHANGE_LOG)

		notices.extend_bootinfo(bootinfo)

		self.assertEqual(bootinfo.change_log, [])

	def test_administrator_keeps_the_whats_new_popup(self):
		frappe.set_user("Administrator")
		bootinfo = frappe._dict(change_log=CHANGE_LOG)

		notices.extend_bootinfo(bootinfo)

		self.assertEqual(bootinfo.change_log, CHANGE_LOG)

	def test_other_users_cannot_open_the_update_available_popup(self):
		frappe.set_user("Guest")
		with patch.object(notices, "_frappe_show_update_popup") as original:
			self.assertIsNone(notices.show_update_popup())
		original.assert_not_called()

	def test_administrator_still_gets_the_update_available_popup(self):
		frappe.set_user("Administrator")
		with patch.object(notices, "_frappe_show_update_popup", return_value="POPUP") as original:
			self.assertEqual(notices.show_update_popup(), "POPUP")
		original.assert_called_once()

	def test_hooks_are_wired_to_these_functions(self):
		self.assertIn(
			"sas_fortuna.support.update_notices.extend_bootinfo",
			wiring.extend_bootinfo,
		)
		self.assertEqual(
			wiring.override_whitelisted_methods["frappe.utils.change_log.show_update_popup"],
			"sas_fortuna.support.update_notices.show_update_popup",
		)
