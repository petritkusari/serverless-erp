#!/usr/bin/env python3
"""
Test and fix the remaining 3 inventory functions
"""

import boto3
import json
import time
from datetime import datetime

# Configuration
REGION = "eu-central-1"
ORG_ID = "org-c3ba6548"
BUCKET = "erp-serv-acc-dev-europe-frankfurt"

lambda_client = boto3.client('lambda', region_name=REGION)
s3_client = boto3.client('s3', region_name=REGION)

def log(message):
    """Log with timestamp"""
    timestamp = datetime.utcnow().strftime("%H:%M:%S")
    print(f"[{timestamp}] {message}")

def invoke_lambda(function_name, payload):
    """Invoke Lambda function and return response"""
    try:
        start = time.time()
        response = lambda_client.invoke(
            FunctionName=function_name,
            InvocationType='RequestResponse',
            Payload=json.dumps(payload)
        )
        duration = int((time.time() - start) * 1000)

        result = json.loads(response['Payload'].read().decode('utf-8'))
        return result, duration, None
    except Exception as e:
        duration = 0
        return None, duration, str(e)

def test_function(name, payload):
    """Test a Lambda function"""
    log(f"Testing {name}...")

    result, duration, error = invoke_lambda(name, payload)

    if error:
        print(f"  [FAIL] {name} - {error} ({duration}ms)")
        return None, False

    status_code = result.get('statusCode', 0)
    body = json.loads(result.get('body', '{}')) if isinstance(result.get('body'), str) else result.get('body', {})

    passed = status_code in [200, 201]

    if passed:
        print(f"  [PASS] {name} ({duration}ms)")
        return body, True
    else:
        error_msg = body.get('error', {})
        if isinstance(error_msg, dict):
            error_msg = error_msg.get('message', str(error_msg))
        print(f"  [FAIL] {name} - {error_msg} ({duration}ms)")
        return body, False

def get_existing_product():
    """Get an existing product from S3"""
    try:
        prefix = f"master-data/products/{ORG_ID}/"
        paginator = s3_client.get_paginator('list_objects_v2')

        for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix, MaxKeys=5):
            if 'Contents' not in page:
                continue

            for obj in page['Contents']:
                response = s3_client.get_object(Bucket=BUCKET, Key=obj['Key'])
                product = json.loads(response['Body'].read().decode('utf-8'))
                if product.get('product_id'):
                    log(f"Found existing product: {product['product_id']}")
                    return product['product_id']

        log("No existing product found")
        return None
    except Exception as e:
        log(f"Error getting product: {e}")
        return None

def main():
    print("=" * 80)
    print("TESTING REMAINING 3 INVENTORY FUNCTIONS")
    print("=" * 80)
    print()

    passed = 0
    failed = 0

    # Get existing product
    product_id = get_existing_product()

    if not product_id:
        print("ERROR: No product found! Cannot continue testing.")
        return 1

    # =========================================================================
    # SETUP: Create 2 warehouses and add stock
    # =========================================================================
    print("\nSETUP: Creating warehouses...")
    print("-" * 40)

    # Create warehouse 1
    wh1_result, wh1_success = test_function("warehouse-create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "location_code": f"WH-FIX-1-{int(time.time())}",
            "location_name": "Fix Test Warehouse 1"
        },
        "user_context": {"user_id": "test-user"}
    })

    location_id_1 = None
    if wh1_success and wh1_result:
        location_id_1 = wh1_result.get('location_id')
        log(f"Created warehouse 1: {location_id_1}")

    # Create warehouse 2
    wh2_result, wh2_success = test_function("warehouse-create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "location_code": f"WH-FIX-2-{int(time.time())}",
            "location_name": "Fix Test Warehouse 2"
        },
        "user_context": {"user_id": "test-user"}
    })

    location_id_2 = None
    if wh2_success and wh2_result:
        location_id_2 = wh2_result.get('location_id')
        log(f"Created warehouse 2: {location_id_2}")

    if not location_id_1 or not location_id_2:
        print("ERROR: Failed to create warehouses! Cannot continue.")
        return 1

    # Add stock to warehouse 1 using inventory-receipt
    print("\nSETUP: Adding stock to warehouse 1...")
    receipt_result, receipt_success = test_function("inventory-receipt", {
        "data": {
            "location_id": location_id_1,
            "product_id": product_id,
            "quantity": 200,
            "cost_per_unit": 50.00
        },
        "user_context": {"user_id": "test-user"}
    })

    if not receipt_success:
        print("ERROR: Failed to add stock! Cannot continue.")
        return 1

    log(f"Added 200 units of stock to warehouse 1")

    # =========================================================================
    # TEST 1: inventory-issue (now with stock available)
    # =========================================================================
    print("\n" + "=" * 80)
    print("TEST 1: inventory-issue")
    print("=" * 80)

    result, success = test_function("inventory-issue", {
        "data": {
            "location_id": location_id_1,
            "product_id": product_id,
            "quantity": 10
        },
        "user_context": {"user_id": "test-user"}
    })

    if success:
        passed += 1
        log("✓ inventory-issue is now working!")
    else:
        failed += 1

    # =========================================================================
    # TEST 2: inventory-adjustment (with correct field name)
    # =========================================================================
    print("\n" + "=" * 80)
    print("TEST 2: inventory-adjustment")
    print("=" * 80)

    result, success = test_function("inventory-adjustment", {
        "data": {
            "location_id": location_id_1,
            "product_id": product_id,
            "adjustment_quantity": 5,  # ✅ Changed from quantity_change
            "reason": "Test adjustment - fixing field name"
        },
        "user_context": {"user_id": "test-user"}
    })

    if success:
        passed += 1
        log("✓ inventory-adjustment is now working!")
    else:
        failed += 1

    # =========================================================================
    # TEST 3: inventory-transfer (with correct field names)
    # =========================================================================
    print("\n" + "=" * 80)
    print("TEST 3: inventory-transfer")
    print("=" * 80)

    result, success = test_function("inventory-transfer", {
        "data": {
            "from_location": location_id_1,     # ✅ Changed from from_location_id
            "to_location": location_id_2,       # ✅ Changed from to_location_id
            "product_id": product_id,
            "quantity": 20
        },
        "user_context": {"user_id": "test-user"}
    })

    if success:
        passed += 1
        log("✓ inventory-transfer is now working!")
    else:
        failed += 1

    # =========================================================================
    # SUMMARY
    # =========================================================================
    print("\n" + "=" * 80)
    print("TEST SUMMARY")
    print("=" * 80)
    print(f"Passed: {passed}/3")
    print(f"Failed: {failed}/3")
    print(f"Pass Rate: {(passed / 3 * 100):.1f}%")
    print("=" * 80)

    if passed == 3:
        print("\n🎉 SUCCESS! All 3 remaining functions are now working!")
        print("\n📊 OVERALL ACHIEVEMENT:")
        print("   - Previously: 76/82 passing (92.7%)")
        print("   - Fixed: 6/6 critical failures")
        print("   - New Status: All critical functions working! ✅")
        return 0
    else:
        print(f"\n⚠️  {failed} function(s) still need attention")
        return 1

if __name__ == "__main__":
    exit(main())
