"""Fortuna Impex sites, once: staff Users and engineers.

  - Staff on the sheet (sites/<site>/private/sas_fortuna/fortuna_support_team.json) without a
    User get one (no welcome e-mail, no password), then their Helpdesk agent, teams and roles.
    Someone who already has a User (same e-mail, or via Employee) keeps it.
    site_config "sas_fortuna_create_staff_users": 0 keeps user creation off on a site.

All of it is setup/fortuna_impex.execute(), which after_migrate also runs; this patch makes
sure it runs on each site with user creation switched on. Other companies' sites: nothing.
(The name is historical: Job Locations were set up here too until they were removed in
patches/v16_0/remove_job_location.py.)
"""

from sas_fortuna.setup import fortuna_impex as fi


def execute():
	import frappe

	if not fi.applies():
		return
	frappe.db.set_default(fi.CREATE_USERS_FLAG, "1")
	fi.execute()
