# DAY 7: STEP FUNCTIONS MIGRATION - DEPLOYMENT GUIDE

**Date**: November 2, 2025
**Status**: IN PROGRESS - Phase 1 (Design & Planning) COMPLETE ✅
**Remaining**: Infrastructure deployment requires admin permissions

---

## 📋 OVERVIEW

This guide documents the migration from Lambda-to-Lambda calls to Step Functions orchestration for the inventory → GL posting workflow.

**Current State**: ❌ Anti-Pattern
- `inventory_manage` directly invokes `journal_entry_create` Lambda
- Synchronous, blocking call
- No retry logic
- No error handling
- Tight coupling

**Target State**: ✅ Best Practice
- `inventory_manage` starts Step Functions execution
- Asynchronous, non-blocking
- Automatic retries with exponential backoff
- DLQ for failed postings
- Loose coupling via event-driven architecture

---

## 🏗️ ARCHITECTURE COMPONENTS

### 1. **Step Functions State Machine**: `erp-gl-posting-workflow`
- **File**: `C:\aws\gl-posting-state-machine.json`
- **Purpose**: Orchestrate GL journal entry creation with retry logic
- **States**:
  1. `CreateJournalEntry` - Invoke journal_entry_create Lambda
  2. `CheckResult` - Verify successful response (200/201)
  3. `SendToDLQ` - Send failed requests to DLQ
  4. `Success` - Terminal state (happy path)
  5. `Failure` - Terminal state (after DLQ)

### 2. **SQS Dead Letter Queue**: `erp-gl-posting-dlq`
- **Purpose**: Store failed journal entry requests
- **Retention**: 14 days (1,209,600 seconds)
- **Visibility Timeout**: 5 minutes (300 seconds)
- **Tags**: Project=ERP, Purpose=GL-Posting-DLQ

### 3. **IAM Role**: `erp-step-functions-gl-posting-role`
- **Purpose**: Allow Step Functions to invoke Lambda and send to SQS
- **Policies**:
  - Invoke `journal_entry_create` Lambda
  - Send messages to SQS DLQ
  - Write X-Ray traces
  - Write CloudWatch Logs

### 4. **Lambda Functions**
- `journal_entry_create` - ✅ X-Ray enabled (TracingConfig: Active)
- `inventory_manage` - Code changes pending

---

## 🚀 DEPLOYMENT STEPS

### ✅ PHASE 1: DESIGN & PLANNING (COMPLETE)

**Completed**:
- [x] Analyzed Lambda-to-Lambda call issue
- [x] Designed Step Functions architecture
- [x] Created state machine definition (ASL JSON)
- [x] Enabled X-Ray on journal_entry_create
- [x] Documented deployment process

**Deliverables**:
- `C:\aws\step-functions-architecture.md` - Architecture design
- `C:\aws\gl-posting-state-machine.json` - State machine definition
- `C:\aws\DAY7_STEP_FUNCTIONS_DEPLOYMENT_GUIDE.md` - This file

---

### ⏳ PHASE 2: INFRASTRUCTURE DEPLOYMENT (REQUIRES ADMIN)

**Prerequisites**: AWS admin permissions for SQS, IAM, and Step Functions

#### Step 2.1: Create SQS Dead Letter Queue

```bash
# Create DLQ
aws sqs create-queue \
  --queue-name erp-gl-posting-dlq \
  --region eu-central-1 \
  --attributes MessageRetentionPeriod=1209600,VisibilityTimeout=300 \
  --tags Project=ERP,Purpose=GL-Posting-DLQ

# Get Queue URL (save for later)
aws sqs get-queue-url \
  --queue-name erp-gl-posting-dlq \
  --region eu-central-1

# Expected output:
# {
#     "QueueUrl": "https://sqs.eu-central-1.amazonaws.com/838559287915/erp-gl-posting-dlq"
# }
```

