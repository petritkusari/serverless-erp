#!/usr/bin/env python3
"""
Comprehensive Test Suite for ALL Lambda Functions
Tests all 84 functions including the 14 newly fixed ones
Handles create-before-delete sequences
"""

import boto3
import json
import time
from datetime import datetime, timedelta

# Configuration
REGION = "eu-central-1"
ORG_ID = "org-c3ba6548"
BUCKET = "erp-serv-acc-dev-europe-frankfurt"

lambda_client = boto3.client('lambda', region_name=REGION)
s3_client = boto3.client('s3', region_name=REGION)

# Test state
test_results = []
created_entities = {}  # Track created entities for later deletion

def fetch_existing_entities():
    """Fetch existing entities from S3 to use in tests"""
    log("Fetching existing test data from S3...")

    # Fetch product
    try:
        prefix = f"master-data/products/{ORG_ID}/"
        paginator = s3_client.get_paginator('list_objects_v2')
        for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix, MaxKeys=5):
            if 'Contents' in page:
                for obj in page['Contents']:
                    response = s3_client.get_object(Bucket=BUCKET, Key=obj['Key'])
                    product = json.loads(response['Body'].read().decode('utf-8'))
                    if product.get('product_id'):
                        created_entities['product_id'] = product['product_id']
                        log(f"  Found product: {product['product_id']}")
                        break
            if 'product_id' in created_entities:
                break
    except Exception as e:
        log(f"  Could not fetch product: {e}")

    # Fetch party
    try:
        prefix = f"master-data/parties/{ORG_ID}/"
        for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix, MaxKeys=5):
            if 'Contents' in page:
                for obj in page['Contents']:
                    response = s3_client.get_object(Bucket=BUCKET, Key=obj['Key'])
                    party = json.loads(response['Body'].read().decode('utf-8'))
                    if party.get('party_id'):
                        created_entities['party_id'] = party['party_id']
                        log(f"  Found party: {party['party_id']}")
                        break
            if 'party_id' in created_entities:
                break
    except Exception as e:
        log(f"  Could not fetch party: {e}")

    # Fetch warehouse/location
    try:
        prefix = f"master-data/warehouses/{ORG_ID}/"
        locations = []
        for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix, MaxKeys=10):
            if 'Contents' in page:
                for obj in page['Contents']:
                    response = s3_client.get_object(Bucket=BUCKET, Key=obj['Key'])
                    warehouse = json.loads(response['Body'].read().decode('utf-8'))
                    if warehouse.get('location_id'):
                        locations.append(warehouse['location_id'])
                        if len(locations) >= 2:
                            break
            if len(locations) >= 2:
                break

        if locations:
            created_entities['location_id'] = locations[0]
            log(f"  Found warehouse: {locations[0]}")
        if len(locations) > 1:
            created_entities['location_id_2'] = locations[1]
            log(f"  Found warehouse 2: {locations[1]}")
    except Exception as e:
        log(f"  Could not fetch warehouses: {e}")

    # Fetch asset
    try:
        prefix = f"master-data/assets/{ORG_ID}/"
        for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix, MaxKeys=5):
            if 'Contents' in page:
                for obj in page['Contents']:
                    response = s3_client.get_object(Bucket=BUCKET, Key=obj['Key'])
                    asset = json.loads(response['Body'].read().decode('utf-8'))
                    if asset.get('asset_code'):
                        created_entities['asset_code'] = asset['asset_code']
                        log(f"  Found asset: {asset['asset_code']}")
                        break
            if 'asset_code' in created_entities:
                break
    except Exception as e:
        log(f"  Could not fetch asset: {e}")

start_time = None

def log(message):
    """Log with timestamp"""
    timestamp = datetime.utcnow().strftime("%H:%M:%S")
    print(f"[{timestamp}] {message}")

def invoke_lambda(function_name, payload, timeout=30):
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
        duration = int((time.time() - start) * 1000) if 'start' in locals() else 0
        return None, duration, str(e)

