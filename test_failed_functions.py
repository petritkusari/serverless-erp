#!/usr/bin/env python3
"""
Test script for the 6 failing functions
Fixes the test payloads to match function requirements
"""

import boto3
import json
import time
import base64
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

def get_existing_warehouse():
    """Get an existing warehouse from S3"""
    try:
        prefix = f"master-data/warehouses/{ORG_ID}/"
        paginator = s3_client.get_paginator('list_objects_v2')

        for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix, MaxKeys=5):
            if 'Contents' not in page:
                continue

            for obj in page['Contents']:
                response = s3_client.get_object(Bucket=BUCKET, Key=obj['Key'])
                warehouse = json.loads(response['Body'].read().decode('utf-8'))
                if warehouse.get('location_id'):
                    log(f"Found existing warehouse: {warehouse['location_id']}")
                    return warehouse['location_id']

        log("No existing warehouse found")
        return None
    except Exception as e:
        log(f"Error getting warehouse: {e}")
        return None

def main():
    print("=" * 80)
    print("TESTING 6 PREVIOUSLY FAILING FUNCTIONS")
    print("=" * 80)
    print()

    passed = 0
    failed = 0

    # Get existing entities
    product_id = get_existing_product()
    location_id = get_existing_warehouse()

    # =========================================================================
    # 1. TEST journal_entry_reverse
    # =========================================================================
    print("\n1. Testing journal_entry_reverse...")
    print("-" * 40)

    # First create a journal entry
    je_result, je_success = test_function("journal_entry_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "entry_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "description": "Test journal entry for reversal",
            "lines": [
                {
                    "account_code": "1000",
                    "account_name": "Cash",
                    "debit": 100.00,
                    "credit": 0.00
                },
                {
                    "account_code": "4000",
                    "account_name": "Revenue",
                    "debit": 0.00,
                    "credit": 100.00
                }
            ]
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    if je_success and je_result and je_result.get('data', {}).get('journal_entry_id'):
        # Now reverse it
        result, success = test_function("journal_entry_reverse", {
            "organization_id": ORG_ID,
            "original_entry_id": je_result['data']['journal_entry_id'],
            "original_entry_date": je_result['data']['entry_date'],
            "reversal_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "reversal_reason": "Test reversal",
            "user_id": "test-user"
        })

        if success:
            passed += 1
        else:
            failed += 1
    else:
        print("  [SKIP] journal_entry_reverse - Failed to create test journal entry")
        failed += 1

    # =========================================================================
    # 2. TEST bank_statement_import
    # =========================================================================
    print("\n2. Testing bank_statement_import...")
    print("-" * 40)

    # Create a test bank account first
    ba_result, ba_success = test_function("bank_account_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "account_name": "Test Bank Account for Import",
            "account_number": f"TEST-{int(time.time())}",
            "bank_name": "Test Bank",
            "currency": "USD",
            "account_type": "CHECKING"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    if ba_success and ba_result and ba_result.get('data', {}).get('bank_account_id'):
        # Create minimal test CSV
        csv_data = "Date,Description,Amount,Type,Balance\n10/01/2025,Test Payment,100.00,CREDIT,1000.00"
        csv_base64 = base64.b64encode(csv_data.encode('utf-8')).decode('utf-8')

        result, success = test_function("bank_statement_import", {
            "operation": "IMPORT_CSV",
            "bank_account_id": ba_result['data']['bank_account_id'],
            "file_content_base64": csv_base64,
            "bank_format": "CHASE",
            "auto_match": False,
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })

        if success:
            passed += 1
        else:
            failed += 1
    else:
        print("  [SKIP] bank_statement_import - Failed to create test bank account")
        failed += 1

    # =========================================================================
    # 3. TEST inventory-receipt
    # =========================================================================
    print("\n3. Testing inventory-receipt...")
    print("-" * 40)

    if product_id and location_id:
        result, success = test_function("inventory-receipt", {
            "operation": "RECEIPT",
            "organization_id": ORG_ID,
            "data": {
                "receipt_id": f"IR-{int(time.time())}",
                "location_id": location_id,
                "items": [
                    {
                        "product_id": product_id,
                        "quantity": 10,
                        "unit_price": 50.00
                    }
                ]
            },
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })

        if success:
            passed += 1
        else:
            failed += 1
    else:
        print("  [SKIP] inventory-receipt - Missing product or warehouse")
        failed += 1

    # =========================================================================
    # 4. TEST inventory-issue
    # =========================================================================
    print("\n4. Testing inventory-issue...")
    print("-" * 40)

    if product_id and location_id:
        result, success = test_function("inventory-issue", {
            "operation": "ISSUE",
            "organization_id": ORG_ID,
            "data": {
                "issue_id": f"II-{int(time.time())}",
                "location_id": location_id,
                "items": [
                    {
                        "product_id": product_id,
                        "quantity": 5
                    }
                ]
            },
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })

        if success:
            passed += 1
        else:
            failed += 1
    else:
        print("  [SKIP] inventory-issue - Missing product or warehouse")
        failed += 1

    # =========================================================================
    # 5. TEST inventory-adjustment
    # =========================================================================
    print("\n5. Testing inventory-adjustment...")
    print("-" * 40)

    if product_id and location_id:
        result, success = test_function("inventory-adjustment", {
            "operation": "ADJUST",
            "organization_id": ORG_ID,
            "data": {
                "adjustment_id": f"IA-{int(time.time())}",
                "location_id": location_id,
                "adjustments": [
                    {
                        "product_id": product_id,
                        "quantity_change": 3,
                        "reason": "Test adjustment"
                    }
                ]
            },
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })

        if success:
            passed += 1
        else:
            failed += 1
    else:
        print("  [SKIP] inventory-adjustment - Missing product or warehouse")
        failed += 1

    # =========================================================================
    # 6. TEST inventory-transfer
    # =========================================================================
    print("\n6. Testing inventory-transfer...")
    print("-" * 40)

    # Get two warehouses
    if location_id:
        # Try to create a second warehouse
        wh2_result, wh2_success = test_function("warehouse-create", {
            "operation": "CREATE",
            "organization_id": ORG_ID,
            "data": {
                "location_code": f"WH-TRANSFER-{int(time.time())}",
                "location_name": "Transfer Test Warehouse"
            },
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })

        if wh2_success and wh2_result and wh2_result.get('data', {}).get('location_id'):
            location_id_2 = wh2_result['data']['location_id']

            result, success = test_function("inventory-transfer", {
                "operation": "TRANSFER",
                "organization_id": ORG_ID,
                "data": {
                    "transfer_id": f"IT-{int(time.time())}",
                    "from_location_id": location_id,
                    "to_location_id": location_id_2,
                    "items": [
                        {
                            "product_id": product_id,
                            "quantity": 2
                        }
                    ] if product_id else []
                },
                "user_context": {"user_id": "test-user", "principal": "test@example.com"}
            })

            if success:
                passed += 1
            else:
                failed += 1
        else:
            print("  [SKIP] inventory-transfer - Failed to create second warehouse")
            failed += 1
    else:
        print("  [SKIP] inventory-transfer - No warehouse available")
        failed += 1

    # =========================================================================
    # SUMMARY
    # =========================================================================
    print("\n" + "=" * 80)
    print("TEST SUMMARY")
    print("=" * 80)
    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total: {passed + failed}")
    print(f"Pass Rate: {(passed / (passed + failed) * 100) if (passed + failed) > 0 else 0:.1f}%")
    print("=" * 80)

if __name__ == "__main__":
    main()
