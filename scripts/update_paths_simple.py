#!/usr/bin/env python3
import os

# Files to update
files = [
    'lambda/create_party/lambda_function.py',
    'lambda/currency_manage/lambda_function.py',
    'lambda/exchange_rate_manage/lambda_function.py',
    'lambda/get_party/lambda_function.py',
    'lambda/inventory_manage/lambda_function.py',
    'lambda/mark_posting_success/lambda_function.py',
    'lambda/posting_queue_manage/lambda_function.py',
    'lambda/products_get/lambda_function.py',
    'lambda/record_pending_posting/lambda_function.py',
    'lambda/record_posting_failure/lambda_function.py',
    'lambda/sales_invoice_create/lambda_function.py',
    'lambda/update-party/lambda_function.py',
    'lambda/lambda/create_party/lambda_function.py',
    'lambda/lambda/get_party/lambda_function.py',
    'lambda/lambda/products_get/lambda_function.py',
    'lambda/lambda/update-party/lambda_function.py',
]

# Replacements
replacements = [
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

base_dir = 'C:/aws'
updated = 0

for file_path in files:
    full_path = os.path.join(base_dir, file_path)

    if not os.path.exists(full_path):
        print(f"[SKIP] File not found: {file_path}")
        continue

    with open(full_path, 'r', encoding='utf-8') as f:
        content = f.read()

    original = content
    changes = []

    for old, new in replacements:
        if old in content:
            count = content.count(old)
            content = content.replace(old, new)
            changes.append(f"{old} -> {new} ({count}x)")

    if content != original:
        with open(full_path, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"[OK] {file_path}")
        for c in changes:
            print(f"     {c}")
        updated += 1
    else:
        print(f"[NO CHANGE] {file_path}")

print(f"\nUpdated {updated}/{len(files)} files")
