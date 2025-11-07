# ARCHITECTURAL RULES - MANDATORY

**Last Updated**: November 4, 2025
**Status**: ⚠️ **CRITICAL - MUST FOLLOW**

---

## 📁 RULE #2: S3 BUCKET STRUCTURE - MANDATORY PATHS

### ⚠️ CRITICAL: Use EXACT Paths - No Variations Allowed

All ERP data is stored in: `s3://erp-serv-acc-dev-europe-frankfurt/`

### Top-Level Folder Structure

```
erp-serv-acc-dev-europe-frankfurt/
├── system/                          # System-level configuration and operational data
│   ├── config/                      # ✅ System configuration files
│   │   ├── field-registry.json      # ✅ CORRECT: Party field definitions
│   │   ├── party-types.json         # Party type definitions
│   │   └── organizations/           # Per-organization config (legacy)
│   ├── idempotency-cache/           # Idempotency keys for duplicate prevention
│   ├── posting-queue/               # Accounting posting queue
│   └── sequences/                   # Auto-increment sequences (e.g., party codes)
│
├── master-data/                     # Master data entities
│   ├── accounts/{org_id}/{account_code}.json
│   ├── assets/{org_id}/{asset_code}.json          # ✅ CORRECT: Fixed assets
│   ├── asset_categories/{org_id}/{category_code}.json
│   ├── asset_locations/{org_id}/{location_code}.json
│   ├── parties/{org_id}/{party_id}.json
│   ├── products/{org_id}/{product_id}.json
│   └── warehouses/{org_id}/{location_code}.json
│
├── transactions/                    # Transactional data
│   ├── invoices/{org_id}/{invoice_id}.json
│   ├── bills/{org_id}/{bill_id}.json
│   ├── journal-entries/{org_id}/{je_id}.json
│   ├── inventory-movements/{org_id}/{movement_id}.json
│   └── payments/{org_id}/{payment_id}.json
│
├── inventory/                       # Inventory balances and movements
│   ├── balances/{org_id}/{location_id}/{product_id}.json
│   ├── reservations/{org_id}/{reservation_id}.json
│   └── cycle-counts/{org_id}/{count_id}.json
│
├── indexes/                         # Secondary indexes for fast lookups
│   ├── parties-by-code/{org_id}/{party_code}.json
│   ├── parties-by-type/{org_id}/{party_type}/{party_code}.json
│   ├── products-by-category/{org_id}/{category}/{product_id}.json
│   └── assets-by-status/{org_id}/{status}/{asset_code}.json
│
├── audit-logs/                      # Audit trail (immutable logs)
│   └── {YYYY}/{MM}/{DD}/{event_type}/{org_id}/{event_id}.json
│
├── reports/                         # Generated reports
│   └── {org_id}/{report_type}/{report_id}.json
│
├── imports/                         # Bulk data imports
│   └── {org_id}/{import_id}/
│
├── industry-templates/              # Industry-specific templates
│   ├── pharmacy.json
│   ├── retail.json
│   ├── restaurant.json
│   └── pharma-distribution.json
│
└── organization-config/             # Per-organization configuration (DEPRECATED)
    └── {org_id}/organization.json   # ❌ OBSOLETE per RULE #3
```

### ⛔ COMMON MISTAKES - NEVER DO THIS

```python
# ❌ WRONG: system-config/ (hyphenated, flat structure)
REGISTRY_KEY = "system-config/field-registry.json"

# ❌ WRONG: master-data/fixed-assets/ (wrong subfolder name)
asset_key = f"master-data/fixed-assets/{org_id}/{asset_id}.json"

# ❌ WRONG: Using asset_id as filename instead of asset_code
asset_key = f"master-data/assets/{org_id}/{asset_id}.json"
```

### ✅ CORRECT USAGE

```python
# ✅ CORRECT: system/config/ (hierarchical structure)
REGISTRY_KEY = "system/config/field-registry.json"

# ✅ CORRECT: master-data/assets/ with asset_code
asset_key = f"master-data/assets/{org_id}/{asset_code}.json"

# ✅ CORRECT: Consistent naming across all entities
party_key = f"master-data/parties/{org_id}/{party_id}.json"
product_key = f"master-data/products/{org_id}/{product_id}.json"
account_key = f"master-data/accounts/{org_id}/{account_code}.json"
```

### 🔍 How to Find the Correct Path

**Before writing any S3 path in code:**

1. Check this ARCHITECTURAL_RULES.md file first
2. If path not documented, search existing Lambda functions:
   ```bash
   grep -r "s3_key\|S3.*path\|master-data" C:/aws/lambda --include="*.py"
   ```
