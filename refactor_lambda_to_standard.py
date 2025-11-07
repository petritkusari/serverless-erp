#!/usr/bin/env python
"""
Batch Refactor Lambda Functions to Standard Structure
Converts existing Lambda functions to use standard request/response format
"""

import os
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List

REGION = "eu-central-1"
LAMBDA_DIR = Path("C:/aws/lambda")
BACKUP_DIR = Path("C:/aws/lambda-backups")

# Function metadata: entity type, main operations
FUNCTION_METADATA = {
    # Products
    "products_get": {"entity": "product", "operations": ["CREATE", "GET", "LIST", "UPDATE", "DELETE", "SEARCH"]},
    "create_product": {"entity": "product", "operations": ["CREATE"]},
    "update_product": {"entity": "product", "operations": ["UPDATE"]},

    # Parties
    "create_party": {"entity": "party", "operations": ["CREATE"]},
    "get_party": {"entity": "party", "operations": ["GET"]},
    "update-party": {"entity": "party", "operations": ["UPDATE"]},
    "get_fields_for_party_type": {"entity": "party", "operations": ["GET_FIELDS"]},

    # Customers
    "customer_create": {"entity": "customer", "operations": ["CREATE"]},
    "customer_list": {"entity": "customer", "operations": ["LIST"]},

    # Vendors
    "vendor_create": {"entity": "vendor", "operations": ["CREATE"]},

    # Warehouses
    "warehouse-create": {"entity": "warehouse", "operations": ["CREATE"]},
    "warehouse-list": {"entity": "warehouse", "operations": ["LIST"]},
    "warehouse-get": {"entity": "warehouse", "operations": ["GET"]},
    "warehouse-get-by-code": {"entity": "warehouse", "operations": ["GET_BY_CODE"]},
    "warehouse-update": {"entity": "warehouse", "operations": ["UPDATE"]},
    "warehouse-delete": {"entity": "warehouse", "operations": ["DELETE"]},
    "warehouse-search": {"entity": "warehouse", "operations": ["SEARCH"]},
    "warehouse-statistics": {"entity": "warehouse", "operations": ["STATISTICS"]},

    # Invoices
    "invoice_create": {"entity": "invoice", "operations": ["CREATE"]},
    "invoice_list": {"entity": "invoice", "operations": ["LIST"]},
    "sales_invoice_create": {"entity": "sales_invoice", "operations": ["CREATE", "POST", "GET"]},
    "sales_invoice_create_multicurrency": {"entity": "sales_invoice", "operations": ["CREATE"]},

    # Bills
    "bill_create": {"entity": "bill", "operations": ["CREATE"]},
    "bill_list": {"entity": "bill", "operations": ["LIST"]},
    "bill_create_multicurrency": {"entity": "bill", "operations": ["CREATE"]},

    # Payments
    "payment_make": {"entity": "payment", "operations": ["CREATE", "GET", "LIST"]},
    "payment_receive": {"entity": "payment", "operations": ["CREATE", "GET", "LIST"]},
    "payment_make_multicurrency": {"entity": "payment", "operations": ["CREATE"]},
    "payment_receive_multicurrency": {"entity": "payment", "operations": ["CREATE"]},

    # Journal Entries
    "journal_entry_create": {"entity": "journal_entry", "operations": ["CREATE"]},
    "journal_entry_list": {"entity": "journal_entry", "operations": ["LIST"]},
    "journal_entry_reverse": {"entity": "journal_entry", "operations": ["REVERSE"]},

    # Accounts
    "account_create": {"entity": "account", "operations": ["CREATE"]},
    "account_list": {"entity": "account", "operations": ["LIST"]},
    "account_update": {"entity": "account", "operations": ["UPDATE"]},

    # Assets
    "asset_create": {"entity": "asset", "operations": ["CREATE"]},
    "asset_get": {"entity": "asset", "operations": ["GET"]},
    "asset_list": {"entity": "asset", "operations": ["LIST"]},
    "asset_update": {"entity": "asset", "operations": ["UPDATE"]},
    "asset_category_manage": {"entity": "asset_category", "operations": ["CREATE", "LIST"]},
    "asset_location_manage": {"entity": "asset_location", "operations": ["CREATE", "LIST"]},

    # Inventory
    "inventory_manage": {"entity": "inventory", "operations": ["GET", "UPDATE", "ADJUST"]},
    "goods_issue_create": {"entity": "goods_issue", "operations": ["CREATE"]},
    "goods_receipt_create": {"entity": "goods_receipt", "operations": ["CREATE"]},
    "goods_return_create": {"entity": "goods_return", "operations": ["CREATE"]},
    "inventory_adjustment_create": {"entity": "inventory_adjustment", "operations": ["CREATE"]},

    # Organization
    "create_organization": {"entity": "organization", "operations": ["CREATE"]},
    "get_organization": {"entity": "organization", "operations": ["GET"]},

    # Bank
    "bank_account_create": {"entity": "bank_account", "operations": ["CREATE"]},
    "bank_statement_import": {"entity": "bank_statement", "operations": ["IMPORT"]},
    "cash_receipt_create": {"entity": "cash_receipt", "operations": ["CREATE"]},
    "reconciliation_auto_match": {"entity": "reconciliation", "operations": ["AUTO_MATCH"]},

    # Currency
    "currency_manage": {"entity": "currency", "operations": ["CREATE", "LIST", "UPDATE"]},
    "exchange_rate_manage": {"entity": "exchange_rate", "operations": ["CREATE", "GET", "LIST"]},
    "currency_revaluation": {"entity": "currency", "operations": ["REVALUATE"]},
    "multicurrency_reporting": {"entity": "report", "operations": ["GENERATE"]},

    # Purchase Orders
    "purchase_order_create": {"entity": "purchase_order", "operations": ["CREATE"]},
    "sales_order_create": {"entity": "sales_order", "operations": ["CREATE"]},

    # Cycle Counts
    "cycle_count_plan_create": {"entity": "cycle_count_plan", "operations": ["CREATE"]},
    "cycle_count_sheet_generate": {"entity": "cycle_count_sheet", "operations": ["GENERATE"]},
    "cycle_count_sheet_update": {"entity": "cycle_count_sheet", "operations": ["UPDATE"]},
    "cycle_count_sheet_complete": {"entity": "cycle_count_sheet", "operations": ["COMPLETE"]},
    "cycle_count_variance_review": {"entity": "cycle_count", "operations": ["REVIEW_VARIANCES"]},
    "cycle_count_report": {"entity": "cycle_count", "operations": ["REPORT"]},

    # Depreciation
    "depreciation_calculate": {"entity": "depreciation", "operations": ["CALCULATE"]},
    "depreciation_run": {"entity": "depreciation", "operations": ["RUN"]},

    # Aging Reports
    "customer_aging": {"entity": "customer", "operations": ["AGING_REPORT"]},
    "vendor_aging": {"entity": "vendor", "operations": ["AGING_REPORT"]},

    # Posting Queue
    "posting_queue_manage": {"entity": "posting_queue", "operations": ["LIST", "RETRY", "CANCEL"]},
    "mark_posting_success": {"entity": "posting", "operations": ["MARK_SUCCESS"]},
    "record_pending_posting": {"entity": "posting", "operations": ["RECORD_PENDING"]},
    "record_posting_failure": {"entity": "posting", "operations": ["RECORD_FAILURE"]},

    # Utilities
    "get-code": {"entity": "code", "operations": ["GET_NEXT"]},
    "erp-validate-industry-templates": {"entity": "template", "operations": ["VALIDATE"]},
}


