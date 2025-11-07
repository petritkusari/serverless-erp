#!/usr/bin/env python
"""
Redeploy Lambda functions with critical bugs fixed
"""
import subprocess
import time
from pathlib import Path

REGION = "eu-central-1"
LAYER_ARN = "arn:aws:lambda:eu-central-1:838559287915:layer:erp-dependencies:1"

# Functions to redeploy (import errors + syntax error fixed)
FUNCTIONS = [
    'products_get',
    'sales_invoice_create',
    'update-party',
    'get_party'
]

def deploy_function(func_name):
    """Deploy a single Lambda function"""
    print(f"\n{'='*60}")
    print(f"Deploying: {func_name}")
    print(f"{'='*60}")

    func_dir = Path(f"C:/aws/lambda/{func_name}")
    if not func_dir.exists():
        print(f"  [ERROR] Directory not found: {func_dir}")
        return False

    # Create deployment package
    zip_file = Path(f"C:/aws/{func_name}.zip")

    # Remove old zip if exists
    if zip_file.exists():
        zip_file.unlink()

    # Create new zip with all files
    print(f"  Creating deployment package...")
    result = subprocess.run([
        'python', '-m', 'zipfile', '-c',
        str(zip_file),
        '.'
    ], cwd=func_dir, capture_output=True, text=True)

    if result.returncode != 0:
        print(f"  [ERROR] Failed to create zip: {result.stderr}")
        return False

    print(f"  Created: {zip_file} ({zip_file.stat().st_size} bytes)")

    # Update Lambda function
    print(f"  Updating Lambda function code...")
    result = subprocess.run([
        'aws', 'lambda', 'update-function-code',
        '--function-name', func_name,
        '--zip-file', f'fileb://{zip_file}',
        '--region', REGION
    ], capture_output=True, text=True)

    if result.returncode != 0:
        print(f"  [ERROR] Failed to update function: {result.stderr}")
        return False

    print(f"  [SUCCESS] Code updated")

    # Wait for function to be ready
    print(f"  Waiting for function to be ready...")
    time.sleep(3)

    # Ensure layer is attached
    print(f"  Verifying layer configuration...")
    result = subprocess.run([
        'aws', 'lambda', 'update-function-configuration',
        '--function-name', func_name,
        '--layers', LAYER_ARN,
        '--region', REGION
    ], capture_output=True, text=True)

    if result.returncode != 0:
        print(f"  [WARNING] Layer update issue: {result.stderr}")
    else:
        print(f"  [SUCCESS] Layer verified")

    print(f"\n  [SUCCESS] {func_name} deployed successfully")
    return True

# Deploy all functions
print("="*60)
print("REDEPLOYING 4 CRITICAL LAMBDA FUNCTIONS")
print("="*60)

success = 0
failed = 0

for func in FUNCTIONS:
    if deploy_function(func):
        success += 1
    else:
        failed += 1
    time.sleep(2)  # Brief pause between deployments

# Summary
print("\n" + "="*60)
print("DEPLOYMENT SUMMARY")
print("="*60)
print(f"Successful: {success}/{len(FUNCTIONS)}")
print(f"Failed: {failed}/{len(FUNCTIONS)}")

if success == len(FUNCTIONS):
    print("\n[SUCCESS] ALL FUNCTIONS DEPLOYED SUCCESSFULLY")
else:
    print(f"\n[WARNING] {failed} FUNCTIONS FAILED")
