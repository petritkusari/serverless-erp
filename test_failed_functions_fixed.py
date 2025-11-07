#!/usr/bin/env python3
"""
Test script for the 6 failing functions - FIXED VERSION
Uses correct payloads and prerequisites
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

def get_existing_journal_entry():
    """Get an existing posted journal entry from S3"""
    try:
        prefix = f"transactions/journal-entries/{ORG_ID}/"
        paginator = s3_client.get_paginator('list_objects_v2')

        for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix, MaxKeys=50):
            if 'Contents' not in page:
                continue

            for obj in page['Contents']:
                if obj['Key'].endswith('.json'):
                    response = s3_client.get_object(Bucket=BUCKET, Key=obj['Key'])
                    je = json.loads(response['Body'].read().decode('utf-8'))

                    # Find a posted entry that hasn't been reversed
                    if (je.get('status') == 'posted' and
                        not je.get('reversal_info', {}).get('reversed_by')):
                        log(f"Found journal entry: {je['journal_entry_id']} from {je['entry_date']}")
                        return je

        log("No suitable journal entry found")
        return None
    except Exception as e:
        log(f"Error getting journal entry: {e}")
        return None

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
                    log(f"Found product: {product['product_id']}")
                    return product['product_id']

        log("No product found")
        return None
    except Exception as e:
        log(f"Error getting product: {e}")
        return None

def get_existing_bank_account():
    """Get existing bank account from S3"""
    try:
        prefix = f"master-data/bank-accounts/{ORG_ID}/"
        paginator = s3_client.get_paginator('list_objects_v2')

        for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix, MaxKeys=5):
            if 'Contents' not in page:
                continue

            for obj in page['Contents']:
                response = s3_client.get_object(Bucket=BUCKET, Key=obj['Key'])
                account = json.loads(response['Body'].read().decode('utf-8'))
                if account.get('bank_account_id'):
                    log(f"Found bank account: {account['bank_account_id']}")
                    return account['bank_account_id']

        log("No bank account found")
        return None
    except Exception as e:
        log(f"Error getting bank account: {e}")
        return None

def main():
    print("=" * 80)
    print("TESTING 6 PREVIOUSLY FAILING FUNCTIONS - FIXED VERSION")
    print("=" * 80)
    print()

    passed = 0
    failed = 0

    # Get existing entities
    product_id = get_existing_product()

    # =========================================================================
    # 1. TEST journal_entry_reverse
    # =========================================================================
    print("\n1. Testing journal_entry_reverse...")
    print("-" * 40)

    je = get_existing_journal_entry()

    if je:
        result, success = test_function("journal_entry_reverse", {
            "organization_id": ORG_ID,
            "original_entry_id": je['journal_entry_id'],
            "original_entry_date": je['entry_date'],
            "reversal_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "reversal_reason": "Test reversal for automated testing",
            "user_id": "test-user"
        })

        if success:
            passed += 1
        else:
            failed += 1
    else:
        print("  [SKIP] journal_entry_reverse - No suitable journal entry found")
        failed += 1

    # =========================================================================
    # 2. TEST bank_statement_import
    # =========================================================================
    print("\n2. Testing bank_statement_import...")
    print("-" * 40)

    bank_account_id = get_existing_bank_account()

    if bank_account_id:
        # Create minimal test CSV
        csv_data = "Date,Description,Amount,Type,Balance\n11/01/2025,Test Payment,100.00,CREDIT,1000.00"
        csv_base64 = base64.b64encode(csv_data.encode('utf-8')).decode('utf-8')

        result, success = test_function("bank_statement_import", {
            "operation": "IMPORT_CSV",
            "bank_account_id": bank_account_id,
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
        print("  [SKIP] bank_statement_import - No bank account found")
        failed += 1

    # =========================================================================
    # 3-6. TEST inventory microservices (need to create warehouses first)
    # =========================================================================
    print("\n3-6. Testing inventory microservices...")
    print("-" * 40)

    # Create test warehouse 1
    wh1_result, wh1_success = test_function("warehouse-create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "location_code": f"WH-TEST-1-{int(time.time())}",
            "location_name": "Test Warehouse 1 for Inventory"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    location_id_1 = None
    if wh1_success and wh1_result:
        location_id_1 = wh1_result.get('location_id')
        log(f"Created warehouse 1: {location_id_1}")

    # Create test warehouse 2 for transfer
    wh2_result, wh2_success = test_function("warehouse-create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "location_code": f"WH-TEST-2-{int(time.time())}",
            "location_name": "Test Warehouse 2 for Transfer"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    location_id_2 = None
    if wh2_success and wh2_result:
        location_id_2 = wh2_result.get('location_id')
        log(f"Created warehouse 2: {location_id_2}")

    # 3. inventory-receipt
    print("\n3. Testing inventory-receipt...")
    if product_id and location_id_1:
        result, success = test_function("inventory-receipt", {
            "operation": "RECEIPT",
            "organization_id": ORG_ID,
            "data": {
                "receipt_id": f"IR-TEST-{int(time.time())}",
                "location_id": location_id_1,
                "items": [
                    {
                        "product_id": product_id,
                        "quantity": 100,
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

    # 4. inventory-issue
    print("\n4. Testing inventory-issue...")
    if product_id and location_id_1:
        result, success = test_function("inventory-issue", {
            "operation": "ISSUE",
            "organization_id": ORG_ID,
            "data": {
                "issue_id": f"II-TEST-{int(time.time())}",
                "location_id": location_id_1,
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

    # 5. inventory-adjustment
    print("\n5. Testing inventory-adjustment...")
    if product_id and location_id_1:
        result, success = test_function("inventory-adjustment", {
            "operation": "ADJUST",
            "organization_id": ORG_ID,
            "data": {
                "adjustment_id": f"IA-TEST-{int(time.time())}",
                "location_id": location_id_1,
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

    # 6. inventory-transfer
    print("\n6. Testing inventory-transfer...")
    if product_id and location_id_1 and location_id_2:
        result, success = test_function("inventory-transfer", {
            "operation": "TRANSFER",
            "organization_id": ORG_ID,
            "data": {
                "transfer_id": f"IT-TEST-{int(time.time())}",
                "from_location_id": location_id_1,
                "to_location_id": location_id_2,
                "items": [
                    {
                        "product_id": product_id,
                        "quantity": 2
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
        print("  [SKIP] inventory-transfer - Missing product or warehouses")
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

    return 0 if failed == 0 else 1

if __name__ == "__main__":
    exit(main())
