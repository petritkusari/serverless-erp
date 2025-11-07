"""
Test Input Validation Implementation
Tests that operations properly validate inputs and return clear error messages
"""

import json
import boto3
import sys
import os
from datetime import datetime

# Set UTF-8 encoding for Windows console
if sys.platform == 'win32':
    os.system('chcp 65001 >nul 2>&1')
    sys.stdout.reconfigure(encoding='utf-8')

# Configure AWS
REGION = 'eu-central-1'
INVENTORY_FUNCTION = 'inventory_manage'
WAREHOUSE_FUNCTION = 'warehouse-manage'
TEST_LOCATION_ID = 'loc-8cf2cfcb-e53'
TEST_PRODUCT_ID = 'prd-test-001'
TEST_ORG_ID = 'org-c3ba6548'

lambda_client = boto3.client('lambda', region_name=REGION)

def invoke_inventory(operation, data, expect_error=False):
    """Helper to invoke inventory_manage Lambda"""
    payload = {
        'operation': operation,
        'data': data,
        'user_context': {'user_id': 'test-user'}
    }

    response = lambda_client.invoke(
        FunctionName=INVENTORY_FUNCTION,
        InvocationType='RequestResponse',
        Payload=json.dumps(payload)
    )

    result = json.loads(response['Payload'].read().decode('utf-8'))

    if expect_error:
        return result['statusCode'] == 400
    return result

def invoke_warehouse(operation, organization_id, data=None, expect_error=False, **kwargs):
    """Helper to invoke warehouse-manage Lambda"""
    payload = {
        'operation': operation,
        'organization_id': organization_id,
        'data': data or {},
        **kwargs
    }

    response = lambda_client.invoke(
        FunctionName=WAREHOUSE_FUNCTION,
        InvocationType='RequestResponse',
        Payload=json.dumps(payload)
    )

    result = json.loads(response['Payload'].read().decode('utf-8'))

    if expect_error:
        return result['statusCode'] == 400
    return result

