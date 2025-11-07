# Transaction Posting Workflow Template - Usage Guide

**Template File**: `TEMPLATE_TransactionPostingWorkflow.json`

This template provides a reusable pattern for all transaction posting workflows with built-in:
- ✅ Posting queue tracking (pending → posted or failed)
- ✅ Automatic retry with exponential backoff (3 attempts)
- ✅ Failed posting recording for manual recovery
- ✅ SNS alerts on critical failures
- ✅ Complete audit trail

---

## 📋 Quick Start

### 1. Copy the Template
```bash
cp step-functions/TEMPLATE_TransactionPostingWorkflow.json step-functions/BillPostingWorkflow.json
```

### 2. Customize for Your Document Type

Replace `[DOCUMENT_TYPE]` with your actual document type:
- SALES_INVOICE
- BILL
- PAYMENT_RECEIVE
- PAYMENT_MAKE
- GOODS_RECEIPT
- GOODS_ISSUE
- etc.

**3 places to update:**

#### a) Comment (line 2)
```json
"Comment": "Bill Posting Workflow with automatic retry and failed posting tracking",
```

#### b) SNS Subject (line 52)
```json
"Subject": "CRITICAL: Bill GL Posting Failed",
```

#### c) SNS Message (line 54)
```json
"Message": {
  "default": "Bill GL posting failed and has been recorded for retry. Check posting queue for details."
}
```

#### d) Comments (lines 67, 74)
```json
"Comment": "Bill saved but GL posting failed - recorded in failed queue for manual retry"
...
"Comment": "Bill successfully posted to GL"
```

### 3. Deploy to AWS
```bash
# Create new state machine
aws stepfunctions create-state-machine \
  --region eu-central-1 \
  --name BillPostingWorkflow \
  --definition "$(cat step-functions/BillPostingWorkflow.json)" \
  --role-arn arn:aws:iam::838559287915:role/StepFunctions-ERP-Execution-Role

# Or update existing
aws stepfunctions update-state-machine \
  --region eu-central-1 \
  --state-machine-arn arn:aws:states:eu-central-1:838559287915:stateMachine:BillPostingWorkflow \
  --definition "$(cat step-functions/BillPostingWorkflow.json)" \
  --role-arn arn:aws:iam::838559287915:role/StepFunctions-ERP-Execution-Role
```

---

## 📥 Input Format

The workflow expects this input structure:

```json
{
  "organization_id": "org-c3ba6548",
  "document_type": "BILL",
  "document_id": "bill-001",
  "document_number": "BILL-2025-001",
  "workflow_execution_arn": "$$.Execution.Id",
  "state_machine_arn": "$$.StateMachine.Id",
  "journal_entry_payload": {
    "organization_id": "org-c3ba6548",
    "entry_date": "2025-11-01",
    "posting_date": "2025-11-01",
    "period": "2025-11",
    "source_type": "BILL",
    "reference": "BILL-2025-001",
    "description": "Vendor bill for office supplies",
    "currency": "EUR",
    "lines": [
      {
        "line_number": 1,
        "account_code": "5000",
        "debit": 1000.00,
        "credit": 0.00,
        "description": "Office supplies expense"
      },
      {
        "line_number": 2,
        "account_code": "2000",
        "debit": 0.00,
        "credit": 1000.00,
        "description": "Accounts payable"
      }
    ],
    "user_id": "user-123"
  }
}
```

### Required Fields

**Top Level:**
- `organization_id` - Organization ID
- `document_type` - Type of document (BILL, SALES_INVOICE, etc.)
- `document_id` - Unique document ID
- `document_number` - Human-readable document number
- `workflow_execution_arn` - Step Functions execution ARN
- `state_machine_arn` - Step Functions state machine ARN
- `journal_entry_payload` - Complete journal entry data

**Journal Entry Payload:**
- `organization_id` - Organization ID (must match top level)
- `entry_date` - Date of transaction (YYYY-MM-DD)
- `posting_date` - GL posting date (YYYY-MM-DD)
- `period` - Accounting period (YYYY-MM)
- `source_type` - Source document type
- `reference` - Reference number
- `description` - Entry description
- `currency` - Currency code (EUR, USD, GBP)
- `lines[]` - Array of journal entry lines (min 2)
- `user_id` - User creating the entry

**Journal Entry Line:**
- `line_number` - Sequential line number
- `account_code` - GL account code
- `debit` - Debit amount (0 if credit)
- `credit` - Credit amount (0 if debit)
- `description` - Line description

---

## 🧪 Testing

### 1. Create Test Input File

