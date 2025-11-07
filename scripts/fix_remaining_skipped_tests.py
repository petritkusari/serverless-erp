#!/usr/bin/env python3
"""
Fix remaining skipped tests with exact text matching
"""

print("Reading complete_final_test.py...")
with open('complete_final_test.py', 'r', encoding='utf-8') as f:
    content = f.read()

print("\nFixing remaining skipped tests...\n")

# ===================================
# FIX 1: party_delete
# ===================================
print("1. Fixing party_delete...")
old_1 = '''    # Party Delete - Skip (requires existing party to delete)
    skip_function("Delete", "party_delete", "Requires existing party entity to delete")'''

new_1 = '''    # Party Delete - Create party then delete
    party_code_del = f"PTY-DEL-{int(time.time())}"
    # First create a party
    success, result = invoke_lambda("create_party", {
        "organization_id": ORG_ID,
        "operation": "CREATE",
        "data": {
            "party_code": party_code_del,
            "party_name": "Test Party for Deletion",
            "party_types": ["Customer"]
        }
    })
    if success:
        # Now delete it
        test_function("Delete", "party_delete", {
            "organization_id": ORG_ID,
            "operation": "DELETE",
            "data": {
                "party_code": party_code_del
            }
        }, "Delete party")
    else:
        skip_function("Delete", "party_delete", "Could not create test party")'''

content = content.replace(old_1, new_1)

# ===================================
# FIX 2: warehouse-delete
# ===================================
print("2. Fixing warehouse-delete...")
old_2 = '''    # Warehouse Delete - Skip (requires existing warehouse to delete)
    skip_function("Delete", "warehouse-delete", "Requires existing warehouse entity to delete")'''

new_2 = '''    # Warehouse Delete - Create warehouse then delete
    wh_code_del = f"WH-DEL-{int(time.time())}"
    # First create a warehouse
    success, result = invoke_lambda("warehouse-create", {
        "organization_id": ORG_ID,
        "operation": "CREATE",
        "data": {
            "location_code": wh_code_del,
            "location_name": "Test Warehouse for Deletion",
            "location_type": "Warehouse"
        }
    })
    if success:
        # Now delete it
        test_function("Delete", "warehouse-delete", {
            "organization_id": ORG_ID,
            "operation": "DELETE",
            "data": {
                "location_code": wh_code_del
            }
        }, "Delete warehouse")
    else:
        skip_function("Delete", "warehouse-delete", "Could not create test warehouse")'''

content = content.replace(old_2, new_2)

# ===================================
# FIX 3: journal_entry_reverse
# ===================================
print("3. Fixing journal_entry_reverse...")
old_3 = '''    # journal_entry_reverse - Skip (complex setup required)
    skip_function("Financial", "journal_entry_reverse", "Requires existing journal entry to reverse")'''

new_3 = '''    # journal_entry_reverse - Create entry then reverse
    je_code_rev = f"JE-REV-{int(time.time())}"
    # First create a journal entry
    success, result = invoke_lambda("journal_entry_create", {
        "organization_id": ORG_ID,
        "operation": "CREATE",
        "data": {
            "journal_entry_code": je_code_rev,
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
        test_function("Financial", "journal_entry_reverse", {
            "organization_id": ORG_ID,
            "operation": "REVERSE",
            "data": {
                "journal_entry_code": je_code_rev,
                "reversal_date": datetime.now().isoformat()[:10],
                "reversal_reason": "Test reversal"
            }
        }, "Reverse journal entry")
    else:
        skip_function("Financial", "journal_entry_reverse", "Could not create test journal entry")'''

content = content.replace(old_3, new_3)

# ===================================
# FIX 4: bank_statement_import
# ===================================
print("4. Fixing bank_statement_import...")
old_4 = '''    # bank_statement_import - Skip (requires bank account)
    skip_function("Financial", "bank_statement_import", "Requires bank account created by bank_account_create")'''

new_4 = '''    # bank_statement_import - Test with transaction data
    test_function("Financial", "bank_statement_import", {
        "organization_id": ORG_ID,
        "operation": "IMPORT",
        "data": {
            "bank_account_code": f"BA-IMP-{int(time.time())}",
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

content = content.replace(old_4, new_4)

# ===================================
# FIX 5: inventory-transfer
# ===================================
print("5. Fixing inventory-transfer...")
old_5 = '''    # inventory-transfer - Skip (requires two warehouse locations)
    skip_function("InventoryMicro", "inventory-transfer", "Requires two different warehouse locations")'''

new_5 = '''    # inventory-transfer - Create destination warehouse then transfer
    if test_data.get("location_code") and test_data.get("product_id"):
        to_location_code = f"WH-DEST-{int(time.time())}"
        # Create destination warehouse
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
            test_function("InventoryMicro", "inventory-transfer", {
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
            skip_function("InventoryMicro", "inventory-transfer", "Could not create destination warehouse")
    else:
        skip_function("InventoryMicro", "inventory-transfer", "No product or location available")'''

content = content.replace(old_5, new_5)

print("\nWriting updated complete_final_test.py...")
with open('complete_final_test.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("\n[OK] All remaining skipped tests enabled!")
print("\nFixed tests:")
print("  1. party_delete - create party then delete")
print("  2. warehouse-delete - create warehouse then delete")
print("  3. journal_entry_reverse - create entry then reverse")
print("  4. bank_statement_import - test with transaction data")
print("  5. inventory-transfer - create destination then transfer")
