"""
Test Idempotency Implementation
Tests that duplicate requests are handled correctly and don't cause double-processing
"""

import json
import boto3
import time
import sys
import os

# Set UTF-8 encoding for Windows console
if sys.platform == 'win32':
    os.system('chcp 65001 >nul 2>&1')
    sys.stdout.reconfigure(encoding='utf-8')

# Configure AWS
REGION = 'eu-central-1'
FUNCTION_NAME = 'inventory_manage'
TEST_LOCATION_ID = 'loc-8cf2cfcb-e53'
TEST_PRODUCT_ID = 'prd-test-001'

lambda_client = boto3.client('lambda', region_name=REGION)

def invoke_lambda(operation, data, user_context=None):
    """Helper to invoke inventory_manage Lambda"""
    payload = {
        'operation': operation,
        'data': data,
        'user_context': user_context or {'user_id': 'test-user'}
    }

    response = lambda_client.invoke(
        FunctionName=FUNCTION_NAME,
        InvocationType='RequestResponse',
        Payload=json.dumps(payload)
    )

    result = json.loads(response['Payload'].read().decode('utf-8'))
    return result

def get_balance():
    """Get current balance"""
    result = invoke_lambda('get_balance', {
        'location_id': TEST_LOCATION_ID,
        'product_id': TEST_PRODUCT_ID
    })

    if result['statusCode'] == 200:
        body = json.loads(result['body'])
        return float(body.get('balance', {}).get('quantity_on_hand', 0))
    return None

def test_1_without_idempotency_key():
    """Test 1: Normal receipt without idempotency key"""
    print("\n" + "="*70)
    print("TEST 1: Receipt without idempotency key (normal processing)")
    print("="*70)

    initial_balance = get_balance()
    print(f"Initial balance: {initial_balance}")

    result = invoke_lambda('receipt', {
        'location_id': TEST_LOCATION_ID,
        'product_id': TEST_PRODUCT_ID,
        'quantity': 10,
        'batch_info': {
            'batch_number': 'IDEM-TEST-001',
            'expiry_date': '2026-12-31',
            'cost_per_unit': '10.00'
        }
    })

    if result['statusCode'] in [200, 201]:
        body = json.loads(result['body'])
        new_balance = float(body.get('balance', {}).get('quantity_on_hand', 0))
        print(f"New balance: {new_balance}")
        print(f"Change: +{new_balance - initial_balance}")

        if new_balance == initial_balance + 10:
            print("PASSED: Receipt processed correctly")
            return True
        else:
            print("FAILED: Balance incorrect")
            return False
    else:
        print(f"FAILED: {result.get('body')}")
        return False

def test_2_first_request_with_idempotency_key():
    """Test 2: First request with idempotency key"""
    print("\n" + "="*70)
    print("TEST 2: First receipt WITH idempotency key")
    print("="*70)

    initial_balance = get_balance()
    print(f"Initial balance: {initial_balance}")

    idempotency_key = f"test-idempotency-{int(time.time())}"
    print(f"Idempotency key: {idempotency_key}")

    result = invoke_lambda('receipt', {
        'location_id': TEST_LOCATION_ID,
        'product_id': TEST_PRODUCT_ID,
        'quantity': 10,
        'idempotency_key': idempotency_key,
        'batch_info': {
            'batch_number': 'IDEM-TEST-002',
            'expiry_date': '2026-12-31',
            'cost_per_unit': '10.00'
        }
    })

    if result['statusCode'] in [200, 201]:
        body = json.loads(result['body'])
        new_balance = float(body.get('balance', {}).get('quantity_on_hand', 0))
        transaction_id = body.get('transaction_id')

        print(f"New balance: {new_balance}")
        print(f"Transaction ID: {transaction_id}")
        print(f"Change: +{new_balance - initial_balance}")

        if new_balance == initial_balance + 10:
            print("PASSED: First request processed and cached")
            return True, idempotency_key, transaction_id, new_balance
        else:
            print("FAILED: Balance incorrect")
            return False, None, None, None
    else:
        print(f"FAILED: {result.get('body')}")
        return False, None, None, None

def test_3_duplicate_request_with_same_key(idempotency_key, expected_transaction_id, expected_balance):
    """Test 3: Duplicate request with same idempotency key (should return cached result)"""
    print("\n" + "="*70)
    print("TEST 3: DUPLICATE receipt with SAME idempotency key")
    print("="*70)

    print(f"Idempotency key: {idempotency_key}")
    print(f"Expected behavior: Return cached result, NO new transaction")

    initial_balance = get_balance()
    print(f"Balance before duplicate request: {initial_balance}")

    # Send EXACT same request again
    result = invoke_lambda('receipt', {
        'location_id': TEST_LOCATION_ID,
        'product_id': TEST_PRODUCT_ID,
        'quantity': 10,  # Same quantity
        'idempotency_key': idempotency_key,  # SAME KEY
        'batch_info': {
            'batch_number': 'IDEM-TEST-002',
            'expiry_date': '2026-12-31',
            'cost_per_unit': '10.00'
        }
    })

    if result['statusCode'] in [200, 201]:
        body = json.loads(result['body'])
        new_balance = float(body.get('balance', {}).get('quantity_on_hand', 0))
        transaction_id = body.get('transaction_id')

        print(f"Balance after duplicate request: {new_balance}")
        print(f"Transaction ID: {transaction_id}")

        # Critical checks:
        # 1. Balance should NOT change (cached response)
        # 2. Transaction ID should be the SAME (cached response)

        balance_unchanged = (new_balance == initial_balance)
        same_transaction = (transaction_id == expected_transaction_id)

        print(f"\nValidation:")
        print(f"  Balance unchanged: {balance_unchanged} (expected: True)")
        print(f"  Same transaction ID: {same_transaction} (expected: True)")

        if balance_unchanged and same_transaction:
            print("\nPASSED: Idempotency worked! Duplicate prevented.")
            print("  - No double-processing occurred")
            print("  - Cached response returned")
            return True
        else:
            print("\nFAILED: Idempotency BROKEN!")
            if not balance_unchanged:
                print(f"  - Balance changed ({initial_balance} -> {new_balance})")
                print("  - Duplicate transaction was processed!")
            if not same_transaction:
                print(f"  - Different transaction ID ({expected_transaction_id} -> {transaction_id})")
            return False
    else:
        print(f"FAILED: {result.get('body')}")
        return False