3. Verify the path exists in S3:
   ```bash
   aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/system/config/
   ```
4. Use EXACT same path - do not create variations

### 📋 Naming Conventions

| Entity | Path Pattern | Filename Key |
|--------|-------------|-------------|
| Accounts | `master-data/accounts/{org_id}/` | `{account_code}.json` |
| Assets | `master-data/assets/{org_id}/` | `{asset_code}.json` |
| Parties | `master-data/parties/{org_id}/` | `{party_id}.json` |
| Products | `master-data/products/{org_id}/` | `{product_id}.json` |
| Invoices | `transactions/invoices/{org_id}/` | `{invoice_id}.json` |
| Audit Logs | `audit-logs/{YYYY}/{MM}/{DD}/{event_type}/{org_id}/` | `{event_id}.json` |

### 🚨 ENFORCEMENT

**Code Review Checklist:**
- [ ] All S3 paths match EXACTLY with this document
- [ ] No `system-config/` paths (use `system/config/`)
- [ ] No `master-data/fixed-assets/` paths (use `master-data/assets/`)
- [ ] Entity filenames use correct key (code vs ID)
- [ ] No new top-level folders without architectural approval

**Search for Violations:**
```bash
# Find deprecated system-config/ usage
grep -r "system-config/" C:/aws/lambda --include="*.py"

# Find fixed-assets/ usage (should be assets/)
grep -r "fixed-assets/" C:/aws/lambda --include="*.py"

# Should return ZERO results
```

---

## ⛔ RULE #1: NO LAMBDA-TO-LAMBDA CALLS

### ❌ FORBIDDEN - NEVER DO THIS

```python
# ❌ WRONG - Direct Lambda invocation
lambda_client = boto3.client('lambda')
response = lambda_client.invoke(
    FunctionName='some_other_function',
    InvocationType='RequestResponse',
    Payload=json.dumps(payload)
)
```

### ✅ REQUIRED - Use Step Functions

```python
# ✅ CORRECT - Use Step Functions for orchestration
stepfunctions_client = boto3.client('stepfunctions')
response = stepfunctions_client.start_execution(
    stateMachineArn='arn:aws:states:...:MyWorkflow',
    name=f'execution-{uuid.uuid4()}',
    input=json.dumps(payload)
)
```

### Why This Rule Exists

1. **Visibility**: Step Functions provide execution history, visualization, and monitoring
2. **Retry Logic**: Built-in automatic retries with exponential backoff
3. **Error Handling**: Automatic error tracking and alerting
4. **X-Ray Tracing**: Complete distributed tracing across workflows
5. **Debugging**: Easy to see what failed and why
6. **Scalability**: Better resource management
7. **Cost**: More predictable and transparent

---

## How to Convert Lambda-to-Lambda to Step Functions

### Step 1: Identify the Lambda Call
```python
# Current code
result = lambda_client.invoke(
    FunctionName='journal_entry_create',
    InvocationType='RequestResponse',
    Payload=json.dumps(je_payload)
)
```

### Step 2: Create Step Functions Workflow
```json
{
  "Comment": "Journal Entry Creation Workflow",
  "StartAt": "CreateJournalEntry",
  "States": {
    "CreateJournalEntry": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:REGION:ACCOUNT:function:journal_entry_create",
      "Retry": [
        {
          "ErrorEquals": ["States.ALL"],
          "IntervalSeconds": 2,
          "MaxAttempts": 3,
          "BackoffRate": 2.0
        }
      ],
      "Catch": [
        {
          "ErrorEquals": ["States.ALL"],
          "Next": "HandleError"
        }
      ],
      "Next": "Success"
    },
    "HandleError": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sns:publish",
      "Parameters": {
        "TopicArn": "arn:aws:sns:REGION:ACCOUNT:posting-failed",
        "Message": "Journal entry creation failed"
      },
      "Next": "Failed"
    },
    "Failed": {
      "Type": "Fail"
    },
    "Success": {
      "Type": "Succeed"
    }
  }
}
```

### Step 3: Replace Lambda Call with Step Functions
```python
# New code
stepfunctions_client = boto3.client('stepfunctions')
execution = stepfunctions_client.start_execution(
    stateMachineArn=os.environ['JOURNAL_ENTRY_WORKFLOW_ARN'],
    name=f'je-{transaction_id}-{int(time.time())}',
    input=json.dumps(je_payload)
)

# Return execution ARN for tracking
execution_arn = execution['executionArn']
```

### Step 4: Handle Async Nature
Since Step Functions are asynchronous, you cannot wait for results inline.

