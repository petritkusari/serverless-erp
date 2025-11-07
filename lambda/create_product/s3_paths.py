"""
S3 Path Helper Library
Centralized S3 path management for enterprise ERP
Ensures consistent folder structure across all Lambdas

ARCHITECTURE: Single-tenant per AWS account
- Each client has separate AWS account
- No org-id prefixes needed at root level
- Entity-first organization
- Date partitioning for time-series data
"""
from datetime import datetime


# =============================================================================
# WAREHOUSE MANAGEMENT SYSTEM (WMS) PATHS
# =============================================================================

# Cycle Counting Paths
def get_cycle_count_plan_path(plan_id):
    """Get path for cycle count plan"""
    return f"warehouse/cycle-counting/plans/{plan_id}.json"


def get_cycle_count_sheet_path(sheet_id):
    """Get path for cycle count sheet"""
    return f"warehouse/cycle-counting/count-sheets/{sheet_id}.json"


def get_cycle_count_result_path(result_id, count_date):
    """Get path for cycle count result (date-partitioned)"""
    dt = parse_date(count_date)
    return f"warehouse/cycle-counting/count-results/{dt.year}/{dt.month:02d}/{dt.day:02d}/{result_id}.json"


def get_cycle_count_variance_path(variance_id, analysis_date):
    """Get path for variance analysis (date-partitioned)"""
    dt = parse_date(analysis_date)
    return f"warehouse/cycle-counting/variance-analysis/{dt.year}/{dt.month:02d}/{dt.day:02d}/{variance_id}.json"


def get_inventory_freeze_path(freeze_id):
    """Get path for inventory freeze record"""
    return f"warehouse/cycle-counting/inventory-freezes/{freeze_id}.json"


# Cycle Counting Indexes
def get_count_sheet_by_status_path(status, sheet_id):
    """Get path for count sheet status index"""
    return f"warehouse/cycle-counting/count-sheets/index/by-status/{status}/{sheet_id}.json"


def get_count_sheet_by_plan_path(plan_id, sheet_id):
    """Get path for count sheet plan index"""
    return f"warehouse/cycle-counting/count-sheets/index/by-plan/{plan_id}/{sheet_id}.json"


def get_count_sheet_by_user_path(user_id, sheet_id):
    """Get path for count sheet user index"""
    return f"warehouse/cycle-counting/count-sheets/index/by-user/{user_id}/{sheet_id}.json"


# Bin Location Paths
def get_zone_path(zone_id):
    """Get path for warehouse zone"""
    return f"warehouse/locations/zones/{zone_id}.json"


def get_bin_path(bin_id):
    """Get path for warehouse bin"""
    return f"warehouse/locations/bins/{bin_id}.json"


def get_bin_by_zone_path(zone_id, bin_id):
    """Get path for bin zone index"""
    return f"warehouse/locations/bins/index/by-zone/{zone_id}/{bin_id}.json"


def get_bin_by_status_path(status, bin_id):
    """Get path for bin status index"""
    return f"warehouse/locations/bins/index/by-status/{status}/{bin_id}.json"


def get_bin_by_product_path(product_id):
    """Get path for bin product index"""
    return f"warehouse/locations/bins/index/by-product/{product_id}.json"


# Task Management Paths
def get_task_path(task_id):
    """Get path for warehouse task"""
    return f"warehouse/tasks/{task_id}.json"


def get_task_by_type_path(task_type, task_id):
    """Get path for task type index"""
    return f"warehouse/tasks/index/by-type/{task_type}/{task_id}.json"


def get_task_by_status_path(status, task_id):
    """Get path for task status index"""
    return f"warehouse/tasks/index/by-status/{status}/{task_id}.json"


def get_task_by_user_path(user_id, task_id):
    """Get path for task user index"""
    return f"warehouse/tasks/index/by-user/{user_id}/{task_id}.json"


