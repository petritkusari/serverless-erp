# Lambda-to-Lambda Violations - Complete List

**Date**: November 3, 2025
**Status**: ⚠️ **23 FILES WITH VIOLATIONS - MUST FIX ALL**

---

## ⛔ CRITICAL: ALL MUST BE CONVERTED TO STEP FUNCTIONS

**Architectural Rule**: NO Lambda-to-Lambda calls allowed. All orchestration must use Step Functions.

---

## Violations Found (23 Lambda Functions)

### Category 1: Journal Entry Posting (11 functions) 🔴 CRITICAL
These all call `journal_entry_create`:

1. **bill_create**
   - Calls: `journal_entry_create`
   - Purpose: Post bill to GL
   - Workflow exists: `BillPostingWorkflow`

2. **bill_create_multicurrency**
   - Calls: `exchange_rate_manage`, `journal_entry_create`
   - Purpose: Get exchange rate, post bill to GL
   - Workflow exists: `MultiCurrencyBillPostingWorkflow`

3. **cash_receipt_create**
   - Calls: `sales_invoice_create` (5x), `journal_entry_create` (4x)
   - Purpose: Multiple GL postings
   - Workflow exists: `CashReceiptPostingWorkflow`

4. **goods_issue_create**
   - Calls: `journal_entry_create`
   - Purpose: Post inventory issue to GL
   - Workflow exists: `GoodsIssuePostingWorkflow`

5. **goods_receipt_create**
   - Calls: `journal_entry_create`
   - Purpose: Post goods receipt to GL
   - Workflow exists: `GoodsReceiptPostingWorkflow`

6. **goods_return_create**
   - Calls: `journal_entry_create`
   - Purpose: Post goods return to GL
   - Workflow exists: `GoodsReturnPostingWorkflow`

7. **inventory_adjustment_create**
   - Calls: `journal_entry_create`
   - Purpose: Post inventory adjustment to GL
   - Workflow exists: `InventoryAdjustmentPostingWorkflow`

8. **invoice_create**
   - Calls: `journal_entry_create`
   - Purpose: Post invoice to GL
   - Workflow exists: `InvoicePostingWorkflow`

9. **payment_make**
   - Calls: `journal_entry_create`
   - Purpose: Post payment to GL
   - Workflow exists: `PaymentMakePostingWorkflow`

10. **payment_make_multicurrency**
    - Calls: `exchange_rate_manage`, `journal_entry_create`
    - Purpose: Get exchange rate, post payment to GL
    - Workflow exists: `MultiCurrencyPaymentMakePostingWorkflow`

11. **payment_receive**
    - Calls: `journal_entry_create`
    - Purpose: Post payment receipt to GL
    - Workflow exists: `PaymentReceiveWorkflow`

12. **payment_receive_multicurrency**
    - Calls: `exchange_rate_manage`, `journal_entry_create`
    - Purpose: Get exchange rate, post payment to GL
    - Workflow exists: `MultiCurrencyPaymentReceivePostingWorkflow`

13. **sales_invoice_create**
    - Calls: `journal_entry_create`
    - Purpose: Post sales invoice to GL
    - Workflow exists: `InvoicePostingWorkflow`

14. **sales_invoice_create_multicurrency**
    - Calls: `exchange_rate_manage`, `journal_entry_create`
    - Purpose: Get exchange rate, post invoice to GL
    - Workflow exists: `MultiCurrencyInvoicePostingWorkflow`

### Category 2: Batch Processing (2 functions) 🔴 CRITICAL

15. **depreciation_run**
    - Calls: `depreciation_calculate`, `journal_entry_create`
    - Purpose: Calculate depreciation for all assets, post to GL
    - Workflow exists: `MonthlyDepreciationBatchWorkflow`

16. **currency_revaluation**
    - Calls: `exchange_rate_manage`, `journal_entry_create`
    - Purpose: Revalue foreign currency balances, post to GL
    - Workflow exists: `CurrencyRevaluationBatchWorkflow`

### Category 3: Inventory Management (1 function) 🔴 CRITICAL

