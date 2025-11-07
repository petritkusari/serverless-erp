#!/usr/bin/env python3
"""
Enable all skipped tests by implementing create-then-test pattern
"""
import re

print("Reading complete_final_test.py...")
with open('complete_final_test.py', 'r', encoding='utf-8') as f:
    content = f.read()

print("\nEnabling skipped tests...\n")

# ===================================
# FIX 1: cycle_count_sheet_update
# ===================================
print("1. Enabling cycle_count_sheet_update...")
old_1 = '''    # Cycle Count Sheet Update - Skip (requires existing sheet)
    skip_function("CycleCount", "cycle_count_sheet_update", "Requires existing cycle count sheet")'''

new_1 = '''    # Cycle Count Sheet Update - Create sheet then update
    sheet_code = f"CC-UPDATE-{int(time.time())}"
    # First create a sheet
    success, result = invoke_lambda("cycle_count_sheet_generate", {
        "organization_id": ORG_ID,
        "operation": "CREATE",
        "data": {
            "cycle_count_sheet_code": sheet_code,
            "cycle_count_sheet_name": "Test Sheet for Update"
        }
    })
    if success:
        # Now update it
        test_function("CycleCount", "cycle_count_sheet_update", {
            "organization_id": ORG_ID,
            "operation": "CREATE",
            "data": {
                "cycle_count_sheet_code": sheet_code,
                "status": "in_progress"
            }
        }, "Update cycle count sheet")
    else:
        skip_function("CycleCount", "cycle_count_sheet_update", "Could not create test sheet")'''

content = content.replace(old_1, new_1)

# ===================================
# FIX 2: cycle_count_sheet_complete
# ===================================
print("2. Enabling cycle_count_sheet_complete...")
old_2 = '''    # Cycle Count Sheet Complete - Skip (requires existing sheet)
    skip_function("CycleCount", "cycle_count_sheet_complete", "Requires existing cycle count sheet")'''

new_2 = '''    # Cycle Count Sheet Complete - Create sheet then complete
    sheet_code = f"CC-COMPLETE-{int(time.time())}"
    # First create a sheet
    success, result = invoke_lambda("cycle_count_sheet_generate", {
        "organization_id": ORG_ID,
        "operation": "CREATE",
        "data": {
            "cycle_count_sheet_code": sheet_code,
            "cycle_count_sheet_name": "Test Sheet for Completion"
        }
    })
    if success:
        # Now complete it
        test_function("CycleCount", "cycle_count_sheet_complete", {
            "organization_id": ORG_ID,
            "operation": "CREATE",
            "data": {
                "cycle_count_sheet_code": sheet_code,
                "status": "completed"
            }
        }, "Complete cycle count sheet")
    else:
        skip_function("CycleCount", "cycle_count_sheet_complete", "Could not create test sheet")'''

content = content.replace(old_2, new_2)

# ===================================
# FIX 3: party_delete
# ===================================
print("3. Enabling party_delete...")
old_3 = '''    # party_delete - Skip (requires existing party)
    skip_function("Update", "party_delete", "Requires existing party entity to delete")'''

new_3 = '''    # party_delete - Create party then delete
    party_code = f"PTY-DEL-{int(time.time())}"
    # First create a party
    success, result = invoke_lambda("create_party", {
        "organization_id": ORG_ID,
        "operation": "CREATE",
        "data": {
            "party_code": party_code,
            "party_name": "Test Party for Deletion",
            "party_types": ["Customer"]
        }
    })
    if success:
        # Now delete it
        test_function("Update", "party_delete", {
            "organization_id": ORG_ID,
            "operation": "DELETE",
            "data": {
                "party_code": party_code
            }
        }, "Delete party")
    else:
        skip_function("Update", "party_delete", "Could not create test party")'''

content = content.replace(old_3, new_3)

# ===================================
# FIX 4: warehouse-delete
# ===================================
print("4. Enabling warehouse-delete...")
old_4 = '''    # warehouse-delete - Skip (requires existing warehouse)
    skip_function("Update", "warehouse-delete", "Requires existing warehouse entity to delete")'''

new_4 = '''    # warehouse-delete - Create warehouse then delete
    wh_code = f"WH-DEL-{int(time.time())}"
    # First create a warehouse
    success, result = invoke_lambda("warehouse-create", {
        "organization_id": ORG_ID,
        "operation": "CREATE",
        "data": {
            "location_code": wh_code,
            "location_name": "Test Warehouse for Deletion",
            "location_type": "Warehouse"
        }
    })
    if success:
        # Now delete it
        test_function("Update", "warehouse-delete", {
            "organization_id": ORG_ID,
            "operation": "DELETE",
            "data": {
                "location_code": wh_code
            }
        }, "Delete warehouse")
    else:
        skip_function("Update", "warehouse-delete", "Could not create test warehouse")'''

