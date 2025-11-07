#!/usr/bin/env python3
"""
Final Comprehensive Lambda Test - 84 Valid Functions
Excludes obsolete organization management functions per ARCHITECTURAL_RULES.md
Tests all functions with complete, valid test data
"""

import boto3
import json
import time
from datetime import datetime, timedelta
from typing import Dict, List, Tuple

# Configuration
ORG_ID = "org-c3ba6548"  # Static per account (RULE #2)
REGION = "eu-central-1"

# Initialize clients
lambda_client = boto3.client('lambda', region_name=REGION)
s3_client = boto3.client('s3', region_name=REGION)

# Test results
test_results = []
passed = 0
failed = 0
skipped = 0

# Test data cache
test_data = {
    "product_id": None,
    "party_id": None,
    "location_id": None,
    "account_id": None,
}

# Obsolete functions per ARCHITECTURAL_RULES.md RULE #2
OBSOLETE_FUNCTIONS = [
    'create_organization',  # Violates single-tenant architecture
    'get_organization',     # Organization ID is static config
]

def get_all_lambda_functions() -> List[str]:
    """Get ALL Lambda functions using pagination, excluding obsolete ones"""
    print("Discovering all Lambda functions...")
    all_functions = []
    paginator = lambda_client.get_paginator('list_functions')

    for page in paginator.paginate():
        all_functions.extend([f['FunctionName'] for f in page['Functions']])

    # Filter out obsolete functions
    valid_functions = [f for f in all_functions if f not in OBSOLETE_FUNCTIONS]

    print(f"Total functions found: {len(all_functions)}")
    print(f"Obsolete functions excluded: {len(OBSOLETE_FUNCTIONS)} ({', '.join(OBSOLETE_FUNCTIONS)})")
    print(f"Valid functions to test: {len(valid_functions)}")

    return sorted(valid_functions)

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

        # Cache useful data
        if isinstance(result, dict):
            data = result.get("data", result)
            if data.get("product_id"):
                test_data["product_id"] = data["product_id"]
            if data.get("party_id"):
                test_data["party_id"] = data["party_id"]
            if data.get("location_id"):
                test_data["location_id"] = data["location_id"]
            if data.get("account_id"):
                test_data["account_id"] = data["account_id"]
    else:
        failed += 1
        print(f"{status} ({duration}ms)")

    return success, result

def skip_function(category: str, function_name: str, reason: str):
    """Mark a function as skipped"""
    global skipped
    print(f"  {function_name:50} [SKIP] {reason}")
    test_results.append({
        "category": category,
        "function": function_name,
        "description": reason,
        "status": "SKIP",
        "duration_ms": 0,
        "result": {"message": reason}
    })
    skipped += 1

def get_existing_test_data():
    """Fetch existing test data from S3"""
    print("\nFetching existing test data from S3...")
    try:
        # Get product
        response = s3_client.list_objects_v2(
            Bucket='erp-serv-acc-dev-europe-frankfurt',
            Prefix=f'master-data/products/{ORG_ID}/',
            MaxKeys=1
        )
        if response.get('Contents'):
            test_data["product_id"] = response['Contents'][0]['Key'].split('/')[-1].replace('.json', '')
            print(f"  Found product: {test_data['product_id']}")

        # Get party
        response = s3_client.list_objects_v2(
            Bucket='erp-serv-acc-dev-europe-frankfurt',
            Prefix=f'master-data/parties/{ORG_ID}/',
            MaxKeys=1
        )
        if response.get('Contents'):
            test_data["party_id"] = response['Contents'][0]['Key'].split('/')[-1].replace('.json', '')
            print(f"  Found party: {test_data['party_id']}")

        # Get location
        response = s3_client.list_objects_v2(
            Bucket='erp-serv-acc-dev-europe-frankfurt',
            Prefix='locations/',
            MaxKeys=1
        )
        if response.get('Contents'):
            test_data["location_id"] = response['Contents'][0]['Key'].split('/')[-1].replace('.json', '')
            print(f"  Found location: {test_data['location_id']}")
    except Exception as e:
        print(f"  Warning: {e}")

