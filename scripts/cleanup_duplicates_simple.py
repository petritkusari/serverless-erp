#!/usr/bin/env python3
"""
Clean up duplicate code sections in complete_final_test.py
"""

print("Reading complete_final_test.py...")
with open('complete_final_test.py', 'r', encoding='utf-8') as f:
    content = f.read()

print("\nCleaning up duplicates...\n")

# ===================================
# CLEANUP 1: Remove duplicate bank_statement_import fragment
# ===================================
print("1. Removing duplicate bank_statement_import code...")
old_duplicate_1 = '''
                    "amount": 100.0,
                    "type": "credit"
                }
            ]
        }
    }, "Import bank statement")'''

content = content.replace(old_duplicate_1, '')

# ===================================
# CLEANUP 2: Remove duplicate inventory-transfer if statements
# ===================================
print("2. Removing duplicate inventory-transfer if statements...")
# Find and replace the section with duplicates
old_section = '''    # inventory-transfer microservice - Skip (requires two different locations)
    # inventory-transfer - Create destination then transfer
    if test_data.get("location_code") and test_data.get("product_id"):
    # inventory-transfer - Create destination then transfer
    if test_data.get("location_code") and test_data.get("product_id") and test_data.get("location_id"):
    # inventory-transfer - Create destination then transfer
    if test_data.get("location_code") and test_data.get("product_id") and test_data.get("location_id"):'''

new_section = '''    # inventory-transfer microservice - Create destination then transfer
    if test_data.get("location_code") and test_data.get("product_id") and test_data.get("location_id"):'''

content = content.replace(old_section, new_section)

print("\nWriting cleaned complete_final_test.py...")
with open('complete_final_test.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("\n[OK] Cleaned up duplicate code sections!")