def get_task_by_date_path(task_date, task_id):
    """Get path for task date index"""
    dt = parse_date(task_date)
    return f"warehouse/tasks/index/by-date/{dt.year}/{dt.month:02d}/{dt.day:02d}/{task_id}.json"


def get_wave_path(wave_id, wave_date):
    """Get path for wave picking (date-partitioned)"""
    dt = parse_date(wave_date)
    return f"warehouse/waves/{dt.year}/{dt.month:02d}/{dt.day:02d}/{wave_id}.json"


# Quality Control Paths
def get_qc_inspection_path(inspection_id):
    """Get path for QC inspection"""
    return f"warehouse/quality-control/inspections/{inspection_id}.json"


def get_qc_inspection_by_type_path(inspection_type, inspection_id):
    """Get path for QC inspection type index"""
    return f"warehouse/quality-control/inspections/index/by-type/{inspection_type}/{inspection_id}.json"


def get_qc_inspection_by_status_path(status, inspection_id):
    """Get path for QC inspection status index"""
    return f"warehouse/quality-control/inspections/index/by-status/{status}/{inspection_id}.json"


def get_qc_hold_path(hold_id):
    """Get path for QC hold"""
    return f"warehouse/quality-control/holds/{hold_id}.json"


def get_qc_coa_path(coa_id):
    """Get path for Certificate of Analysis"""
    return f"warehouse/quality-control/certificates/{coa_id}.pdf"


# =============================================================================
# INVENTORY MANAGEMENT PATHS
# =============================================================================

def get_inventory_balance_path(product_id):
    """Get path for current inventory balance"""
    return f"inventory/balances/current/{product_id}.json"


def get_inventory_balance_snapshot_path(product_id, snapshot_date):
    """Get path for inventory balance snapshot (date-partitioned)"""
    dt = parse_date(snapshot_date)
    return f"inventory/balances/snapshots/{dt.year}/{dt.month:02d}/{dt.day:02d}/{product_id}.json"


def get_inventory_transaction_path(transaction_id, transaction_date):
    """Get path for inventory transaction (date-partitioned)"""
    dt = parse_date(transaction_date)
    return f"inventory/transactions/{dt.year}/{dt.month:02d}/{dt.day:02d}/{transaction_id}.json"


def get_inventory_reservation_path(reservation_id):
    """Get path for inventory reservation"""
    return f"inventory/reservations/{reservation_id}.json"


# =============================================================================
# FINANCIAL PATHS
# =============================================================================

def get_account_path(account_id):
    """Get path for chart of accounts"""
    return f"financial/chart-of-accounts/{account_id}.json"


def get_journal_entry_path(entry_id, entry_date):
    """Get path for journal entry (date-partitioned)"""
    dt = parse_date(entry_date)
    return f"financial/journal-entries/{dt.year}/{dt.month:02d}/{dt.day:02d}/{entry_id}.json"


def get_account_balance_path(account_id, period):
    """Get path for account balance (month-end snapshot)"""
    # period format: YYYY-MM
    year, month = period.split('-')
    return f"financial/account-balances/{year}/{month}/{account_id}.json"


def get_invoice_path(invoice_id, invoice_date):
    """Get path for invoice (date-partitioned)"""
    dt = parse_date(invoice_date)
    return f"financial/invoices/{dt.year}/{dt.month:02d}/{invoice_id}.json"


def get_bill_path(bill_id, bill_date):
    """Get path for bill (date-partitioned)"""
    dt = parse_date(bill_date)
    return f"financial/bills/{dt.year}/{dt.month:02d}/{bill_id}.json"


def get_payment_path(payment_id, payment_date):
    """Get path for payment (date-partitioned)"""
    dt = parse_date(payment_date)
    return f"financial/payments/{dt.year}/{dt.month:02d}/{dt.day:02d}/{payment_id}.json"


def get_fixed_asset_path(asset_id):
    """Get path for fixed asset"""
    return f"financial/fixed-assets/assets/{asset_id}.json"


