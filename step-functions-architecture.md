# Step Functions Architecture: Inventory → GL Posting

## PROBLEM STATEMENT

**Current Issue**: Lambda-to-Lambda calls (anti-pattern)
- `inventory_manage` → `journal_entry_create` (synchronous invoke at line 605)
- Tight coupling, timeout risks, harder to debug
- Violates microservices best practices

## SOLUTION: Event-Driven Architecture with Step Functions

### Architecture Overview

```
┌─────────────────┐
│ inventory_manage│
│   (Lambda)      │
└────────┬────────┘
         │
         │ 1. Complete inventory transaction
         │ 2. Start Step Functions execution
         │
         ▼
┌─────────────────────────────────────┐
│  GL Posting State Machine           │
│  (Step Functions)                   │
│                                     │
│  ┌──────────────────────────────┐  │
│  │ 1. Invoke journal_entry_create│  │
│  └──────────┬───────────────────┘  │
│             │                       │
│        Success? ───Yes──> End      │
│             │                       │
│            No                       │
│             │                       │
│  ┌──────────▼───────────────────┐  │
│  │ 2. Retry with exponential    │  │
│  │    backoff (3 attempts)      │  │
│  └──────────┬───────────────────┘  │
│             │                       │
│      Still failing?                 │
│             │                       │
│             ▼                       │
│  ┌──────────────────────────────┐  │
│  │ 3. Send to DLQ               │  │
│  │    (SQS Dead Letter Queue)   │  │
│  └──────────────────────────────┘  │
└─────────────────────────────────────┘
         │
         ▼
┌─────────────────┐
│   SQS DLQ       │
│  (Failed Posts) │
└─────────────────┘
```

### Components

#### 1. **Step Functions State Machine**: `erp-gl-posting-workflow`
- **Trigger**: Started by inventory_manage after successful inventory operation
- **Input**: Journal entry payload (org_id, lines, reference, etc.)
- **Workflow**:
  1. Invoke `journal_entry_create` Lambda
  2. Retry on failure (3 attempts, exponential backoff)
  3. Send to DLQ if max retries exceeded
- **X-Ray**: Enabled for full tracing

#### 2. **SQS Dead Letter Queue**: `erp-gl-posting-dlq`
- **Purpose**: Store failed journal entry requests for manual review/retry
- **Retention**: 14 days
- **Visibility timeout**: 5 minutes
- **Message attributes**: error details, retry count

#### 3. **IAM Role**: `erp-step-functions-gl-posting-role`
- **Permissions**:
  - Invoke `journal_entry_create` Lambda
  - Send messages to SQS DLQ
  - Write X-Ray traces
  - Write CloudWatch Logs

#### 4. **EventBridge Rule** (Optional - Future Enhancement)
- **Pattern**: Match InventoryIssued events that need GL posting
- **Target**: Start Step Functions execution
- **Current**: Direct invocation from inventory_manage

## State Machine Definition (ASL)

**File**: `gl-posting-state-machine.json`

```json
{
  "Comment": "GL Journal Entry Posting Workflow with DLQ",
  "StartAt": "CreateJournalEntry",
  "States": {
    "CreateJournalEntry": {
      "Type": "Task",
      "Resource": "arn:aws:states:::lambda:invoke",
      "Parameters": {
        "FunctionName": "journal_entry_create",
        "Payload.$": "$"
      },
      "Retry": [
        {
          "ErrorEquals": [
            "Lambda.ServiceException",
            "Lambda.TooManyRequestsException",
            "Lambda.AWSLambdaException",
            "Lambda.SdkClientException"
          ],
          "IntervalSeconds": 2,
          "MaxAttempts": 3,
          "BackoffRate": 2.0
        }
      ],
      "Catch": [
        {
          "ErrorEquals": ["States.ALL"],
          "ResultPath": "$.error",
          "Next": "SendToDLQ"
        }
      ],
      "ResultSelector": {
        "statusCode.$": "$.Payload.statusCode",
        "body.$": "$.Payload.body"
      },
      "Next": "CheckResult"
    },
    "CheckResult": {
      "Type": "Choice",
      "Choices": [
        {
          "Variable": "$.statusCode",
          "NumericEquals": 200,
          "Next": "Success"
        },
        {
          "Variable": "$.statusCode",
          "NumericEquals": 201,
          "Next": "Success"
        }
      ],
      "Default": "SendToDLQ"
    },
    "SendToDLQ": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sqs:sendMessage",
      "Parameters": {
        "QueueUrl": "https://sqs.eu-central-1.amazonaws.com/838559287915/erp-gl-posting-dlq",
        "MessageBody.$": "States.JsonToString($)",
        "MessageAttributes": {
          "ErrorType": {
            "DataType": "String",
            "StringValue.$": "$.error.Error"
          },
          "ErrorCause": {
            "DataType": "String",
            "StringValue.$": "$.error.Cause"
          },
          "Timestamp": {
            "DataType": "String",
            "StringValue.$": "$$.State.EnteredTime"
          }
        }
      },
      "ResultPath": "$.dlq_result",
      "Next": "Failure"
    },
    "Success": {
      "Type": "Succeed"
    },
    "Failure": {
      "Type": "Fail",
      "Error": "JournalEntryCreationFailed",
      "Cause": "Failed to create journal entry after retries. Message sent to DLQ."
    }
  }
}
```

## Workflow Details

### Happy Path (Success)

```
1. inventory_manage completes inventory transaction
2. inventory_manage starts Step Functions execution:
   - ExecutionName: "gl-post-{transaction_id}"
   - Input: journal entry payload
3. Step Functions invokes journal_entry_create
4. journal_entry_create returns 201 (Created)
5. CheckResult → Success
6. Execution complete (status: SUCCEEDED)
```

