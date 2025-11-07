#!/usr/bin/env python3
"""
Clean up duplicate code sections in complete_final_test.py
"""

print("Reading complete_final_test.py...")
with open('complete_final_test.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

print("\nCleaning up duplicates...\n")

# Track lines to remove
lines_to_remove = []

# ===================================
# CLEANUP 1: Remove duplicate bank_statement_import lines (1391-1396)
# ===================================
print("1. Removing duplicate bank_statement_import code...")
for i, line in enumerate(lines):
    if i >= 1390 and i <= 1395:  # Lines 1391-1396 (0-indexed: 1390-1395)
        if '"amount": 100.0' in line or '"type": "credit"' in line or ']' in line or '}' in line:
            if i not in lines_to_remove:
                lines_to_remove.append(i)

# ===================================
# CLEANUP 2: Remove duplicate inventory-transfer if statements
# ===================================
print("2. Removing duplicate inventory-transfer if statements...")
found_first_transfer_if = False
for i, line in enumerate(lines):
    if 'if test_data.get("location_code") and test_data.get("product_id")' in line and 'inventory-transfer' in lines[i-1] if i > 0 else False:
        if not found_first_transfer_if:
            found_first_transfer_if = True
        else:
            # This is a duplicate, mark for removal
            lines_to_remove.append(i)

# Remove lines in reverse order to preserve indices
for i in sorted(set(lines_to_remove), reverse=True):
    print(f"   Removing line {i+1}: {lines[i].strip()[:60]}")
    del lines[i]

print("\nWriting cleaned complete_final_test.py...")
with open('complete_final_test.py', 'w', encoding='utf-8') as f:
    f.writelines(lines)

print(f"\n[OK] Removed {len(set(lines_to_remove))} duplicate lines!")