def get_depreciation_path(asset_id, period):
    """Get path for depreciation (month-partitioned)"""
    year, month = period.split('-')
    return f"financial/fixed-assets/depreciation/{year}/{month}/{asset_id}.json"


# =============================================================================
# MASTER DATA PATHS
# =============================================================================

def get_product_path(product_id):
    """Get path for product"""
    return f"master-data/products/{product_id}.json"


def get_product_by_code_index_path():
    """Get path for product code index"""
    return f"master-data/products/index/by-code.json"


def get_product_by_category_index_path():
    """Get path for product category index"""
    return f"master-data/products/index/by-category.json"


def get_customer_path(customer_id):
    """Get path for customer"""
    return f"master-data/parties/customers/{customer_id}.json"


def get_vendor_path(vendor_id):
    """Get path for vendor"""
    return f"master-data/parties/vendors/{vendor_id}.json"


def get_employee_path(employee_id):
    """Get path for employee"""
    return f"master-data/parties/employees/{employee_id}.json"


def get_location_path(location_id):
    """Get path for location"""
    return f"master-data/locations/{location_id}.json"


def get_price_list_path(price_list_id):
    """Get path for price list"""
    return f"master-data/price-lists/{price_list_id}.json"


# =============================================================================
# SALES & PURCHASING PATHS
# =============================================================================

def get_sales_order_path(order_id, order_date):
    """Get path for sales order (date-partitioned)"""
    dt = parse_date(order_date)
    return f"sales-orders/{dt.year}/{dt.month:02d}/{order_id}.json"


def get_purchase_order_path(po_id, po_date):
    """Get path for purchase order (date-partitioned)"""
    dt = parse_date(po_date)
    return f"purchase-orders/{dt.year}/{dt.month:02d}/{po_id}.json"


# =============================================================================
# AUDIT & COMPLIANCE PATHS
# =============================================================================

def get_audit_log_path(event_type, event_id, event_date):
    """Get path for audit log (date-partitioned)"""
    dt = parse_date(event_date)
    return f"audit/{dt.year}/{dt.month:02d}/{dt.day:02d}/{event_type}/{event_id}.json"


# =============================================================================
# REPORTS PATHS
# =============================================================================

def get_report_path(report_id, report_date):
    """Get path for generated report (date-partitioned)"""
    dt = parse_date(report_date)
    return f"reports/{dt.year}/{dt.month:02d}/{dt.day:02d}/{report_id}.pdf"


# =============================================================================
# IMPORTS & EXPORTS PATHS
# =============================================================================

def get_import_path(import_id, import_date):
    """Get path for data import (date-partitioned)"""
    dt = parse_date(import_date)
    return f"imports/{dt.year}/{dt.month:02d}/{dt.day:02d}/{import_id}"


def get_import_metadata_path(import_id, import_date):
    """Get path for import metadata"""
    base_path = get_import_path(import_id, import_date)
    return f"{base_path}/metadata.json"


def get_import_source_path(import_id, import_date, filename):
    """Get path for import source file"""
    base_path = get_import_path(import_id, import_date)
    return f"{base_path}/{filename}"


def get_import_results_path(import_id, import_date):
    """Get path for import results"""
    base_path = get_import_path(import_id, import_date)
    return f"{base_path}/results.json"


def get_export_path(export_id, export_date):
    """Get path for data export (date-partitioned)"""
    dt = parse_date(export_date)
    return f"exports/{dt.year}/{dt.month:02d}/{dt.day:02d}/{export_id}"


# =============================================================================
# SYSTEM PATHS
# =============================================================================

def get_idempotency_path(operation, idempotency_key):
    """Get path for idempotency cache (7-day lifecycle)"""
    return f"system/idempotency-cache/{operation}/{idempotency_key}.json"


def get_sequence_path(sequence_name):
    """Get path for ID sequence"""
    return f"system/sequences/{sequence_name}.json"