def backup_function(func_name: str):
    """Backup existing Lambda function"""
    source = LAMBDA_DIR / func_name
    if not source.exists():
        return False

    BACKUP_DIR.mkdir(exist_ok=True)
    dest = BACKUP_DIR / func_name

    if dest.exists():
        shutil.rmtree(dest)

    shutil.copytree(source, dest)
    print(f"  [BACKUP] {func_name} backed up to {dest}")
    return True


def add_standard_handler(func_name: str):
    """Add standard_handler.py to function directory"""
    func_dir = LAMBDA_DIR / func_name
    standard_handler_src = LAMBDA_DIR / "common" / "standard_handler.py"
    standard_handler_dest = func_dir / "standard_handler.py"

    if not standard_handler_dest.exists():
        shutil.copy(standard_handler_src, standard_handler_dest)
        print(f"  [ADD] Added standard_handler.py to {func_name}")
        return True
    return False


def generate_wrapper_code(func_name: str, metadata: Dict) -> str:
    """Generate standard wrapper code for existing function"""

    entity = metadata["entity"]
    operations = metadata["operations"]

    # Generate operation mapping
    operation_handlers = []
    for op in operations:
        handler_func = f"handle_{op.lower()}"
        operation_handlers.append(f'        "{op}": {handler_func}')

    operation_mapping = ",\n".join(operation_handlers)

    wrapper_code = f'''"""
{func_name} - Refactored with Standard Structure
"""

import json
from typing import Dict, Any
from standard_handler import StandardHandler, extract_entity_id, extract_data, extract_filters, extract_pagination, extract_user_context

# Import original handlers (to be implemented based on existing code)
# from original_handlers import ...

# Initialize standard handler
handler_instance = StandardHandler("{func_name}", "{entity}")


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler using standard structure

    Standard Request Format:
    {{
        "operation": "CREATE|GET|UPDATE|DELETE|LIST",
        "organization_id": "org-xxx",
        "entity_id": "{entity}-xxx",
        "data": {{}},
        "filters": {{}},
        "pagination": {{"page": 1, "page_size": 50}}
    }}
    """

    # Define operation handlers
    handlers = {{
{operation_mapping}
    }}

    # Use standard handler to process request
    return handler_instance.handle(event, handlers)


# ==================== OPERATION HANDLERS (TO BE IMPLEMENTED) ====================
# These should wrap the existing function logic

'''

    for op in operations:
        handler_func = f"handle_{op.lower()}"
        wrapper_code += f'''
def {handler_func}(event: Dict[str, Any]) -> Dict[str, Any]:
    """Handle {op} operation"""
    # TODO: Implement {op} logic
    # Extract parameters using standard utilities:
    # - organization_id = event["organization_id"]
    # - entity_id = extract_entity_id(event, "{entity}")
    # - data = extract_data(event)
    # - filters = extract_filters(event)
    # - pagination = extract_pagination(event)
    # - user_context = extract_user_context(event)

    raise NotImplementedError("{op} operation not yet implemented")

'''

    return wrapper_code


