#!/usr/bin/env python3
"""
Add AWS X-Ray tracing to Lambda functions
Automatically instruments Lambda code with X-Ray SDK
"""

import os
import re
from pathlib import Path

def add_xray_to_lambda(file_path):
    """Add X-Ray instrumentation to a Lambda function"""

    print(f"\nProcessing: {file_path}")

    # Read file
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()

    # Check if already has X-Ray
    if 'from aws_xray_sdk.core import xray_recorder' in content:
        print("  [SKIP] Already has X-Ray instrumentation")
        return False

    # Backup original
    backup_path = str(file_path) + '.pre-xray-backup'
    with open(backup_path, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f"  [BACKUP] Created: {backup_path}")

    # Add X-Ray imports at the top
    if 'import boto3' in content:
        # Add X-Ray import after boto3
        content = content.replace(
            'import boto3',
            '''import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()'''
        )
        print("  [ADDED] X-Ray imports and patching")
    else:
        print("  [WARNING] No boto3 import found - adding at top")
        # Add imports at the very beginning
        content = '''import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

''' + content

    # Add X-Ray decorator to lambda_handler
    if 'def lambda_handler(' in content:
        # Find the lambda_handler function
        pattern = r'(def lambda_handler\(event, context\):)'
        replacement = r'@xray_recorder.capture("lambda_handler")\n\1'
        content = re.sub(pattern, replacement, content)
        print("  [ADDED] @xray_recorder.capture decorator to lambda_handler")

    # Add X-Ray subsegments to main operations
    # This is optional but adds more granular tracing

    # Look for common operation patterns and add subsegments
    operations = [
        ('def handle_receipt', 'handle_receipt'),
        ('def handle_issue', 'handle_issue'),
        ('def handle_adjustment', 'handle_adjustment'),
        ('def handle_transfer', 'handle_transfer'),
        ('def handle_create', 'handle_create'),
        ('def handle_update', 'handle_update'),
        ('def handle_delete', 'handle_delete'),
        ('def handle_list', 'handle_list'),
        ('def handle_get', 'handle_get'),
    ]

    for pattern, operation_name in operations:
        if pattern in content and f'@xray_recorder.capture("{operation_name}")' not in content:
            content = content.replace(
                pattern,
                f'    @xray_recorder.capture("{operation_name}")\n    {pattern}'
            )
            print(f"  [ADDED] X-Ray capture for {operation_name}")

    # Write updated content
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)

    print(f"  [UPDATED] X-Ray instrumentation added")
    return True

def main():
    print("=" * 80)
    print("AWS X-Ray Lambda Instrumentation")
    print("=" * 80)
    print("\nAdding X-Ray tracing to all Lambda functions...")

    lambda_dir = Path('C:/aws/lambda')

    # Find all lambda_function.py files
    lambda_files = list(lambda_dir.glob('*/lambda_function.py'))

    print(f"\nFound {len(lambda_files)} Lambda functions")

    updated_count = 0

    for lambda_file in lambda_files:
        if add_xray_to_lambda(lambda_file):
            updated_count += 1

    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Processed: {len(lambda_files)} Lambda functions")
    print(f"Updated: {updated_count} functions")
    print(f"Already instrumented: {len(lambda_files) - updated_count} functions")

    print("\n[NEXT STEPS]")
    print("1. Install X-Ray SDK in Lambda layers or each function")
    print("2. Enable active tracing on Lambda configurations")
    print("3. Redeploy all updated Lambda functions")
    print("4. View traces in AWS X-Ray console")

if __name__ == '__main__':
    main()