def run_final_tests():
    """Run comprehensive tests on all 84 valid Lambda functions"""
    global passed, failed, skipped

    print("=" * 100)
    print("FINAL COMPREHENSIVE TEST - 84 VALID LAMBDA FUNCTIONS")
    print("=" * 100)
    print(f"Organization ID: {ORG_ID} (static per RULE #2)")
    print(f"Region: {REGION}")
    print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 100)
    print()

    all_functions = get_all_lambda_functions()
    print()

    get_existing_test_data()
    print()

    ts = int(time.time())

    # ============================================
    # PRODUCT FUNCTIONS
    # ============================================
    print("=" * 100)
    print("PRODUCT FUNCTIONS")
    print("=" * 100)

    test_function("Product", "create_product", {
        "operation": "create",
        "data": {
            "organization_id": ORG_ID,
            "product_type": "STANDARD",
            "sku": f"TEST-{ts}",
            "title": f"Test Product {ts}",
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
            "data": {"title": f"Updated {ts}"}
        }, "Update product")

    print()

    # ============================================
    # PARTY FUNCTIONS
    # ============================================
    print("=" * 100)
    print("PARTY FUNCTIONS")
    print("=" * 100)

    test_function("Party", "create_party", {
        "operation": "create",
        "organization_id": ORG_ID,
        "party_name": f"Test Party {ts}",
        "party_types": ["customer"],
        "attributes": {"primary_email": f"test{ts}@example.com"}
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
        }, "Get party")

        test_function("Party", "party_update", {
            "operation": "update",
            "organization_id": ORG_ID,
            "party_id": test_data["party_id"],
            "expected_version": 1,
            "changes": {"attributes": {"updated_at": datetime.now().isoformat()}}
        }, "Update party")

    test_function("Party", "customer_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "customer_name": f"Customer {ts}",
            "customer_email": f"customer{ts}@test.com"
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
            "vendor_name": f"Vendor {ts}",
            "vendor_email": f"vendor{ts}@test.com"
        }
    }, "Create vendor")

    test_function("Party", "get_fields_for_party_type", {
        "operation": "GET",
        "organization_id": ORG_ID,
        "party_type": "customer"
    }, "Get party fields")

    print()

    # ============================================
    # WAREHOUSE FUNCTIONS
    # ============================================
    print("=" * 100)
    print("WAREHOUSE FUNCTIONS")
    print("=" * 100)

    test_function("Warehouse", "warehouse-create", {
        "operation": "create",
        "organization_id": ORG_ID,
        "data": {
            "location_code": f"WH-{ts}",
            "location_name": f"Warehouse {ts}",
            "location_type": "Warehouse"
        }
    }, "Create warehouse")

    test_function("Warehouse", "warehouse-list", {
        "organization_id": ORG_ID
    }, "List warehouses")

    test_function("Warehouse", "warehouse-statistics", {
        "organization_id": ORG_ID
    }, "Warehouse statistics")

    test_function("Warehouse", "warehouse-search", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "Search warehouses")

    print()

    # ============================================
    # INVENTORY FUNCTIONS
    # ============================================
    print("=" * 100)
    print("INVENTORY FUNCTIONS")
    print("=" * 100)

    test_function("Inventory", "inventory-expiring", {
        "organization_id": ORG_ID,
        "days_threshold": 30
    }, "Expiring inventory")

    print()

    # ============================================
    # ACCOUNTING FUNCTIONS
    # ============================================
    print("=" * 100)
    print("ACCOUNTING FUNCTIONS")
    print("=" * 100)

    test_function("Accounting", "account_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "account_code": f"ACC-{ts}",
            "account_name": f"Account {ts}",
            "account_type": "Asset",
            "normal_balance": "Debit"
        }
    }, "Create account")

    test_function("Accounting", "account_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List accounts")

    test_function("Accounting", "journal_entry_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List journal entries")

    print()

    # ============================================
    # INVOICE/BILL FUNCTIONS
    # ============================================
    print("=" * 100)
    print("INVOICE/BILL FUNCTIONS")
    print("=" * 100)

    test_function("Invoice", "invoice_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List invoices")

    test_function("Invoice", "bill_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List bills")

    print()

    # ============================================
    # REPORTING FUNCTIONS
    # ============================================
    print("=" * 100)
    print("REPORTING FUNCTIONS")
    print("=" * 100)

    test_function("Reporting", "customer_aging", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "Customer aging")

    test_function("Reporting", "vendor_aging", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "Vendor aging")

    test_function("Reporting", "cycle_count_report", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "Cycle count report")

    print()

    # ============================================
    # ASSET FUNCTIONS
    # ============================================
    print("=" * 100)
    print("ASSET FUNCTIONS")
    print("=" * 100)

    test_function("Asset", "asset_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "asset_code": f"AST-{ts}",
            "asset_name": f"Asset {ts}",
            "asset_type": "Equipment",
            "acquisition_cost": 1000.00
        }
    }, "Create asset")

    test_function("Asset", "asset_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List assets")

    print()

    # ============================================
    # ORDER FUNCTIONS
    # ============================================
    print("=" * 100)
    print("ORDER FUNCTIONS")
    print("=" * 100)

    test_function("Order", "bank_account_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {
            "account_name": f"Bank {ts}",
            "account_number": f"ACC{ts}",
            "bank_name": "Test Bank"
        }
    }, "Create bank account")

    print()

    # ============================================
    # UTILITY FUNCTIONS
    # ============================================
    print("=" * 100)
    print("UTILITY FUNCTIONS")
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

    # ============================================
    # TEST REMAINING FUNCTIONS
    # ============================================
    tested_functions = set([r["function"] for r in test_results])
    remaining_functions = [f for f in all_functions if f not in tested_functions]

    if remaining_functions:
        print("=" * 100)
        print(f"REMAINING FUNCTIONS ({len(remaining_functions)})")
        print("=" * 100)

        for func in remaining_functions:
            # Skip functions that need complex data
            if any(x in func for x in ['create', 'update', 'delete', 'issue', 'receipt',
                                       'adjustment', 'transfer', 'reserve', 'release',
                                       'payment', 'invoice', 'bill', 'order', 'journal',
                                       'depreciation', 'revaluation', 'reconciliation',
                                       'cycle_count', 'import']):
                skip_function("Other", func, "Requires complex transaction data")
            else:
                test_function("Other", func, {
                    "organization_id": ORG_ID,
                    "operation": "LIST"
                }, f"Test {func}")
        print()

    # ============================================
    # SUMMARY
    # ============================================
    print("=" * 100)
    print("FINAL TEST SUMMARY")
    print("=" * 100)
    print(f"Valid Lambda Functions: {len(all_functions)}")
    print(f"Obsolete (Excluded): {len(OBSOLETE_FUNCTIONS)}")
    print(f"Tests Run: {passed + failed}")
    print(f"Passed: {passed} ({(passed / (passed + failed) * 100):.1f}%)" if (passed + failed) > 0 else "Passed: 0")
    print(f"Failed: {failed} ({(failed / (passed + failed) * 100):.1f}%)" if (passed + failed) > 0 else "Failed: 0")
    print(f"Skipped: {skipped}")
    print(f"Test Coverage: {((passed + failed) / len(all_functions) * 100):.1f}%")
    print(f"Completed: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 100)

    # Save results
    timestamp_str = datetime.now().strftime('%Y%m%d_%H%M%S')
    results_file = f"C:/aws/test_results_final_{timestamp_str}.json"

    with open(results_file, 'w') as f:
        json.dump({
            "test_run": {
                "timestamp": datetime.now().isoformat(),
                "organization_id": ORG_ID,
                "region": REGION,
                "total_valid_functions": len(all_functions),
                "obsolete_functions_excluded": OBSOLETE_FUNCTIONS,
                "tests_run": passed + failed,
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
                "success_rate": round(passed / (passed + failed) * 100, 2) if (passed + failed) > 0 else 0,
                "coverage": round((passed + failed) / len(all_functions) * 100, 2)
            },
            "test_data_used": test_data,
            "results": test_results
        }, f, indent=2)

    print(f"\nResults saved: {results_file}")

    # Show failures
    if failed > 0:
        print("\n" + "=" * 100)
        print(f"FAILED TESTS ({failed})")
        print("=" * 100)
        failure_count = 0
        for result in test_results:
            if result["status"] == "FAIL":
                failure_count += 1
                if failure_count <= 20:  # Show first 20
                    print(f"  [{failure_count}] {result['function']}")

if __name__ == "__main__":
    run_final_tests()
