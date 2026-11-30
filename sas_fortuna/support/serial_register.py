"""Bring historical units into ERPNext as Serial No master records (Fortuna review #4).

These are pre-ERPNext sales: the register carries each unit's Item, Customer, warranty / AMC
dates and the old invoice number, but there is NO stock movement and NO accounting. A Serial No
is created (or updated) directly, so no Stock Ledger or GL entry is made.

For a bulk load, the standard route is Data Import on the Serial No doctype (map the columns to
the fields below). This helper performs the same mapping and validation for a list of rows -- it
powers the test and can be called from a patch or the console:

    bench --site <site> execute sas_fortuna.support.serial_register.import_serial_register --kwargs "{'rows': [...]}"

Row keys (item_code and serial_no are required, the rest optional):
    item_code, serial_no, customer, warranty_end, amc_start, amc_end,
    software_version, invoice_no, invoice_date
"""

import frappe

# Row key -> Serial No field it fills.
FIELD_MAP = {
	"customer": "custom_sold_to",
	"warranty_end": "custom_warranty_end",
	"amc_start": "custom_amc_start_date",
	"amc_end": "amc_expiry_date",  # standard Serial No field
	"software_version": "custom_software_version",
	"invoice_no": "custom_legacy_invoice_no",  # free text: legacy sales had no ERPNext invoice
	"invoice_date": "custom_invoice_date",
}


def import_serial_register(rows):
	"""Create or update Serial No master records from `rows`; make no stock or accounting entry.

	Returns {"created": [...], "updated": [...], "skipped": [{"serial_no", "reason"}, ...]}. A row
	is skipped (never raised) when it is missing a serial/item, or names an Item or Customer that
	does not exist, so one bad line never stops the rest of the import."""
	created, updated, skipped = [], [], []
	for raw in rows:
		row = frappe._dict(raw)
		serial_no = (row.serial_no or "").strip()
		item_code = (row.item_code or "").strip()
		if not serial_no or not item_code:
			skipped.append({"serial_no": serial_no, "reason": "serial_no and item_code are required"})
			continue
		if not frappe.db.exists("Item", item_code):
			skipped.append({"serial_no": serial_no, "reason": f"Item {item_code} not found"})
			continue
		if row.customer and not frappe.db.exists("Customer", row.customer):
			skipped.append({"serial_no": serial_no, "reason": f"Customer {row.customer} not found"})
			continue

		values = {dest: row.get(src) for src, dest in FIELD_MAP.items() if row.get(src) not in (None, "")}
		if frappe.db.exists("Serial No", serial_no):
			doc = frappe.get_doc("Serial No", serial_no)
			doc.item_code = item_code
			doc.update(values)
			doc.save(ignore_permissions=True)
			updated.append(serial_no)
		else:
			doc = frappe.get_doc(
				{"doctype": "Serial No", "serial_no": serial_no, "item_code": item_code, **values}
			)
			doc.insert(ignore_permissions=True)
			created.append(serial_no)
	return {"created": created, "updated": updated, "skipped": skipped}
