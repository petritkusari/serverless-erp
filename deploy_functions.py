#!/usr/bin/env python
"""
Deploy Updated Lambda Functions
Uses Python zipfile to create packages and AWS CLI to deploy
"""

import os
import sys
import json
import subprocess
import zipfile
from pathlib import Path
import time

# Configuration
REGION = "eu-central-1"
LAMBDA_DIR = Path("C:/aws/lambda")
DEPLOY_DIR = Path("C:/aws/deploy")

# Functions to deploy
FUNCTIONS = [
    "goods_issue_create",
    "goods_receipt_create",
    "goods_return_create",
    "inventory_adjustment_create",
    "cash_receipt_create",
    "bank_statement_import"
]

# Create deploy directory
DEPLOY_DIR.mkdir(exist_ok=True)

# Counters
success_count = 0
fail_count = 0

print("=" * 60)
print("   Lambda Function Deployment Script")
print("   Deploying Production-Ready Updates")
print("=" * 60)
print()

print(f"Functions to deploy: {len(FUNCTIONS)}")
print()

def create_zip(source_dir, zip_path):
    """Create deployment zip file"""
    exclude_patterns = [
        '.git', '.pyc', '__pycache__',
        '.backup', '.pre-xray-backup', 'test_'
    ]

    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(source_dir):
            # Remove excluded directories
            dirs[:] = [d for d in dirs if not any(p in d for p in exclude_patterns)]

            for file in files:
                # Skip excluded files
                if any(p in file for p in exclude_patterns):
                    continue

                file_path = os.path.join(root, file)
                arcname = os.path.relpath(file_path, source_dir)
                zipf.write(file_path, arcname)

    return zip_path.stat().st_size

def deploy_function(func_name):
    """Deploy a single Lambda function"""
    global success_count, fail_count

    print("-" * 60)
    print(f"Processing: {func_name}")
    print("-" * 60)

    func_dir = LAMBDA_DIR / func_name
    zip_file = DEPLOY_DIR / f"{func_name}.zip"

    # Check if function directory exists
    if not func_dir.exists():
        print(f"ERROR: Directory not found: {func_dir}")
        fail_count += 1
        return

    # Create zip package
    print("   Creating deployment package...")

    try:
        # Remove old zip if exists
        if zip_file.exists():
            zip_file.unlink()

        # Create new zip
        size = create_zip(func_dir, zip_file)
        size_mb = size / (1024 * 1024)

        print(f"   [OK] Package created: {size_mb:.2f} MB")

    except Exception as e:
        print(f"   [ERROR] Failed to create zip: {e}")
        fail_count += 1
        return

    # Deploy to AWS
    print("   Deploying to AWS Lambda...")

    try:
        result = subprocess.run([
            'aws', 'lambda', 'update-function-code',
            '--function-name', func_name,
            '--zip-file', f'fileb://{zip_file}',
            '--region', REGION,
            '--output', 'json'
        ], capture_output=True, text=True, timeout=60)

        if result.returncode == 0:
            print("   [OK] Deployed successfully")
            success_count += 1

            # Wait for function to be ready
            print("   Waiting for function to be ready...")

            wait_result = subprocess.run([
                'aws', 'lambda', 'wait', 'function-updated',
                '--function-name', func_name,
                '--region', REGION
            ], capture_output=True, timeout=120)

            if wait_result.returncode == 0:
                print("   [OK] Function ready")
            else:
                print("   [WARN] Timeout waiting for function")

        else:
            print(f"   [ERROR] Deployment failed")
            print(f"   {result.stderr}")
            fail_count += 1

    except subprocess.TimeoutExpired:
        print("   [ERROR] Deployment timeout")
        fail_count += 1
    except Exception as e:
        print(f"   [ERROR] {e}")
        fail_count += 1

    print()

# Deploy all functions
for func in FUNCTIONS:
    deploy_function(func)

# Summary
print("=" * 60)
print("   Deployment Summary")
print("=" * 60)
print()
print(f"[OK] Successfully deployed: {success_count}")
print(f"[FAIL] Failed deployments: {fail_count}")
print()

if fail_count == 0:
    print("SUCCESS: ALL FUNCTIONS DEPLOYED!")
    print()
    print("Next steps:")
    print("  1. Run test suite: python run_tests.py")
    print("  2. Check CloudWatch logs")
    print("  3. Verify Step Functions executions")
    sys.exit(0)
else:
    print("WARNING: SOME DEPLOYMENTS FAILED")
    print("Please check error messages above")
    sys.exit(1)