**Verification**:
```bash
aws sqs get-queue-attributes \
  --queue-url https://sqs.eu-central-1.amazonaws.com/838559287915/erp-gl-posting-dlq \
  --attribute-names All \
  --region eu-central-1
```

---

#### Step 2.2: Create IAM Role for Step Functions

**Create trust policy file**: `C:\aws\step-functions-trust-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Service": "states.amazonaws.com"
      },
      "Action": "sts:AssumeRole"
    }
  ]
}
```

**Create permissions policy file**: `C:\aws\step-functions-permissions-policy.json`

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "InvokeLambda",
      "Effect": "Allow",
      "Action": [
        "lambda:InvokeFunction"
      ],
      "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:journal_entry_create"
    },
    {
      "Sid": "SendToSQS",
      "Effect": "Allow",
      "Action": [
        "sqs:SendMessage"
      ],
      "Resource": "arn:aws:sqs:eu-central-1:838559287915:erp-gl-posting-dlq"
    },
    {
      "Sid": "XRayTracing",
      "Effect": "Allow",
      "Action": [
        "xray:PutTraceSegments",
        "xray:PutTelemetryRecords"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudWatchLogs",
      "Effect": "Allow",
      "Action": [
        "logs:CreateLogDelivery",
        "logs:GetLogDelivery",
        "logs:UpdateLogDelivery",
        "logs:DeleteLogDelivery",
        "logs:ListLogDeliveries",
        "logs:PutResourcePolicy",
        "logs:DescribeResourcePolicies",
        "logs:DescribeLogGroups"
      ],
      "Resource": "*"
    }
  ]
}
```

**Create IAM role**:

```bash
# Create role
aws iam create-role \
  --role-name erp-step-functions-gl-posting-role \
  --assume-role-policy-document file://C:/aws/step-functions-trust-policy.json \
  --description "IAM role for ERP GL Posting Step Functions workflow"

# Attach inline policy
aws iam put-role-policy \
  --role-name erp-step-functions-gl-posting-role \
  --policy-name StepFunctionsGLPostingPolicy \
  --policy-document file://C:/aws/step-functions-permissions-policy.json

# Verify
aws iam get-role \
  --role-name erp-step-functions-gl-posting-role
```

---

#### Step 2.3: Deploy Step Functions State Machine

```bash
# Deploy state machine
aws stepfunctions create-state-machine \
  --name erp-gl-posting-workflow \
  --definition file://C:/aws/gl-posting-state-machine.json \
  --role-arn arn:aws:iam::838559287915:role/erp-step-functions-gl-posting-role \
  --type EXPRESS \
  --tracing-configuration enabled=true \
  --logging-configuration level=ALL,includeExecutionData=true,destinations='[{"cloudWatchLogsLogGroup":{"logGroupArn":"arn:aws:logs:eu-central-1:838559287915:log-group:/aws/vendedlogs/states/erp-gl-posting-workflow"}}]' \
  --region eu-central-1

# Note: CloudWatch Log Group must be created first:
aws logs create-log-group \
  --log-group-name /aws/vendedlogs/states/erp-gl-posting-workflow \
  --region eu-central-1
```

**Verification**:
```bash
aws stepfunctions describe-state-machine \
  --state-machine-arn arn:aws:states:eu-central-1:838559287915:stateMachine:erp-gl-posting-workflow \
  --region eu-central-1
```

---

#### Step 2.4: Update inventory_manage IAM Role

Add Step Functions permissions to `erp-inventory-lambda-role`:

```bash
# Create permissions policy file: C:\aws\inventory-lambda-stepfunctions-policy.json
```

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "states:StartExecution",
        "states:DescribeExecution"
      ],
      "Resource": "arn:aws:states:eu-central-1:838559287915:stateMachine:erp-gl-posting-workflow"
    }
  ]
}
```