def test_function(name, payload, expected_status=None):
    """Test a Lambda function"""
    log(f"  Testing {name}...")

    result, duration, error = invoke_lambda(name, payload)

    if error:
        test_results.append({
            "function": name,
            "status": "FAIL",
            "duration": duration,
            "error": error
        })
        log(f"    [FAIL] {name} - {error} ({duration}ms)")
        return None

    status_code = result.get('statusCode', 0)
    body = json.loads(result.get('body', '{}')) if isinstance(result.get('body'), str) else result.get('body', {})

    # Determine pass/fail
    if expected_status:
        passed = status_code == expected_status
    else:
        passed = status_code in [200, 201]

    if passed:
        test_results.append({
            "function": name,
            "status": "PASS",
            "duration": duration
        })
        log(f"    [PASS] {name} ({duration}ms)")
        return body
    else:
        error = body.get('error', {})
        if isinstance(error, dict):
            error_msg = error.get('message', 'Unknown error')
        else:
            error_msg = str(error) if error else 'Unknown error'

        test_results.append({
            "function": name,
            "status": "FAIL",
            "duration": duration,
            "error": error_msg
        })
        log(f"    [FAIL] {name} - {error_msg} ({duration}ms)")
        return None

def skip_function(name, reason):
    """Skip a function with reason"""
    test_results.append({
        "function": name,
        "status": "SKIP",
        "duration": 0,
        "reason": reason
    })
    log(f"    [SKIP] {name} - {reason}")

# =============================================================================
# TEST SUITE
# =============================================================================

