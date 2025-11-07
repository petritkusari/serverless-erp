# Deployment and Testing Guide

**Date**: November 3, 2025
**Status**: ⚠️ **UPDATES READY FOR DEPLOYMENT**

---

## ⚠️ IMPORTANT NOTE

The Lambda functions have been **updated locally** but **not yet deployed** to AWS.

- ✅ Local code files updated with all fixes
- ❌ AWS Lambda functions still running old code
- 📦 Need to package and deploy updates

---

## 🚀 DEPLOYMENT STEPS

### Prerequisites

Before deploying, ensure you have:
- AWS CLI configured with appropriate credentials
- Access to deploy Lambda functions
- Step Functions workflows already deployed (✅ Done)

### Step 1: Package Lambda Functions

Each Lambda function needs to be packaged with its dependencies:

```bash
# Navigate to Lambda directory
cd /c/aws/lambda

# List of functions to deploy
FUNCTIONS=(
  "goods_issue_create"
  "goods_receipt_create"
  "goods_return_create"
  "inventory_adjustment_create"
  "cash_receipt_create"
  "bank_statement_import"
)

# Package and deploy each function
for FUNC in "${FUNCTIONS[@]}"; do
  echo "📦 Packaging $FUNC..."

  cd /c/aws/lambda/$FUNC

  # Create deployment package
  if [ -f "requirements.txt" ]; then
    # Install dependencies
    pip install -r requirements.txt -t .
  fi

  # Create zip file
  zip -r "../$FUNC.zip" . -x "*.git*" "*.pyc" "__pycache__/*"

  echo "🚀 Deploying $FUNC..."

  # Update Lambda function
  aws lambda update-function-code \
    --function-name $FUNC \
    --zip-file fileb://../$FUNC.zip \
    --region eu-central-1

  echo "✅ $FUNC deployed"
  echo ""

  # Wait for function to be updated
  aws lambda wait function-updated \
    --function-name $FUNC \
    --region eu-central-1

  cd ..
done

echo "🎉 All functions deployed!"
```

### Step 2: Verify Deployments

Check that all functions were updated:

```bash
aws lambda list-functions \
  --region eu-central-1 \
  --query 'Functions[?contains(FunctionName, `goods`) || contains(FunctionName, `inventory`) || contains(FunctionName, `cash`) || contains(FunctionName, `bank`)].{Name:FunctionName,Modified:LastModified,Runtime:Runtime}' \
  --output table
```

---

## 🧪 TESTING PLAN

### Test 1: Inventory Functions

#### 1.1 Test goods_issue_create

**Test Payload** (`test-goods-issue.json`):
```json
{
  "operation": "CREATE",
  "organization_id": "org-c3ba6548",
  "issue_date": "2025-11-03",
  "issue_type": "SALES",
  "location_id": "loc-464f5f5c-337",
  "reference_number": "TEST-ISSUE-001",
  "lines": [
    {
      "line_number": 1,
      "product_id": "prd-aspirin-500mg",
      "quantity_issued": 5,
      "notes": "Test goods issue"
    }
  ],
  "user_context": {
    "user_id": "test-user-001",
    "username": "test@example.com"
  }
}
```

**Test Command**:
```bash
aws lambda invoke \
  --function-name goods_issue_create \
  --payload file://test-goods-issue.json \
  --region eu-central-1 \
  --cli-binary-format raw-in-base64-out \
  response-goods-issue.json

cat response-goods-issue.json | python -m json.tool
```

**Expected Behavior**:
- ✅ Function executes successfully
- ✅ Inventory balance updated in S3 (quantity reduced by 5)
- ✅ COGS calculated based on weighted average
- ✅ Step Functions workflow started for GL posting
- ✅ No Lambda-to-Lambda errors

**Verification**:
```bash
# Check inventory balance
aws s3 cp s3://erp-serv-acc-dev-europe-frankfurt/inventory/balances/org-c3ba6548/loc-464f5f5c-337/prd-aspirin-500mg.json - | python -m json.tool

# Check Step Functions execution
aws stepfunctions list-executions \
  --state-machine-arn arn:aws:states:eu-central-1:838559287915:stateMachine:GoodsIssuePostingWorkflow \
  --max-results 5 \
  --region eu-central-1
```

