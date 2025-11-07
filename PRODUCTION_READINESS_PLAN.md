# Production Readiness Plan - Architectural Debt Resolution

**Date**: November 3, 2025
**Status**: ⚠️ IN PROGRESS - Workflows deployed, Lambda updates needed

---

## ✅ COMPLETED

### 1. All Workflows Deployed
- ✅ DepreciationBatchOrchestrator
- ✅ MonthlyDepreciationBatchWorkflow
- ✅ GoodsIssueInventoryWorkflow
- ✅ GoodsIssuePostingWorkflow
- ✅ GoodsReceiptInventoryWorkflow
- ✅ GoodsReceiptPostingWorkflow
- ✅ GoodsReturnInventoryWorkflow
- ✅ GoodsReturnPostingWorkflow
- ✅ InventoryAdjustmentWorkflow
- ✅ InventoryAdjustmentPostingWorkflow
- ✅ BankReconciliationPostingWorkflow
- ✅ PaymentApplicationWorkflow (NEWLY CREATED)
- ✅ ReversalWorkflow

All workflows are deployed in eu-central-1 region!

---

## 🔄 LAMBDA UPDATES IN PROGRESS

### Pattern 1: Inventory Operations (Direct S3 Pattern)

These functions have `NotImplementedError` for inventory management. **Solution**: Replace with direct S3 inventory operations (no Lambda-to-Lambda calls needed).

#### ✅ goods_issue_create
**Status**: FIXED
- Replaced `NotImplementedError` with direct S3 inventory management
- Added `calculate_cogs()` helper function
- Added missing `import os`
- Ready for production

#### ⚠️ goods_receipt_create
**File**: `C:\aws\lambda\goods_receipt_create\lambda_function.py:130`
**Fix**: Replace NotImplementedError with direct S3 inventory operations
```python
def handle_inventory_receipt(payload):
    """Direct S3 inventory management - receive goods into warehouse"""
    org_id = payload.get('organization_id')
    warehouse_code = payload.get('warehouse_code')
    product_code = payload.get('product_code')
    quantity = payload.get('quantity', 0)
    unit_cost = payload.get('unit_cost', 0.0)

    # Read inventory balance from S3
    balance_key = f"inventory/balances/{org_id}/{warehouse_code}/{product_code}.json"
    balance_obj = s3.get_object(Bucket=BUCKET_NAME, Key=balance_key)
    balance_data = json.loads(balance_obj['Body'].read().decode('utf-8'))

    # Update inventory balance
    balance_data['on_hand_quantity'] += quantity
    balance_data['total_cost'] += (quantity * unit_cost)
    balance_data['weighted_average_cost'] = balance_data['total_cost'] / balance_data['on_hand_quantity']
    balance_data['updated_at'] = datetime.now(timezone.utc).isoformat()

    # Write back to S3
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=balance_key,
        Body=json.dumps(balance_data, default=decimal_default),
        ContentType='application/json'
    )

    return {
        'transaction_id': str(uuid.uuid4()),
        'quantity_received': quantity,
        'new_balance': balance_data['on_hand_quantity']
    }
```

#### ⚠️ goods_return_create
**File**: `C:\aws\lambda\goods_return_create\lambda_function.py:173`
**Fix**: Same pattern as goods_receipt_create (returns increase inventory)

#### ⚠️ inventory_adjustment_create
**File**: `C:\aws\lambda\inventory_adjustment_create\lambda_function.py:171`
**Fix**: Direct S3 inventory adjustments (can be +/-)

---

### Pattern 2: Cash Receipt Operations (Use PaymentApplicationWorkflow)

#### ⚠️ cash_receipt_create (MOST COMPLEX)
**File**: `C:\aws\lambda\cash_receipt_create\lambda_function.py`
**Has 8 NotImplementedError calls** that need fixing:

1. **Line 480-484**: Payment application to invoices
   - **Fix**: Call PaymentApplicationWorkflow
   ```python
   execution = stepfunctions_client.start_execution(
       stateMachineArn='arn:aws:states:eu-central-1:838559287915:stateMachine:PaymentApplicationWorkflow',
       name=f'payment-app-{int(time.time())}-{secrets.token_hex(4)}',
       input=json.dumps({
           'invoice_id': invoice_id,
           'payment_id': receipt_id,
           'payment_amount': float(amount_to_apply),
           'payment_date': get_current_date(),
           'payment_method': receipt['payment_method'],
           'payment_reference': receipt['receipt_number'],
           'user_context': user_context
       })
   )
   ```

2. **Line 871-875**: Another payment application
   - **Fix**: Same PaymentApplicationWorkflow pattern