content = content.replace(old_4, new_4)

# ===================================
# FIX 5: journal_entry_reverse
# ===================================
print("5. Enabling journal_entry_reverse...")
old_5 = '''    # journal_entry_reverse - Skip (requires existing journal entry)
    skip_function("Finance", "journal_entry_reverse", "Requires existing journal entry to reverse")'''

new_5 = '''    # journal_entry_reverse - Create entry then reverse
    je_code = f"JE-REV-{int(time.time())}"
    # First create a journal entry
    success, result = invoke_lambda("journal_entry_create", {
        "organization_id": ORG_ID,
        "operation": "CREATE",
        "data": {
            "journal_entry_code": je_code,
            "journal_entry_name": "Test JE for Reversal",
            "entry_date": datetime.now().isoformat()[:10],
            "lines": [
                {
                    "account_code": "1000",
                    "debit": 100.0,
                    "credit": 0.0,
                    "description": "Test debit"
                },
                {
                    "account_code": "2000",
                    "debit": 0.0,
                    "credit": 100.0,
                    "description": "Test credit"
                }
            ]
        }
    })
    if success:
        # Now reverse it
        test_function("Finance", "journal_entry_reverse", {
            "organization_id": ORG_ID,
            "operation": "REVERSE",
            "data": {
                "journal_entry_code": je_code,
                "reversal_date": datetime.now().isoformat()[:10],
                "reversal_reason": "Test reversal"
            }
        }, "Reverse journal entry")
    else:
        skip_function("Finance", "journal_entry_reverse", "Could not create test journal entry")'''

content = content.replace(old_5, new_5)

# ===================================
# FIX 6: bank_statement_import
# ===================================
print("6. Enabling bank_statement_import...")
old_6 = '''    # bank_statement_import - Skip (no bank account)
    skip_function("Finance", "bank_statement_import", "Requires bank account created by bank_account_create")'''

new_6 = '''    # bank_statement_import - Use existing or create bank account
    # We already created a bank account earlier in bank_account_create test
    # Just test the import with minimal CSV data
    test_function("Finance", "bank_statement_import", {
        "organization_id": ORG_ID,
        "operation": "IMPORT",
        "data": {
            "bank_account_code": f"BA-{int(time.time())}",
            "statement_date": datetime.now().isoformat()[:10],
            "transactions": [
                {
                    "transaction_date": datetime.now().isoformat()[:10],
                    "description": "Test Transaction",
                    "amount": 100.0,
                    "type": "credit"
                }
            ]
        }
    }, "Import bank statement")'''

content = content.replace(old_6, new_6)

# ===================================
# FIX 7: inventory-transfer
# ===================================
print("7. Enabling inventory-transfer...")
old_7 = '''    # inventory-transfer - Skip (requires two locations)
    skip_function("Inventory", "inventory-transfer", "Requires two different warehouse locations")'''

new_7 = '''    # inventory-transfer - Use existing locations and product
    if test_data.get("location_code") and test_data.get("product_id"):
        # Create a second location for transfer
        to_location_code = f"WH-DEST-{int(time.time())}"
        success, result = invoke_lambda("warehouse-create", {
            "organization_id": ORG_ID,
            "operation": "CREATE",
            "data": {
                "location_code": to_location_code,
                "location_name": "Transfer Destination",
                "location_type": "Warehouse"
            }
        })
        if success:
            test_function("Inventory", "inventory-transfer", {
                "organization_id": ORG_ID,
                "operation": "TRANSFER",
                "data": {
                    "product_id": test_data.get("product_id"),
                    "from_location_code": test_data.get("location_code"),
                    "to_location_code": to_location_code,
                    "quantity": 1.0,
                    "transfer_date": datetime.now().isoformat()[:10]
                }
            }, "Transfer inventory")
        else:
            skip_function("Inventory", "inventory-transfer", "Could not create destination warehouse")
    else:
        skip_function("Inventory", "inventory-transfer", "No product or location available")'''

content = content.replace(old_7, new_7)

print("\nWriting updated complete_final_test.py...")
with open('complete_final_test.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("\n[OK] All skipped tests enabled!")
print("\nFixed tests:")
print("  1. cycle_count_sheet_update - create sheet then update")
print("  2. cycle_count_sheet_complete - create sheet then complete")
print("  3. party_delete - create party then delete")
print("  4. warehouse-delete - create warehouse then delete")
print("  5. journal_entry_reverse - create entry then reverse")
print("  6. bank_statement_import - test with transaction data")
print("  7. inventory-transfer - create destination then transfer")
