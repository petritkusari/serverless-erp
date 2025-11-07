# START HERE B - ENTERPRISE WMS PROJECT
## Quick Reference for Second Terminal Session

**Last Updated**: November 1, 2025
**Current Status**: Week 1, Day 5 COMPLETE ✅
**Next Task**: Day 6 - AWS X-Ray Tracing

---

## 📍 CURRENT PROJECT STATUS

### **Week 1 Progress: Enterprise Features (Days 1-5 COMPLETE)**

✅ **Day 1 (3h)**: Optimistic Locking + boto3 Pooling
✅ **Day 2 (2h)**: Idempotency (S3-based, 24-hour TTL)
✅ **Day 3 (1.5h)**: Pagination (cursor-based, max 1000 items)
✅ **Day 4 (1.5h)**: Structured JSON Logging (CloudWatch Insights-ready)
✅ **Day 5 (1.5h)**: Input Validation (7 validation helpers, 9 operations)

**Total Time Invested**: 9.5 hours
**Status**: **AHEAD OF SCHEDULE** 🚀

---

## 🎯 NEXT TASK: DAY 6 - AWS X-RAY TRACING

### **Objective**
Add AWS X-Ray distributed tracing to visualize request flows, identify performance bottlenecks, and debug issues in production.

### **Scope**
- Add X-Ray SDK to both Lambda functions
- Instrument S3 calls, Lambda invocations, EventBridge events
- Create X-Ray service map
- Set up subsegments for key operations
- Enable active tracing in Lambda configuration

### **Expected Duration**: 1.5 days (3 hours)

### **Files to Modify**
1. `C:\aws\lambda\inventory_manage\lambda_function.py`
2. `C:\aws\lambda\warehouse-manage\lambda_function.py`
3. Lambda function configurations (enable X-Ray tracing)

### **Key Implementation Steps**
```python
# 1. Import X-Ray SDK
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# 2. Patch AWS SDK calls
patch_all()

# 3. Add subsegments for operations
@xray_recorder.capture('handle_receipt')
def handle_receipt(event_data, user_context):
    # Operation logic
    pass

# 4. Custom subsegments
with xray_recorder.capture('s3_get_inventory_balance'):
    balance = s3.get_object(Bucket=BUCKET_NAME, Key=balance_key)
```

### **Testing**
- Create test script to generate traces
- View traces in AWS X-Ray Console
- Verify service map shows all dependencies
- Check performance metrics and bottlenecks

---

## 🏗️ SYSTEM ARCHITECTURE

### **AWS Resources**

**S3 Bucket**: `erp-serv-acc-dev-europe-frankfurt`
**Region**: `eu-central-1`
**Organization ID**: `org-c3ba6548`

**Lambda Functions**:
1. `inventory_manage` - 8 operations (receipt, issue, adjustment, transfer, reserve, release_reservation, get_balance, get_expiring)
2. `warehouse-manage` - 8 operations (create, get, get_by_code, list, search, update, delete, statistics)

**Test Resources**:
- Test Location: `loc-8cf2cfcb-e53`
- Test Product: `prd-test-001`
- Test Org: `org-c3ba6548`

### **S3 Structure**
```
erp-serv-acc-dev-europe-frankfurt/
├── master-data/
│   ├── locations/{org_id}/{location_id}.json
│   └── products/{org_id}/{product_id}.json
├── inventory/
│   └── balances/{location_id}/{product_id}.json
├── transactions/
│   └── {org_id}/{year}/{month}/{day}/{transaction_id}.json
├── idempotency-cache/
│   └── {org_id}/{year}/{month}/{day}/{idempotency_key}.json
└── indexes/
    └── locations-by-code/{org_id}/{location_code}.json
```

---

## ⚠️ CRITICAL ARCHITECTURAL REQUIREMENTS

### **HARD REQUIREMENT: Step Functions, NOT Lambda-to-Lambda**
- ❌ **NEVER** call Lambda from Lambda directly
- ✅ **ALWAYS** use Step Functions for orchestration
- Current violation: `invoke_journal_entry_create()` at line 489 in inventory_manage
- **Must fix by Day 8-10** (Step Functions Migration)

### **Other Architecture Preferences**
1. **S3-first architecture** - Store everything in S3, use Lambda for compute
2. **Event-driven** - Use EventBridge for async workflows
3. **Idempotency** - All write operations support idempotency keys
4. **Optimistic locking** - Use ETags for concurrent update handling
5. **Structured logging** - JSON logs for CloudWatch Insights

---

## 📝 IMPLEMENTATION PATTERNS

### **Pattern 1: Write Operations with Full Enterprise Features**

