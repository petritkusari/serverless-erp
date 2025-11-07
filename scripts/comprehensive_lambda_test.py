#!/usr/bin/env python3
"""
Comprehensive Lambda Test - ALL 86 Functions with Full Test Data
Tests every Lambda function with appropriate payloads
"""

import boto3
import json
import time
from datetime import datetime
from typing import Dict, List, Tuple

# Configuration
ORG_ID = "org-c3ba6548"
REGION = "eu-central-1"

# Initialize clients
lambda_client = boto3.client('lambda', region_name=REGION)
s3_client = boto3.client('s3', region_name=REGION)

# Test results
test_results = []
passed = 0
failed = 0

# Test data cache (will be populated during test)
test_data = {
    "product_id": None,
    "party_id": None,
    "customer_id": None,
    "vendor_id": None,
    "location_id": None,
    "account_id": None,
    "journal_entry_id": None,
    "invoice_id": None,
    "bill_id": None,
    "asset_id": None
}

def get_all_lambda_functions() -> List[str]:
    """Get ALL Lambda functions using pagination"""
    print("Discovering all Lambda functions...")
    all_functions = []
    paginator = lambda_client.get_paginator('list_functions')

    for page in paginator.paginate():
        all_functions.extend([f['FunctionName'] for f in page['Functions']])

    return sorted(all_functions)

def invoke_lambda(function_name: str, payload: Dict) -> Tuple[bool, Dict]:
    """Invoke a Lambda function and return success status and response"""
    try:
        response = lambda_client.invoke(
            FunctionName=function_name,
            InvocationType='RequestResponse',
            Payload=json.dumps(payload)
        )

        result = json.loads(response['Payload'].read())
        success = response['StatusCode'] == 200

        # Check result for errors
        if success and isinstance(result, dict):
            if result.get("ok") is False or "error" in result:
                success = False
            elif result.get("statusCode", 200) >= 400:
                success = False

        return success, result
    except Exception as e:
        return False, {"error": str(e)}

def test_function(category: str, function_name: str, payload: Dict, description: str = ""):
    """Test a single Lambda function"""
    global passed, failed

    print(f"  {function_name:50} ", end="", flush=True)

    start_time = time.time()
    success, result = invoke_lambda(function_name, payload)
    duration = int((time.time() - start_time) * 1000)

    status = "[PASS]" if success else "[FAIL]"

    test_results.append({
        "category": category,
        "function": function_name,
        "description": description,
        "status": "PASS" if success else "FAIL",
        "duration_ms": duration,
        "payload": payload,
        "result": result
    })

    if success:
        passed += 1
        print(f"{status} ({duration}ms)")

        # Cache test data for later use
        if isinstance(result, dict):
            if result.get("product_id"):
                test_data["product_id"] = result["product_id"]
            if result.get("party_id"):
                test_data["party_id"] = result["party_id"]
            if result.get("account_id"):
                test_data["account_id"] = result["account_id"]
            if result.get("location_id"):
                test_data["location_id"] = result["location_id"]
    else:
        failed += 1
        print(f"{status} ({duration}ms)")
        if isinstance(result, dict):
            error = result.get("error", "")
            if isinstance(error, dict):
                print(f"      Error: {error.get('message', error)}")
            elif error:
                print(f"      Error: {error}")

    return success, result

def get_existing_ids():
    """Get existing IDs from S3 to use in tests"""
    print("Fetching existing test data from S3...")

    try:
        # Get a product ID
        response = s3_client.list_objects_v2(
            Bucket='erp-serv-acc-dev-europe-frankfurt',
            Prefix=f'master-data/products/{ORG_ID}/',
            MaxKeys=1
        )
        if response.get('Contents'):
            key = response['Contents'][0]['Key']
            product_id = key.split('/')[-1].replace('.json', '')
            test_data["product_id"] = product_id
            print(f"  Found product: {product_id}")

        # Get a party ID
        response = s3_client.list_objects_v2(
            Bucket='erp-serv-acc-dev-europe-frankfurt',
            Prefix=f'master-data/parties/{ORG_ID}/',
            MaxKeys=1
        )
        if response.get('Contents'):
            key = response['Contents'][0]['Key']
            party_id = key.split('/')[-1].replace('.json', '')
            test_data["party_id"] = party_id
            print(f"  Found party: {party_id}")

        # Get a location ID
        response = s3_client.list_objects_v2(
            Bucket='erp-serv-acc-dev-europe-frankfurt',
            Prefix='locations/',
            MaxKeys=1
        )
        if response.get('Contents'):
            key = response['Contents'][0]['Key']
            location_id = key.split('/')[-1].replace('.json', '')
            test_data["location_id"] = location_id
            print(f"  Found location: {location_id}")

    except Exception as e:
        print(f"  Warning: Could not fetch existing data: {e}")

    print()