def run_tests():
    global start_time
    start_time = datetime.utcnow()

    print("=" * 80)
    print("COMPREHENSIVE TEST SUITE - ALL LAMBDA FUNCTIONS")
    print("=" * 80)
    print(f"Organization ID: {ORG_ID}")
    print(f"Region: {REGION}")
    print(f"Started: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)
    print()

    # Fetch existing test data
    log("Fetching existing test data from S3...")
    try:
        # Get existing product
        products = s3_client.list_objects_v2(
            Bucket=BUCKET,
            Prefix=f"master-data/products/{ORG_ID}/",
            MaxKeys=1
        )
        if products.get('Contents'):
            product_key = products['Contents'][0]['Key']
            product_code = product_key.split('/')[-1].replace('.json', '')
            obj = s3_client.get_object(Bucket=BUCKET, Key=product_key)
            product_data = json.loads(obj['Body'].read().decode('utf-8'))
            created_entities['product_code'] = product_code
            created_entities['product_id'] = product_data.get('product_id')
            log(f"  Found product: {product_code}")

        # Get existing party
        parties = s3_client.list_objects_v2(
            Bucket=BUCKET,
            Prefix=f"master-data/parties/{ORG_ID}/",
            MaxKeys=1
        )
        if parties.get('Contents'):
            party_key = parties['Contents'][0]['Key']
            party_code = party_key.split('/')[-1].replace('.json', '')
            obj = s3_client.get_object(Bucket=BUCKET, Key=party_key)
            party_data = json.loads(obj['Body'].read().decode('utf-8'))
            created_entities['party_code'] = party_code
            created_entities['party_id'] = party_data.get('party_id')
            log(f"  Found party: {party_code}")

        # Get existing warehouse
        warehouses = s3_client.list_objects_v2(
            Bucket=BUCKET,
            Prefix=f"master-data/warehouses/{ORG_ID}/",
            MaxKeys=2
        )
        if warehouses.get('Contents'):
            wh1_key = warehouses['Contents'][0]['Key']
            wh1_code = wh1_key.split('/')[-1].replace('.json', '')
            obj = s3_client.get_object(Bucket=BUCKET, Key=wh1_key)
            wh1_data = json.loads(obj['Body'].read().decode('utf-8'))
            created_entities['warehouse_code'] = wh1_code
            created_entities['location_id'] = wh1_data.get('location_id')
            log(f"  Found warehouse: {wh1_code}")

            if len(warehouses['Contents']) > 1:
                wh2_key = warehouses['Contents'][1]['Key']
                wh2_code = wh2_key.split('/')[-1].replace('.json', '')
                obj = s3_client.get_object(Bucket=BUCKET, Key=wh2_key)
                wh2_data = json.loads(obj['Body'].read().decode('utf-8'))
                created_entities['warehouse_code_2'] = wh2_code
                created_entities['location_id_2'] = wh2_data.get('location_id')
                log(f"  Found warehouse 2: {wh2_code}")

        # Get existing account
        accounts = s3_client.list_objects_v2(
            Bucket=BUCKET,
            Prefix=f"master-data/accounts/{ORG_ID}/",
            MaxKeys=1
        )
        if accounts.get('Contents'):
            acc_key = accounts['Contents'][0]['Key']
            acc_code = acc_key.split('/')[-1].replace('.json', '')
            created_entities['account_code'] = acc_code
            log(f"  Found account: {acc_code}")

        # Get existing asset
        assets = s3_client.list_objects_v2(
            Bucket=BUCKET,
            Prefix=f"master-data/assets/{ORG_ID}/",
            MaxKeys=1
        )
        if assets.get('Contents'):
            asset_key = assets['Contents'][0]['Key']
            asset_code = asset_key.split('/')[-1].replace('.json', '')
            obj = s3_client.get_object(Bucket=BUCKET, Key=asset_key)
            asset_data = json.loads(obj['Body'].read().decode('utf-8'))
            created_entities['asset_code'] = asset_code
            created_entities['asset_id'] = asset_data.get('asset_id')
            log(f"  Found asset: {asset_code}")

        # Get existing bank account
        bank_accounts = s3_client.list_objects_v2(
            Bucket=BUCKET,
            Prefix=f"transactions/bank-accounts/{ORG_ID}/",
            MaxKeys=1
        )
        if bank_accounts.get('Contents'):
            ba_key = bank_accounts['Contents'][0]['Key']
            ba_id = ba_key.split('/')[-1].replace('.json', '')
            created_entities['bank_account_id'] = ba_id
            log(f"  Found bank account: {ba_id}")

    except Exception as e:
        log(f"  Warning: Could not fetch existing data: {e}")

    print()

    # =========================================================================
    # PRODUCT FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("PRODUCT FUNCTIONS")
    print("=" * 80)

    # Create product for testing
    timestamp = int(time.time())
    new_product_code = f"TEST-PROD-{timestamp}"
    result = test_function("create_product", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "product_code": new_product_code,
            "product_name": "Test Product for Deletion",
            "product_type": "Goods",
            "status": "active"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })
    if result and result.get('data', {}).get('product_code'):
        created_entities['new_product_code'] = result['data']['product_code']

    test_function("products_get", {
        "operation": "LIST",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    # Test UPDATE operation on newly created product
    if 'new_product_code' in created_entities:
        test_function("update_product", {
            "operation": "UPDATE",
            "organization_id": ORG_ID,
            "data": {
                "product_code": created_entities['new_product_code'],
                "product_name": "Updated Test Product",
                "status": "active"
            },
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })
    else:
        skip_function("update_product", "No product created for update test")

    print()

    # =========================================================================
    # PARTY FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("PARTY FUNCTIONS")
    print("=" * 80)

    # Create party for deletion test
    new_party_code = f"TEST-PTY-{timestamp}"
    result = test_function("create_party", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "data": {
                "party_code": new_party_code,
                "party_name": "Test Party for Deletion",
                "party_type": "Customer"
            }
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })
    if result and result.get('data', {}).get('party_code'):
        created_entities['new_party_code'] = result['data']['party_code']
        created_entities['new_party_id'] = result['data'].get('party_id')

    test_function("party_list", {
        "operation": "LIST",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("party_statistics", {
        "operation": "STATISTICS",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    if 'party_id' in created_entities:
        test_function("party_get", {
            "operation": "GET",
            "organization_id": ORG_ID,
            "data": {"party_id": created_entities['party_id']},
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })

        test_function("party_update", {
            "operation": "UPDATE",
            "organization_id": ORG_ID,
            "data": {
                "party_id": created_entities['party_id'],
                "party_name": "Updated Party Name"
            },
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })

    test_function("customer_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "customer_code": f"CUST-{timestamp}",
            "customer_name": "Test Customer"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("customer_list", {
        "operation": "LIST",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    if 'party_code' in created_entities:
        test_function("party_get_by_code", {
            "operation": "GET_BY_CODE",
            "organization_id": ORG_ID,
            "data": {"party_code": created_entities['party_code']},
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })

        test_function("party_search", {
            "operation": "SEARCH",
            "organization_id": ORG_ID,
            "data": {"search_term": created_entities['party_code']},
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })

    test_function("vendor_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "vendor_code": f"VEND-{timestamp}",
            "vendor_name": "Test Vendor"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("get_fields_for_party_type", {
        "operation": "GET_FIELDS",
        "organization_id": ORG_ID,
        "data": {"party_type": "Customer"},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    # Test DELETE on newly created party (no transactions linked)
    if 'new_party_code' in created_entities:
        test_function("party_delete", {
            "operation": "DELETE",
            "organization_id": ORG_ID,
            "data": {"party_code": created_entities['new_party_code']},
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })
    else:
        skip_function("party_delete", "No party created for deletion test")

    print()

    # =========================================================================
    # WAREHOUSE FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("WAREHOUSE FUNCTIONS")
    print("=" * 80)

    # Create warehouse for deletion test
    new_wh_code = f"TEST-WH-{timestamp}"
    result = test_function("warehouse-create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "location_code": new_wh_code,
            "location_name": "Test Warehouse for Deletion",
            "location_type": "warehouse"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })
    if result and result.get('data', {}).get('location_code'):
        created_entities['new_wh_code'] = result['data']['location_code']
        created_entities['new_location_id'] = result['data'].get('location_id')

    test_function("warehouse-list", {
        "operation": "LIST",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("warehouse-statistics", {
        "operation": "STATISTICS",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("warehouse-search", {
        "operation": "SEARCH",
        "organization_id": ORG_ID,
        "data": {"search_term": "warehouse"},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    if 'warehouse_code' in created_entities:
        test_function("warehouse-get-by-code", {
            "operation": "GET_BY_CODE",
            "organization_id": ORG_ID,
            "data": {"location_code": created_entities['warehouse_code']},
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })

        if 'location_id' in created_entities:
            test_function("warehouse-get", {
                "operation": "GET",
                "organization_id": ORG_ID,
                "data": {"location_id": created_entities['location_id']},
                "user_context": {"user_id": "test-user", "principal": "test@example.com"}
            })

            test_function("warehouse-update", {
                "operation": "UPDATE",
                "organization_id": ORG_ID,
                "data": {
                    "location_id": created_entities['location_id'],
                    "location_name": "Updated Warehouse Name"
                },
                "user_context": {"user_id": "test-user", "principal": "test@example.com"}
            })

    # Test DELETE on newly created warehouse (no transactions linked)
    if 'new_wh_code' in created_entities:
        test_function("warehouse-delete", {
            "operation": "DELETE",
            "organization_id": ORG_ID,
            "data": {"location_code": created_entities['new_wh_code']},
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })
    else:
        skip_function("warehouse-delete", "No warehouse created for deletion test")

    print()

    # =========================================================================
    # INVENTORY FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("INVENTORY FUNCTIONS")
    print("=" * 80)

    test_function("inventory-expiring", {
        "operation": "GET_EXPIRING",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("inventory-balance", {
        "operation": "GET_BALANCE",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # ACCOUNTING FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("ACCOUNTING FUNCTIONS")
    print("=" * 80)

    # Create account for testing UPDATE
    new_acc_code = f"9999-{timestamp}"
    result = test_function("account_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "account_code": new_acc_code,
            "account_name": "Test Account for Update",
            "account_type": "Asset",
            "balance_type": "Debit"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })
    if result and result.get('data', {}).get('account_code'):
        created_entities['new_acc_code'] = result['data']['account_code']

    test_function("account_list", {
        "operation": "LIST",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    # Test UPDATE operation
    if 'new_acc_code' in created_entities:
        test_function("account_update", {
            "operation": "UPDATE",
            "organization_id": ORG_ID,
            "data": {
                "account_code": created_entities['new_acc_code'],
                "account_name": "Updated Test Account"
            },
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })
    else:
        skip_function("account_update", "No account created for update test")

    test_function("journal_entry_list", {
        "operation": "LIST",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # INVOICE/BILL FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("INVOICE/BILL FUNCTIONS")
    print("=" * 80)

    test_function("invoice_list", {
        "operation": "LIST",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("bill_list", {
        "operation": "LIST",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # REPORTING FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("REPORTING FUNCTIONS")
    print("=" * 80)

    test_function("customer_aging", {
        "operation": "REPORT",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("vendor_aging", {
        "operation": "REPORT",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("cycle_count_report", {
        "operation": "REPORT",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # ASSET FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("ASSET FUNCTIONS")
    print("=" * 80)

    # Create asset for testing UPDATE
    new_asset_code = f"ASSET-TEST-{timestamp}"
    result = test_function("asset_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "asset_code": new_asset_code,
            "asset_name": "Test Asset for Update",
            "asset_type": "Equipment",
            "purchase_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "purchase_cost": 10000.00
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })
    if result and result.get('data', {}).get('asset_code'):
        created_entities['new_asset_code'] = result['data']['asset_code']

    test_function("asset_list", {
        "operation": "LIST",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    if 'asset_code' in created_entities:
        test_function("asset_get", {
            "operation": "GET",
            "organization_id": ORG_ID,
            "data": {"asset_code": created_entities['asset_code']},
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })

    # Test UPDATE operation
    if 'new_asset_code' in created_entities:
        test_function("asset_update", {
            "operation": "UPDATE",
            "organization_id": ORG_ID,
            "data": {
                "asset_code": created_entities['new_asset_code'],
                "asset_name": "Updated Test Asset"
            },
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })
    else:
        skip_function("asset_update", "No asset created for update test")

    test_function("asset_category_manage", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "category_code": f"CAT-{timestamp}",
            "category_name": "Test Asset Category"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("asset_location_manage", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "location_code": f"LOC-{timestamp}",
            "location_name": "Test Asset Location"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # BANK ACCOUNT FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("BANK ACCOUNT FUNCTIONS")
    print("=" * 80)

    result = test_function("bank_account_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "account_number": f"BANK-{timestamp}",
            "bank_name": "Test Bank",
            "account_type": "Checking"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })
    if result and result.get('data', {}).get('bank_account_id'):
        created_entities['new_bank_account_id'] = result['data']['bank_account_id']

    print()

    # =========================================================================
    # CURRENCY & EXCHANGE RATE FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("CURRENCY & EXCHANGE RATE FUNCTIONS")
    print("=" * 80)

    test_function("currency_manage", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "currency_code": "USD",
            "currency_name": "US Dollar",
            "currency_symbol": "$"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("exchange_rate_manage", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "from_currency": "USD",
            "to_currency": "EUR",
            "rate": 0.85,
            "effective_date": datetime.utcnow().strftime("%Y-%m-%d")
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # POSTING QUEUE FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("POSTING QUEUE FUNCTIONS")
    print("=" * 80)

    test_function("posting_queue_manage", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "transaction_id": f"txn-{timestamp}",
            "transaction_type": "Invoice"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("record_pending_posting", {
        "organization_id": ORG_ID,
        "transaction_id": f"txn-{timestamp}",
        "transaction_type": "Invoice"
    })

    test_function("record_posting_failure", {
        "organization_id": ORG_ID,
        "transaction_id": f"txn-{timestamp}",
        "error_message": "Test error"
    })

    test_function("mark_posting_success", {
        "organization_id": ORG_ID,
        "transaction_id": f"txn-{timestamp}"
    })

    print()

    # =========================================================================
    # TRANSACTION FUNCTIONS - FINANCIAL
    # =========================================================================
    print("=" * 80)
    print("TRANSACTION FUNCTIONS - FINANCIAL")
    print("=" * 80)

    test_function("invoice_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "invoice_number": f"INV-{timestamp}",
            "customer_id": created_entities.get('party_id', 'default-customer'),
            "invoice_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "due_date": (datetime.utcnow() + timedelta(days=30)).strftime("%Y-%m-%d"),
            "line_items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("bill_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "bill_number": f"BILL-{timestamp}",
            "vendor_id": created_entities.get('party_id', 'default-vendor'),
            "bill_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "due_date": (datetime.utcnow() + timedelta(days=30)).strftime("%Y-%m-%d"),
            "line_items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("journal_entry_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "entry_number": f"JE-{timestamp}",
            "entry_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "description": "Test journal entry",
            "line_items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("payment_make", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "payment_number": f"PAY-{timestamp}",
            "vendor_id": created_entities.get('party_id', 'default-vendor'),
            "payment_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "amount": 1000.00
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("payment_receive", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "payment_number": f"REC-{timestamp}",
            "customer_id": created_entities.get('party_id', 'default-customer'),
            "payment_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "amount": 1000.00
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("cash_receipt_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "receipt_number": f"CR-{timestamp}",
            "receipt_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "amount": 500.00
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    # Test sales_invoice_create with IAM fix
    test_function("sales_invoice_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "invoice_number": f"SINV-{timestamp}",
            "customer_id": created_entities.get('party_id', 'default-customer'),
            "invoice_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "line_items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # TRANSACTION FUNCTIONS - MULTICURRENCY
    # =========================================================================
    print("=" * 80)
    print("TRANSACTION FUNCTIONS - MULTICURRENCY")
    print("=" * 80)

    test_function("sales_invoice_create_multicurrency", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "invoice_number": f"MCINV-{timestamp}",
            "customer_id": created_entities.get('party_id', 'default-customer'),
            "invoice_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "currency": "USD",
            "line_items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("bill_create_multicurrency", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "bill_number": f"MCBILL-{timestamp}",
            "vendor_id": created_entities.get('party_id', 'default-vendor'),
            "bill_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "currency": "EUR",
            "line_items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("payment_make_multicurrency", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "payment_number": f"MCPAY-{timestamp}",
            "vendor_id": created_entities.get('party_id', 'default-vendor'),
            "payment_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "currency": "USD",
            "amount": 1000.00
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("payment_receive_multicurrency", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "payment_number": f"MCREC-{timestamp}",
            "customer_id": created_entities.get('party_id', 'default-customer'),
            "payment_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "currency": "EUR",
            "amount": 1000.00
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # ORDER FUNCTIONS - PURCHASE & SALES
    # =========================================================================
    print("=" * 80)
    print("ORDER FUNCTIONS - PURCHASE & SALES")
    print("=" * 80)

    test_function("purchase_order_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "po_number": f"PO-{timestamp}",
            "vendor_id": created_entities.get('party_id', 'default-vendor'),
            "order_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "line_items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("sales_order_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "so_number": f"SO-{timestamp}",
            "customer_id": created_entities.get('party_id', 'default-customer'),
            "order_date": datetime.utcnow().strftime("%Y-%m-%d"),
            "line_items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # INVENTORY MOVEMENT FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("INVENTORY MOVEMENT FUNCTIONS")
    print("=" * 80)

    test_function("inventory_adjustment_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "adjustment_id": f"ADJ-{timestamp}",
            "location_id": created_entities.get('location_id', 'default-location'),
            "adjustments": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("goods_receipt_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "receipt_id": f"GR-{timestamp}",
            "location_id": created_entities.get('location_id', 'default-location'),
            "items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("goods_issue_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "issue_id": f"GI-{timestamp}",
            "location_id": created_entities.get('location_id', 'default-location'),
            "items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("goods_return_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "return_id": f"GRT-{timestamp}",
            "location_id": created_entities.get('location_id', 'default-location'),
            "items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # CYCLE COUNTING FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("CYCLE COUNTING FUNCTIONS")
    print("=" * 80)

    result = test_function("cycle_count_plan_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "plan_id": f"PLAN-{timestamp}",
            "plan_name": "Test Cycle Count Plan"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })
    if result and result.get('data', {}).get('plan_id'):
        created_entities['cycle_count_plan_id'] = result['data']['plan_id']

    # Generate cycle count sheet
    if 'cycle_count_plan_id' in created_entities:
        result = test_function("cycle_count_sheet_generate", {
            "operation": "CREATE",
            "organization_id": ORG_ID,
            "data": {
                "plan_id": created_entities['cycle_count_plan_id'],
                "sheet_id": f"SHEET-{timestamp}"
            },
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })
        if result and result.get('data', {}).get('sheet_id'):
            created_entities['cycle_count_sheet_id'] = result['data']['sheet_id']
    else:
        skip_function("cycle_count_sheet_generate", "No cycle count plan created")

    # Update cycle count sheet
    if 'cycle_count_sheet_id' in created_entities:
        test_function("cycle_count_sheet_update", {
            "operation": "UPDATE",
            "organization_id": ORG_ID,
            "data": {
                "sheet_id": created_entities['cycle_count_sheet_id'],
                "counted_quantities": []
            },
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })
    else:
        skip_function("cycle_count_sheet_update", "No cycle count sheet generated")

    # Complete cycle count sheet
    if 'cycle_count_sheet_id' in created_entities:
        test_function("cycle_count_sheet_complete", {
            "operation": "COMPLETE",
            "organization_id": ORG_ID,
            "data": {
                "sheet_id": created_entities['cycle_count_sheet_id']
            },
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })
    else:
        skip_function("cycle_count_sheet_complete", "No cycle count sheet generated")

    test_function("cycle_count_variance_review", {
        "operation": "REVIEW",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # FINANCIAL OPERATIONS
    # =========================================================================
    print("=" * 80)
    print("FINANCIAL OPERATIONS")
    print("=" * 80)

    # Test journal_entry_reverse - get existing journal entry and reverse it
    try:
        # Get an existing posted journal entry from S3
        prefix = f"transactions/journal-entries/{ORG_ID}/"
        paginator = s3_client.get_paginator('list_objects_v2')
        je_found = None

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
                        je_found = je
                        break
            if je_found:
                break

        if je_found:
            test_function("journal_entry_reverse", {
                "organization_id": ORG_ID,
                "original_entry_id": je_found['journal_entry_id'],
                "original_entry_date": je_found['entry_date'],
                "reversal_date": datetime.utcnow().strftime("%Y-%m-%d"),
                "reversal_reason": "Test reversal for automated testing",
                "user_id": "test-user"
            })
        else:
            skip_function("journal_entry_reverse", "No suitable journal entry found")
    except Exception as e:
        skip_function("journal_entry_reverse", f"Error: {str(e)}")

    test_function("currency_revaluation", {
        "operation": "REVALUE",
        "organization_id": ORG_ID,
        "data": {
            "revaluation_date": datetime.utcnow().strftime("%Y-%m-%d")
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("depreciation_calculate", {
        "operation": "CALCULATE",
        "organization_id": ORG_ID,
        "data": {
            "calculation_date": datetime.utcnow().strftime("%Y-%m-%d")
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("depreciation_run", {
        "operation": "RUN",
        "organization_id": ORG_ID,
        "data": {
            "run_date": datetime.utcnow().strftime("%Y-%m-%d")
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("reconciliation_auto_match", {
        "operation": "AUTO_MATCH",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    # Test bank_statement_import with bank account
    if 'new_bank_account_id' in created_entities:
        import base64
        # Create minimal test CSV
        csv_data = "Date,Description,Amount,Type,Balance\n11/07/2025,Test Payment,100.00,CREDIT,1000.00"
        csv_base64 = base64.b64encode(csv_data.encode('utf-8')).decode('utf-8')

        test_function("bank_statement_import", {
            "operation": "IMPORT_CSV",
            "bank_account_id": created_entities['new_bank_account_id'],
            "file_content_base64": csv_base64,
            "bank_format": "CHASE",
            "auto_match": False,
            "user_context": {"user_id": "test-user", "principal": "test@example.com"}
        })
    else:
        skip_function("bank_statement_import", "No bank account created")

    test_function("multicurrency_reporting", {
        "operation": "REPORT",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # UTILITY FUNCTIONS
    # =========================================================================
    print("=" * 80)
    print("UTILITY FUNCTIONS")
    print("=" * 80)

    test_function("erp-validate-industry-templates", {
        "operation": "VALIDATE",
        "organization_id": ORG_ID,
        "data": {},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    test_function("get-code", {
        "operation": "GET_CODE",
        "organization_id": ORG_ID,
        "data": {"entity_type": "invoice"},
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # INVENTORY MICROSERVICES
    # =========================================================================
    print("=" * 80)
    print("INVENTORY MICROSERVICES")
    print("=" * 80)

    # Test inventory-receipt with correct payload format
    if created_entities.get('location_id') and created_entities.get('product_id'):
        test_function("inventory-receipt", {
            "data": {
                "location_id": created_entities['location_id'],
                "product_id": created_entities['product_id'],
                "quantity": 100,
                "cost_per_unit": 50.00
            },
            "user_context": {"user_id": "test-user"}
        })
    else:
        skip_function("inventory-receipt", "Missing product or warehouse")

    # Test inventory-issue with correct payload format
    if created_entities.get('location_id') and created_entities.get('product_id'):
        test_function("inventory-issue", {
            "data": {
                "location_id": created_entities['location_id'],
                "product_id": created_entities['product_id'],
                "quantity": 5
            },
            "user_context": {"user_id": "test-user"}
        })
    else:
        skip_function("inventory-issue", "Missing product or warehouse")

    # Test inventory-adjustment with correct payload format
    if created_entities.get('location_id') and created_entities.get('product_id'):
        test_function("inventory-adjustment", {
            "data": {
                "location_id": created_entities['location_id'],
                "product_id": created_entities['product_id'],
                "adjustment_quantity": 3,
                "reason": "Test adjustment"
            },
            "user_context": {"user_id": "test-user"}
        })
    else:
        skip_function("inventory-adjustment", "Missing product or warehouse")

    # Test inventory-transfer with two warehouses
    if (created_entities.get('location_id') and created_entities.get('location_id_2')
        and created_entities.get('product_id')):
        test_function("inventory-transfer", {
            "data": {
                "from_location": created_entities['location_id'],
                "to_location": created_entities['location_id_2'],
                "product_id": created_entities['product_id'],
                "quantity": 2
            },
            "user_context": {"user_id": "test-user"}
        })
    else:
        skip_function("inventory-transfer", "Requires two warehouse locations and product")

    # Test inventory-reserve
    test_function("inventory-reserve", {
        "operation": "RESERVE",
        "organization_id": ORG_ID,
        "data": {
            "reservation_id": f"IRSV-{timestamp}",
            "location_id": created_entities.get('location_id', 'default-location'),
            "items": []
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    # Test inventory-release
    test_function("inventory-release", {
        "operation": "RELEASE",
        "organization_id": ORG_ID,
        "data": {
            "reservation_id": f"IRSV-{timestamp}",
            "release_reason": "Test release"
        },
        "user_context": {"user_id": "test-user", "principal": "test@example.com"}
    })

    print()

    # =========================================================================
    # SUMMARY
    # =========================================================================
    print("=" * 80)
    print("TEST SUMMARY")
    print("=" * 80)

    passed = sum(1 for r in test_results if r['status'] == 'PASS')
    failed = sum(1 for r in test_results if r['status'] == 'FAIL')
    skipped = sum(1 for r in test_results if r['status'] == 'SKIP')
    total_run = passed + failed
    total = passed + failed + skipped

    print(f"Total Functions Tested: {total}")
    print(f"Tests Run: {total_run}")
    print(f"Passed: {passed} ({100*passed/total_run:.1f}%)" if total_run > 0 else "Passed: 0")
    print(f"Failed: {failed} ({100*failed/total_run:.1f}%)" if total_run > 0 else "Failed: 0")
    print(f"Skipped: {skipped}")
    print(f"Test Coverage: {100*total_run/total:.1f}%")
    print()

    if failed > 0:
        print("=" * 80)
        print(f"FAILED TESTS ({failed})")
        print("=" * 80)
        for i, result in enumerate([r for r in test_results if r['status'] == 'FAIL'], 1):
            print(f"  [{i}] {result['function']:40} - {result.get('error', 'Unknown error')}")
        print()

    end_time = datetime.utcnow()
    duration = (end_time - start_time).total_seconds()
    print(f"Completed: {end_time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Total Duration: {duration:.1f}s")
    print("=" * 80)

    # Save results to file
    output_file = f"C:/aws/test_results_comprehensive_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.json"
    with open(output_file, 'w') as f:
        json.dump({
            "summary": {
                "total": total,
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
                "pass_rate": f"{100*passed/total_run:.1f}%" if total_run > 0 else "0%",
                "coverage": f"{100*total_run/total:.1f}%",
                "duration": f"{duration:.1f}s"
            },
            "results": test_results
        }, f, indent=2)

    print(f"\nResults saved: {output_file}")

    return passed, failed, skipped

if __name__ == "__main__":
    run_tests()