17. **inventory_manage**
    - Calls: `journal_entry_create`
    - Purpose: Post inventory transactions to GL
    - Location: Line 489 (`invoke_journal_entry_create`)
    - Workflow exists: Multiple (GoodsReceiptInventoryWorkflow, GoodsIssueInventoryWorkflow, etc.)

### Category 4: Complex Transactions (4 functions) 🟡 HIGH

18. **asset_create**
    - Calls: `exchange_rate_manage`
    - Purpose: Get exchange rates for asset valuation
    - Workflow exists: `AssetCreationWorkflow`

19. **bank_statement_import**
    - Calls: `reconciliation_auto_match`
    - Purpose: Auto-match imported transactions
    - Workflow exists: `BankReconciliationPostingWorkflow`

20. **inventory_adjustment_create**
    - Calls: `journal_entry_create`
    - Purpose: Post adjustment to GL
    - Workflow exists: `InventoryAdjustmentWorkflow`

21. **purchase_order_create**
    - Calls: Unknown (need to check)
    - Purpose: Create PO
    - Workflow exists: `PurchaseOrderPostingWorkflow`

22. **sales_order_create**
    - Calls: Unknown (need to check)
    - Purpose: Create sales order
    - Workflow exists: `SalesOrderPostingWorkflow`

### Category 5: Reporting (1 function) 🟢 LOW

23. **multicurrency_reporting**
    - Calls: `exchange_rate_manage`
    - Purpose: Get exchange rates for reporting
    - Workflow exists: None (reporting function)

24. **cycle_count_variance_review**
    - Calls: `inventory_adjustment` (commented out/TODO)
    - Purpose: Trigger inventory adjustments
    - Workflow exists: None yet (newly created)

---

## Fix Priority

### Phase 1: Critical - Journal Entry Posting (14 functions) 🔥
**Impact**: Every financial transaction
**Timeline**: IMMEDIATE
**Approach**: Use existing posting workflows

All functions that call `journal_entry_create` must be converted to start Step Functions workflows instead.

**Pattern**:
```python
# ❌ OLD (FORBIDDEN)
response = lambda_client.invoke(
    FunctionName='journal_entry_create',
    Payload=json.dumps(je_payload)
)

# ✅ NEW (REQUIRED)
execution = stepfunctions_client.start_execution(
    stateMachineArn=os.environ['POSTING_WORKFLOW_ARN'],
    input=json.dumps(je_payload)
)
# Store execution_arn for tracking
```

### Phase 2: Batch Processing (2 functions) 🔥
**Impact**: Monthly batch jobs
**Timeline**: IMMEDIATE
**Approach**: Wrapper workflows already created

- depreciation_run → Use MonthlyDepreciationBatchWorkflow
- currency_revaluation → Use CurrencyRevaluationBatchWorkflow

### Phase 3: Inventory (1 function) 🔥
**Impact**: All inventory operations
**Timeline**: IMMEDIATE
**Approach**: Use inventory workflow orchestrators

- inventory_manage → Break into separate workflows per operation type

### Phase 4: Complex Transactions (4 functions) 🟡
**Impact**: Asset management, bank reconciliation, PO/SO
**Timeline**: Week 2
**Approach**: Create wrapper workflows if not exist

### Phase 5: Reporting (2 functions) 🟢
**Impact**: Reporting only
**Timeline**: Week 3-4
**Approach**: Can be deferred if needed, but should still fix

---

## Conversion Strategy

### Option A: Quick Fix (Recommended for Phase 1)
**Keep Lambda logic, just change invocation method**

