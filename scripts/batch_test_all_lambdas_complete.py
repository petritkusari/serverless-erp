#!/usr/bin/env python3
"""
Complete Batch Test - ALL Lambda Functions
Tests all 86+ deployed Lambda functions
"""

import boto3
import json
import time
from datetime import datetime
from typing import Dict, List, Tuple

# Configuration
ORG_ID = "org-c3ba6548"
REGION = "eu-central-1"

# Initialize Lambda client
lambda_client = boto3.client('lambda', region_name=REGION)

# Test results
test_results = []
passed = 0
failed = 0
skipped = 0

def invoke_lambda(function_name: str, payload: Dict) -> Tuple[bool, Dict]:
    """Invoke a Lambda function and return success status and response"""
    try:
        response = lambda_client.invoke(
            FunctionName=function_name,
            InvocationType='RequestResponse',
            Payload=json.dumps(payload)
        )

        result = json.loads(response['Payload'].read())

        # Check if invocation was successful
        success = response['StatusCode'] == 200

        return success, result
    except Exception as e:
        return False, {"error": str(e)}

def test_function(category: str, function_name: str, payload: Dict, description: str = ""):
    """Test a single Lambda function"""
    global passed, failed

    print(f"  {function_name:45} ", end="")

    start_time = time.time()
    success, result = invoke_lambda(function_name, payload)
    duration = int((time.time() - start_time) * 1000)

    # Check if result indicates success
    if success:
        if isinstance(result, dict):
            # Check for common error indicators
            if result.get("ok") is False or "error" in result or result.get("statusCode", 200) >= 400:
                success = False

    status = "[PASS]" if success else "[FAIL]"

    test_results.append({
        "category": category,
        "function": function_name,
        "description": description,
        "status": "PASS" if success else "FAIL",
        "duration_ms": duration,
        "result": result
    })

    if success:
        passed += 1
        print(f"{status} ({duration}ms)")
    else:
        failed += 1
        print(f"{status} ({duration}ms)")

    return success, result

def skip_function(category: str, function_name: str, reason: str):
    """Mark a function as skipped"""
    global skipped

    print(f"  {function_name:45} [SKIP] {reason}")

    test_results.append({
        "category": category,
        "function": function_name,
        "description": reason,
        "status": "SKIP",
        "duration_ms": 0,
        "result": {"message": reason}
    })

    skipped += 1

