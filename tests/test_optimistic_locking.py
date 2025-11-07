"""
Test Optimistic Locking Implementation
Tests concurrent inventory updates with ETag-based optimistic locking

Run: python test_optimistic_locking.py
"""

import json
import boto3
import sys
import os
from decimal import Decimal
from datetime import datetime, timezone
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

# Set UTF-8 encoding for Windows console
if sys.platform == 'win32':
    os.system('chcp 65001 >nul 2>&1')
    sys.stdout.reconfigure(encoding='utf-8')

# Configure AWS
REGION = 'eu-central-1'
FUNCTION_NAME = 'inventory_manage'
TEST_LOCATION_ID = 'loc-8cf2cfcb-e53'  # Created test location
TEST_ORG_ID = 'org-c3ba6548'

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

def test_1_simple_receipt():
    """Test 1: Simple receipt with optimistic locking (should succeed)"""
    print("\n" + "="*80)
    print("TEST 1: Simple Receipt with Optimistic Locking")
    print("="*80)

    try:
        result = invoke_lambda('receipt', {
            'location_id': TEST_LOCATION_ID,
            'product_id': 'prd-test-lock',
            'quantity': 100,
            'batch_info': {
                'batch_number': 'BATCH-TEST-001',
                'expiry_date': '2026-12-31',
                'cost_per_unit': '10.00'
            },
            'reference_type': 'TEST',
            'reference_id': 'test-001'
        })

        if result['statusCode'] == 200 or result['statusCode'] == 201:
            body = json.loads(result['body'])
            print(f"✅ SUCCESS: Receipt completed")
            print(f"   Transaction ID: {body.get('transaction_id')}")
            print(f"   New balance: {body.get('balance', {}).get('quantity_on_hand', 'N/A')}")
            return True
        else:
            print(f"❌ FAILED: Status {result['statusCode']}")
            print(f"   Error: {result.get('body')}")
            return False

    except Exception as e:
        print(f"❌ EXCEPTION: {str(e)}")
        return False

def test_2_concurrent_receipts_sequential():
    """Test 2: Sequential receipts (should work without conflict)"""
    print("\n" + "="*80)
    print("TEST 2: Sequential Receipts (No Conflict Expected)")
    print("="*80)

    try:
        # Receipt 1
        result1 = invoke_lambda('receipt', {
            'location_id': TEST_LOCATION_ID,
            'product_id': 'prd-test-lock',
            'quantity': 10,
            'batch_info': {
                'batch_number': 'BATCH-TEST-001',
                'expiry_date': '2026-12-31',
                'cost_per_unit': '10.00'
            }
        })

        # Receipt 2 (after first completes)
        result2 = invoke_lambda('receipt', {
            'location_id': TEST_LOCATION_ID,
            'product_id': 'prd-test-lock',
            'quantity': 10,
            'batch_info': {
                'batch_number': 'BATCH-TEST-001',
                'expiry_date': '2026-12-31',
                'cost_per_unit': '10.00'
            }
        })

        if (result1['statusCode'] in [200, 201] and result2['statusCode'] in [200, 201]):
            body2 = json.loads(result2['body'])
            print(f"✅ SUCCESS: Both receipts completed sequentially")
            print(f"   Final balance: {body2.get('balance', {}).get('quantity_on_hand')}")
            return True
        else:
            print(f"❌ FAILED: One or both receipts failed")
            return False

    except Exception as e:
        print(f"❌ EXCEPTION: {str(e)}")
        return False

def concurrent_receipt(receipt_num):
    """Helper function for concurrent test"""
    try:
        result = invoke_lambda('receipt', {
            'location_id': TEST_LOCATION_ID,
            'product_id': 'prd-concurrent',
            'quantity': 10,
            'batch_info': {
                'batch_number': f'BATCH-CONCURRENT-{receipt_num}',
                'expiry_date': '2026-12-31',
                'cost_per_unit': '10.00'
            }
        })

        return {
            'receipt_num': receipt_num,
            'success': result['statusCode'] in [200, 201],
            'status_code': result['statusCode'],
            'body': json.loads(result['body']) if result['statusCode'] in [200, 201] else result.get('body')
        }
    except Exception as e:
        return {
            'receipt_num': receipt_num,
            'success': False,
            'error': str(e)
        }