def refactor_function(func_name: str, dry_run: bool = False) -> bool:
    """Refactor a single Lambda function to standard structure"""

    print(f"\n{'='*80}")
    print(f"Refactoring: {func_name}")
    print(f"{'='*80}")

    if func_name not in FUNCTION_METADATA:
        print(f"  [SKIP] No metadata for {func_name}")
        return False

    func_dir = LAMBDA_DIR / func_name
    if not func_dir.exists():
        print(f"  [ERROR] Directory not found: {func_dir}")
        return False

    metadata = FUNCTION_METADATA[func_name]

    # Backup
    if not dry_run:
        backup_function(func_name)

    # Add standard handler
    if not dry_run:
        add_standard_handler(func_name)

    # Generate wrapper (saved as lambda_function_standard.py for review)
    wrapper_code = generate_wrapper_code(func_name, metadata)

    if not dry_run:
        wrapper_file = func_dir / "lambda_function_standard.py"
        with open(wrapper_file, 'w') as f:
            f.write(wrapper_code)
        print(f"  [GENERATE] Created {wrapper_file}")
        print(f"  [MANUAL] Review and integrate lambda_function_standard.py with existing code")
    else:
        print(f"  [DRY RUN] Would generate wrapper with {len(metadata['operations'])} operations")

    return True


def batch_refactor(function_list: List[str], dry_run: bool = False):
    """Batch refactor multiple functions"""

    print("="*80)
    print(f"BATCH REFACTOR: {len(function_list)} functions")
    print(f"Mode: {'DRY RUN' if dry_run else 'LIVE'}")
    print("="*80)

    success = 0
    skipped = 0
    failed = 0

    for func in function_list:
        try:
            if refactor_function(func, dry_run):
                success += 1
            else:
                skipped += 1
        except Exception as e:
            print(f"  [ERROR] Failed to refactor {func}: {e}")
            failed += 1

    print(f"\n{'='*80}")
    print("SUMMARY")
    print(f"{'='*80}")
    print(f"Success: {success}")
    print(f"Skipped: {skipped}")
    print(f"Failed: {failed}")
    print(f"Total: {len(function_list)}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        if sys.argv[1] == "--dry-run":
            # Dry run on all functions
            batch_refactor(list(FUNCTION_METADATA.keys()), dry_run=True)
        elif sys.argv[1] == "--priority":
            # Refactor priority functions only
            priority_functions = [
                "products_get", "create_product", "update_product",
                "create_party", "get_party", "update-party",
                "customer_create", "customer_list",
                "vendor_create",
                "warehouse-create", "warehouse-list", "warehouse-get",
                "invoice_create", "invoice_list",
                "bill_create", "bill_list"
            ]
            batch_refactor(priority_functions, dry_run=False)
        elif sys.argv[1] == "--all":
            # Refactor all functions
            batch_refactor(list(FUNCTION_METADATA.keys()), dry_run=False)
        else:
            # Refactor specific function
            refactor_function(sys.argv[1], dry_run=False)
    else:
        print("Usage:")
        print("  python refactor_lambda_to_standard.py --dry-run     # Dry run on all")
        print("  python refactor_lambda_to_standard.py --priority    # Refactor priority functions")
        print("  python refactor_lambda_to_standard.py --all         # Refactor all functions")
        print("  python refactor_lambda_to_standard.py FUNCTION_NAME # Refactor specific function")
