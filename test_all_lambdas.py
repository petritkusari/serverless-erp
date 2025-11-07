#!/usr/bin/env python
"""
Comprehensive Lambda Function Test Suite
Tests ALL Lambda functions in AWS account
"""

import json
import subprocess
import time
from pathlib import Path

REGION = "eu-central-1"
RESULTS_DIR = Path("C:/aws/all-test-results")
RESULTS_DIR.mkdir(exist_ok=True)

# Already tested - skip these
TESTED = {
    'goods_issue_create', 'goods_receipt_create', 'goods_return_create',
    'inventory_adjustment_create', 'cash_receipt_create', 'bank_statement_import'
}

# Test payloads organized by function type
TEST_PAYLOADS = {
    # Warehouse functions
    'warehouse-list': {'operation': 'LIST', 'organization_id': 'org-c3ba6548'},
    'warehouse-get': {'operation': 'GET', 'organization_id': 'org-c3ba6548', 'warehouse_id': 'loc-464f5f5c-337'},
    'warehouse-get-by-code': {'operation': 'GET_BY_CODE', 'organization_id': 'org-c3ba6548', 'warehouse_code': 'WH-001'},
    'warehouse-statistics': {'operation': 'GET_STATISTICS', 'organization_id': 'org-c3ba6548', 'warehouse_id': 'loc-464f5f5c-337'},

    # Inventory query functions
    'inventory-balance': {'operation': 'GET_BALANCE', 'organization_id': 'org-c3ba6548', 'location_id': 'loc-464f5f5c-337', 'product_id': 'prd-aspirin-500mg'},
    'inventory-expiring': {'operation': 'GET_EXPIRING', 'organization_id': 'org-c3ba6548', 'days': 30},

    # Product functions
    'products_get': {'operation': 'GET', 'organization_id': 'org-c3ba6548', 'product_id': 'prd-aspirin-500mg'},

    # Party functions
    'get_party': {'operation': 'GET', 'organization_id': 'org-c3ba6548', 'party_id': 'party-001'},

    # Organization functions
    'get_organization': {'operation': 'GET', 'organization_id': 'org-c3ba6548'},

    # Invoice functions
    'invoice_list': {'operation': 'LIST', 'organization_id': 'org-c3ba6548', 'limit': 10},

    # Bill functions
    'bill_list': {'operation': 'LIST', 'organization_id': 'org-c3ba6548', 'limit': 10},

    # Journal Entry functions
    'journal_entry_list': {'operation': 'LIST', 'organization_id': 'org-c3ba6548', 'limit': 10},

    # Account functions
    'account_list': {'operation': 'LIST', 'organization_id': 'org-c3ba6548'},

    # Customer functions
    'customer_list': {'operation': 'LIST', 'organization_id': 'org-c3ba6548', 'limit': 10},

    # Asset functions
    'asset_list': {'operation': 'LIST', 'organization_id': 'org-c3ba6548', 'limit': 10},

    # Posting queue functions
    'posting_queue_manage': {'operation': 'LIST', 'organization_id': 'org-c3ba6548', 'status': 'PENDING'},
}

results = {'pass': 0, 'fail': 0, 'skip': 0, 'details': []}

def test_function(func_name):
    """Test a single Lambda function"""
    if func_name in TESTED:
        results['skip'] += 1
        print(f"[SKIP] {func_name} - already tested")
        return

    payload = TEST_PAYLOADS.get(func_name, {})
    if not payload:
        payload = {'operation': 'LIST', 'organization_id': 'org-c3ba6548'}

    print(f"\n[TEST] {func_name}")

    # Create temp payload file
    payload_file = RESULTS_DIR / f"payload-{func_name}.json"
    with open(payload_file, 'w') as f:
        json.dump(payload, f)

    # Invoke function
    response_file = RESULTS_DIR / f"response-{func_name}.json"

    try:
        result = subprocess.run([
            'aws', 'lambda', 'invoke',
            '--function-name', func_name,
            '--payload', f'file://{payload_file}',
            '--region', REGION,
            '--cli-binary-format', 'raw-in-base64-out',
            str(response_file)
        ], capture_output=True, text=True, timeout=30)

        if result.returncode != 0:
            print(f"  [FAIL] Invocation failed: {result.stderr}")
            results['fail'] += 1
            results['details'].append({
                'function': func_name,
                'status': 'FAIL',
                'error': result.stderr
            })
            return

        # Check response
        if response_file.exists():
            with open(response_file, 'r') as f:
                response = json.load(f)

            status_code = response.get('statusCode', 0)

            if status_code in [200, 201]:
                print(f"  [PASS] Status {status_code}")
                results['pass'] += 1
                results['details'].append({
                    'function': func_name,
                    'status': 'PASS',
                    'status_code': status_code
                })
            else:
                error = response.get('body', response.get('errorMessage', 'Unknown error'))
                print(f"  [FAIL] Status {status_code}: {error[:100]}")
                results['fail'] += 1
                results['details'].append({
                    'function': func_name,
                    'status': 'FAIL',
                    'status_code': status_code,
                    'error': error
                })
        else:
            print(f"  [FAIL] No response")
            results['fail'] += 1

    except subprocess.TimeoutExpired:
        print(f"  [FAIL] Timeout")
        results['fail'] += 1
    except Exception as e:
        print(f"  [FAIL] {e}")
        results['fail'] += 1

# Get all functions
print("Getting Lambda functions list...")
result = subprocess.run([
    'aws', 'lambda', 'list-functions',
    '--region', REGION,
    '--query', 'Functions[].FunctionName',
    '--output', 'text'
], capture_output=True, text=True)

functions = result.stdout.strip().split()
print(f"\nFound {len(functions)} Lambda functions")
print(f"Already tested: {len(TESTED)}")
print(f"To test: {len(functions) - len(TESTED)}\n")

# Test priority functions first
priority = ['warehouse-list', 'warehouse-get', 'inventory-balance', 'products_get', 'invoice_list', 'account_list']
other_functions = [f for f in functions if f not in priority and f not in TESTED]

# Test in order: priority first, then others
for func in priority:
    if func in functions:
        test_function(func)

for func in sorted(other_functions):
    test_function(func)

# Summary
print("\n" + "="*60)
print("TEST SUMMARY")
print("="*60)
print(f"Passed: {results['pass']}")
print(f"Failed: {results['fail']}")
print(f"Skipped: {results['skip']}")
print(f"Total: {len(functions)}")
print(f"Pass Rate: {results['pass']}/{len(functions) - results['skip']} ({100*results['pass']/(len(functions)-results['skip']) if len(functions) > results['skip'] else 0:.1f}%)")

# Save results
with open(RESULTS_DIR / 'test_results.json', 'w') as f:
    json.dump(results, f, indent=2)

print(f"\nDetailed results saved to: {RESULTS_DIR / 'test_results.json'}")