1. Lambda saves transaction data to S3
2. Lambda starts Step Functions workflow
3. Step Functions calls journal_entry_create
4. Step Functions handles retry/error
5. Lambda returns success (doesn't wait for GL posting)

**Changes Required per Lambda**:
- Remove `lambda_client = boto3.client('lambda')`
- Add `stepfunctions_client = boto3.client('stepfunctions')`
- Replace `.invoke()` with `.start_execution()`
- Remove synchronous result handling
- Store execution ARN for tracking

### Option B: Full Refactor (Ideal, but takes longer)
**Move orchestration logic to Step Functions**

1. Lambda only handles business logic (create bill, calculate totals, etc.)
2. Lambda saves result to S3
3. Step Functions orchestrates the entire workflow:
   - Get exchange rate (if needed)
   - Create transaction
   - Post to GL
   - Handle errors
   - Send notifications

**Better architecture, but requires rewriting workflows**

---

## Implementation Plan

### Week 1: Critical Fixes (Phase 1 + 2 + 3)
**Day 1-2: Journal Entry Functions**
- Fix all 14 functions that call journal_entry_create
- Use existing posting workflows
- Test each one

**Day 3: Batch Processing**
- Fix depreciation_run
- Fix currency_revaluation
- Test monthly batch

**Day 4: Inventory**
- Fix inventory_manage
- Break into separate handlers
- Test inventory operations

**Day 5: Testing & Deployment**
- Integration tests
- Deploy all fixes
- Monitor for issues

### Week 2: Remaining Fixes (Phase 4 + 5)
**Day 6-8: Complex Transactions**
- Fix asset_create, bank_statement_import, etc.
- Create workflows if needed
- Test

**Day 9-10: Reporting & Final Testing**
- Fix multicurrency_reporting
- Fix cycle_count_variance_review
- Complete end-to-end testing

---

## Testing Strategy

### Per Function
1. **Unit Test**: Lambda starts workflow correctly
2. **Integration Test**: Workflow completes successfully
3. **Error Test**: Workflow handles failures correctly
4. **X-Ray Test**: Tracing shows complete path

### Overall System
1. **End-to-End**: Complete transaction workflows
2. **Performance**: No degradation in response times
3. **Monitoring**: All workflows visible in Step Functions console
4. **Alerts**: Error notifications working

---

## Success Criteria

✅ **Zero** lambda_client.invoke() calls in codebase
✅ All orchestration via Step Functions
✅ X-Ray traces show complete workflow paths
✅ No functional regressions
✅ All tests passing
✅ Documentation updated

---

## Risks & Mitigation

### Risk 1: Async Behavior Change
**Problem**: Lambdas can no longer wait for results
**Mitigation**: Store execution ARNs, implement status checking if needed

### Risk 2: Error Handling Change
**Problem**: Can't catch errors inline
**Mitigation**: Step Functions handle errors, send SNS notifications

### Risk 3: Testing Complexity
**Problem**: Harder to test async workflows
**Mitigation**: Use Step Functions local testing, comprehensive integration tests

### Risk 4: Deployment Complexity
**Problem**: Must deploy workflows AND Lambdas
**Mitigation**: Use SAM/CloudFormation templates, deploy as atomic unit

---

## Files to Create/Update

### New Step Functions Workflows (if needed)
- Any missing workflows for the 23 functions
- Wrapper workflows for quick fixes

### Updated Lambda Functions (23 files)
- All functions listed above
- Remove lambda_client
- Add stepfunctions_client
- Update logic for async execution

### Scripts
- `scripts/check_lambda_violations.sh` - Automated violation checker
- `scripts/convert_lambda_to_stepfunctions.py` - Migration helper
- `scripts/test_all_workflows.py` - Test all Step Functions

### Documentation
- ✅ `ARCHITECTURAL_RULES.md` - Already created
- ✅ `LAMBDA_TO_LAMBDA_VIOLATIONS.md` - This file
- `STEP_FUNCTIONS_MIGRATION_GUIDE.md` - Step-by-step conversion guide
- Update all function README files

---

## Next Steps

1. **✅ Document violations** - DONE (this file)
2. **Start with most critical** - Journal entry posting functions (14 files)
3. **Create conversion script** - Automate where possible
4. **Fix one function completely** - Use as template for others
5. **Batch convert similar functions** - Efficiency
6. **Test thoroughly** - No regressions
7. **Deploy incrementally** - One category at a time
8. **Monitor** - Watch for issues
9. **Complete all 23** - Zero violations remaining

---

**Status**: ⚠️ **READY TO START FIXES**
**Priority**: 🔥 **CRITICAL - START IMMEDIATELY**
**Estimated Effort**: 2 weeks (40 hours) for all 23 functions
**Target Completion**: November 17, 2025

---

**Remember**: NO Lambda-to-Lambda calls. This is not optional. Every single one must be fixed.
