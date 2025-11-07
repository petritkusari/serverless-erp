#!/usr/bin/env python
"""
Lambda Function Test Suite
Tests all updated Lambda functions
"""

import os
import sys
import json
import subprocess
from pathlib import Path
import time

# Configuration
REGION = "eu-central-1"
TEST_DIR = Path("C:/aws/tests")
RESULTS_DIR = Path("C:/aws/test-results")

# Create results directory
RESULTS_DIR.mkdir(exist_ok=True)

# Test counter
pass_count = 0
fail_count = 0

print("=" * 60)
print("   Lambda Function Test Suite")
print("   Testing Production-Ready Updates")
print("=" * 60)
print()

def test_lambda(func_name, test_file, test_name):
    """Test a Lambda function"""
    global pass_count, fail_count

    print("-" * 60)
    print(f"Testing: {test_name}")
    print(f"   Function: {func_name}")
    print(f"   Payload: {test_file}")
    print("-" * 60)

    # Check if test file exists
    test_path = TEST_DIR / test_file
    if not test_path.exists():
        print(f"[FAIL]: Test file not found: {test_file}")
        fail_count += 1
        return

    # Invoke Lambda
    response_file = RESULTS_DIR / f"response-{func_name}-{int(time.time())}.json"

    try:
        result = subprocess.run([
            'aws', 'lambda', 'invoke',
            '--function-name', func_name,
            '--payload', f'file://{test_path}',
            '--region', REGION,
            '--cli-binary-format', 'raw-in-base64-out',
            str(response_file)
        ], capture_output=True, text=True, timeout=30)

        if result.returncode == 0:
            print("   [OK] Lambda invoked successfully")

            # Check response
            if response_file.exists():
                with open(response_file, 'r') as f:
                    response = json.load(f)

                status_code = response.get('statusCode', 0)

                if status_code in [200, 201]:
                    print(f"   [PASS]: Status code {status_code}")
                    pass_count += 1

                    # Show response snippet
                    print("   Response:")
                    print(json.dumps(response, indent=2)[:500])
                else:
                    print(f"   [FAIL]: Status code {status_code}")
                    fail_count += 1

                    # Show error
                    print("   Error:")
                    print(json.dumps(response, indent=2)[:800])
            else:
                print("   [FAIL]: No response file")
                fail_count += 1
        else:
            print(f"   [FAIL]: Lambda invocation failed: {result.stderr}")
            fail_count += 1

    except subprocess.TimeoutExpired:
        print("   [FAIL]: Lambda invocation timeout")
        fail_count += 1
    except Exception as e:
        print(f"   [FAIL]: {e}")
        fail_count += 1

    print()

# Run Tests
print("Running test suite...")
print()

# Test 1: goods_issue_create
test_lambda("goods_issue_create", "test-goods-issue-v2.json", "Goods Issue")

# Test 2: goods_receipt_create
test_lambda("goods_receipt_create", "test-goods-receipt.json", "Goods Receipt")

# Test 3: goods_return_create
test_lambda("goods_return_create", "test-goods-return.json", "Goods Return")

# Test 4: inventory_adjustment_create
test_lambda("inventory_adjustment_create", "test-inventory-adjustment.json", "Inventory Adjustment")

# Test 5: cash_receipt_create
test_lambda("cash_receipt_create", "test-cash-receipt.json", "Cash Receipt")

# Test 6: bank_statement_import
test_lambda("bank_statement_import", "test-bank-statement-import.json", "Bank Statement Import")

print("=" * 60)
print("   Test Summary")
print("=" * 60)
print()
print(f"[PASS] Tests Passed: {pass_count}")
print(f"[FAIL] Tests Failed: {fail_count}")
print()

# Check Step Functions executions
print("Checking Step Functions executions...")
print()

try:
    result = subprocess.run([
        'aws', 'stepfunctions', 'list-executions',
        '--state-machine-arn', 'arn:aws:states:eu-central-1:838559287915:stateMachine:GoodsIssuePostingWorkflow',
        '--max-results', '5',
        '--region', REGION,
        '--query', 'executions[].{Name:name,Status:status,StartDate:startDate}',
        '--output', 'table'
    ], capture_output=True, text=True, timeout=30)

    if result.returncode == 0:
        print(result.stdout)
    else:
        print("No executions found")
except Exception as e:
    print(f"Could not check Step Functions: {e}")

print()

if fail_count == 0:
    print("[SUCCESS] ALL TESTS PASSED!")
    sys.exit(0)
else:
    print("[WARNING] SOME TESTS FAILED")
    print(f"Check results in: {RESULTS_DIR}")
    sys.exit(1)