def test_4_different_key_processes_normally(idempotency_key):
    """Test 4: Different idempotency key should process normally"""
    print("\n" + "="*70)
    print("TEST 4: Same operation with DIFFERENT idempotency key")
    print("="*70)

    print(f"Previous key: {idempotency_key}")
    new_key = f"{idempotency_key}-different"
    print(f"New key: {new_key}")

    initial_balance = get_balance()
    print(f"Initial balance: {initial_balance}")

    result = invoke_lambda('receipt', {
        'location_id': TEST_LOCATION_ID,
        'product_id': TEST_PRODUCT_ID,
        'quantity': 10,
        'idempotency_key': new_key,  # DIFFERENT KEY
        'batch_info': {
            'batch_number': 'IDEM-TEST-003',
            'expiry_date': '2026-12-31',
            'cost_per_unit': '10.00'
        }
    })

    if result['statusCode'] in [200, 201]:
        body = json.loads(result['body'])
        new_balance = float(body.get('balance', {}).get('quantity_on_hand', 0))

        print(f"New balance: {new_balance}")
        print(f"Change: +{new_balance - initial_balance}")

        if new_balance == initial_balance + 10:
            print("PASSED: Different key processed as new operation")
            return True
        else:
            print("FAILED: Balance incorrect")
            return False
    else:
        print(f"FAILED: {result.get('body')}")
        return False

def test_5_multiple_rapid_duplicates(idempotency_key, expected_transaction_id):
    """Test 5: Multiple rapid duplicate requests"""
    print("\n" + "="*70)
    print("TEST 5: Multiple rapid duplicate requests (stress test)")
    print("="*70)

    print(f"Sending 5 duplicate requests with key: {idempotency_key}")

    initial_balance = get_balance()
    print(f"Initial balance: {initial_balance}")

    results = []
    for i in range(5):
        result = invoke_lambda('receipt', {
            'location_id': TEST_LOCATION_ID,
            'product_id': TEST_PRODUCT_ID,
            'quantity': 10,
            'idempotency_key': idempotency_key,
            'batch_info': {
                'batch_number': 'IDEM-TEST-002',
                'expiry_date': '2026-12-31',
                'cost_per_unit': '10.00'
            }
        })
        results.append(result)

    final_balance = get_balance()
    print(f"Final balance: {final_balance}")

    # All should return success
    all_success = all(r['statusCode'] in [200, 201] for r in results)

    # All should have same transaction ID
    transaction_ids = [json.loads(r['body']).get('transaction_id') for r in results if r['statusCode'] in [200, 201]]
    same_transaction = all(tid == expected_transaction_id for tid in transaction_ids)

    # Balance should not change
    balance_unchanged = (final_balance == initial_balance)

    print(f"\nValidation:")
    print(f"  All requests succeeded: {all_success}")
    print(f"  All same transaction ID: {same_transaction}")
    print(f"  Balance unchanged: {balance_unchanged}")

    if all_success and same_transaction and balance_unchanged:
        print("\nPASSED: Multiple duplicates handled correctly")
        return True
    else:
        print("\nFAILED: Issues with multiple duplicates")
        return False

def main():
    """Run all idempotency tests"""
    print("\n" + "="*70)
    print("IDEMPOTENCY TEST SUITE")
    print("Testing S3-based idempotency with 24-hour TTL")
    print("="*70)

    results = []

    # Test 1: Normal operation without idempotency
    passed = test_1_without_idempotency_key()
    results.append(("Without idempotency key", passed))
    time.sleep(1)

    # Test 2: First request with idempotency key
    passed, idem_key, txn_id, balance = test_2_first_request_with_idempotency_key()
    results.append(("First request with key", passed))
    time.sleep(1)

    if passed and idem_key:
        # Test 3: Duplicate request (CRITICAL TEST)
        passed = test_3_duplicate_request_with_same_key(idem_key, txn_id, balance)
        results.append(("Duplicate prevention", passed))
        time.sleep(1)

        # Test 4: Different key
        passed = test_4_different_key_processes_normally(idem_key)
        results.append(("Different key processes", passed))
        time.sleep(1)

        # Test 5: Multiple rapid duplicates
        passed = test_5_multiple_rapid_duplicates(idem_key, txn_id)
        results.append(("Multiple rapid duplicates", passed))

    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)

    for test_name, passed in results:
        status = "PASSED" if passed else "FAILED"
        print(f"{status}: {test_name}")

    total_passed = sum(1 for _, passed in results if passed)
    total_tests = len(results)

    print(f"\nOverall: {total_passed}/{total_tests} tests passed")

    if total_passed == total_tests:
        print("\nALL TESTS PASSED! Idempotency is working correctly.")
        return 0
    else:
        print(f"\n{total_tests - total_passed} test(s) failed.")
        return 1

if __name__ == '__main__':
    exit_code = main()
    sys.exit(exit_code)