```python
@with_idempotency  # Decorator for idempotency
def handle_receipt(event_data, user_context):
    # 1. Input validation (Day 5)
    validate_required(event_data, ['location_id', 'product_id', 'quantity'])
    validate_id_format(location_id, 'location_id', prefix='loc-')
    validate_positive(quantity, 'quantity')

    # 2. Structured logging (Day 4)
    logger.operation_start('receipt', user_id=user_id, product_id=product_id)

    # 3. Business logic with optimistic locking (Day 1)
    balance = update_inventory_balance(
        location_id, product_id, quantity,
        operation="receipt",
        user_context=user_context,
        max_retries=5  # Exponential backoff for conflicts
    )

    # 4. Success logging
    logger.operation_end('receipt', duration_ms, success=True,
                       transaction_id=transaction_id)

    return result
```

### **Pattern 2: Optimistic Locking with ETag**

```python
# Get with ETag
response = s3.get_object(Bucket=BUCKET_NAME, Key=balance_key)
current_etag = response['ETag'].strip('"')

# Update with ETag check (prevents concurrent modification)
s3.put_object(
    Bucket=BUCKET_NAME,
    Key=balance_key,
    Body=json.dumps(balance),
    IfMatch=current_etag  # Fails if ETag changed
)
```

### **Pattern 3: Structured Logging**

```python
# Initialize logger in lambda_handler
logger = StructuredLogger('inventory_manage', context)

# Log operation start
logger.operation_start('receipt', user_id='user-123', product_id='prd-456')

# Log conflicts
logger.conflict_detected(attempt=2, max_retries=5, error_code='PreconditionFailed')

# Log operation end
logger.operation_end('receipt', duration_ms=250, success=True,
                   transaction_id='txn-abc123')
```

### **Pattern 4: Pagination**

```python
def handle_list(organization_id, event):
    page_size = event.get('page_size')  # Optional
    page_token = event.get('page_token')  # Optional

    # Load all items
    locations = load_all_locations(organization_id)

    # Apply pagination if requested
    if page_size is not None:
        paginated = paginate_list_results(locations, page_size, page_token)
        return {
            'items': paginated['items'],
            'total_count': paginated['total_count'],
            'page_size': paginated['page_size'],
            'has_more': paginated['has_more'],
            'next_page_token': paginated['next_page_token']
        }
    else:
        return {'items': locations, 'total_count': len(locations)}
```

---

## 🧪 TESTING

### **Test Files Available**
```bash
# Optimistic locking (Day 1)
python C:/aws/tests/test_optimistic_locking.py

# Idempotency (Day 2)
python C:/aws/tests/test_idempotency.py

# Pagination (Day 3)
python C:/aws/tests/test_pagination.py

# Input validation (Day 5)
python C:/aws/tests/test_validation.py
```

### **Quick Test Commands**
```bash
# Test receipt operation
aws lambda invoke \
  --function-name inventory_manage \
  --region eu-central-1 \
  --payload '{"operation":"receipt","data":{"location_id":"loc-8cf2cfcb-e53","product_id":"prd-test-001","quantity":10,"batch_info":{"batch_number":"BATCH-001","expiry_date":"2026-12-31T23:59:59Z"}},"user_context":{"user_id":"test-user"}}' \
  response.json && cat response.json

# Test get_balance
aws lambda invoke \
  --function-name inventory_manage \
  --region eu-central-1 \
  --payload '{"operation":"get_balance","data":{"location_id":"loc-8cf2cfcb-e53","product_id":"prd-test-001"},"user_context":{"user_id":"test-user"}}' \
  response.json && cat response.json
```

---

## 📦 DEPLOYMENT

### **Deploy Lambda Functions**

```bash
# Deploy inventory_manage
cd C:/aws/lambda/inventory_manage
/c/Users/User/AppData/Local/Programs/Python/Python310/python -m zipfile -c inventory_manage.zip lambda_function.py
aws lambda update-function-code \
  --function-name inventory_manage \
  --zip-file fileb://inventory_manage.zip \
  --region eu-central-1

# Deploy warehouse-manage
cd C:/aws/lambda/warehouse-manage
/c/Users/User/AppData/Local/Programs/Python/Python310/python -m zipfile -c warehouse-manage.zip lambda_function.py
aws lambda update-function-code \
  --function-name warehouse-manage \
  --zip-file fileb://warehouse-manage.zip \
  --region eu-central-1

# Wait for deployment
aws lambda wait function-updated --function-name inventory_manage --region eu-central-1
aws lambda wait function-updated --function-name warehouse-manage --region eu-central-1
```

---

## 📚 DOCUMENTATION FILES

### **Progress Documentation**
- `DAY1_OPTIMISTIC_LOCKING_COMPLETE.md` - Optimistic locking implementation
- `DAY2_IDEMPOTENCY_COMPLETE.md` - Idempotency implementation
- `DAY3_PAGINATION_COMPLETE.md` - Pagination implementation
- `DAY4_STRUCTURED_LOGGING_PROGRESS.md` - Structured logging implementation
- `DAY5_INPUT_VALIDATION_COMPLETE.md` - Input validation implementation