```bash
aws iam put-role-policy \
  --role-name erp-inventory-lambda-role \
  --policy-name AllowStepFunctionsExecution \
  --policy-document file://C:/aws/inventory-lambda-stepfunctions-policy.json
```

---

### ⏳ PHASE 3: CODE CHANGES (PENDING)

#### Step 3.1: Update inventory_manage Lambda

**File to modify**: `C:\aws\lambda\inventory_manage\lambda_function.py`

**Changes needed**:

1. **Add Step Functions client** (after line 49):
```python
stepfunctions = boto3.client('stepfunctions', config=boto_config)
```

2. **Replace invoke_journal_entry_create function** (lines 504-524):

**DELETE THIS**:
```python
def invoke_journal_entry_create(payload):
    """Invoke journal_entry_create Lambda function for rounding adjustments"""
    try:
        response = lambda_client.invoke(
            FunctionName='journal_entry_create',
            InvocationType='RequestResponse',
            Payload=json.dumps(payload)
        )
        result = json.loads(response['Payload'].read().decode('utf-8'))

        # Check if the Lambda invocation succeeded (201 for created, 200 for success)
        if result.get('statusCode') not in [200, 201]:
            error_body = json.loads(result.get('body', '{}'))
            raise Exception(f"Journal entry creation failed: {error_body.get('error_message', 'Unknown error')}")

        body = json.loads(result['body'])
        return body
    except Exception as e:
        print(f"Error invoking journal_entry_create for rounding adjustment: {str(e)}")
        # Don't raise - rounding adjustment failure shouldn't block inventory transaction
        return None
```

**REPLACE WITH**:
```python
@xray_recorder.capture('start_gl_posting_workflow')
def start_gl_posting_workflow(payload, transaction_id):
    """
    Start Step Functions execution for GL posting (async)

    This replaces the synchronous Lambda-to-Lambda call with
    event-driven orchestration via Step Functions.

    Args:
        payload: Journal entry payload
        transaction_id: Transaction ID for tracking

    Returns:
        dict with execution_arn and started_at, or None if failed
    """
    try:
        state_machine_arn = 'arn:aws:states:eu-central-1:838559287915:stateMachine:erp-gl-posting-workflow'

        response = stepfunctions.start_execution(
            stateMachineArn=state_machine_arn,
            name=f"gl-post-{transaction_id}-{uuid.uuid4().hex[:8]}",  # Unique execution name
            input=json.dumps(payload, default=decimal_default)
        )

        if logger:
            logger.info('Started GL posting workflow',
                       execution_arn=response['executionArn'],
                       transaction_id=transaction_id,
                       state_machine=state_machine_arn)

        return {
            'execution_arn': response['executionArn'],
            'started_at': response['startDate'].isoformat(),
            'transaction_id': transaction_id
        }
    except Exception as e:
        # Log error but don't fail inventory transaction
        if logger:
            logger.error('Failed to start GL posting workflow',
                        error=str(e),
                        error_type=type(e).__name__,
                        transaction_id=transaction_id)

        print(f"Error starting Step Functions workflow for GL posting: {str(e)}")
        return None
```

3. **Update post_rounding_adjustment function** (line 605):

**CHANGE FROM**:
```python
result = invoke_journal_entry_create(je_payload)

if result:
    je_id = result.get('journal_entry_id')
    print(f"Rounding adjustment posted successfully: {je_id}")
    return je_id
else:
    print("Rounding adjustment failed but continuing inventory transaction")
    return None
```

**CHANGE TO**:
```python
# Start asynchronous GL posting workflow
result = start_gl_posting_workflow(je_payload, f"rounding-{location_id}-{product_id}")

if result:
    execution_arn = result.get('execution_arn')
    print(f"GL posting workflow started: {execution_arn}")
    # Note: We don't have journal_entry_id immediately (async)
    # It will be available in Step Functions execution history
    return execution_arn  # Return execution ARN instead of JE ID
else:
    print("Failed to start GL posting workflow, but continuing inventory transaction")
    return None
```