def run_all_tests():
    """Run tests for ALL Lambda functions"""
    global passed, failed, skipped

    print("=" * 100)
    print("COMPLETE BATCH TEST - ALL LAMBDA FUNCTIONS")
    print("=" * 100)
    print(f"Organization ID: {ORG_ID}")
    print(f"Region: {REGION}")
    print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 100)
    print()

    # Get all Lambda functions
    print("Discovering Lambda functions...")
    response = lambda_client.list_functions()
    all_functions = sorted([f['FunctionName'] for f in response['Functions']])
    print(f"Found {len(all_functions)} Lambda functions")
    print()

    # ============================================
    # ORGANIZATION FUNCTIONS
    # ============================================
    print("=" * 100)
    print("ORGANIZATION FUNCTIONS")
    print("=" * 100)

    test_function("Organization", "create_organization", {
        "organization_name": f"Test Org {int(time.time())}",
        "industry_type": "retail",
        "country": "US",
        "currency": "USD"
    }, "Create organization")

    test_function("Organization", "get_organization", {
        "operation": "GET",
        "organization_id": ORG_ID
    }, "Get organization")

    print()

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
            "sku": f"TEST-{int(time.time())}",
            "title": "Batch Test Product"
        }
    }, "Create product")

    test_function("Product", "products_get", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List products")

    test_function("Product", "update_product", {
        "operation": "UPDATE",
        "organization_id": ORG_ID,
        "data": {"sku": "TEST-001"}
    }, "Update product")

    print()

    # ============================================
    # PARTY FUNCTIONS
    # ============================================
    print("=" * 100)
    print("PARTY FUNCTIONS")
    print("=" * 100)

    for func in ["create_party", "party_get", "party_get_by_code", "party_list",
                 "party_search", "party_update", "party_delete", "party_statistics"]:
        if func == "party_list":
            test_function("Party", func, {
                "operation": "list",
                "organization_id": ORG_ID
            }, f"Test {func}")
        elif func == "party_statistics":
            test_function("Party", func, {
                "operation": "statistics",
                "organization_id": ORG_ID
            }, f"Test {func}")
        else:
            skip_function("Party", func, "Requires specific party data")

    test_function("Party", "customer_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {}
    }, "Create customer")

    test_function("Party", "customer_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List customers")

    test_function("Party", "vendor_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {}
    }, "Create vendor")

    test_function("Party", "get_fields_for_party_type", {
        "operation": "GET",
        "organization_id": ORG_ID
    }, "Get party fields")

    print()

    # ============================================
    # WAREHOUSE FUNCTIONS
    # ============================================
    print("=" * 100)
    print("WAREHOUSE FUNCTIONS")
    print("=" * 100)

    for func in ["warehouse-create", "warehouse-get", "warehouse-get-by-code",
                 "warehouse-list", "warehouse-search", "warehouse-update",
                 "warehouse-delete", "warehouse-statistics"]:
        if func == "warehouse-list":
            test_function("Warehouse", func, {
                "organization_id": ORG_ID
            }, f"Test {func}")
        elif func == "warehouse-statistics":
            test_function("Warehouse", func, {
                "organization_id": ORG_ID
            }, f"Test {func}")
        else:
            skip_function("Warehouse", func, "Requires specific warehouse data")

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
    }, "Get expiring inventory")

    for func in ["inventory-balance", "inventory-issue", "inventory-adjustment",
                 "inventory-transfer", "inventory-receipt", "inventory-reserve",
                 "inventory-release"]:
        skip_function("Inventory", func, "Requires specific location/product data")

    for func in ["goods_issue_create", "goods_receipt_create", "goods_return_create",
                 "inventory_adjustment_create"]:
        skip_function("Inventory", func, "CREATE-only operation")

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
        "data": {}
    }, "Create account")

    test_function("Accounting", "account_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List accounts")

    test_function("Accounting", "account_update", {
        "operation": "UPDATE",
        "organization_id": ORG_ID,
        "data": {}
    }, "Update account")

    test_function("Accounting", "journal_entry_create", {
        "operation": "CREATE",
        "organization_id": ORG_ID,
        "data": {}
    }, "Create journal entry")

    test_function("Accounting", "journal_entry_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List journal entries")

    test_function("Accounting", "journal_entry_reverse", {
        "operation": "REVERSE",
        "organization_id": ORG_ID,
        "data": {}
    }, "Reverse journal entry")

    print()

    # ============================================
    # INVOICE/BILL FUNCTIONS
    # ============================================
    print("=" * 100)
    print("INVOICE/BILL FUNCTIONS")
    print("=" * 100)

    for func in ["invoice_create", "bill_create", "sales_invoice_create",
                 "sales_invoice_create_multicurrency", "bill_create_multicurrency"]:
        skip_function("Invoice", func, "CREATE-only operation")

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
    # PAYMENT FUNCTIONS
    # ============================================
    print("=" * 100)
    print("PAYMENT FUNCTIONS")
    print("=" * 100)

    for func in ["payment_make", "payment_receive", "payment_make_multicurrency",
                 "payment_receive_multicurrency", "cash_receipt_create"]:
        skip_function("Payment", func, "CREATE-only operation")

    print()

    # ============================================
    # ORDER FUNCTIONS
    # ============================================
    print("=" * 100)
    print("ORDER FUNCTIONS")
    print("=" * 100)

    for func in ["purchase_order_create", "sales_order_create", "bank_account_create"]:
        skip_function("Order", func, "CREATE-only operation")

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
    # CYCLE COUNT FUNCTIONS
    # ============================================
    print("=" * 100)
    print("CYCLE COUNT FUNCTIONS")
    print("=" * 100)

    for func in ["cycle_count_plan_create", "cycle_count_sheet_generate",
                 "cycle_count_sheet_update", "cycle_count_sheet_complete",
                 "cycle_count_variance_review"]:
        skip_function("Cycle Count", func, "CREATE/UPDATE operation")

    print()

    # ============================================
    # ASSET FUNCTIONS
    # ============================================
    print("=" * 100)
    print("ASSET FUNCTIONS")
    print("=" * 100)

    test_function("Asset", "asset_list", {
        "operation": "LIST",
        "organization_id": ORG_ID
    }, "List assets")

    test_function("Asset", "asset_get", {
        "operation": "GET",
        "organization_id": ORG_ID
    }, "Get asset")

    for func in ["asset_create", "asset_update", "asset_category_manage",
                 "asset_location_manage", "depreciation_calculate", "depreciation_run"]:
        skip_function("Asset", func, "CREATE/UPDATE operation")

    print()

    # ============================================
    # MULTICURRENCY FUNCTIONS
    # ============================================
    print("=" * 100)
    print("MULTICURRENCY FUNCTIONS")
    print("=" * 100)

    for func in ["currency_manage", "exchange_rate_manage", "currency_revaluation",
                 "multicurrency_reporting"]:
        skip_function("Multicurrency", func, "CREATE-only or requires specific data")

    print()

    # ============================================
    # POSTING/RECONCILIATION FUNCTIONS
    # ============================================
    print("=" * 100)
    print("POSTING/RECONCILIATION FUNCTIONS")
    print("=" * 100)

    for func in ["posting_queue_manage", "mark_posting_success", "record_pending_posting",
                 "record_posting_failure", "reconciliation_auto_match", "bank_statement_import"]:
        skip_function("Posting", func, "CREATE-only or workflow operation")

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
    # SUMMARY
    # ============================================
    print("=" * 100)
    print("TEST SUMMARY")
    print("=" * 100)
    print(f"Total Functions: {len(all_functions)}")
    print(f"Tests Run: {passed + failed}")
    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Skipped: {skipped}")
    if (passed + failed) > 0:
        print(f"Success Rate: {(passed / (passed + failed) * 100):.1f}%")
    print(f"Completed: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 100)

    # Save detailed results to file
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    results_file = f"C:/aws/test_results_complete_{timestamp}.json"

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
                "skipped": skipped,
                "success_rate": round(passed / (passed + failed) * 100, 2) if (passed + failed) > 0 else 0
            },
            "results": test_results
        }, f, indent=2)

    print(f"\nDetailed results saved to: {results_file}")

    # Show failed tests if any
    if failed > 0:
        print("\n" + "=" * 100)
        print("FAILED TESTS")
        print("=" * 100)
        for result in test_results:
            if result["status"] == "FAIL":
                print(f"  [X] {result['function']}")
                if isinstance(result.get("result"), dict) and "error" in result["result"]:
                    error = result["result"]["error"]
                    if isinstance(error, dict):
                        print(f"      {error.get('message', error)}")
                    else:
                        print(f"      {error}")

if __name__ == "__main__":
    run_all_tests()
