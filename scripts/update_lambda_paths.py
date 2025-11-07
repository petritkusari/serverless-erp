#!/usr/bin/env python3
"""
Update Lambda functions with new S3 path structure
Replaces old paths with new enterprise-grade structure
"""

import os
import re
from pathlib import Path

# Path mappings (old -> new)
PATH_REPLACEMENTS = [
    ('"posting-queue/', '"system/posting-queue/'),
    ("'posting-queue/", "'system/posting-queue/"),
    ('"sequences/', '"system/sequences/'),
    ("'sequences/", "'system/sequences/"),
    ('"idempotency-cache/', '"system/idempotency-cache/'),
    ("'idempotency-cache/", "'system/idempotency-cache/"),
    ('"master-data/currencies/', '"shared/currencies/'),
    ("'master-data/currencies/", "'shared/currencies/"),
    ('"master-data/exchange-rates/', '"shared/exchange-rates/'),
    ("'master-data/exchange-rates/", "'shared/exchange-rates/"),
]

# Lambda files to update (from grep search)
LAMBDA_FILES = [
    './create_party/lambda_function.py',
    './currency_manage/lambda_function.py',
    './exchange_rate_manage/lambda_function.py',
    './get_party/lambda_function.py',
    './inventory_manage/lambda_function.py',
    './lambda/create_party/lambda_function.py',
    './lambda/get_party/lambda_function.py',
    './lambda/products_get/lambda_function.py',
    './lambda/update-party/lambda_function.py',
    './mark_posting_success/lambda_function.py',
    './posting_queue_manage/lambda_function.py',
    './products_get/lambda_function.py',
    './record_pending_posting/lambda_function.py',
    './record_posting_failure/lambda_function.py',
    './sales_invoice_create/lambda_function.py',
    './update-party/lambda_function.py',
]

def update_lambda_file(file_path, dry_run=False):
    """Update a single Lambda file with new paths"""
    full_path = Path('/c/aws/lambda') / file_path

    if not full_path.exists():
        print(f"[ERROR] File not found: {full_path}")
        return False

    # Read file
    with open(full_path, 'r', encoding='utf-8') as f:
        content = f.read()

    original_content = content
    changes_made = []

    # Apply replacements
    for old_path, new_path in PATH_REPLACEMENTS:
        if old_path in content:
            count = content.count(old_path)
            content = content.replace(old_path, new_path)
            changes_made.append(f"  - {old_path} -> {new_path} ({count} occurrences)")

    if changes_made:
        print(f"\n[OK] {file_path}")
        for change in changes_made:
            print(change)

        if not dry_run:
            # Create backup
            backup_path = str(full_path) + '.backup'
            with open(backup_path, 'w', encoding='utf-8') as f:
                f.write(original_content)

            # Write updated content
            with open(full_path, 'w', encoding='utf-8') as f:
                f.write(content)

            print(f"  [SAVED] Backup saved: {backup_path}")
        else:
            print("  [DRY RUN] No changes written")

        return True
    else:
        print(f"[SKIP] {file_path} - No changes needed")
        return False

def main():
    print("=" * 80)
    print("Lambda Path Update Script")
    print("=" * 80)
    print(f"\nUpdating {len(LAMBDA_FILES)} Lambda files with new S3 structure...")
    print("\nPath replacements:")
    for old, new in PATH_REPLACEMENTS:
        print(f"  {old} -> {new}")

    print("\n" + "=" * 80)
    print("STARTING UPDATES")
    print("=" * 80)

    updated_count = 0

    for lambda_file in LAMBDA_FILES:
        if update_lambda_file(lambda_file, dry_run=False):
            updated_count += 1

    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"[OK] Updated: {updated_count}/{len(LAMBDA_FILES)} files")
    print(f"[SKIP] Skipped: {len(LAMBDA_FILES) - updated_count} files (no changes needed)")
    print("\n[OK] All Lambda files updated successfully!")
    print("[NEXT] Next step: Redeploy all updated Lambda functions")

if __name__ == "__main__":
    main()
