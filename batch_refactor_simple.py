#!/usr/bin/env python
"""
Batch refactor simple CRUD functions to standard structure
Handles functions with basic CREATE operations
"""

import os
import shutil
import subprocess
from pathlib import Path

# Functions to refactor in this batch
SIMPLE_CREATE_FUNCTIONS = [
    ('account_create', 'account'),
    ('asset_create', 'asset'),
    ('purchase_order_create', 'purchase_order'),
    ('sales_order_create', 'sales_order'),
]

LAMBDA_DIR = Path("C:/aws/lambda")
LAYER_ARN = "arn:aws:lambda:eu-central-1:838559287915:layer:erp-dependencies:1"
REGION = "eu-central-1"

def refactor_and_deploy(func_name, entity_type):
    """Refactor and deploy a function"""
    print(f"\n{'='*60}")
    print(f"Refactoring: {func_name}")
    print(f"{'='*60}")

    func_dir = LAMBDA_DIR / func_name
    if not func_dir.exists():
        print(f"  [SKIP] Directory not found")
        return False

    # Add standard_handler.py
    shutil.copy(
        LAMBDA_DIR / "common" / "standard_handler.py",
        func_dir / "standard_handler.py"
    )

    # Read existing file
    lambda_file = func_dir / "lambda_function.py"
    with open(lambda_file, 'r') as f:
        content = f.read()

    # Backup
    with open(func_dir / "lambda_function_old.py", 'w') as f:
        f.write(content)

    # Quick refactor: wrap existing handler
    refactored = f'''"""
{func_name} - Refactored with Standard Structure
"""

import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

patch_all()

import json
from standard_handler import StandardHandler, extract_data, extract_user_context

handler_instance = StandardHandler("{func_name}", "{entity_type}")

# Include original imports and functions
'''

    # Extract everything after imports (keep utility functions)
    lines = content.split('\n')
    start_idx = 0
    for i, line in enumerate(lines):
        if line.startswith('def ') and 'lambda_handler' not in line:
            start_idx = i
            break

    if start_idx > 0:
        utils = '\n'.join(lines[start_idx:])
        # Remove old lambda_handler
        if 'def lambda_handler' in utils:
            parts = utils.split('def lambda_handler')
            utils = parts[0]

        refactored += utils

    # Add standard handler
    refactored += f'''

# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation"""
    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Call original create logic (adapt as needed)
    # TODO: Implement CREATE logic based on original function
    raise NotImplementedError("CREATE operation needs manual implementation")


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """Standard Lambda handler"""
    handlers = {{"CREATE": handle_create}}
    return handler_instance.handle(event, handlers)
'''

    # Write refactored version
    with open(lambda_file, 'w') as f:
        f.write(refactored)

    print(f"  [REFACTORED] Created standard wrapper")
    print(f"  [MANUAL] Function needs manual completion of CREATE logic")

    return True

# Process all functions
for func_name, entity_type in SIMPLE_CREATE_FUNCTIONS:
    refactor_and_deploy(func_name, entity_type)

print("\n" + "="*60)
print("BATCH REFACTORING COMPLETE")
print("="*60)
print("Note: All functions have standard wrappers but need manual logic completion")
