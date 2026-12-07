"""Unit tests: who gets a new ticket, now that Job Location is gone (7 Dec 2026).

  Coordinator .... every new ticket is assigned to the coordinator (amc@fortunaindia.com) only,
                   customer or not (support/external_support.py); they assign the engineer
  No routing ..... a ticket gets no Team from its type, so no team round-robin runs; the
                   Assignee list is Helpdesk's own (no Job Location filter, no rule override)
  Settings ....... Team Routing: one row per Ticket Type; the portal lists each type once
  Removal ........ patches/v16_0/remove_job_location.py: field, column, records, DocType gone
  Staff patch .... patches/v16_0/fortuna_staff_and_job_locations: user creation switch

ZZ-named records only; IntegrationTestCase rolls them back.

    bash apps/sas_fortuna/tools/run_unit_tests.sh test_ticket_routing
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from sas_fortuna.support import external_support, hd_ticket

COORDINATOR = "amc@fortunaindia.com"


def _row(ticket_type, team):
	return frappe._dict(ticket_type=ticket_type, team=team)


# ---------------------------------------------------------------------------
# Coordinator
# ---------------------------------------------------------------------------
class TestCoordinator(IntegrationTestCase):
	def _assign(self, **ticket):
		doc = frappe._dict(doctype="HD Ticket", name="ZZ-TR-1", **ticket)
		with (
			patch.object(external_support, "coordinator_users", return_value=[COORDINATOR]),
			patch("frappe.desk.form.assign_to.add") as add,
		):
			external_support.assign_to_coordinator(doc)
		return add

	def test_every_new_ticket_goes_to_the_coordinator(self):
		add = self._assign(custom_erpnext_customer="ZZ Customer")
		add.assert_called_once()
		args = add.call_args.args[0]
		self.assertEqual((args["assign_to"], args["doctype"], args["name"]), ([COORDINATOR], "HD Ticket", "ZZ-TR-1"))

	def test_a_ticket_without_a_customer_goes_there_too(self):
		self._assign().assert_called_once()

	def test_no_coordinator_logs_and_never_stops_the_ticket(self):
		doc = frappe._dict(doctype="HD Ticket", name="ZZ-TR-2")
		with (
			patch.object(external_support, "coordinator_users", return_value=[]),
			patch("frappe.desk.form.assign_to.add") as add,
			patch("frappe.log_error") as log,
		):
			external_support.assign_to_coordinator(doc)
		add.assert_not_called()
		log.assert_called_once()

	def test_after_insert_assigns_the_coordinator(self):
		doc = frappe._dict(doctype="HD Ticket", name="ZZ-TR-3", via_customer_portal=0)
		with (
			patch.object(external_support, "assign_to_coordinator") as assign,
			patch("sas_fortuna.support.ticket_emails.notify_coordinator_new_ticket"),
		):
			hd_ticket.after_insert(doc)
		assign.assert_called_once_with(doc)

	def test_the_coordinator_is_the_support_mailbox_user(self):
		with patch("sas_fortuna.support.ticket_emails.coordinator_email", return_value=COORDINATOR):
			if frappe.db.exists("User", COORDINATOR):
				self.assertEqual(external_support.coordinator_users(), [COORDINATOR])


# ---------------------------------------------------------------------------
# No Team routing, no Job Location
# ---------------------------------------------------------------------------
class TestNoRouting(IntegrationTestCase):
	def test_no_team_or_location_step_on_save(self):
		for name in ("route_to_team", "team_for", "apply_job_location", "has_active_agent"):
			self.assertFalse(hasattr(hd_ticket, name), name)

	def test_the_assignee_list_and_rules_are_helpdesks_own(self):
		# Helpdesk's own Assignment Rule class stays; sas_fortuna no longer replaces it.
		rule_classes = frappe.get_hooks("override_doctype_class").get("Assignment Rule", [])
		self.assertFalse([c for c in rule_classes if c.startswith("sas_fortuna.")])
		agent_queries = frappe.get_hooks("permission_query_conditions").get("HD Agent", [])
		self.assertFalse([q for q in agent_queries if q.startswith("sas_fortuna.")])

	def test_job_location_is_gone(self):
		self.assertFalse(frappe.db.exists("DocType", "Job Location"))
		for doctype in ("HD Ticket", "HD Agent"):
			self.assertFalse(frappe.get_meta(doctype).has_field("custom_job_location"), doctype)
		self.assertFalse(frappe.get_meta("Fortuna Team Route").has_field("job_location"))


# ---------------------------------------------------------------------------
# Settings and the portal
# ---------------------------------------------------------------------------
class TestSettingsAndPortal(IntegrationTestCase):
	def test_one_row_per_ticket_type(self):
		from sas_fortuna.sas_fortuna.doctype.fortuna_support_settings.fortuna_support_settings import (
			FortunaSupportSettings,
		)

		check = FortunaSupportSettings._check_unique_routes
		check(frappe._dict(team_routing=[_row("A", "T"), _row("B", "T")]))
		with self.assertRaises(frappe.ValidationError):
			check(frappe._dict(team_routing=[_row("A", "T"), _row("A", "T2")]))

	def test_portal_lists_each_ticket_type_once(self):
		from sas_fortuna.support import portal

		routes = [_row("A", "T"), _row("A", "T2"), _row("B", "T")]
		with patch("sas_fortuna.support.utils.get_settings", return_value=frappe._dict(team_routing=routes)):
			self.assertEqual(portal.customer_ticket_types(), ["A", "B"])


# ---------------------------------------------------------------------------
# The removal patch
# ---------------------------------------------------------------------------
class TestRemovalPatch(IntegrationTestCase):
	def test_listed_after_the_model_sync(self):
		import os

		path = os.path.join(os.path.dirname(frappe.get_app_path("sas_fortuna")), "sas_fortuna", "patches.txt")
		with open(path) as f:
			text = f.read()
		post = text.split("[post_model_sync]", 1)[1]
		self.assertIn("sas_fortuna.patches.v16_0.remove_job_location", post)

	def test_safe_to_run_again(self):
		from sas_fortuna.patches.v16_0 import remove_job_location as p

		p.execute()  # nothing left to remove: must not fail
		self.assertFalse(frappe.db.table_exists("Job Location"))

	def test_service_call_report_cell(self):
		from sas_fortuna.patches.v16_0 import remove_job_location as p

		self.assertIn("agent_group", p.NEW_CELL)
		self.assertIn("custom_job_location", p.OLD_CELL)


# ---------------------------------------------------------------------------
# Staff patch (kept from the old Job Location tests: the user-creation switch)
# ---------------------------------------------------------------------------
class TestStaffPatch(IntegrationTestCase):
	"""patches/v16_0/fortuna_staff_and_job_locations: once per site on migrate."""

	def setUp(self):
		from sas_fortuna.setup import fortuna_impex as fi

		super().setUp()
		self.fi = fi
		frappe.db.set_default(fi.CREATE_USERS_FLAG, "")
		self.addCleanup(frappe.db.set_default, fi.CREATE_USERS_FLAG, "")

	def _conf(self, value):
		conf = frappe._dict(frappe.conf)
		conf.pop(self.fi.CREATE_USERS_KEY, None)
		if value is not None:
			conf[self.fi.CREATE_USERS_KEY] = value
		return patch.object(frappe.local, "conf", conf)

	def test_user_creation_off_by_default(self):
		with self._conf(None):
			self.assertFalse(self.fi.create_users_enabled())

	def test_patch_flag_turns_user_creation_on(self):
		frappe.db.set_default(self.fi.CREATE_USERS_FLAG, "1")
		with self._conf(None):
			self.assertTrue(self.fi.create_users_enabled())

	def test_site_config_zero_still_switches_it_off(self):
		frappe.db.set_default(self.fi.CREATE_USERS_FLAG, "1")
		with self._conf(0):
			self.assertFalse(self.fi.create_users_enabled())
		with self._conf(1):
			self.assertTrue(self.fi.create_users_enabled())

	def test_patch_on_a_fortuna_site_switches_on_and_runs_the_setup(self):
		from sas_fortuna.patches.v16_0 import fortuna_staff_and_job_locations as p

		with (
			patch.object(self.fi, "applies", return_value=True),
			patch.object(self.fi, "execute", return_value=["ran"]) as run,
		):
			p.execute()
		run.assert_called_once()
		self.assertTrue(self.fi._flag_set(self.fi.CREATE_USERS_FLAG))

	def test_patch_on_other_sites_does_nothing(self):
		from sas_fortuna.patches.v16_0 import fortuna_staff_and_job_locations as p

		with (
			patch.object(self.fi, "applies", return_value=False),
			patch.object(self.fi, "execute") as run,
		):
			p.execute()
		run.assert_not_called()
		self.assertFalse(self.fi._flag_set(self.fi.CREATE_USERS_FLAG))

	def test_no_job_location_steps_left(self):
		names = {getattr(step, "__name__", "") for step in self.fi.STEPS}
		self.assertFalse({n for n in names if "location" in n})

	def test_assignment_limited_to_the_team_once(self):
		frappe.db.set_default(self.fi.ASSIGN_WITHIN_TEAM_FLAG, "")
		self.addCleanup(frappe.db.set_default, self.fi.ASSIGN_WITHIN_TEAM_FLAG, "")
		frappe.db.set_single_value("HD Settings", "assign_within_team", 0)
		self.fi.enable_assign_within_team()
		self.assertTrue(frappe.db.get_single_value("HD Settings", "assign_within_team"))
		frappe.db.set_single_value("HD Settings", "assign_within_team", 0)  # an admin switches it off
		self.assertEqual(self.fi.enable_assign_within_team(), [])
		self.assertFalse(frappe.db.get_single_value("HD Settings", "assign_within_team"))
