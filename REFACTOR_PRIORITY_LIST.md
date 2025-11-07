# Lambda Function Refactoring Priority List

## Phase 1: Simple CRUD Functions (Highest Priority)

These are straightforward create/get/list functions - easiest to refactor first.

### Completed:
1. ✅ products_get - DONE (pilot function)

### In Progress - Master Data Functions:
2. customer_create - Simple CREATE operation
3. customer_list - Simple LIST operation
4. vendor_create - Simple CREATE operation
5. create_party - Party creation with validation
6. get_party - Simple GET operation
7. update-party - Simple UPDATE operation

### Warehouse Functions:
8. warehouse-create - CREATE with validation
9. warehouse-get - Simple GET
10. warehouse-update - UPDATE operation
11. warehouse-delete - Soft DELETE
12. warehouse-get-by-code - GET by alternate key

## Phase 2: Financial Transactions (Medium Priority)

More complex with business logic and posting workflows.

13. invoice_create - Invoice creation
14. bill_create - Bill creation
15. sales_invoice_create - Sales invoice with posting
16. bill_create_multicurrency - Multicurrency bills
17. payment_make - Payment creation
18. payment_receive - Payment receipt
19. journal_entry_create - Manual journal entries
20. journal_entry_reverse - Reversal logic

## Phase 3: Inventory & Operations (Medium Priority)

Already mostly working, just need standard wrapper.

21. goods_issue_create - Already passing tests
22. goods_receipt_create - Already passing tests
23. goods_return_create - Already passing tests
24. inventory_adjustment_create - Already passing tests
25. inventory_manage - Inventory operations

## Phase 4: Reporting & Analytics (Lower Priority)

Read-only functions, simpler than transactional ones.

26. customer_aging - Aging report
27. vendor_aging - Aging report
28. cycle_count_report - Already passing
29. multicurrency_reporting - Currency reports
30. account_list - Already passing

## Phase 5: Specialized Operations (Lower Priority)

Complex or specialized logic.

31. cash_receipt_create - Already passing
32. bank_statement_import - Already passing
33. reconciliation_auto_match - Matching logic
34. currency_revaluation - Revaluation logic
35. depreciation_calculate - Depreciation math
36. depreciation_run - Batch depreciation

## Phase 6: System Functions (Lowest Priority)

37. create_organization - Org setup
38. get_organization - Org retrieval
39. get-code - Sequence generation
40. posting_queue_manage - Queue management
41. mark_posting_success - Posting callbacks
42. record_pending_posting - Posting tracking
43. record_posting_failure - Error tracking

---

## Refactoring Strategy

For each function:

1. **Backup** - Save original lambda_function.py as lambda_function_old.py
2. **Analyze** - Understand existing operations and logic
3. **Refactor** - Apply standard structure template
4. **Test** - Create standard test payload and invoke
5. **Verify** - Confirm 200/201 response with proper structure
6. **Deploy** - Update function in AWS
7. **Document** - Update test results

---

## Success Criteria

- Function accepts standard request format
- Function returns standard response format
- All existing functionality preserved
- Proper error handling with standard error codes
- Tests pass with new payloads

---

## Current Status

- **Completed**: 1/81 (1.2%)
- **Target for Today**: 20/81 (25%)
- **Target for Week**: 81/81 (100%)