### **Project Planning**
- `PROJECT_PLAN_ENTERPRISE_WMS.md` - 6-month execution plan
- `START_HERE.md` - Original start here file (Terminal 1)
- `START_HERE_B.md` - This file (Terminal 2)

---

## 🔧 QUICK REFERENCE: Common Operations

### **Check CloudWatch Logs**
```bash
# Inventory manage logs
aws logs tail /aws/lambda/inventory_manage --follow --region eu-central-1

# Warehouse manage logs
aws logs tail /aws/lambda/warehouse-manage --follow --region eu-central-1
```

### **CloudWatch Insights Queries**

**Average operation duration**:
```sql
fields @timestamp, operation, duration_ms
| filter event_type = "operation_end"
| stats avg(duration_ms) as avg_duration_ms by operation
| sort avg_duration_ms desc
```

**Error rate by operation**:
```sql
fields @timestamp, operation, success
| filter event_type = "operation_end"
| stats count(*) as total, sum(success) as successful by operation
| fields operation, total, successful, (total - successful) as failed
```

**Find optimistic locking conflicts**:
```sql
fields @timestamp, operation, product_id, attempt, max_retries
| filter event_type = "conflict_detected"
| sort @timestamp desc
```

### **S3 Operations**
```bash
# List inventory balances
aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/inventory/balances/ --recursive --region eu-central-1

# Get specific balance
aws s3 cp s3://erp-serv-acc-dev-europe-frankfurt/inventory/balances/loc-8cf2cfcb-e53/prd-test-001.json - --region eu-central-1 | python -m json.tool

# List transactions for today
aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/transactions/org-c3ba6548/2025/11/01/ --region eu-central-1
```

---

## 🎯 WEEK 1 REMAINING TASKS

### **Days 6-7: AWS X-Ray Tracing** (Next - 1.5 days)
- Add X-Ray SDK to Lambda functions
- Instrument S3, EventBridge, Lambda calls
- Create service map
- Test and validate traces

### **Days 8-10: Step Functions Migration** (2 days)
- **Critical**: Remove Lambda-to-Lambda calls
- Create Step Functions state machine for inventory→GL workflow
- Implement SQS DLQ for failed postings
- Update event publishing to trigger Step Functions

---

## 📋 TRACK A vs TRACK B

### **Track A: Fix & Split Existing 16 Operations (Months 1-2)**
- **Week 1-2**: Enterprise features (optimistic locking, idempotency, pagination, logging, validation, X-Ray, Step Functions) ← **Currently here**
- **Week 3-4**: Split into 16 separate Lambda functions

### **Track B: Build 41 New Operations (Months 1-6, runs in parallel)**
- **Not started yet** - Will begin according to original plan
- Month 1: Cycle Counting (6 ops)
- Month 2: Bin Management (8 ops)
- Month 3: Task Management (6 ops)
- Month 4-6: QC, Returns, Kitting, Advanced (21 ops)

**User confirmed**: Stick with original plan (Track A first, Track B in parallel according to schedule)

---

## 💡 TIPS FOR WORKING IN TWO TERMINALS

### **Terminal 1** (START_HERE.md)
- Use for main development work
- Lambda function modifications
- Testing and deployment

### **Terminal 2** (START_HERE_B.md - This file)
- Use for CloudWatch log monitoring
- S3 operations and data inspection
- Running parallel tests
- Documentation updates

### **Avoiding Conflicts**
- Don't edit the same file in both terminals simultaneously
- Use Terminal 1 for code changes, Terminal 2 for monitoring/testing
- If both need to deploy, coordinate to avoid race conditions

---

## 🚨 IMPORTANT REMINDERS

1. **Always use idempotency keys** for write operations in tests
2. **Batch tracking required** for `prd-test-001` - include `batch_info` in receipts
3. **ETag-based optimistic locking** - max 5 retries with exponential backoff
4. **Structured logging** - Use `logger.operation_start()` and `logger.operation_end()`
5. **Input validation** - All write operations validate inputs at API boundary
6. **Step Functions preference** - Never Lambda-to-Lambda (except legacy code to be fixed)

---

## 📞 HELP & REFERENCES

### **AWS CLI Help**
```bash
aws lambda help
aws s3 help
aws logs help
aws xray help
aws stepfunctions help
```

### **Python Path (Windows)**
```bash
/c/Users/User/AppData/Local/Programs/Python/Python310/python
```

### **Working Directory**
```bash
C:\aws
```

---

## ✅ READY TO START DAY 6?

When you're ready to continue with AWS X-Ray Tracing, just say:

**"Start Day 6: AWS X-Ray Tracing"**

Or if you need to review anything first:
- "Show me Day 5 results"
- "Review Week 1 progress"
- "Explain X-Ray implementation approach"

---

**Last Updated**: November 1, 2025
**Next Session**: Day 6 - AWS X-Ray Tracing
**Project Status**: Week 1 Day 5 Complete, Ahead of Schedule 🚀
