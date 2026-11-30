"""Legacy serial register import (Fortuna review #4): historical units become Serial No master
records with warranty / AMC, and NO stock or accounting entry. TDD.

    bash apps/sas_fortuna/tools/run_unit_tests.sh test_serial_register
"""

import frappe
from frappe.tests import IntegrationTestCase

from sas_fortuna.support import serial_register

ITEM = "ZZ-SR-ITEM"
SERIAL = "ZZ-SR-0001"


def _ensure_item():
	if frappe.db.exists("Item", ITEM):
		return
	group = frappe.db.get_value("Item Group", {"is_group": 0}, "name") or "All Item Groups"
	# india_compliance makes HSN/SAC mandatory on items; use any code from the GST HSN master.
	hsn = frappe.db.get_value("GST HSN Code", {}, "name")
	item = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": ITEM,
			"item_name": "ZZ Serial Register Item",
			"item_group": group,
			"stock_uom": "Nos",
			"is_stock_item": 1,
			"has_serial_no": 1,
			"gst_hsn_code": hsn,
		}
	)
	item.flags.ignore_mandatory = True  # dodge any Fortuna mandatory custom fields on Item
	item.insert(ignore_permissions=True)


class TestRegisterField(IntegrationTestCase):
	def test_legacy_invoice_field_exists(self):
		self.assertTrue(frappe.get_meta("Serial No").has_field("custom_legacy_invoice_no"))


class TestImport(IntegrationTestCase):
	def setUp(self):
		_ensure_item()

	def test_creates_a_serial_with_warranty_amc_and_no_stock_entry(self):
		before = frappe.db.count("Stock Ledger Entry")
		result = serial_register.import_serial_register(
			[
				{
					"item_code": ITEM,
					"serial_no": SERIAL,
					"warranty_end": "2026-12-31",
					"amc_end": "2027-12-31",
					"software_version": "v2.1",
					"invoice_no": "OLD/2021/0042",
					"invoice_date": "2021-04-01",
				}
			]
		)
		self.assertEqual(result["created"], [SERIAL])
		sn = frappe.get_doc("Serial No", SERIAL)
		self.assertEqual(sn.item_code, ITEM)
		self.assertEqual(str(sn.custom_warranty_end), "2026-12-31")
		self.assertEqual(str(sn.amc_expiry_date), "2027-12-31")
		self.assertEqual(sn.custom_legacy_invoice_no, "OLD/2021/0042")
		# The master record must not have moved any stock (no accounting transaction).
		self.assertEqual(frappe.db.count("Stock Ledger Entry"), before)

	def test_reimport_updates_the_same_serial(self):
		serial_register.import_serial_register([{"item_code": ITEM, "serial_no": SERIAL}])
		result = serial_register.import_serial_register(
			[{"item_code": ITEM, "serial_no": SERIAL, "software_version": "v9"}]
		)
		self.assertEqual(result["updated"], [SERIAL])
		self.assertEqual(frappe.db.get_value("Serial No", SERIAL, "custom_software_version"), "v9")

	def test_bad_rows_are_skipped_not_raised(self):
		result = serial_register.import_serial_register(
			[
				{"item_code": ITEM},  # no serial
				{"serial_no": "ZZ-SR-9", "item_code": "NOPE-ITEM"},  # item missing
				{"serial_no": "ZZ-SR-9", "item_code": ITEM, "customer": "No Such Customer"},
			]
		)
		self.assertEqual(result["created"], [])
		self.assertEqual(len(result["skipped"]), 3)
