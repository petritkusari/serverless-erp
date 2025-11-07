#!/usr/bin/env python3
"""
Fix syntax errors in complete_final_test.py
"""

print("Reading complete_final_test.py...")
with open('complete_final_test.py', 'r', encoding='utf-8') as f:
    content = f.read()

print("\nFixing syntax errors...\n")

# ===================================
# FIX 1: Remove duplicate comment lines for journal_entry_reverse
# ===================================
print("1. Removing duplicate journal_entry_reverse comments...")
old_comments = '''    # Journal Entry Reverse - Skip (requires existing journal entry)
    # journal_entry_reverse - Create entry then reverse
    # journal_entry_reverse - Create entry then reverse
    # journal_entry_reverse - Create entry then reverse'''

new_comments = '''    # Journal Entry Reverse - Create entry then reverse'''

content = content.replace(old_comments, new_comments)

# ===================================
# FIX 2: Remove duplicate else block for journal_entry_reverse
# ===================================
print("2. Removing duplicate else block...")
old_duplicate_else = '''    else:
        skip_function("Financial", "journal_entry_reverse", "Could not create test journal entry")

    else:
        skip_function("Financial", "journal_entry_reverse", "Could not create test journal entry")'''

new_single_else = '''    else:
        skip_function("Financial", "journal_entry_reverse", "Could not create test journal entry")'''

content = content.replace(old_duplicate_else, new_single_else)

print("\nWriting fixed complete_final_test.py...")
with open('complete_final_test.py', 'w', encoding='utf-8') as f:
    f.write(content)

print("\n[OK] Fixed syntax errors!")
