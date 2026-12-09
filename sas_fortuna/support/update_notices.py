"""Show Frappe's app update pop-ups to the main Administrator only.

Frappe shows two pop-ups to System Managers:
- "Updated To A New Version": what changed in each installed app (bootinfo.change_log).
- "New updates are available": a newer release on GitHub (show_update_popup).

Both are switched off here for every user except Administrator.
Wired in support/wiring.py (extend_bootinfo, override_whitelisted_methods).
"""

import frappe
from frappe.utils.change_log import show_update_popup as _frappe_show_update_popup

MAIN_ADMINISTRATOR = "Administrator"


def is_main_administrator(user=None):
	# Only this one account sees the update pop-ups.
	return (user or frappe.session.user) == MAIN_ADMINISTRATOR


def extend_bootinfo(bootinfo):
	# Runs on every boot, after Frappe fills bootinfo.change_log.
	# An empty list means the desk has nothing to show.
	if not is_main_administrator():
		bootinfo["change_log"] = []


@frappe.whitelist()
def show_update_popup():
	# Replaces Frappe's whitelisted show_update_popup, which the desk calls when
	# bootinfo.has_app_updates is set. Other users get nothing.
	if not is_main_administrator():
		return None
	return _frappe_show_update_popup()