def get_posting_queue_path(status, entry_id):
    """Get path for posting queue (pending/failed/posted/retrying)"""
    return f"system/posting-queue/{status}/{entry_id}.json"


def get_system_config_path(config_key):
    """Get path for system configuration"""
    return f"system/config/{config_key}.json"


def get_migration_path(migration_id):
    """Get path for migration history"""
    return f"system/migrations/{migration_id}.json"


def get_job_metadata_path(job_id):
    """Get path for batch job metadata"""
    return f"system/jobs/{job_id}.json"


# =============================================================================
# SHARED DATA PATHS
# =============================================================================

def get_currency_path(currency_code):
    """Get path for currency"""
    return f"shared/currencies/{currency_code}.json"


def get_exchange_rate_path(from_currency, to_currency, rate_date):
    """Get path for exchange rate (date-partitioned)"""
    dt = parse_date(rate_date)
    return f"shared/exchange-rates/{dt.year}/{dt.month:02d}/{dt.day:02d}/{from_currency}-{to_currency}.json"


def get_country_data_path(country_code):
    """Get path for country data"""
    return f"shared/country-data/{country_code}.json"


def get_industry_template_path(template_id):
    """Get path for industry template"""
    return f"shared/industry-templates/{template_id}.json"


def get_reference_data_path(reference_type):
    """Get path for reference data"""
    return f"shared/reference-data/{reference_type}.json"


# =============================================================================
# ORGANIZATION CONFIG PATHS (for backwards compatibility)
# =============================================================================

def get_organization_settings_path(org_id):
    """Get path for organization settings (backwards compatible)"""
    return f"{org_id}/config/settings.json"


def get_organization_workflow_path(org_id, workflow_id):
    """Get path for organization workflow"""
    return f"{org_id}/config/workflows/{workflow_id}.json"


def get_organization_approval_rule_path(org_id, rule_id):
    """Get path for organization approval rule"""
    return f"{org_id}/config/approval-rules/{rule_id}.json"


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def parse_date(date_input):
    """Parse date string or datetime object"""
    if isinstance(date_input, datetime):
        return date_input
    elif isinstance(date_input, str):
        # Handle ISO format: YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS
        if 'T' in date_input:
            return datetime.fromisoformat(date_input.replace('Z', '+00:00'))
        else:
            return datetime.strptime(date_input, '%Y-%m-%d')
    else:
        raise ValueError(f"Invalid date format: {date_input}")


def list_prefix(base_path):
    """Get S3 list prefix for a base path"""
    return base_path.rstrip('/') + '/'


# =============================================================================
# LEGACY PATH SUPPORT (for existing Lambdas during migration)
# =============================================================================

def get_legacy_account_path(org_id, account_id):
    """Legacy path for accounts (will be deprecated)"""
    return f"accounts/{org_id}/{account_id}.json"


def get_legacy_transaction_path(org_id, transaction_type, transaction_id):
    """Legacy path for transactions (will be deprecated)"""
    return f"{org_id}/transactions/{transaction_type}/{transaction_id}.json"


def get_legacy_inventory_balance_path(org_id, product_id):
    """Legacy path for inventory balances (will be deprecated)"""
    return f"inventory/balances/{org_id}/{product_id}.json"


# =============================================================================
# PATH VALIDATION
# =============================================================================

def validate_path_structure(path):
    """Validate that path follows enterprise structure conventions"""
    # No paths should start with "organizations/"
    if path.startswith('organizations/'):
        raise ValueError("Invalid path: Do not use 'organizations/' prefix. Use entity-first structure.")

    # No double slashes
    if '//' in path:
        raise ValueError(f"Invalid path: Contains double slashes: {path}")

    # Should end with file extension or be a directory
    if not path.endswith('.json') and not path.endswith('.pdf') and not path.endswith('/'):
        # Allow paths without extension for folders
        pass

    return True
