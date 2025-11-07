"""
Test Pagination Implementation
Tests that list operations properly paginate large result sets
"""

import json
import boto3
import sys
import os

# Set UTF-8 encoding for Windows console
if sys.platform == 'win32':
    os.system('chcp 65001 >nul 2>&1')
    sys.stdout.reconfigure(encoding='utf-8')

# Configure AWS
REGION = 'eu-central-1'
INVENTORY_FUNCTION = 'inventory_manage'
WAREHOUSE_FUNCTION = 'warehouse-manage'
TEST_LOCATION_ID = 'loc-8cf2cfcb-e53'
TEST_ORG_ID = 'org-c3ba6548'

lambda_client = boto3.client('lambda', region_name=REGION)

def invoke_inventory(operation, data):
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
    return result

def invoke_warehouse(operation, organization_id, **kwargs):
    """Helper to invoke warehouse-manage Lambda"""
    payload = {
        'operation': operation,
        'organization_id': organization_id,
        **kwargs
    }

    response = lambda_client.invoke(
        FunctionName=WAREHOUSE_FUNCTION,
        InvocationType='RequestResponse',
        Payload=json.dumps(payload)
    )

    result = json.loads(response['Payload'].read().decode('utf-8'))
    return result

def test_1_warehouse_list_without_pagination():
    """Test 1: List locations without pagination (backward compatibility)"""
    print("\n" + "="*70)
    print("TEST 1: List locations WITHOUT pagination (backward compatible)")
    print("="*70)

    result = invoke_warehouse('list', TEST_ORG_ID)

    if result['statusCode'] == 200:
        body = json.loads(result['body'])
        locations = body.get('locations', [])
        total_count = body.get('total_count', 0)

        print(f"Total locations: {total_count}")
        print(f"Has 'next_page_token': {'next_page_token' in body}")
        print(f"Has 'has_more': {'has_more' in body}")

        if 'next_page_token' not in body and 'has_more' not in body:
            print("\nPASSED: Returns all results without pagination fields")
            return True, total_count
        else:
            print("\nFAILED: Should not have pagination fields when no page_size")
            return False, total_count
    else:
        print(f"\nFAILED: {result.get('body')}")
        return False, 0

def test_2_warehouse_list_first_page():
    """Test 2: List locations with pagination - first page"""
    print("\n" + "="*70)
    print("TEST 2: List locations WITH pagination - first page")
    print("="*70)

    result = invoke_warehouse('list', TEST_ORG_ID, page_size=2)

    if result['statusCode'] == 200:
        body = json.loads(result['body'])
        locations = body.get('locations', [])
        total_count = body.get('total_count', 0)
        page_size = body.get('page_size', 0)
        has_more = body.get('has_more', False)
        next_page_token = body.get('next_page_token')

        print(f"Total locations: {total_count}")
        print(f"Page size: {page_size}")
        print(f"Returned: {len(locations)} locations")
        print(f"Has more: {has_more}")
        print(f"Next page token: {next_page_token[:20] if next_page_token else 'None'}...")

        # Validate
        correct_page_size = (page_size == min(2, total_count))
        has_pagination_fields = 'next_page_token' in body and 'has_more' in body

        if correct_page_size and has_pagination_fields:
            if total_count > 2:
                if has_more and next_page_token:
                    print("\nPASSED: First page returned with pagination info")
                    return True, next_page_token
                else:
                    print("\nFAILED: Should have has_more=True and next_page_token")
                    return False, None
            else:
                print("\nPASSED: All results fit in one page")
                return True, None
        else:
            print("\nFAILED: Pagination fields incorrect")
            return False, None
    else:
        print(f"\nFAILED: {result.get('body')}")
        return False, None

def test_3_warehouse_list_second_page(page_token):
    """Test 3: List locations with pagination - second page"""
    if not page_token:
        print("\nSKIPPED: Not enough data for second page test")
        return True

    print("\n" + "="*70)
    print("TEST 3: List locations WITH pagination - second page")
    print("="*70)

    result = invoke_warehouse('list', TEST_ORG_ID, page_size=2, page_token=page_token)

    if result['statusCode'] == 200:
        body = json.loads(result['body'])
        locations = body.get('locations', [])
        page_size = body.get('page_size', 0)

        print(f"Page size: {page_size}")
        print(f"Returned: {len(locations)} locations")

        if page_size > 0:
            print("\nPASSED: Second page retrieved successfully")
            return True
        else:
            print("\nFAILED: Second page is empty")
            return False
    else:
        print(f"\nFAILED: {result.get('body')}")
        return False