def run_comprehensive_tests():
    """Run comprehensive tests on ALL Lambda functions"""
    global passed, failed

    print("=" * 100)
    print("COMPREHENSIVE LAMBDA TEST - ALL 86 FUNCTIONS")
    print("=" * 100)
    print(f"Organization ID: {ORG_ID}")
    print(f"Region: {REGION}")
    print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 100)
    print()

    # Get all functions
    all_functions = get_all_lambda_functions()
    print(f"Total Lambda functions discovered: {len(all_functions)}")
    print()

    # Get existing test data
    get_existing_ids()

    timestamp = int(time.time())

    # ============================================
    # ORGANIZATION FUNCTIONS
    # ============================================
    print("=" * 100)
    print("ORGANIZATION FUNCTIONS (2)")
    print("=" * 100)

    test_function("Organization", "create_organization", {
        "organization_name": f"Test Org {timestamp}",
        "industry_type": "retail",
        "country": "US",
        "currency": "USD",
        "idempotency_key": f"test-org-{timestamp}"
    }, "Create organization")

    test_function("Organization", "get_organization", {
        "operation": "GET",
        "organization_id": ORG_ID,
        "entity_id": ORG_ID
    }, "Get organization")

    print()

    # ============================================
    # PRODUCT FUNCTIONS
    # ============================================
    print("=" * 100)
    print("PRODUCT FUNCTIONS (3)")
    print("=" * 100)

    success, result = test_function("Product", "create_product", {
        "operation": "create",
        "data": {
            "organization_id": ORG_ID,
            "product_type": "STANDARD",
            "sku": f"TEST-{timestamp}",
            "title": f"Test Product {timestamp}",
            "description": "Automated test product"
        }
    }, "Create product")

    test_function("Product", "products_get", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List products")

    if test_data["product_id"]:
        test_function("Product", "update_product", {
            "operation": "UPDATE",
            "organization_id": ORG_ID,
            "entity_id": test_data["product_id"],
            "data": {
                "title": f"Updated Product {timestamp}"
            }
        }, "Update product")
    else:
        print(f"  {'update_product':50} [SKIP] No product ID available")

    print()

    # ============================================
    # PARTY FUNCTIONS
    # ============================================
    print("=" * 100)
    print("PARTY FUNCTIONS (11)")
    print("=" * 100)

    success, result = test_function("Party", "create_party", {
        "operation": "create",
        "organization_id": ORG_ID,
        "party_name": f"Test Party {timestamp}",
        "party_types": ["customer"],
        "attributes": {
            "primary_email": f"test{timestamp}@example.com"
        }
    }, "Create party")

    test_function("Party", "party_list", {
        "operation": "list",
        "organization_id": ORG_ID
    }, "List parties")

    test_function("Party", "party_statistics", {
        "operation": "statistics",
        "organization_id": ORG_ID
    }, "Party statistics")

    if test_data["party_id"]:
        test_function("Party", "party_get", {
            "operation": "get",
            "organization_id": ORG_ID,
            "party_id": test_data["party_id"]
        }, "Get party by ID")

        test_function("Party", "party_update", {
            "operation": "update",
            "organization_id": ORG_ID,
            "party_id": test_data["party_id"],
            "expected_version": 1,
            "changes": {
                "attributes": {
                    "primary_phone": "+1-555-1234"
                }
            }
        }, "Update party")

    test_function("Party", "customer_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "customer_name": f"Test Customer {timestamp}",
            "customer_type": "corporate"
        }
    }, "Create customer")

    test_function("Party", "customer_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List customers")

    test_function("Party", "vendor_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "vendor_name": f"Test Vendor {timestamp}",
            "vendor_type": "supplier"
        }
    }, "Create vendor")

    test_function("Party", "get_fields_for_party_type", {
        "operation": "GET",
        "organization_id": ORG_ID,
        "party_type": "customer"
    }, "Get party type fields")

    print()

    # ============================================
    # WAREHOUSE FUNCTIONS
    # ============================================
    print("=" * 100)
    print("WAREHOUSE FUNCTIONS (8)")
    print("=" * 100)

    success, result = test_function("Warehouse", "warehouse-create", {
        "operation": "create",
        "organization_id": ORG_ID,
        "data": {
            "location_code": f"WH-TEST-{timestamp}",
            "location_name": f"Test Warehouse {timestamp}",
            "location_type": "Warehouse"
        }
    }, "Create warehouse")

    test_function("Warehouse", "warehouse-list", {
        "organization_id": ORG_ID
    }, "List warehouses")

    test_function("Warehouse", "warehouse-statistics", {
        "organization_id": ORG_ID
    }, "Warehouse statistics")

    if test_data["location_id"]:
        test_function("Warehouse", "warehouse-get", {
            "operation": "get",
            "organization_id": ORG_ID,
            "location_id": test_data["location_id"]
        }, "Get warehouse by ID")

    print()

    # ============================================
    # INVENTORY FUNCTIONS
    # ============================================
    print("=" * 100)
    print("INVENTORY FUNCTIONS (12)")
    print("=" * 100)

    test_function("Inventory", "inventory-expiring", {
        "organization_id": ORG_ID,
        "days_threshold": 30
    }, "Get expiring inventory")

    if test_data["location_id"] and test_data["product_id"]:
        test_function("Inventory", "inventory-balance", {
            "operation": "get_balance",
            "organization_id": ORG_ID,
            "location_id": test_data["location_id"],
            "product_id": test_data["product_id"]
        }, "Get inventory balance")

        test_function("Inventory", "goods_receipt_create", {
            "operation": "CREATE",
            "organization_id": ORG_ID,
            "data": {
                "receipt_type": "purchase_order",
                "location_id": test_data["location_id"],
                "items": [{
                    "product_id": test_data["product_id"],
                    "quantity": 10
                }]
            }
        }, "Create goods receipt")

    print()

    # ============================================
    # ACCOUNTING FUNCTIONS
    # ============================================
    print("=" * 100)
    print("ACCOUNTING FUNCTIONS (6)")
    print("=" * 100)

    success, result = test_function("Accounting", "account_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "account_code": f"TEST-{timestamp}",
            "account_name": f"Test Account {timestamp}",
            "account_type": "Asset",
            "normal_balance": "Debit"
        }
    }, "Create account")

    test_function("Accounting", "account_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List accounts")

    if test_data["account_id"]:
        test_function("Accounting", "account_update", {
            "operation": "UPDATE",
            "organization_id": ORG_ID,
            "entity_id": test_data["account_id"],
            "data": {
                "account_name": f"Updated Account {timestamp}"
            }
        }, "Update account")

    test_function("Accounting", "journal_entry_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List journal entries")

    print()

    # ============================================
    # INVOICE/BILL FUNCTIONS
    # ============================================
    print("=" * 100)
    print("INVOICE/BILL FUNCTIONS (7)")
    print("=" * 100)

    test_function("Invoice", "invoice_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List invoices")

    test_function("Invoice", "bill_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List bills")

    if test_data["party_id"] and test_data["product_id"]:
        test_function("Invoice", "invoice_create", {
            "operation": "CREATE",
            "organization_id": ORG_ID,
            "data": {
                "customer_id": test_data["party_id"],
                "invoice_date": datetime.now().strftime("%Y-%m-%d"),
                "line_items": [{
                    "product_id": test_data["product_id"],
                    "quantity": 1,
                    "unit_price": 100.00
                }]
            }
        }, "Create invoice")

        test_function("Invoice", "bill_create", {
            "operation": "CREATE",
            "organization_id": ORG_ID,
            "data": {
                "vendor_id": test_data["party_id"],
                "bill_date": datetime.now().strftime("%Y-%m-%d"),
                "line_items": [{
                    "product_id": test_data["product_id"],
                    "quantity": 1,
                    "unit_price": 80.00
                }]
            }
        }, "Create bill")

    print()

    # ============================================
    # REPORTING FUNCTIONS
    # ============================================
    print("=" * 100)
    print("REPORTING FUNCTIONS (3)")
    print("=" * 100)

    test_function("Reporting", "customer_aging", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "Customer aging report")

    test_function("Reporting", "vendor_aging", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "Vendor aging report")

    test_function("Reporting", "cycle_count_report", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "Cycle count report")

    print()

    # ============================================
    # ASSET FUNCTIONS
    # ============================================
    print("=" * 100)
    print("ASSET FUNCTIONS (8)")
    print("=" * 100)

    success, result = test_function("Asset", "asset_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "asset_code": f"ASSET-{timestamp}",
            "asset_name": f"Test Asset {timestamp}",
            "asset_type": "Equipment",
            "acquisition_cost": 5000.00
        }
    }, "Create asset")

    test_function("Asset", "asset_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List assets")

    print()

    # ============================================
    # UTILITY FUNCTIONS
    # ============================================
    print("=" * 100)
    print("UTILITY FUNCTIONS (2)")
    print("=" * 100)

    test_function("Utility", "erp-validate-industry-templates", {}, "Validate templates")

    test_function("Utility", "get-code", {
        "operation": "LOOKUP",
        "organization_id": ORG_ID,
        "data": {
            "code": "CUST-000001",
            "entity_type": "party"
        }
    }, "Lookup code")

    print()

    # Test remaining functions
    tested_functions = set([r["function"] for r in test_results])
    remaining_functions = [f for f in all_functions if f not in tested_functions]

    if remaining_functions:
        print("=" * 100)
        print(f"REMAINING FUNCTIONS ({len(remaining_functions)})")
        print("=" * 100)
        for func in remaining_functions:
            # Try to test with minimal payload
            test_function("Other", func, {
                "organization_id": ORG_ID,
                "operation": "LIST"
            }, f"Test {func}")
        print()

    # ============================================
    # SUMMARY
    # ============================================
    print("=" * 100)
    print("TEST SUMMARY")
    print("=" * 100)
    print(f"Total Lambda Functions: {len(all_functions)}")
    print(f"Tests Run: {passed + failed}")
    print(f"Passed: {passed} ({(passed / (passed + failed) * 100):.1f}%)" if (passed + failed) > 0 else "Passed: 0")
    print(f"Failed: {failed} ({(failed / (passed + failed) * 100):.1f}%)" if (passed + failed) > 0 else "Failed: 0")
    print(f"Coverage: {((passed + failed) / len(all_functions) * 100):.1f}%")
    print(f"Completed: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 100)

    # Save results
    timestamp_str = datetime.now().strftime('%Y%m%d_%H%M%S')
    results_file = f"C:/aws/test_results_comprehensive_{timestamp_str}.json"

    with open(results_file, 'w') as f:
        json.dump({
            "test_run": {
                "timestamp": datetime.now().isoformat(),
                "organization_id": ORG_ID,
                "region": REGION,
                "total_functions": len(all_functions),
                "tests_run": passed + failed,
                "passed": passed,
                "failed": failed,
                "success_rate": round(passed / (passed + failed) * 100, 2) if (passed + failed) > 0 else 0,
                "coverage": round((passed + failed) / len(all_functions) * 100, 2)
            },
            "test_data_used": test_data,
            "results": test_results
        }, f, indent=2)

    print(f"\nDetailed results saved to: {results_file}")

    # Show failed tests
    if failed > 0:
        print("\n" + "=" * 100)
        print("FAILED TESTS")
        print("=" * 100)
        for result in test_results:
            if result["status"] == "FAIL":
                print(f"  [X] {result['function']}")
                if isinstance(result.get("result"), dict):
                    error = result["result"].get("error", "")
                    if isinstance(error, dict):
                        print(f"      {error.get('message', error)}")
                    elif error:
                        print(f"      {error}")

if __name__ == "__main__":
    run_comprehensive_tests()
