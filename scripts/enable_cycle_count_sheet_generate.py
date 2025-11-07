#!/usr/bin/env python3
"""
Enable cycle_count_sheet_generate test
"""
import re

print("Reading complete_final_test.py...")
with open('complete_final_test.py', 'r', encoding='utf-8') as f:
    content = f.read()

print("Enabling cycle_count_sheet_generate test...")

# Replace the skip with an actual test
old_text = '''    # Cycle Count Sheet Generate - Skip (creates persistent data)
    skip_function("CycleCount", "cycle_count_sheet_generate", "Skipped to avoid creating duplicate persistent data")'''

new_text = '''    # Cycle Count Sheet Generate - Test with unique timestamp code
    test_function("CycleCount", "cycle_count_sheet_generate", {
        "organization_id": ORG_ID,
        "operation": "CREATE",
        "data": {
            "cycle_count_sheet_code": f"CC-TEST-{int(time.time())}",
            "cycle_count_sheet_name": "Test Cycle Count Sheet"
        }
    }, "Generate cycle count sheet")'''

content = content.replace(old_text, new_text)

print("Writing updated complete_final_test.py...")
with open('complete_final_test.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("[OK] cycle_count_sheet_generate test enabled!")