#### 1.2 Test goods_receipt_create

**Test Payload** (`test-goods-receipt.json`):
```json
{
  "operation": "CREATE",
  "organization_id": "org-c3ba6548",
  "receipt_date": "2025-11-03",
  "location_id": "loc-464f5f5c-337",
  "po_id": "po-test-001",
  "reference_number": "GR-TEST-001",
  "lines": [
    {
      "line_number": 1,
      "product_id": "prd-aspirin-500mg",
      "quantity_received": 10,
      "unit_cost": 2.50,
      "notes": "Test goods receipt"
    }
  ],
  "user_context": {
    "user_id": "test-user-001",
    "username": "test@example.com"
  }
}
```

**Expected Behavior**:
- ✅ Inventory balance increased by 10 units
- ✅ Weighted average cost recalculated
- ✅ New balance record created if doesn't exist
- ✅ GL posting workflow started

#### 1.3 Test goods_return_create

**Test Payload** (`test-goods-return.json`):
```json
{
  "operation": "CREATE",
  "organization_id": "org-c3ba6548",
  "return_date": "2025-11-03",
  "location_id": "loc-464f5f5c-337",
  "goods_issue_id": "gi-test-001",
  "return_reason": "DAMAGED",
  "lines": [
    {
      "line_number": 1,
      "product_id": "prd-aspirin-500mg",
      "quantity_returned": 2,
      "unit_cost": 2.50,
      "notes": "Damaged units returned"
    }
  ],
  "user_context": {
    "user_id": "test-user-001",
    "username": "test@example.com"
  }
}
```

**Expected Behavior**:
- ✅ Inventory increased by 2 units
- ✅ Return value calculated
- ✅ COGS reversed via GL workflow

#### 1.4 Test inventory_adjustment_create

**Test Payload** (`test-inventory-adjustment.json`):
```json
{
  "operation": "CREATE",
  "organization_id": "org-c3ba6548",
  "adjustment_date": "2025-11-03",
  "location_id": "loc-464f5f5c-337",
  "adjustment_reason": "CYCLE_COUNT",
  "reference_number": "ADJ-TEST-001",
  "lines": [
    {
      "line_number": 1,
      "product_id": "prd-aspirin-500mg",
      "quantity_adjustment": -3,
      "notes": "Cycle count adjustment"
    }
  ],
  "user_context": {
    "user_id": "test-user-001",
    "username": "test@example.com"
  }
}
```

**Expected Behavior**:
- ✅ Inventory adjusted (can be + or -)
- ✅ Prevents negative inventory
- ✅ Tracks adjustment reason
- ✅ GL workflow started

### Test 2: Cash Receipt Function

#### 2.1 Test cash_receipt_create

**Test Payload** (`test-cash-receipt.json`):
```json
{
  "operation": "CREATE",
  "organization_id": "org-c3ba6548",
  "customer_id": "cust-test-001",
  "receipt_date": "2025-11-03",
  "payment_method": "CHECK",
  "payment_amount": 100.00,
  "payment_reference": "CHK-12345",
  "receipt_type": "PAYMENT",
  "allocations": [
    {
      "invoice_id": "inv-test-001",
      "invoice_number": "INV-2025-001",
      "amount_applied": 100.00,
      "discount_taken": 0.00
    }
  ],
  "user_context": {
    "user_id": "test-user-001",
    "username": "test@example.com"
  }
}
```

**Expected Behavior After Update**:
- ✅ Invoice lookup via direct S3 read (no Lambda call)
- ✅ PaymentApplicationWorkflow started (not Lambda call)
- ✅ Journal entry workflow started
- ✅ Execution ARNs returned (not journal_entry_id)

**Critical Tests**:
1. **Invoice Lookup**: Should read from S3, not call Lambda
2. **Payment Application**: Should call PaymentApplicationWorkflow
3. **Payment Reversal**: Should call ReversalWorkflow

### Test 3: Bank Statement Import

#### 3.1 Test bank_statement_import