**Options:**
1. **Fire and Forget**: Start execution, continue processing
2. **Track Execution ARN**: Store ARN for later status checking
3. **Callback Pattern**: Use Step Functions callback to notify completion
4. **Polling**: Poll execution status if needed (not recommended)

---

## ⚠️ FINDING VIOLATIONS

### Search for Lambda Client Usage
```bash
# Find all lambda_client usage
grep -r "lambda_client" /c/aws/lambda/ --include="*.py"

# Find all lambda invocations
grep -r "lambda_client.invoke" /c/aws/lambda/ --include="*.py"

# Find lambda client initialization
grep -r "boto3.client('lambda')" /c/aws/lambda/ --include="*.py"
```

### Common Violations
- ❌ `lambda_client = boto3.client('lambda')`
- ❌ `lambda_client.invoke()`
- ❌ `InvocationType='RequestResponse'`
- ❌ Any direct Lambda-to-Lambda communication

---

## ✅ APPROVED PATTERNS

### Pattern 1: Step Functions for Orchestration
```python
# Lambda A starts a Step Functions workflow that calls Lambda B
stepfunctions_client.start_execution(
    stateMachineArn=WORKFLOW_ARN,
    input=json.dumps(data)
)
```

### Pattern 2: EventBridge for Event-Driven
```python
# Lambda A publishes event, Lambda B subscribes
eventbridge_client.put_events(
    Entries=[{
        'Source': 'erp.inventory',
        'DetailType': 'InventoryReceived',
        'Detail': json.dumps(event_data)
    }]
)
```

### Pattern 3: SQS for Queue-Based
```python
# Lambda A sends message to queue, Lambda B polls queue
sqs_client.send_message(
    QueueUrl=QUEUE_URL,
    MessageBody=json.dumps(message)
)
```

### Pattern 4: Direct API Gateway (if needed)
```python
# Lambda A calls API Gateway endpoint that triggers Lambda B
requests.post(
    f'{API_GATEWAY_URL}/endpoint',
    json=payload,
    headers={'Authorization': f'Bearer {token}'}
)
```

**Step Functions is ALWAYS preferred for orchestration**

---

## 🚨 ENFORCEMENT

### Code Review Checklist
- [ ] No `boto3.client('lambda')` in any Lambda function
- [ ] No `lambda_client.invoke()` calls
- [ ] All orchestration uses Step Functions
- [ ] All workflows have retry logic
- [ ] All workflows have error handling
- [ ] All workflows have X-Ray tracing enabled

### Automated Checks
```bash
# Run this before every deployment
./scripts/check_lambda_violations.sh

# Should return: "✅ No Lambda-to-Lambda violations found"
```

---

## 📚 ADDITIONAL RULES

### Rule #2: All Lambdas Must Have X-Ray Tracing
```python
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all
patch_all()

@xray_recorder.capture("lambda_handler")
def lambda_handler(event, context):
    # Your code here
```

### Rule #3: All Write Operations Must Be Idempotent
```python
from erp_common.idempotency import with_idempotency

@with_idempotency(operation='receipt')
def lambda_handler(event, context):
    # Automatically handles duplicate requests
```

### Rule #4: All Lambdas Use Common Layer
```python
# Always import from erp_common layer
from erp_common import get_s3_client, success_response, error_response
from erp_common.validation import validate_inputs
```

### Rule #5: Structured JSON Logging
```python
from erp_common.logging_config import get_logger
logger = get_logger(__name__)

logger.info('Operation started', extra={
    'operation': 'receipt',
    'correlation_id': correlation_id
})
```

---

## 🔧 MIGRATION GUIDE

### If You Find a Lambda-to-Lambda Call:

1. **Stop** - Do not deploy this code
2. **Identify** - What is the Lambda trying to call?
3. **Check** - Is there already a Step Functions workflow for this?
4. **Create** - If no workflow exists, create one
5. **Replace** - Replace lambda_client.invoke() with stepfunctions_client.start_execution()
6. **Test** - Verify the workflow executes correctly
7. **Deploy** - Deploy the fixed Lambda function

---

## 📞 QUESTIONS?

If you're unsure whether your code violates these rules:

1. Read this document again
2. Check existing Step Functions workflows for patterns
3. Look at cycle counting functions as examples (they follow all rules)
4. When in doubt, use Step Functions

---

## ⚠️ CRITICAL REMINDER

**NO LAMBDA-TO-LAMBDA CALLS - EVER**

This is not optional. This is not a suggestion. This is a **mandatory architectural rule**.

Every Lambda-to-Lambda call must be converted to use Step Functions.

No exceptions.

---

**Last Updated**: November 4, 2025
**Applies To**: All Lambda functions in the ERP system
**Enforcement**: Immediate - No Lambda-to-Lambda calls allowed in production