---

#### Step 3.2: Deploy Updated inventory_manage

```bash
cd C:/aws/lambda/inventory_manage

# Create deployment package (full package with dependencies)
/c/Users/User/AppData/Local/Programs/Python/Python310/python -c "import shutil; shutil.make_archive('inventory_manage_full', 'zip', '.')"
mv inventory_manage_full.zip inventory_manage.zip

# Deploy
aws lambda update-function-code \
  --function-name inventory_manage \
  --zip-file fileb://inventory_manage.zip \
  --region eu-central-1

# Wait for update
aws lambda wait function-updated \
  --function-name inventory_manage \
  --region eu-central-1

echo "Deployment complete!"
```

---

### ⏳ PHASE 4: TESTING (PENDING)

#### Test 1: Happy Path (Successful GL Posting)

```bash
# Test payload
cat > C:/aws/test_stepfunctions_receipt.json <<EOF
{
  "operation": "receipt",
  "data": {
    "location_id": "loc-8cf2cfcb-e53",
    "product_id": "prd-test-001",
    "quantity": 10,
    "batch_info": {
      "batch_number": "BATCH-SF-TEST-001",
      "expiry_date": "2026-12-31T23:59:59Z",
      "cost_per_unit": 15.00
    }
  },
  "user_context": {
    "user_id": "stepfunctions-test-user",
    "idempotency_key": "sf-test-receipt-001"
  }
}
EOF

# Invoke
aws lambda invoke \
  --function-name inventory_manage \
  --region eu-central-1 \
  --cli-binary-format raw-in-base64-out \
  --payload file://C:/aws/test_stepfunctions_receipt.json \
  C:/aws/response.json

# Check response
cat C:/aws/response.json | python -m json.tool

# Check Step Functions execution
aws stepfunctions list-executions \
  --state-machine-arn arn:aws:states:eu-central-1:838559287915:stateMachine:erp-gl-posting-workflow \
  --region eu-central-1 \
  --max-results 5
```

---

#### Test 2: Verify X-Ray Traces

```bash
# Get recent traces (shows Lambda → Step Functions → Lambda flow)
aws xray get-trace-summaries \
  --start-time 2025-11-02T09:30:00 \
  --end-time 2025-11-02T10:00:00 \
  --region eu-central-1
```

**Expected X-Ray Service Map**:
```
inventory_manage (Lambda)
    ↓
erp-gl-posting-workflow (Step Functions)
    ↓
journal_entry_create (Lambda)
    ↓
S3 (journal entries storage)
```

---

#### Test 3: Error Handling (DLQ)

**Simulate failure** by passing invalid journal entry data:

```bash
# Direct Step Functions test with invalid data
aws stepfunctions start-execution \
  --state-machine-arn arn:aws:states:eu-central-1:838559287915:stateMachine:erp-gl-posting-workflow \
  --name test-failure-dlq \
  --input '{"organization_id":"org-invalid","lines":[]}' \
  --region eu-central-1

# Check DLQ after ~10 seconds
aws sqs receive-message \
  --queue-url https://sqs.eu-central-1.amazonaws.com/838559287915/erp-gl-posting-dlq \
  --max-number-of-messages 1 \
  --region eu-central-1
```

**Expected**: Message in DLQ with error details in MessageAttributes

---

### ⏳ PHASE 5: MONITORING (PENDING)

#### CloudWatch Dashboard

Create dashboard: `ERP-GL-Posting-Workflow`

**Metrics to track**:
1. Step Functions:
   - `ExecutionsStarted`
   - `ExecutionsSucceeded`
   - `ExecutionsFailed`
   - `ExecutionTime`
   - `ExecutionThrottled`

2. SQS DLQ:
   - `ApproximateNumberOfMessagesVisible`
   - `ApproximateAgeOfOldestMessage`