```bash
cat > step-functions/test-bill-posting.json << 'EOF'
{
  "organization_id": "org-c3ba6548",
  "document_type": "BILL",
  "document_id": "bill-test-001",
  "document_number": "BILL-2025-TEST-001",
  "workflow_execution_arn": "test-execution",
  "state_machine_arn": "arn:aws:states:eu-central-1:838559287915:stateMachine:BillPostingWorkflow",
  "journal_entry_payload": {
    "organization_id": "org-c3ba6548",
    "entry_date": "2025-11-01",
    "posting_date": "2025-11-01",
    "period": "2025-11",
    "source_type": "BILL",
    "reference": "BILL-2025-TEST-001",
    "description": "Test bill posting via Step Functions",
    "currency": "EUR",
    "lines": [
      {
        "line_number": 1,
        "account_code": "6500",
        "debit": 100.00,
        "credit": 0.00,
        "description": "Expense - Office supplies"
      },
      {
        "line_number": 2,
        "account_code": "1650",
        "debit": 0.00,
        "credit": 100.00,
        "description": "Accounts Payable"
      }
    ],
    "user_id": "test-user"
  }
}
EOF
```

### 2. Execute Workflow

```bash
aws stepfunctions start-execution \
  --region eu-central-1 \
  --state-machine-arn arn:aws:states:eu-central-1:838559287915:stateMachine:BillPostingWorkflow \
  --name test-execution-001 \
  --input "$(cat step-functions/test-bill-posting.json)"
```

### 3. Check Execution Status

```bash
aws stepfunctions describe-execution \
  --region eu-central-1 \
  --execution-arn arn:aws:states:eu-central-1:838559287915:execution:BillPostingWorkflow:test-execution-001
```

### 4. Verify Results

**Success Case:**
```bash
# Check posted folder
aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/posting-queue/posted/org-c3ba6548/2025-11/BILL/

# Check journal entry created
aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/transactions/journal-entries/org-c3ba6548/2025/11/01/
```

**Failure Case:**
```bash
# Check failed folder
aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/posting-queue/failed/org-c3ba6548/BILL/

# View failed posting details
aws s3 cp s3://erp-serv-acc-dev-europe-frankfurt/posting-queue/failed/org-c3ba6548/BILL/bill-test-001.json - | python -m json.tool
```

---

## 🔧 Advanced Customization

### Custom Retry Strategy

To customize retry behavior, modify the `Retry` block:

```json
"Retry": [
  {
    "ErrorEquals": ["States.ALL"],
    "IntervalSeconds": 5,      // Wait 5 seconds before first retry
    "MaxAttempts": 5,          // Try 5 times total
    "BackoffRate": 3           // Triple wait time after each retry
  }
]
```

### Error-Specific Handling

To handle specific error types differently:

```json
"Catch": [
  {
    "ErrorEquals": ["ValueError"],
    "ResultPath": "$.validation_error",
    "Next": "ValidationFailed"
  },
  {
    "ErrorEquals": ["RuntimeError"],
    "ResultPath": "$.runtime_error",
    "Next": "PostingFailed"
  },
  {
    "ErrorEquals": ["States.ALL"],
    "ResultPath": "$.error",
    "Next": "PostingFailed"
  }
]
```

### Pre-Posting Validation

Add a validation step before posting:

```json
"RecordPendingPosting": {
  ...
  "Next": "ValidateDocument"
},
"ValidateDocument": {
  "Type": "Task",
  "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:validate_bill",
  "ResultPath": "$.validation_result",
  "Catch": [
    {
      "ErrorEquals": ["States.ALL"],
      "ResultPath": "$.validation_error",
      "Next": "ValidationFailed"
    }
  ],
  "Next": "PostJournalEntry"
},
"ValidationFailed": {
  "Type": "Task",
  "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:record_posting_failure",
  "ResultPath": "$.posting_failure",
  "Next": "SendFailureAlert"
}
```

### Multi-Step Workflows

For complex workflows with multiple journal entries:

```json
"PostJournalEntry": {
  ...
  "Next": "PostSecondaryJournalEntry"
},
"PostSecondaryJournalEntry": {
  "Type": "Task",
  "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:journal_entry_create",
  "Parameters": {
    "organization_id.$": "$.secondary_journal_entry_payload.organization_id",
    // ... other parameters
  },
  "ResultPath": "$.secondary_journal_entry_result",
  "Catch": [
    {
      "ErrorEquals": ["States.ALL"],
      "ResultPath": "$.error",
      "Next": "ReverseFirstEntry"
    }
  ],
  "Next": "MarkPosted"
},
"ReverseFirstEntry": {
  "Type": "Task",
  "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:journal_entry_reverse",
  "Parameters": {
    "journal_entry_id.$": "$.journal_entry_result.body.journal_entry_id"
  },
  "ResultPath": "$.reversal_result",
  "Next": "PostingFailed"
}
```