def test_3_concurrent_receipts_parallel():
    """Test 3: Concurrent receipts with optimistic locking retry"""
    print("\n" + "="*80)
    print("TEST 3: Concurrent Parallel Receipts (Optimistic Locking Retry Expected)")
    print("="*80)
    print("Launching 10 simultaneous receipt operations...")
    print("Expected: Some may retry due to conflicts, but all should succeed\n")

    try:
        # Launch 10 concurrent receipts
        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(concurrent_receipt, i) for i in range(1, 11)]

            results = []
            for future in as_completed(futures):
                result = future.result()
                results.append(result)
                status = "✅ SUCCESS" if result['success'] else "❌ FAILED"
                print(f"   Receipt {result['receipt_num']}: {status}")

        # Check results
        successful = sum(1 for r in results if r['success'])
        failed = len(results) - successful

        print(f"\n📊 RESULTS:")
        print(f"   Total: {len(results)}")
        print(f"   Successful: {successful}")
        print(f"   Failed: {failed}")

        if successful == len(results):
            print(f"\n✅ TEST PASSED: All concurrent operations succeeded")
            print(f"   Optimistic locking handled conflicts correctly!")
            return True
        else:
            print(f"\n⚠️  TEST PARTIALLY FAILED: {failed} operations failed")
            return False

    except Exception as e:
        print(f"❌ EXCEPTION: {str(e)}")
        return False

def test_4_check_final_balance():
    """Test 4: Verify final balance is correct"""
    print("\n" + "="*80)
    print("TEST 4: Verify Final Balance")
    print("="*80)

    try:
        result = invoke_lambda('get_balance', {
            'location_id': TEST_LOCATION_ID,
            'product_id': 'prd-concurrent'
        })

        if result['statusCode'] == 200:
            body = json.loads(result['body'])
            balance = body.get('balance', {})

            qty_on_hand = balance.get('quantity_on_hand')
            batches = balance.get('batches', [])

            print(f"📦 FINAL BALANCE:")
            print(f"   Quantity on Hand: {qty_on_hand}")
            print(f"   Number of Batches: {len(batches)}")
            print(f"   Expected Quantity: 100 (10 receipts × 10 units)")

            if float(qty_on_hand) == 100.0:
                print(f"\n✅ TEST PASSED: Balance is correct!")
                print(f"   No lost updates - optimistic locking worked!")
                return True
            else:
                print(f"\n❌ TEST FAILED: Balance mismatch!")
                print(f"   This indicates lost updates (race condition)")
                return False
        else:
            print(f"❌ FAILED: Could not get balance")
            return False

    except Exception as e:
        print(f"❌ EXCEPTION: {str(e)}")
        return False

def main():
    """Run all tests"""
    print("\n" + "="*80)
    print("OPTIMISTIC LOCKING TEST SUITE")
    print("Testing inventory_manage Lambda with ETag-based optimistic locking")
    print("="*80)

    tests = [
        ("Simple Receipt", test_1_simple_receipt),
        ("Sequential Receipts", test_2_concurrent_receipts_sequential),
        ("Concurrent Receipts (10 parallel)", test_3_concurrent_receipts_parallel),
        ("Final Balance Verification", test_4_check_final_balance)
    ]

    results = []
    for test_name, test_func in tests:
        try:
            passed = test_func()
            results.append((test_name, passed))
        except Exception as e:
            print(f"\n❌ Test '{test_name}' crashed: {str(e)}")
            results.append((test_name, False))

        time.sleep(1)  # Small delay between tests

    # Summary
    print("\n" + "="*80)
    print("TEST SUMMARY")
    print("="*80)

    for test_name, passed in results:
        status = "✅ PASSED" if passed else "❌ FAILED"
        print(f"{status}: {test_name}")

    total_passed = sum(1 for _, passed in results if passed)
    total_tests = len(results)

    print(f"\nOverall: {total_passed}/{total_tests} tests passed")

    if total_passed == total_tests:
        print("\n🎉 ALL TESTS PASSED! Optimistic locking is working correctly.")
        return 0
    else:
        print(f"\n⚠️  {total_tests - total_passed} test(s) failed.")
        return 1

if __name__ == '__main__':
    exit_code = main()
    sys.exit(exit_code)
