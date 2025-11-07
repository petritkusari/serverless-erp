#!/usr/bin/env python3
"""
Batch Test All Lambda Functions
Comprehensive test suite for all deployed Lambda functions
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

    print(f"  Testing {function_name}...", end=" ")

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
        if isinstance(result, dict) and "error" in result:
            print(f"    Error: {result.get('error')}")

    return success, result

def run_tests():
    """Run all Lambda function tests"""
    global passed, failed

    print("=" * 80)
    print("BATCH TEST - ALL LAMBDA FUNCTIONS")
    print("=" * 80)
    print(f"Organization ID: {ORG_ID}")
    print(f"Region: {REGION}")
    print(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)
    print()

    # ============================================
    # 1. ORGANIZATION FUNCTIONS
    # ============================================
    print("[1/15] Organization Functions")
    print("-" * 80)

    test_function(
        "Organization",
        "create_organization",
        {
            "organization_name": f"Test Org {int(time.time())}",
            "industry_type": "retail",
            "country": "US",
            "currency": "USD"
        },
        "Create new organization"
    )

    print()

    # ============================================
    # 2. PRODUCT FUNCTIONS
    # ============================================
    print("[2/15] Product Functions")
    print("-" * 80)

    test_function(
        "Product",
        "create_product",
        {
            "operation": "create",
            "data": {
                "organization_id": ORG_ID,
                "product_type": "STANDARD",
                "sku": f"TEST-{int(time.time())}",
                "title": "Batch Test Product"
            }
        },
        "Create new product"
    )

    test_function(
        "Product",
        "products_get",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "List all products"
    )

    print()

    # ============================================
    # 3. PARTY FUNCTIONS
    # ============================================
    print("[3/15] Party Functions")
    print("-" * 80)

    test_function(
        "Party",
        "party_list",
        {
            "organization_id": ORG_ID,
            "operation": "list"
        },
        "List all parties"
    )

    test_function(
        "Party",
        "party_statistics",
        {
            "organization_id": ORG_ID,
            "operation": "statistics"
        },
        "Get party statistics"
    )

    print()

    # ============================================
    # 4. WAREHOUSE FUNCTIONS
    # ============================================
    print("[4/15] Warehouse Functions")
    print("-" * 80)

    test_function(
        "Warehouse",
        "warehouse-list",
        {
            "organization_id": ORG_ID
        },
        "List all warehouses"
    )

    test_function(
        "Warehouse",
        "warehouse-statistics",
        {
            "organization_id": ORG_ID
        },
        "Get warehouse statistics"
    )

    print()

    # ============================================
    # 5. INVENTORY FUNCTIONS
    # ============================================
    print("[5/15] Inventory Functions")
    print("-" * 80)

    test_function(
        "Inventory",
        "inventory-balance",
        {
            "operation": "get_balance",
            "organization_id": ORG_ID
        },
        "Get inventory balances"
    )

    test_function(
        "Inventory",
        "inventory-expiring",
        {
            "organization_id": ORG_ID,
            "days_threshold": 30
        },
        "Get expiring inventory"
    )

    print()

    # ============================================
    # 6. ACCOUNTING FUNCTIONS
    # ============================================
    print("[6/15] Accounting Functions")
    print("-" * 80)

    test_function(
        "Accounting",
        "account_list",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "List all accounts"
    )

    test_function(
        "Accounting",
        "journal_entry_list",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "List all journal entries"
    )

    print()

    # ============================================
    # 7. INVOICE/BILL FUNCTIONS
    # ============================================
    print("[7/15] Invoice/Bill Functions")
    print("-" * 80)

    test_function(
        "Invoice",
        "invoice_list",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "List all invoices"
    )

    test_function(
        "Bill",
        "bill_list",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "List all bills"
    )

    print()

    # ============================================
    # 8. REPORTING FUNCTIONS
    # ============================================
    print("[8/15] Reporting Functions")
    print("-" * 80)

    test_function(
        "Reporting",
        "customer_aging",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "Customer aging report"
    )

    test_function(
        "Reporting",
        "vendor_aging",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "Vendor aging report"
    )

    print()

    # ============================================
    # 9. CYCLE COUNT FUNCTIONS
    # ============================================
    print("[9/15] Cycle Count Functions")
    print("-" * 80)

    test_function(
        "Cycle Count",
        "cycle_count_report",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "Cycle count report"
    )

    print()

    # ============================================
    # 10. ASSET FUNCTIONS
    # ============================================
    print("[10/15] Asset Functions")
    print("-" * 80)

    test_function(
        "Asset",
        "asset_list",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "List all assets"
    )

    print()

    # ============================================
    # 11. MULTICURRENCY FUNCTIONS
    # ============================================
    print("[11/15] Multicurrency Functions")
    print("-" * 80)

    test_function(
        "Currency",
        "currency_manage",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "List currencies"
    )

    test_function(
        "Currency",
        "exchange_rate_manage",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "List exchange rates"
    )

    print()

    # ============================================
    # 12. GOODS MOVEMENT FUNCTIONS
    # ============================================
    print("[12/15] Goods Movement Functions")
    print("-" * 80)

    test_function(
        "Goods Movement",
        "goods_issue_create",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "Goods issue (list test)"
    )

    print()

    # ============================================
    # 13. POSTING QUEUE FUNCTIONS
    # ============================================
    print("[13/15] Posting Queue Functions")
    print("-" * 80)

    test_function(
        "Posting",
        "posting_queue_manage",
        {
            "operation": "LIST",
            "organization_id": ORG_ID
        },
        "List pending postings"
    )

    print()

    # ============================================
    # 14. VALIDATION FUNCTIONS
    # ============================================
    print("[14/15] Validation Functions")
    print("-" * 80)

    test_function(
        "Validation",
        "erp-validate-industry-templates",
        {},
        "Validate industry templates"
    )

    print()

    # ============================================
    # 15. UTILITY FUNCTIONS
    # ============================================
    print("[15/15] Utility Functions")
    print("-" * 80)

    test_function(
        "Utility",
        "get-code",
        {
            "operation": "LOOKUP",
            "organization_id": ORG_ID,
            "data": {
                "code": "CUST-000001",
                "entity_type": "party"
            }
        },
        "Lookup code"
    )

    print()

    # ============================================
    # SUMMARY
    # ============================================
    print("=" * 80)
    print("TEST SUMMARY")
    print("=" * 80)
    print(f"Total Tests: {passed + failed}")
    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Success Rate: {(passed / (passed + failed) * 100):.1f}%")
    print(f"Completed: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)

    # Save detailed results to file
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    results_file = f"C:/aws/test_results_{timestamp}.json"

    with open(results_file, 'w') as f:
        json.dump({
            "test_run": {
                "timestamp": datetime.now().isoformat(),
                "organization_id": ORG_ID,
                "region": REGION,
                "total_tests": passed + failed,
                "passed": passed,
                "failed": failed,
                "success_rate": round(passed / (passed + failed) * 100, 2)
            },
            "results": test_results
        }, f, indent=2)

    print(f"\nDetailed results saved to: {results_file}")

    # Show failed tests if any
    if failed > 0:
        print("\n" + "=" * 80)
        print("FAILED TESTS")
        print("=" * 80)
        for result in test_results:
            if result["status"] == "FAIL":
                print(f"  [X] {result['function']}")
                if "error" in result.get("result", {}):
                    print(f"    Error: {result['result']['error']}")

if __name__ == "__main__":
    run_tests()