---

## 📊 Monitoring

### CloudWatch Metrics

The workflow automatically tracks:
- `ExecutionTime` - Total workflow execution time
- `ExecutionsSucceeded` - Number of successful postings
- `ExecutionsFailed` - Number of failed postings
- `ExecutionsTimedOut` - Number of timeouts

### Custom Alarms

Create CloudWatch alarms for posting failures:

```bash
aws cloudwatch put-metric-alarm \
  --region eu-central-1 \
  --alarm-name "BillPostingFailures" \
  --alarm-description "Alert when bill postings fail" \
  --metric-name ExecutionsFailed \
  --namespace AWS/States \
  --statistic Sum \
  --period 300 \
  --threshold 1 \
  --comparison-operator GreaterThanThreshold \
  --evaluation-periods 1 \
  --dimensions Name=StateMachineArn,Value=arn:aws:states:eu-central-1:838559287915:stateMachine:BillPostingWorkflow
```

---

## 🔐 Security Best Practices

### 1. Least Privilege IAM
The workflow uses `StepFunctions-ERP-Execution-Role` with permissions limited to:
- Invoke specific Lambda functions (journal_entry_create, record_pending_posting, etc.)
- Publish to specific SNS topics (posting-failed-critical)
- Write to CloudWatch Logs

### 2. Input Validation
All inputs are validated by Lambda functions before processing:
- Required fields checked
- Journal entry must be balanced
- Accounts must exist and be active
- Amounts must be non-negative

### 3. Error Information
Error details are logged but sensitive information is excluded from SNS alerts.

---

## 📝 Common Use Cases

### 1. Sales Invoice Posting
- Document Type: `SALES_INVOICE`
- Typical Accounts: Debit AR (1200), Credit Revenue (4000)

### 2. Bill Posting
- Document Type: `BILL`
- Typical Accounts: Debit Expense (5000-6999), Credit AP (2000)

### 3. Payment Receipt
- Document Type: `PAYMENT_RECEIVE`
- Typical Accounts: Debit Cash (1000), Credit AR (1200)

### 4. Payment Made
- Document Type: `PAYMENT_MAKE`
- Typical Accounts: Debit AP (2000), Credit Cash (1000)

### 5. Goods Receipt
- Document Type: `GOODS_RECEIPT`
- Typical Accounts: Debit Inventory (1300), Credit AP/Accrual (2000/2100)

### 6. Goods Issue
- Document Type: `GOODS_ISSUE`
- Typical Accounts: Debit COGS (5000), Credit Inventory (1300)

---

## 🚨 Troubleshooting

### Workflow Fails Immediately
**Symptom**: Execution fails at RecordPendingPosting
**Cause**: Invalid input format or missing required fields
**Solution**: Validate input JSON against schema above

### Journal Entry Not Created
**Symptom**: Workflow succeeds but no journal entry in S3
**Cause**: Workflow caught error and recorded in failed queue
**Solution**: Check `posting-queue/failed/` for error details

### SNS Alert Not Received
**Symptom**: Workflow records failure but no email
**Cause**: SNS topic subscription not confirmed
**Solution**: Check email for confirmation link, confirm subscription

### Posting Stuck in Pending
**Symptom**: Posting remains in pending folder after workflow completes
**Cause**: Workflow failed before MarkPosted or PostingFailed state
**Solution**: Check CloudWatch Logs for workflow execution errors

### Account Balance Not Updated
**Symptom**: Journal entry created but account balance unchanged
**Cause**: Error in account balance update (concurrent modification)
**Solution**: Lambda has automatic retry; check if balance updated eventually

---

## 📚 Related Documentation

- `Step_Functions_Week1_Day1_COMPLETE.md` - Initial setup and first workflow
- `Step_Functions_Week1_Day2_COMPLETE.md` - Error handling and testing
- `Step_Functions_Migration_COMPREHENSIVE.md` - Complete migration plan
- `Lambda_to_Lambda_Audit_Report.md` - All workflows to migrate

---

## 💡 Tips

1. **Always test with valid accounts** - Use accounts that exist in master-data/accounts/
2. **Monitor failed queue** - Set up daily checks of posting-queue/failed/
3. **Use consistent naming** - Follow pattern: `[DocumentType]PostingWorkflow`
4. **Document customizations** - Add comments for any workflow-specific logic
5. **Test failure scenarios** - Always test with unbalanced entries and invalid accounts

---

**Last Updated**: November 1, 2025
**Version**: 1.0
**Template Location**: `C:\aws\step-functions\TEMPLATE_TransactionPostingWorkflow.json`