**Test Payload** (`test-bank-import.json`):
```json
{
  "operation": "IMPORT_CSV",
  "bank_account_id": "bank-acc-001",
  "file_content_base64": "ZGF0ZSxkZXNjcmlwdGlvbixhbW91bnQsYmFsYW5jZQoyMDI1LTExLTAxLERlcG9zaXQsMTAwMC4wMCwxMDAwMC4wMAoyMDI1LTExLTAyLFdpdGhkcmF3YWwsLTUwMC4wMCw5NTAwLjAw",
  "bank_format": "GENERIC",
  "auto_match": true,
  "user_context": {
    "user_id": "test-user-001",
    "username": "test@example.com"
  }
}
```

**Expected Behavior After Update**:
- ✅ Transactions imported to S3
- ✅ BankReconciliationPostingWorkflow started (not Lambda call)
- ✅ Execution ARN returned
- ✅ No "auto-match not triggered" warning

### Test 4: Depreciation Run

#### 4.1 Test depreciation_run

**Test Payload** (`test-depreciation.json`):
```json
{
  "organization_id": "org-c3ba6548",
  "calculation_date": "2025-11-03",
  "book": "TAX",
  "run_type": "MONTHLY"
}
```

**Expected Behavior**:
- ✅ Already compliant (no changes needed)
- ✅ Uses DepreciationCalculateWorkflow
- ✅ Processes assets via Step Functions

---

## 🔍 VERIFICATION CHECKLIST

After deployment and testing, verify:

### Code Verification
- [ ] No `NotImplementedError` in deployed code
- [ ] No `lambda_client.invoke()` calls in deployed code
- [ ] All inventory functions use direct S3 operations
- [ ] Cash receipt uses PaymentApplicationWorkflow
- [ ] Bank import uses BankReconciliationPostingWorkflow

### Runtime Verification
- [ ] All functions execute without errors
- [ ] S3 inventory balances update correctly
- [ ] Step Functions workflows start successfully
- [ ] Execution ARNs returned (not blocking on results)
- [ ] CloudWatch logs show ✅ success messages
- [ ] X-Ray traces show async patterns (no Lambda chains)

### Data Verification
```bash
# Check inventory balance changes
aws s3 cp s3://erp-serv-acc-dev-europe-frankfurt/inventory/balances/org-c3ba6548/loc-464f5f5c-337/prd-aspirin-500mg.json -

# Check Step Functions executions
aws stepfunctions list-executions \
  --state-machine-arn arn:aws:states:eu-central-1:838559287915:stateMachine:GoodsIssuePostingWorkflow \
  --max-results 10

# Check CloudWatch logs
aws logs tail /aws/lambda/goods_issue_create --follow
```

---

## 📊 TEST RESULTS TEMPLATE

Create `TEST_RESULTS.md` after testing:

```markdown
# Test Results - Lambda Functions

**Test Date**: [Date]
**Tester**: [Name]

## Summary
- Functions Tested: 7
- Functions Passed: X/7
- Functions Failed: X/7
- Critical Issues: X

## Detailed Results

### goods_issue_create
- Status: ✅ PASS / ❌ FAIL
- Issues: [None / List issues]
- S3 Updates: ✅ Verified
- Workflow Started: ✅ Verified

### goods_receipt_create
- Status: ✅ PASS / ❌ FAIL
- Issues: [None / List issues]

[Continue for all functions...]

## Issues Found

1. [Issue description]
   - Function: [name]
   - Severity: High/Medium/Low
   - Resolution: [steps]

## Recommendations

[Any recommendations based on test results]
```

---

## 🚨 ROLLBACK PLAN

If issues are found after deployment:

```bash
# Rollback specific function to previous version
aws lambda update-function-code \
  --function-name [FUNCTION_NAME] \
  --s3-bucket [BACKUP_BUCKET] \
  --s3-key [BACKUP_KEY] \
  --region eu-central-1

# Or use version-specific rollback
aws lambda update-alias \
  --function-name [FUNCTION_NAME] \
  --name PROD \
  --function-version [PREVIOUS_VERSION] \
  --region eu-central-1
```

---

## 📝 NEXT STEPS

1. ✅ Review this deployment guide
2. 📦 Package all updated Lambda functions
3. 🚀 Deploy functions to AWS (one at a time or all at once)
4. 🧪 Run test suite
5. 🔍 Verify results
6. 📊 Document test results
7. ✅ Mark as production-ready

---

**Status**: ⚠️ READY TO DEPLOY
**Last Updated**: November 3, 2025