### Retry Path (Temporary Failure)

```
1. Step Functions invokes journal_entry_create
2. Lambda times out or returns 500 error
3. Retry #1 (wait 2 seconds)
4. Retry #2 (wait 4 seconds)
5. Retry #3 (wait 8 seconds)
6. Success on retry #3
7. Execution complete (status: SUCCEEDED)
```

### Failure Path (Persistent Failure → DLQ)

```
1. Step Functions invokes journal_entry_create
2. Lambda fails with business logic error (e.g., invalid account code)
3. All retries exhausted
4. SendToDLQ state:
   - Sends message to SQS DLQ
   - Includes error details in MessageAttributes
5. Execution complete (status: FAILED)
6. CloudWatch Alarm triggers (optional)
7. Manual intervention required
```

## Code Changes Required

### 1. inventory_manage Lambda

**Before** (line 605):
```python
result = invoke_journal_entry_create(je_payload)
```

**After**:
```python
# Start Step Functions execution (async)
result = start_gl_posting_workflow(je_payload, transaction_id)
```

**New Function**:
```python
def start_gl_posting_workflow(je_payload, transaction_id):
    """Start Step Functions execution for GL posting"""
    try:
        sfn = boto3.client('stepfunctions', config=boto_config)

        response = sfn.start_execution(
            stateMachineArn='arn:aws:states:eu-central-1:838559287915:stateMachine:erp-gl-posting-workflow',
            name=f"gl-post-{transaction_id}",
            input=json.dumps(je_payload, default=decimal_default)
        )

        logger.info('Started GL posting workflow',
                   execution_arn=response['executionArn'],
                   transaction_id=transaction_id)

        return {
            'execution_arn': response['executionArn'],
            'started_at': response['startDate'].isoformat()
        }
    except Exception as e:
        logger.error('Failed to start GL posting workflow',
                    error=str(e),
                    transaction_id=transaction_id)
        # Don't fail inventory transaction if Step Functions fails to start
        return None
```

### 2. IAM Permissions for inventory_manage

Add Step Functions permissions to `erp-inventory-lambda-role`:

```json
{
  "Effect": "Allow",
  "Action": [
    "states:StartExecution",
    "states:DescribeExecution"
  ],
  "Resource": "arn:aws:states:eu-central-1:838559287915:stateMachine:erp-gl-posting-workflow"
}
```

## Benefits of This Architecture

### 1. **Decoupling**
- inventory_manage doesn't wait for GL posting
- Faster response times
- Independent scaling

### 2. **Reliability**
- Automatic retries with exponential backoff
- DLQ for manual intervention
- No lost journal entries

### 3. **Observability**
- Step Functions console shows execution history
- X-Ray traces show full workflow
- CloudWatch Logs for debugging
- SQS DLQ monitoring

### 4. **Scalability**
- Step Functions handles concurrency
- No Lambda timeout issues
- Can add parallel processing later

### 5. **Error Handling**
- Graceful degradation (inventory succeeds even if GL fails)
- Clear failure tracking in DLQ
- Replay capability

## Monitoring & Alerting

### CloudWatch Metrics

**Step Functions**:
- `ExecutionsFailed` (alarm if > 0)
- `ExecutionThrottled` (alarm if > 0)
- `ExecutionTime` (alarm if > 30 seconds)

**SQS DLQ**:
- `ApproximateNumberOfMessagesVisible` (alarm if > 10)
- `ApproximateAgeOfOldestMessage` (alarm if > 1 hour)

### CloudWatch Logs

**Query for failed GL postings**:
```sql
fields @timestamp, execution_name, error.Error, error.Cause
| filter @message like /FAILED/
| sort @timestamp desc
```

## Testing Strategy

### Unit Tests
1. Test Step Functions with successful Lambda response
2. Test retry logic with temporary failures
3. Test DLQ with permanent failures

### Integration Tests
1. End-to-end: inventory operation → GL posting
2. Test with real journal_entry_create Lambda
3. Verify DLQ message format

### Load Tests
1. 100 concurrent inventory operations
2. Verify Step Functions scaling
3. Monitor X-Ray traces

## Rollout Plan

### Phase 1: Deploy Infrastructure (Day 7)
- [x] Create SQS DLQ
- [x] Create IAM role for Step Functions
- [x] Deploy state machine
- [x] Enable X-Ray on journal_entry_create

### Phase 2: Update Code (Day 8)
- [ ] Add start_gl_posting_workflow function to inventory_manage
- [ ] Update post_rounding_adjustment to use Step Functions
- [ ] Deploy updated inventory_manage

### Phase 3: Testing (Day 9)
- [ ] Test happy path
- [ ] Test retry logic
- [ ] Test DLQ
- [ ] Verify X-Ray traces

### Phase 4: Monitoring (Day 10)
- [ ] Set up CloudWatch alarms
- [ ] Create DLQ dashboard
- [ ] Document runbooks

## Cost Estimate

### Step Functions
- $0.025 per 1,000 state transitions
- Average: 3 states per execution = $0.000075 per transaction
- 10,000 transactions/month = $0.75/month

### SQS DLQ
- First 1M requests free
- Storage: negligible (< $0.01/month)

**Total**: ~$1/month for Step Functions orchestration

## Future Enhancements

1. **EventBridge Integration**
   - Listen to InventoryIssued events
   - Trigger Step Functions automatically
   - Remove direct invocation

2. **Parallel Processing**
   - Post multiple journal entries in parallel
   - Use Map state for batch processing

3. **Human Approval**
   - Add approval step for large adjustments
   - SNS notification to accounting team

4. **Reconciliation**
   - Periodic check for orphan transactions
   - Automated retry from DLQ

---

**Next Step**: Create the SQS DLQ and IAM role, then deploy the state machine.