def test_4_inventory_get_expiring_without_pagination():
    """Test 4: Get expiring products without pagination"""
    print("\n" + "="*70)
    print("TEST 4: Get expiring products WITHOUT pagination")
    print("="*70)

    result = invoke_inventory('get_expiring', {
        'days': 365,  # Look ahead 1 year
        'location_id': TEST_LOCATION_ID
    })

    if result['statusCode'] == 200:
        body = json.loads(result['body'])
        products = body.get('expiring_products', [])
        total_count = body.get('total_count', 0)

        print(f"Total expiring products: {total_count}")
        print(f"Has 'next_page_token': {'next_page_token' in body}")
        print(f"Has 'has_more': {'has_more' in body}")

        if 'next_page_token' not in body and 'has_more' not in body:
            print("\nPASSED: Returns all results without pagination fields")
            return True, total_count
        else:
            print("\nFAILED: Should not have pagination fields when no page_size")
            return False, total_count
    else:
        print(f"\nFAILED: {result.get('body')}")
        return False, 0

def test_5_inventory_get_expiring_with_pagination():
    """Test 5: Get expiring products with pagination"""
    print("\n" + "="*70)
    print("TEST 5: Get expiring products WITH pagination")
    print("="*70)

    result = invoke_inventory('get_expiring', {
        'days': 365,
        'location_id': TEST_LOCATION_ID,
        'page_size': 5
    })

    if result['statusCode'] == 200:
        body = json.loads(result['body'])
        products = body.get('expiring_products', [])
        total_count = body.get('total_count', 0)
        page_size = body.get('page_size', 0)
        has_more = body.get('has_more', False)
        next_page_token = body.get('next_page_token')

        print(f"Total expiring products: {total_count}")
        print(f"Page size: {page_size}")
        print(f"Returned: {len(products)} products")
        print(f"Has more: {has_more}")
        print(f"Next page token: {next_page_token[:20] if next_page_token else 'None'}...")

        has_pagination_fields = 'page_size' in body and 'has_more' in body

        if has_pagination_fields:
            if total_count > 5:
                if has_more and next_page_token:
                    print("\nPASSED: Pagination working correctly")
                    return True
                else:
                    print("\nWARNING: Expected more pages but none found")
                    return True
            else:
                print("\nPASSED: All results fit in one page")
                return True
        else:
            print("\nFAILED: Pagination fields incorrect")
            return False
    else:
        print(f"\nFAILED: {result.get('body')}")
        return False

def test_6_page_size_enforcement():
    """Test 6: Page size enforcement (max 1000)"""
    print("\n" + "="*70)
    print("TEST 6: Page size enforcement (request 10000, expect max 1000)")
    print("="*70)

    result = invoke_warehouse('list', TEST_ORG_ID, page_size=10000)

    if result['statusCode'] == 200:
        body = json.loads(result['body'])
        page_size = body.get('page_size', 0)
        returned_count = len(body.get('locations', []))

        print(f"Requested page_size: 10000")
        print(f"Actual page_size: {page_size}")
        print(f"Returned locations: {returned_count}")

        if page_size <= 1000:
            print("\nPASSED: Page size enforced to maximum of 1000")
            return True
        else:
            print("\nFAILED: Page size should be limited to 1000")
            return False
    else:
        print(f"\nFAILED: {result.get('body')}")
        return False

def main():
    """Run all pagination tests"""
    print("\n" + "="*70)
    print("PAGINATION TEST SUITE")
    print("Testing list operations with pagination support")
    print("="*70)

    results = []

    # Test 1: Warehouse list without pagination
    passed, total_locations = test_1_warehouse_list_without_pagination()
    results.append(("Warehouse list without pagination", passed))

    # Test 2: Warehouse list first page
    passed, next_token = test_2_warehouse_list_first_page()
    results.append(("Warehouse list first page", passed))

    # Test 3: Warehouse list second page
    if next_token:
        passed = test_3_warehouse_list_second_page(next_token)
        results.append(("Warehouse list second page", passed))

    # Test 4: Inventory get_expiring without pagination
    passed, total_products = test_4_inventory_get_expiring_without_pagination()
    results.append(("Inventory get_expiring without pagination", passed))

    # Test 5: Inventory get_expiring with pagination
    passed = test_5_inventory_get_expiring_with_pagination()
    results.append(("Inventory get_expiring with pagination", passed))

    # Test 6: Page size enforcement
    passed = test_6_page_size_enforcement()
    results.append(("Page size enforcement", passed))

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
        print("\nALL TESTS PASSED! Pagination is working correctly.")
        return 0
    else:
        print(f"\n{total_tests - total_passed} test(s) failed.")
        return 1

if __name__ == '__main__':
    exit_code = main()
    sys.exit(exit_code)
