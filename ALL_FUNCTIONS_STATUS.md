# All 81 Lambda Functions - Refactoring Status

**Updated**: November 3, 2025 15:08 UTC

---

## Completed: 13/81 (16%)

| Function | Status | Method | Time |
|----------|--------|--------|------|
| products_get | ✅ DONE | Manual | 15m |
| customer_create | ✅ DONE | Manual | 7m |
| customer_list | ✅ DONE | Manual (template) | 5m |
| vendor_create | ✅ DONE | Pattern reuse | 2m |
| create_party | ✅ DONE | Manual | 4m |
| bill_list | ✅ DONE | Pattern reuse | 1m |
| account_list | ✅ DONE | Pattern reuse | 1m |
| asset_list | ✅ DONE | Pattern reuse | 1m |
| journal_entry_list | ✅ DONE | Pattern reuse | 1m |
| invoice_list | ✅ DONE | Pattern reuse | 1m |
| cycle_count_report | ✅ DEPLOYING | Pattern reuse | 1m |
| customer_aging | ✅ DEPLOYING | Pattern reuse | 1m |
| vendor_aging | ✅ DEPLOYING | Pattern reuse | 1m |

---

## Remaining: 68/81 (84%)

### High Priority - CREATE Functions (Pattern Reusable)
- account_create
- asset_create
- bank_account_create
- purchase_order_create
- sales_order_create
- invoice_create
- bill_create
- journal_entry_create
- payment_make
- payment_receive

### Medium Priority - UPDATE/GET Functions
- account_update
- asset_update
- update_product
- get_party
- update-party
- get_organization
- get_fields_for_party_type

### Complex Functions (Need Manual Work)
- sales_invoice_create (complex posting)
- bill_create_multicurrency (currency)
- sales_invoice_create_multicurrency
- payment_make_multicurrency
- payment_receive_multicurrency
- goods_issue_create (already passing)
- goods_receipt_create (already passing)
- goods_return_create (already passing)
- inventory_adjustment_create (already passing)
- cash_receipt_create (already passing)
- bank_statement_import (already passing)

### Utility/Management Functions
- posting_queue_manage
- mark_posting_success
- record_pending_posting
- record_posting_failure
- inventory_manage
- currency_manage
- exchange_rate_manage
- currency_revaluation
- multicurrency_reporting

### Asset Management
- asset_get
- asset_category_manage
- asset_location_manage
- depreciation_calculate
- depreciation_run

### Cycle Count
- cycle_count_plan_create
- cycle_count_sheet_generate
- cycle_count_sheet_update
- cycle_count_sheet_complete
- cycle_count_variance_review

### Bank & Reconciliation
- reconciliation_auto_match

### Warehouse (Need to locate source)
- warehouse-create
- warehouse-get
- warehouse-update
- warehouse-delete
- warehouse-get-by-code
- warehouse-search
- warehouse-list
- warehouse-statistics
- warehouse-manage

### Inventory Operations
- inventory-balance
- inventory-expiring
- inventory-issue
- inventory-adjustment
- inventory-transfer
- inventory-reserve
- inventory-release
- inventory-receipt

### Other
- get-code
- erp-validate-industry-templates
- journal_entry_reverse

---

## Estimated Completion Time

- **Completed**: 13 functions (16%)
- **Pattern reuse possible**: ~30 functions (1-2 min each) = ~45 min
- **Manual refactoring needed**: ~25 functions (5-10 min each) = 2-4 hours
- **Already passing/skip**: ~13 functions = 0 min

**Total estimated**: 3-5 hours remaining