def test_1_missing_required_fields():
    """Test 1: Missing required fields returns ValidationError"""
    print("\n" + "="*70)
    print("TEST 1: Missing required fields")
    print("="*70)

    tests_passed = 0
    tests_total = 0

    # Test inventory receipt without location_id
    print("\n1a. Receipt without location_id:")
    tests_total += 1
    if invoke_inventory('receipt', {'product_id': TEST_PRODUCT_ID, 'quantity': 10}, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    # Test inventory receipt without product_id
    print("\n1b. Receipt without product_id:")
    tests_total += 1
    if invoke_inventory('receipt', {'location_id': TEST_LOCATION_ID, 'quantity': 10}, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    # Test inventory receipt without quantity
    print("\n1c. Receipt without quantity:")
    tests_total += 1
    if invoke_inventory('receipt', {'location_id': TEST_LOCATION_ID, 'product_id': TEST_PRODUCT_ID}, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    # Test warehouse create without location_code
    print("\n1d. Warehouse create without location_code:")
    tests_total += 1
    if invoke_warehouse('create', TEST_ORG_ID, {'location_name': 'Test', 'location_type': 'Warehouse'}, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    print(f"\nTest 1 Result: {tests_passed}/{tests_total} passed")
    return tests_passed == tests_total

def test_2_invalid_id_formats():
    """Test 2: Invalid ID formats return ValidationError"""
    print("\n" + "="*70)
    print("TEST 2: Invalid ID formats")
    print("="*70)

    tests_passed = 0
    tests_total = 0

    # Test with invalid location_id (wrong prefix)
    print("\n2a. Receipt with invalid location_id (wrong prefix):")
    tests_total += 1
    if invoke_inventory('receipt', {'location_id': 'wrong-123', 'product_id': TEST_PRODUCT_ID, 'quantity': 10}, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    # Test with invalid product_id (too short)
    print("\n2b. Receipt with invalid product_id (too short):")
    tests_total += 1
    if invoke_inventory('receipt', {'location_id': TEST_LOCATION_ID, 'product_id': 'p-', 'quantity': 10}, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    # Test with invalid product_id (wrong prefix)
    print("\n2c. Receipt with invalid product_id (wrong prefix):")
    tests_total += 1
    if invoke_inventory('receipt', {'location_id': TEST_LOCATION_ID, 'product_id': 'loc-123456', 'quantity': 10}, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    print(f"\nTest 2 Result: {tests_passed}/{tests_total} passed")
    return tests_passed == tests_total

def test_3_invalid_quantity_values():
    """Test 3: Invalid quantity values return ValidationError"""
    print("\n" + "="*70)
    print("TEST 3: Invalid quantity values")
    print("="*70)

    tests_passed = 0
    tests_total = 0

    # Test with negative quantity
    print("\n3a. Receipt with negative quantity:")
    tests_total += 1
    if invoke_inventory('receipt', {'location_id': TEST_LOCATION_ID, 'product_id': TEST_PRODUCT_ID, 'quantity': -10}, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    # Test with zero quantity
    print("\n3b. Receipt with zero quantity:")
    tests_total += 1
    if invoke_inventory('receipt', {'location_id': TEST_LOCATION_ID, 'product_id': TEST_PRODUCT_ID, 'quantity': 0}, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    # Test issue with negative quantity
    print("\n3c. Issue with negative quantity:")
    tests_total += 1
    if invoke_inventory('issue', {'location_id': TEST_LOCATION_ID, 'product_id': TEST_PRODUCT_ID, 'quantity': -5}, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    print(f"\nTest 3 Result: {tests_passed}/{tests_total} passed")
    return tests_passed == tests_total

def test_4_invalid_location_type():
    """Test 4: Invalid location_type returns ValidationError"""
    print("\n" + "="*70)
    print("TEST 4: Invalid location_type")
    print("="*70)

    tests_passed = 0
    tests_total = 0

    # Test with invalid location_type
    print("\n4a. Create location with invalid type:")
    tests_total += 1
    if invoke_warehouse('create', TEST_ORG_ID, {
        'location_code': 'TEST-INVALID-TYPE',
        'location_name': 'Test Invalid Type',
        'location_type': 'InvalidType'
    }, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    print(f"\nTest 4 Result: {tests_passed}/{tests_total} passed")
    return tests_passed == tests_total

def test_5_transfer_same_location():
    """Test 5: Transfer to same location returns ValidationError"""
    print("\n" + "="*70)
    print("TEST 5: Transfer to same location")
    print("="*70)

    tests_passed = 0
    tests_total = 0

    # Test transfer to same location
    print("\n5a. Transfer to same location:")
    tests_total += 1
    if invoke_inventory('transfer', {
        'from_location_id': TEST_LOCATION_ID,
        'to_location_id': TEST_LOCATION_ID,
        'product_id': TEST_PRODUCT_ID,
        'quantity': 10
    }, expect_error=True):
        print("   ✓ PASSED: Returns 400 error")
        tests_passed += 1
    else:
        print("   ✗ FAILED: Should return 400 error")

    print(f"\nTest 5 Result: {tests_passed}/{tests_total} passed")
    return tests_passed == tests_total

def test_6_valid_inputs_still_work():
    """Test 6: Valid inputs still work correctly"""
    print("\n" + "="*70)
    print("TEST 6: Valid inputs still work")
    print("="*70)

    tests_passed = 0
    tests_total = 0

    # Test valid receipt
    print("\n6a. Valid receipt:")
    tests_total += 1
    result = invoke_inventory('receipt', {
        'location_id': TEST_LOCATION_ID,
        'product_id': TEST_PRODUCT_ID,
        'quantity': 5,
        'batch_info': {
            'batch_number': 'BATCH-VAL-TEST',
            'expiry_date': '2026-12-31T23:59:59Z',
            'cost_per_unit': 10.50
        },
        'idempotency_key': f'test-validation-{int(datetime.now().timestamp())}'
    })
    if result['statusCode'] == 200:
        print(f"   ✓ PASSED: Receipt successful")
        tests_passed += 1
    else:
        print(f"   ✗ FAILED: {result.get('body')}")

    # Test valid get_balance
    print("\n6b. Valid get_balance:")
    tests_total += 1
    result = invoke_inventory('get_balance', {
        'location_id': TEST_LOCATION_ID,
        'product_id': TEST_PRODUCT_ID
    })
    if result['statusCode'] == 200:
        body = json.loads(result['body'])
        print(f"   ✓ PASSED: Balance retrieved (qty: {body['balance']['quantity_on_hand']})")
        tests_passed += 1
    else:
        print(f"   ✗ FAILED: {result.get('body')}")

    print(f"\nTest 6 Result: {tests_passed}/{tests_total} passed")
    return tests_passed == tests_total

def main():
    """Run all validation tests"""
    print("\n" + "="*70)
    print("INPUT VALIDATION TEST SUITE")
    print("Testing that invalid inputs return clear validation errors")
    print("="*70)

    results = []

    # Run tests
    results.append(("Missing required fields", test_1_missing_required_fields()))
    results.append(("Invalid ID formats", test_2_invalid_id_formats()))
    results.append(("Invalid quantity values", test_3_invalid_quantity_values()))
    results.append(("Invalid location_type", test_4_invalid_location_type()))
    results.append(("Transfer to same location", test_5_transfer_same_location()))
    results.append(("Valid inputs still work", test_6_valid_inputs_still_work()))

    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)

    for test_name, passed in results:
        status = "✓ PASSED" if passed else "✗ FAILED"
        print(f"{status}: {test_name}")

    total_passed = sum(1 for _, passed in results if passed)
    total_tests = len(results)

    print(f"\nOverall: {total_passed}/{total_tests} test groups passed")

    if total_passed == total_tests:
        print("\n✓ ALL TESTS PASSED! Input validation is working correctly.")
        return 0
    else:
        print(f"\n✗ {total_tests - total_passed} test group(s) failed.")
        return 1

if __name__ == '__main__':
    exit_code = main()
    sys.exit(exit_code)
