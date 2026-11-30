"""Coordinator routing + external service provider (Supplier) + Purchase Order (review #6). TDD.

    bash apps/sas_fortuna/tools/run_unit_tests.sh test_external_support
"""

import frappe
from frappe.tests import IntegrationTestCase

from sas_fortuna.support import external_support as es

SUP = "ZZ-SERVICE-PROVIDER"
SVC_ITEM = "ZZ-EXT-SERVICE"


def _ticket(**values):
	return frappe.get_doc(
		{
			"doctype": "HD Ticket",
			"subject": "ZZ external support",
			"raised_by": "zz.ext@example.com",
			"description": "<p>x</p>",
			**values,
		}
	).insert(ignore_permissions=True)


def _ensure_supplier():
	if frappe.db.exists("Supplier", SUP):
		return
	group = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name") or "All Supplier Groups"
	supplier = frappe.get_doc(
		{"doctype": "Supplier", "supplier_name": SUP, "supplier_group": group, "gst_category": "Unregistered"}
	)
	supplier.flags.ignore_mandatory = True
	supplier.insert(ignore_permissions=True)
	# fortuna_erp disables new suppliers until approved; enable it so a PO can be raised.
	if frappe.db.get_value("Supplier", SUP, "disabled"):
		frappe.db.set_value("Supplier", SUP, "disabled", 0)


def _ensure_service_item_and_company():
	if not frappe.db.exists("Item", SVC_ITEM):
		group = frappe.db.get_value("Item Group", {"is_group": 0}, "name") or "All Item Groups"
		hsn = frappe.db.get_value("GST HSN Code", {}, "name")
		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": SVC_ITEM,
				"item_name": "ZZ External Service",
				"item_group": group,
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_purchase_item": 1,
				"gst_hsn_code": hsn,
			}
		)
		# fortuna_erp keeps items disabled until custom_status is Approved; approve so it is buyable.
		if item.meta.has_field("custom_status"):
			item.custom_status = "Approved"
		item.flags.ignore_mandatory = True
		item.insert(ignore_permissions=True)
	if frappe.db.get_value("Item", SVC_ITEM, "disabled"):
		frappe.db.set_value("Item", SVC_ITEM, "disabled", 0)
	frappe.db.set_single_value("Fortuna Support Settings", "service_charge_item", SVC_ITEM)
	if not frappe.db.get_single_value("Fortuna Support Settings", "company"):
		frappe.db.set_single_value("Fortuna Support Settings", "company", frappe.db.get_value("Company", {}, "name"))


class TestFields(IntegrationTestCase):
	def test_external_fields_exist(self):
		meta = frappe.get_meta("HD Ticket")
		self.assertTrue(meta.has_field("custom_external_support"))
		self.assertEqual(meta.get_field("custom_service_provider").options, "Supplier")
		self.assertEqual(meta.get_field("custom_service_po").options, "Purchase Order")
		self.assertEqual(
			frappe.get_meta("Purchase Order").get_field("custom_hd_ticket").options, "HD Ticket"
		)


class TestAssignExternal(IntegrationTestCase):
	def setUp(self):
		_ensure_supplier()

	def test_marks_the_ticket_external_with_the_provider(self):
		t = _ticket()
		es.assign_external(t.name, SUP)
		t = frappe.get_doc("HD Ticket", t.name)
		self.assertEqual((t.custom_external_support, t.custom_service_provider), (1, SUP))

	def test_unknown_supplier_is_refused(self):
		t = _ticket()
		with self.assertRaises(frappe.ValidationError):
			es.assign_external(t.name, "NO-SUCH-SUPPLIER")


class TestServicePO(IntegrationTestCase):
	def setUp(self):
		_ensure_supplier()
		_ensure_service_item_and_company()

	def test_requires_a_provider_first(self):
		with self.assertRaises(frappe.ValidationError):
			es.create_service_po(_ticket().name)

	def test_creates_a_linked_draft_po(self):
		t = _ticket()
		es.assign_external(t.name, SUP)
		po_name = es.create_service_po(t.name)
		po = frappe.get_doc("Purchase Order", po_name)
		self.assertEqual(po.supplier, SUP)
		self.assertEqual(po.custom_hd_ticket, t.name)
		self.assertEqual(po.docstatus, 0)  # a draft the buyer reviews before submitting
		self.assertEqual(frappe.db.get_value("HD Ticket", t.name, "custom_service_po"), po_name)

	def test_pressing_create_twice_returns_the_same_po(self):
		t = _ticket()
		es.assign_external(t.name, SUP)
		self.assertEqual(es.create_service_po(t.name), es.create_service_po(t.name))


class TestCoordinator(IntegrationTestCase):
	def test_no_customer_is_left_alone(self):
		es.assign_to_coordinator(frappe._dict(name="ZZ-NONE", customer=None, custom_erpnext_customer=None))

	def test_coordinator_users_returns_a_list(self):
		self.assertIsInstance(es.coordinator_users(), list)