3. Lambda (journal_entry_create):
   - `Invocations`
   - `Errors`
   - `Duration`
   - `Throttles`

---

#### CloudWatch Alarms

```bash
# Alarm 1: DLQ has messages
aws cloudwatch put-metric-alarm \
  --alarm-name erp-gl-posting-dlq-has-messages \
  --alarm-description "Alert when DLQ receives failed GL postings" \
  --metric-name ApproximateNumberOfMessagesVisible \
  --namespace AWS/SQS \
  --statistic Average \
  --period 300 \
  --threshold 1 \
  --comparison-operator GreaterThanThreshold \
  --dimensions Name=QueueName,Value=erp-gl-posting-dlq \
  --evaluation-periods 1 \
  --region eu-central-1

# Alarm 2: Step Functions failures
aws cloudwatch put-metric-alarm \
  --alarm-name erp-gl-posting-workflow-failures \
  --alarm-description "Alert when Step Functions executions fail" \
  --metric-name ExecutionsFailed \
  --namespace AWS/States \
  --statistic Sum \
  --period 300 \
  --threshold 5 \
  --comparison-operator GreaterThanThreshold \
  --dimensions Name=StateMachineArn,Value=arn:aws:states:eu-central-1:838559287915:stateMachine:erp-gl-posting-workflow \
  --evaluation-periods 1 \
  --region eu-central-1
```

---

## 📊 PROGRESS TRACKING

### Completed (Phase 1)

- [x] Architecture design and documentation
- [x] State machine definition (ASL JSON)
- [x] X-Ray enabled on journal_entry_create
- [x] Deployment guide created
- [x] Code changes documented

### Pending (Requires Admin Permissions)

- [ ] Create SQS DLQ (`erp-gl-posting-dlq`)
- [ ] Create IAM role (`erp-step-functions-gl-posting-role`)
- [ ] Deploy Step Functions state machine
- [ ] Update inventory_manage IAM permissions
- [ ] Deploy updated inventory_manage code
- [ ] End-to-end testing
- [ ] Set up CloudWatch monitoring

---

## 🎯 BENEFITS ACHIEVED (After Full Deployment)

### Technical Benefits

1. **Decoupling**: inventory_manage no longer waits for GL posting
2. **Resilience**: Automatic retries with exponential backoff
3. **Observability**: Step Functions console + X-Ray traces
4. **Error Handling**: DLQ for manual intervention
5. **Scalability**: Step Functions handles concurrency

### Business Benefits

1. **Faster Response Times**: Inventory transactions complete immediately
2. **No Lost Data**: DLQ ensures no journal entries are lost
3. **Audit Trail**: Step Functions execution history
4. **Cost Optimization**: Pay only for successful executions

---

## 📚 NEXT STEPS

**For Admin/DevOps**:
1. Review this deployment guide
2. Execute Phase 2 (Infrastructure Deployment)
3. Verify all resources created successfully

**For Developers** (after Phase 2 complete):
1. Apply code changes to inventory_manage
2. Deploy updated Lambda function
3. Execute Phase 4 (Testing)

**For Team**:
1. Review architecture documentation
2. Understand new error handling flow
3. Monitor DLQ dashboard

---

## 📞 SUPPORT

**Documentation**:
- Architecture: `C:\aws\step-functions-architecture.md`
- State Machine: `C:\aws\gl-posting-state-machine.json`
- Deployment Guide: This file

**AWS Documentation**:
- [Step Functions Developer Guide](https://docs.aws.amazon.com/step-functions/latest/dg/)
- [Step Functions Best Practices](https://docs.aws.amazon.com/step-functions/latest/dg/bp-express.html)
- [X-Ray with Step Functions](https://docs.aws.amazon.com/step-functions/latest/dg/concepts-xray-tracing.html)

---

**Last Updated**: November 2, 2025
**Status**: Design complete, awaiting infrastructure deployment
**Project**: Enterprise WMS - Pure S3 Serverless ERP