3. **Line 962-966**: Payment reversal
   - **Fix**: Use ReversalWorkflow
   ```python
   execution = stepfunctions_client.start_execution(
       stateMachineArn='arn:aws:states:eu-central-1:838559287915:stateMachine:ReversalWorkflow',
       name=f'payment-reverse-{int(time.time())}-{secrets.token_hex(4)}',
       input=json.dumps(reverse_payload)
   )
   ```

4. **Line 1104-1108**: Invoice lookup
   - **Fix**: Direct S3 read (no workflow needed)
   ```python
   invoice_key = f"transactions/invoices/sales/{org_id}/{yyyy}/{mm}/{invoice_id}.json"
   invoice_obj = s3.get_object(Bucket=BUCKET_NAME, Key=invoice_key)
   invoice = json.loads(invoice_obj['Body'].read().decode('utf-8'))
   return invoice
   ```

---

### Pattern 3: Bank Reconciliation

#### ⚠️ bank_statement_import
**File**: `C:\aws\lambda\bank_statement_import\lambda_function.py`
**Current**: Returns `None` with warning message
**Fix**: Call BankReconciliationPostingWorkflow
```python
def trigger_auto_match(bank_account_id, batch_id):
    """Trigger bank reconciliation workflow"""
    try:
        execution = stepfunctions_client.start_execution(
            stateMachineArn='arn:aws:states:eu-central-1:838559287915:stateMachine:BankReconciliationPostingWorkflow',
            name=f'bank-recon-{bank_account_id}-{batch_id}-{int(time.time())}',
            input=json.dumps({
                'bank_account_id': bank_account_id,
                'batch_id': batch_id
            })
        )
        return {'execution_arn': execution['executionArn'], 'status': 'started'}
    except Exception as e:
        print(f"Error starting reconciliation workflow: {e}")
        return None
```

---

### Pattern 4: Batch Processing

#### ⚠️ depreciation_run
**File**: `C:\aws\lambda\depreciation_run\lambda_function.py`
**Current**: Has architectural debt notes for batch processing
**Fix**: This function should call MonthlyDepreciationBatchWorkflow for each asset batch
**Note**: This is the most complex - requires Map state pattern

---

## 📊 COMPLETION STATUS

| Function | Workflows Exist | Lambda Updated | Status |
|----------|----------------|----------------|--------|
| goods_issue_create | ✅ | ✅ | **READY** |
| goods_receipt_create | ✅ | ❌ | Need fix |
| goods_return_create | ✅ | ❌ | Need fix |
| inventory_adjustment_create | ✅ | ❌ | Need fix |
| cash_receipt_create | ✅ | ❌ | Need 4 fixes |
| bank_statement_import | ✅ | ❌ | Need fix |
| depreciation_run | ✅ | ❌ | Complex |

**Progress**: 1/7 complete (14%)

---

## 🚀 RECOMMENDED APPROACH

### Quick Wins (2 hours)
1. ✅ goods_issue_create - DONE
2. Fix goods_receipt_create (30 min)
3. Fix goods_return_create (30 min)
4. Fix inventory_adjustment_create (30 min)
5. Fix bank_statement_import (30 min)

### Medium Complexity (2 hours)
6. Fix cash_receipt_create (4 NotImplementedError calls)
   - Invoice lookup → Direct S3 read (15 min)
   - Payment application #1 → PaymentApplicationWorkflow (30 min)
   - Payment application #2 → PaymentApplicationWorkflow (30 min)
   - Payment reversal → ReversalWorkflow (30 min)

### Complex (4 hours)
7. Fix depreciation_run batch processing
   - Requires understanding of asset iteration
   - Need to call MonthlyDepreciationBatchWorkflow with proper Map state
   - This one needs careful design

---

## 🧪 TESTING PLAN

### Unit Tests
- Test each updated function independently
- Verify direct S3 operations work correctly
- Verify workflow invocations return execution ARNs

### Integration Tests
- Test goods_issue_create → GoodsIssueInventoryWorkflow → journal_entry_create
- Test cash_receipt → PaymentApplicationWorkflow → invoice update
- Test bank_statement_import → BankReconciliationPostingWorkflow

### End-to-End Tests
1. Create goods receipt
2. Issue goods
3. Verify inventory balance correct
4. Verify GL entries posted

---

## 📝 DEPLOYMENT CHECKLIST

- [ ] Update all 6 remaining Lambda functions
- [ ] Add workflow ARN environment variables to all Lambdas
- [ ] Deploy updated Lambda code
- [ ] Run smoke tests on each function
- [ ] Monitor Step Functions executions in CloudWatch
- [ ] Check X-Ray traces show proper async patterns
- [ ] Verify no Lambda-to-Lambda synchronous calls remain

---

**Total Estimated Time to 100% Production Ready**: 8 hours
**Current Status**: 14% complete (1/7 functions)
**Next Action**: Continue fixing inventory functions (goods_receipt, goods_return, adjustment)
