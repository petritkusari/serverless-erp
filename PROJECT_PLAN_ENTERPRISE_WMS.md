# PROJECT PLAN: ENTERPRISE-READY WMS
## Option C - Parallel Development (6 Months)

**Project Start**: November 1, 2025
**Target Completion**: May 1, 2026 (6 months)
**Approach**: Split existing + Build new in parallel

---

## EXECUTIVE SUMMARY

**Objective**: Transform current 16 operations into enterprise-ready WMS with 57 operations

**Strategy**:
- **Track A (Months 1-2)**: Fix and split existing 16 operations
- **Track B (Months 1-6)**: Build 41 new Phase 1 operations as separate Lambdas from day 1

**Outcome**: After 6 months, you'll have:
- ✅ 16 existing operations (enterprise-hardened & split)
- ✅ 41 new operations (built correctly from the start)
- ✅ **57 total operations** (45% enterprise coverage)
- ✅ All using Step Functions orchestration
- ✅ Production-ready for large-scale enterprises

---

## PROJECT PHASES OVERVIEW

```
MONTH 1-2 (Track A): Fix & Split Existing
├── Week 1-2: Critical Fixes (optimistic locking, idempotency, pagination)
├── Week 3-4: High-Priority Improvements (logging, validation, tracing)
├── Week 5-6: Split into 16 Lambdas
└── Week 7-8: Step Functions migration

MONTH 1-6 (Track B - PARALLEL): Build New Features
├── Month 1-2: Cycle Counting (6 ops)
├── Month 2-3: Bin Locations (8 ops)
├── Month 3-5: Task Management (12 ops)
├── Month 5-6: Quality Control (8 ops)
└── Month 6: Returns Management (7 ops)

MONTH 7-8: Integration & Testing
└── End-to-end testing, performance testing, production deployment
```

**Total Timeline**: 6 months to Phase 1 complete, +2 months for hardening = **8 months**

---

# TRACK A: FIX & SPLIT EXISTING (Months 1-2)

## PHASE A1: CRITICAL FIXES (Week 1-2)

### **Week 1: Concurrency & Data Integrity**

#### **Day 1-3: Optimistic Locking for Inventory Balances** 🔴 CRITICAL

**Location**: `inventory_manage:713` (`update_inventory_balance`)

**Problem**: Race conditions corrupt inventory data under concurrent load

**Solution**:
```python
def update_inventory_balance(..., max_retries=5):
    for attempt in range(max_retries):
        try:
            # Get balance WITH ETag
            response = s3.get_object(Bucket=BUCKET_NAME, Key=balance_key)
            balance = json.loads(response['Body'].read())
            current_etag = response['ETag'].strip('"')

            # Modify balance
            balance['quantity_on_hand'] += quantity_change
            balance['version'] += 1

            # Save with ETag check (atomic compare-and-swap)
            s3.put_object(
                Bucket=BUCKET_NAME,
                Key=balance_key,
                Body=json.dumps(balance),
                IfMatch=current_etag  # Only write if unchanged
            )
            return balance

        except ClientError as e:
            if e.response['Error']['Code'] == 'PreconditionFailed':
                # Conflict - retry with exponential backoff
                time.sleep((2 ** attempt) * 0.1)
                continue
            raise
```

**Changes Required**:
- ✅ Add ETag retrieval to `get_inventory_balance()`
- ✅ Add IfMatch parameter to all S3 balance writes
- ✅ Add retry logic with exponential backoff
- ✅ Add `ConcurrentModificationError` exception
- ✅ Update all balance operations: receipt, issue, adjustment, transfer

**Testing**:
- Concurrent receipt test (2 users add 10 units simultaneously → should = 20, not 10)
- Concurrent issue test
- Stress test: 100 concurrent updates

**Deliverable**: inventory_manage v2.0 with optimistic locking
**Effort**: 3 days

---

#### **Day 4-5: Idempotency for All Write Operations** 🔴 CRITICAL

**Location**: All handlers (receipt, issue, adjustment, transfer, create_location, etc.)

**Problem**: Network retries create duplicate transactions

**Solution**:
```python
def handle_receipt(event_data, user_context):
    # Generate or extract idempotency key
    idempotency_key = event_data.get('idempotency_key')
    if not idempotency_key:
        idempotency_key = hashlib.sha256(
            json.dumps({
                'operation': 'receipt',
                'location_id': event_data.get('location_id'),
                'product_id': event_data.get('product_id'),
                'quantity': str(event_data.get('quantity')),
                'batch_number': event_data.get('batch_info', {}).get('batch_number'),
                'reference_id': event_data.get('reference_id'),
                'timestamp': event_data.get('timestamp')
            }, sort_keys=True).encode()
        ).hexdigest()

    # Check if already processed
    idempotency_path = f"idempotency/inventory-receipt/{ORG_ID}/{idempotency_key}.json"
    try:
        response = s3.get_object(Bucket=BUCKET_NAME, Key=idempotency_path)
        cached = json.loads(response['Body'].read())

        # Check expiry (24 hours)
        cached_time = datetime.fromisoformat(cached['processed_at'])
        if (datetime.now(timezone.utc) - cached_time).seconds < 86400:
            return cached['result']  # Return cached result
    except s3.exceptions.NoSuchKey:
        pass  # Not cached, proceed

    # Process normally
    result = {
        'transaction_id': transaction_id,
        'balance': balance,
        'message': f'Received {quantity} units'
    }

    # Cache result (TTL: 24 hours)
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=idempotency_path,
        Body=json.dumps({
            'idempotency_key': idempotency_key,
            'processed_at': get_current_timestamp(),
            'request': event_data,
            'result': result
        })
    )

    return result
```

**Changes Required**:
- ✅ Add idempotency wrapper function
- ✅ Apply to all write operations (8 inventory ops + 3 warehouse ops)
- ✅ Create idempotency S3 prefix structure
- ✅ Add TTL cleanup (S3 lifecycle policy)

**Operations to Update**:
- inventory_manage: receipt, issue, adjustment, transfer, reserve
- warehouse-manage: create, update, delete

**Testing**:
- Duplicate request test (call receipt twice with same params → only 1 transaction)
- Network retry simulation
- TTL expiry test

**Deliverable**: Idempotent write operations
**Effort**: 2 days

---

### **Week 2: Scalability & Performance**

#### **Day 6-7: Pagination for List Operations** 🔴 CRITICAL

**Location**: `warehouse-manage:342`, `inventory_manage:1518`

**Problem**: Loading all records causes memory exhaustion with >10K items

**Solution**:
```python
def handle_list(organization_id, event):
    # Extract pagination params
    page_size = int(event.get('page_size', 100))  # Default 100
    page_token = event.get('page_token')  # Continuation token
    max_results = int(event.get('max_results', 1000))  # Safety limit

    prefix = f"master-data/locations/{organization_id}/"
    locations = []
    count = 0
    next_token = None

    paginator = s3.get_paginator('list_objects_v2')
    page_iterator = paginator.paginate(
        Bucket=BUCKET_NAME,
        Prefix=prefix,
        PaginationConfig={
            'MaxItems': max_results,
            'PageSize': page_size,
            'StartingToken': page_token
        }
    )

    for page in page_iterator:
        for obj in page.get('Contents', []):
            if count >= max_results:
                next_token = page_iterator.build_full_result().get('NextToken')
                break

            response = s3.get_object(Bucket=BUCKET_NAME, Key=obj['Key'])
            location = json.loads(response['Body'].read())
            locations.append(location)
            count += 1

    return success_response({
        'locations': locations,
        'total_returned': count,
        'page_size': page_size,
        'next_token': next_token,
        'has_more': next_token is not None
    })
```

**Changes Required**:
- ✅ Add pagination to `warehouse-manage/handle_list`
- ✅ Add pagination to `inventory_manage/handle_get_expiring`
- ✅ Add pagination to `warehouse-manage/handle_search`
- ✅ Update API documentation

**Testing**:
- Small dataset (10 items)
- Large dataset (10,000 items) - should paginate
- Page token continuation test

**Deliverable**: Paginated list operations
**Effort**: 1.5 days

---

#### **Day 8-9: S3 Connection Pooling & Retries** 🔴 CRITICAL

**Location**: Both Lambdas - module-level initialization

**Problem**: No connection reuse, throttling at scale

**Solution**:
```python
import botocore.config

# Configure connection pooling
config = botocore.config.Config(
    max_pool_connections=50,  # Reuse connections
    retries={
        'max_attempts': 3,
        'mode': 'adaptive'  # Smart backoff
    },
    connect_timeout=5,
    read_timeout=30,
    region_name=AWS_REGION
)

s3 = boto3.client('s3', config=config)
eventbridge = boto3.client('events', config=config)

# Remove lambda_client (will use Step Functions instead)
```

**Changes Required**:
- ✅ Add botocore.config to both Lambdas
- ✅ Configure connection pooling (max_pool_connections=50)
- ✅ Configure retries (adaptive mode)
- ✅ Set appropriate timeouts
- ✅ Update requirements.txt

**Testing**:
- Load test: 500 concurrent invocations
- Monitor connection metrics in CloudWatch

**Deliverable**: Optimized AWS SDK configuration
**Effort**: 0.5 days

---

#### **Day 10: Replace Lambda-to-Lambda with Step Functions** 🟡 HIGH

**Location**: `inventory_manage:489` (`invoke_journal_entry_create`)

**Problem**: Goes against architectural preference, poor visibility

**Solution**: Create Step Function state machine

```json
{
  "Comment": "Inventory Receipt with GL Posting",
  "StartAt": "ReceiveInventory",
  "States": {
    "ReceiveInventory": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:REGION:ACCOUNT:function:inventory_receipt",
      "Next": "CheckGLRequired"
    },
    "CheckGLRequired": {
      "Type": "Choice",
      "Choices": [{
        "Variable": "$.gl_posting_required",
        "BooleanEquals": true,
        "Next": "PostJournalEntry"
      }],
      "Default": "Success"
    },
    "PostJournalEntry": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:REGION:ACCOUNT:function:journal_entry_create",
      "Retry": [{
        "ErrorEquals": ["States.ALL"],
        "IntervalSeconds": 2,
        "MaxAttempts": 3,
        "BackoffRate": 2.0
      }],
      "Catch": [{
        "ErrorEquals": ["States.ALL"],
        "Next": "SendToFailedPostingQueue"
      }],
      "Next": "Success"
    },
    "SendToFailedPostingQueue": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sqs:sendMessage",
      "Parameters": {
        "QueueUrl": "FAILED_POSTING_QUEUE_URL",
        "MessageBody.$": "$"
      },
      "Next": "PartialSuccess"
    },
    "Success": {
      "Type": "Succeed"
    },
    "PartialSuccess": {
      "Type": "Succeed"
    }
  }
}
```

**Changes Required**:
- ✅ Remove `invoke_journal_entry_create()` function
- ✅ Remove `lambda_client` initialization
- ✅ Create Step Functions state machine (receipt_with_gl_posting)
- ✅ Create SQS queue for failed GL postings
- ✅ Update inventory_manage to return GL posting data instead of calling
- ✅ Update callers to invoke Step Function instead of Lambda directly

**Testing**:
- Receipt with GL posting (happy path)
- GL posting fails (should queue to DLQ)
- Verify Step Functions execution history

**Deliverable**: Step Functions orchestration for inventory→GL workflow
**Effort**: 1 day

---

## PHASE A2: HIGH-PRIORITY IMPROVEMENTS (Week 3-4)

### **Week 3: Observability**

#### **Day 11-13: Structured JSON Logging** 🟡 HIGH

**Current**: `print(f"✓ Found location: {location.get('location_code')}")`

**Solution**:
```python
import logging
import json

logger = logging.getLogger()
logger.setLevel(os.environ.get('LOG_LEVEL', 'INFO'))

class StructuredFormatter(logging.Formatter):
    def format(self, record):
        log_data = {
            'timestamp': datetime.utcnow().isoformat(),
            'level': record.levelname,
            'message': record.getMessage(),
            'function': record.funcName,
            'line': record.lineno
        }

        # Add custom fields
        if hasattr(record, 'correlation_id'):
            log_data['correlation_id'] = record.correlation_id
        if hasattr(record, 'organization_id'):
            log_data['organization_id'] = record.organization_id
        if hasattr(record, 'operation'):
            log_data['operation'] = record.operation

        return json.dumps(log_data)

handler = logging.StreamHandler()
handler.setFormatter(StructuredFormatter())
logger.addHandler(handler)

# Usage
logger.info('Processing inventory receipt', extra={
    'correlation_id': correlation_id,
    'organization_id': org_id,
    'operation': 'receipt',
    'location_id': location_id,
    'product_id': product_id
})
```

**Changes Required**:
- ✅ Create StructuredFormatter class
- ✅ Replace all `print()` statements with `logger.info/warning/error()`
- ✅ Add correlation IDs to all operations
- ✅ Add operation context to logs

**CloudWatch Insights Queries**:
```sql
# Find all errors for org
fields @timestamp, message, error
| filter level = "ERROR" and organization_id = "org-c3ba6548"
| sort @timestamp desc

# Performance by operation
fields operation, avg(duration_ms) as avg_duration
| stats avg(duration_ms) by operation
```

**Deliverable**: JSON structured logging in both Lambdas
**Effort**: 3 days

---

#### **Day 14-15: AWS X-Ray Tracing** 🟡 HIGH

**Solution**:
```python
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch all AWS SDK calls
patch_all()

@xray_recorder.capture('handle_receipt')
def handle_receipt(event_data, user_context):
    # Add metadata
    xray_recorder.put_metadata('organization_id', org_id)
    xray_recorder.put_metadata('location_id', location_id)

    # Trace subsegments
    with xray_recorder.capture('validate_location'):
        location = validate_location(location_id)

    with xray_recorder.capture('update_balance'):
        balance = update_inventory_balance(...)

    # Add annotations for filtering
    xray_recorder.put_annotation('operation', 'receipt')
    xray_recorder.put_annotation('success', True)
```

**Changes Required**:
- ✅ Add aws-xray-sdk to requirements.txt
- ✅ Patch AWS SDK calls
- ✅ Add @xray_recorder.capture decorators to key functions
- ✅ Add metadata and annotations
- ✅ Enable X-Ray in Lambda configuration

**Deliverable**: Distributed tracing with X-Ray
**Effort**: 2 days

---

### **Week 4: Security & Validation**

#### **Day 16-18: Input Validation** 🟡 HIGH

**Solution**:
```python
import re
from decimal import Decimal, InvalidOperation

class ValidationError(Exception):
    pass

def validate_product_id(product_id):
    if not product_id or not isinstance(product_id, str):
        raise ValidationError("product_id must be non-empty string")
    if not re.match(r'^prd-[a-f0-9]{12}$', product_id):
        raise ValidationError(f"Invalid product_id format: {product_id}")
    return product_id

def validate_quantity(quantity, min_value=None, max_value=None):
    try:
        qty = Decimal(str(quantity))
    except (InvalidOperation, ValueError):
        raise ValidationError(f"Invalid quantity: {quantity}")

    if min_value and qty < Decimal(str(min_value)):
        raise ValidationError(f"Quantity must be >= {min_value}")
    if max_value and qty > Decimal(str(max_value)):
        raise ValidationError(f"Quantity must be <= {max_value}")

    return qty

def validate_location_id(location_id):
    if not re.match(r'^loc-[a-f0-9]{12}$', location_id):
        raise ValidationError(f"Invalid location_id: {location_id}")
    return location_id

def validate_date(date_str):
    try:
        datetime.fromisoformat(date_str.replace('Z', '+00:00'))
        return date_str
    except ValueError:
        raise ValidationError(f"Invalid date format: {date_str}")
```

**Changes Required**:
- ✅ Create validation module
- ✅ Add validation to all handler inputs
- ✅ Add ValidationError exception
- ✅ Return 400 errors for validation failures

**Deliverable**: Comprehensive input validation
**Effort**: 3 days

---

#### **Day 19-20: Encryption at Rest (KMS)** 🟡 HIGH

**Solution**:
```python
# S3 encryption
s3.put_object(
    Bucket=BUCKET_NAME,
    Key=s3_key,
    Body=json.dumps(data),
    ContentType='application/json',
    ServerSideEncryption='aws:kms',
    SSEKMSKeyId=os.environ.get('KMS_KEY_ID')
)

# Client-side encryption for sensitive fields
from cryptography.fernet import Fernet

encryption_key = get_secret('erp-field-encryption-key')['key']
cipher = Fernet(encryption_key.encode())

def encrypt_field(value):
    return cipher.encrypt(str(value).encode()).decode()

def decrypt_field(encrypted_value):
    return cipher.decrypt(encrypted_value.encode()).decode()

# Use for cost_per_unit, pricing, etc.
batch_info['cost_per_unit'] = encrypt_field(cost_per_unit)
```

**Changes Required**:
- ✅ Create KMS key for ERP data
- ✅ Add SSE-KMS to all S3 writes
- ✅ Add client-side encryption for sensitive fields
- ✅ Update IAM roles with KMS permissions

**Deliverable**: KMS encryption enabled
**Effort**: 2 days

---

## PHASE A3: SPLIT INTO 16 LAMBDAS (Week 5-6)

### **Week 5: Create Lambda Layer & Infrastructure**

#### **Day 21-23: Create Shared Lambda Layer**

**Shared Code to Extract**:
```
lambda_layer/
└── python/
    └── erp_common/
        ├── __init__.py
        ├── aws_clients.py (s3, eventbridge with pooling)
        ├── exceptions.py (all custom exceptions)
        ├── helpers.py (decimal_default, timestamps, s3_path, etc.)
        ├── validation.py (all validation functions)
        ├── responses.py (success_response, error_response)
        ├── logging_config.py (structured logging)
        ├── idempotency.py (idempotency wrapper)
        └── encryption.py (KMS encryption helpers)
```

**Layer Structure**:
```python
# erp_common/aws_clients.py
import boto3
import botocore.config

_s3_client = None
_eventbridge_client = None

def get_s3_client():
    global _s3_client
    if _s3_client is None:
        config = botocore.config.Config(
            max_pool_connections=50,
            retries={'max_attempts': 3, 'mode': 'adaptive'}
        )
        _s3_client = boto3.client('s3', config=config)
    return _s3_client

def get_eventbridge_client():
    global _eventbridge_client
    if _eventbridge_client is None:
        _eventbridge_client = boto3.client('events')
    return _eventbridge_client
```

**Usage in Lambdas**:
```python
# lambda/inventory_receipt/lambda_function.py
from erp_common import get_s3_client, success_response, error_response
from erp_common.validation import validate_product_id, validate_quantity
from erp_common.idempotency import with_idempotency
from erp_common.exceptions import InventoryError

s3 = get_s3_client()

@with_idempotency(operation='receipt')
def lambda_handler(event, context):
    # Clean handler code
    ...
```

**Deliverables**:
- ✅ Create lambda_layer directory structure
- ✅ Extract common code from both Lambdas
- ✅ Package layer: `cd lambda_layer && zip -r layer.zip python/`
- ✅ Deploy layer: `aws lambda publish-layer-version --layer-name erp-common --zip-file fileb://layer.zip`
- ✅ Test layer with sample Lambda

**Effort**: 3 days

---

#### **Day 24-25: Create 16 Separate Lambda Functions**

**New Lambda Structure**:
```
lambda/
├── inventory_receipt/
│   ├── lambda_function.py (only receipt handler)
│   └── requirements.txt (minimal deps)
├── inventory_issue/
│   ├── lambda_function.py (only issue handler)
│   └── requirements.txt
├── inventory_adjustment/
├── inventory_transfer/
├── inventory_get_balance/
├── inventory_reserve/
├── inventory_release_reservation/
├── inventory_get_expiring/
├── warehouse_create/
├── warehouse_get/
├── warehouse_get_by_code/
├── warehouse_list/
├── warehouse_search/
├── warehouse_update/
├── warehouse_delete/
└── warehouse_statistics/
```

**Example Split Lambda** - `inventory_receipt/lambda_function.py`:
```python
"""
Inventory Receipt Lambda
Handles receiving inventory from purchases, production, or returns
"""
from erp_common import (
    get_s3_client, get_eventbridge_client,
    success_response, error_response,
    get_current_timestamp, s3_path, generate_transaction_id
)
from erp_common.validation import (
    validate_location_id, validate_product_id, validate_quantity
)
from erp_common.idempotency import with_idempotency
from erp_common.exceptions import InventoryError, LocationNotFoundError
from erp_common.logging_config import get_logger

import json
from decimal import Decimal
from datetime import datetime, timezone

logger = get_logger(__name__)
s3 = get_s3_client()
eventbridge = get_eventbridge_client()

BUCKET_NAME = os.environ['BUCKET_NAME']
ORG_ID = os.environ.get('ORG_ID')  # For backward compat, will be removed

@with_idempotency(operation='receipt')
def lambda_handler(event, context):
    """
    Handle inventory receipt

    Event structure:
    {
        "location_id": "loc-123",
        "product_id": "prd-456",
        "quantity": 100,
        "batch_info": { ... },
        "user_context": { ... }
    }
    """
    logger.info('Inventory receipt started', extra={
        'operation': 'receipt',
        'correlation_id': event.get('correlation_id')
    })

    try:
        # Validate inputs
        location_id = validate_location_id(event.get('location_id'))
        product_id = validate_product_id(event.get('product_id'))
        quantity = validate_quantity(event.get('quantity'), min_value=0.01)

        # Business logic here...
        result = handle_receipt(
            location_id=location_id,
            product_id=product_id,
            quantity=quantity,
            batch_info=event.get('batch_info'),
            serial_numbers=event.get('serial_numbers'),
            reference_type=event.get('reference_type', 'MANUAL'),
            reference_id=event.get('reference_id'),
            notes=event.get('notes', ''),
            user_context=event.get('user_context', {})
        )

        logger.info('Inventory receipt completed', extra={
            'transaction_id': result['transaction_id'],
            'quantity': str(quantity)
        })

        return success_response(result, 201)

    except LocationNotFoundError as e:
        logger.error('Location not found', extra={'error': str(e)})
        return error_response('LocationNotFoundError', str(e), 404)
    except InventoryError as e:
        logger.error('Inventory error', extra={'error': str(e)})
        return error_response('InventoryError', str(e), 400)
    except Exception as e:
        logger.error('Unexpected error', extra={'error': str(e)}, exc_info=True)
        return error_response('InternalError', 'An unexpected error occurred', 500)


def handle_receipt(location_id, product_id, quantity, batch_info,
                   serial_numbers, reference_type, reference_id,
                   notes, user_context):
    """Business logic for receipt"""
    # Implementation here (moved from monolithic Lambda)
    ...

    return {
        'transaction_id': transaction_id,
        'balance': balance,
        'message': f'Received {quantity} units'
    }
```

**Deliverables**:
- ✅ Create 16 separate Lambda directories
- ✅ Split handlers from monolithic functions
- ✅ Add layer reference to each Lambda
- ✅ Add minimal requirements.txt (only function-specific deps)
- ✅ Test each Lambda individually

**Effort**: 2 days

---

### **Week 6: Deploy & Test Split Lambdas**

#### **Day 26-27: Create Infrastructure as Code (SAM Template)**

**SAM Template**: `template.yaml`
```yaml
AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: Enterprise ERP - Inventory & Warehouse Management

Globals:
  Function:
    Runtime: python3.11
    Timeout: 30
    MemorySize: 512
    Layers:
      - !Ref ERPCommonLayer
    Environment:
      Variables:
        BUCKET_NAME: !Ref ERPBucket
        AWS_REGION: !Ref AWS::Region
        LOG_LEVEL: INFO
        KMS_KEY_ID: !Ref ERPKMSKey
    Tracing: Active  # X-Ray enabled

Resources:
  # Lambda Layer
  ERPCommonLayer:
    Type: AWS::Serverless::LayerVersion
    Properties:
      LayerName: erp-common
      Description: Shared ERP utilities
      ContentUri: lambda_layer/
      CompatibleRuntimes:
        - python3.11
      RetentionPolicy: Retain

  # S3 Bucket
  ERPBucket:
    Type: AWS::S3::Bucket
    Properties:
      BucketName: !Sub 'erp-${AWS::AccountId}-${AWS::Region}'
      BucketEncryption:
        ServerSideEncryptionConfiguration:
          - ServerSideEncryptionByDefault:
              SSEAlgorithm: 'aws:kms'
              KMSMasterKeyID: !Ref ERPKMSKey
      VersioningConfiguration:
        Status: Enabled
      LifecycleConfiguration:
        Rules:
          - Id: DeleteOldIdempotency
            Prefix: idempotency/
            Status: Enabled
            ExpirationInDays: 7

  # KMS Key
  ERPKMSKey:
    Type: AWS::KMS::Key
    Properties:
      Description: ERP data encryption key
      KeyPolicy:
        Version: '2012-10-17'
        Statement:
          - Sid: Enable IAM User Permissions
            Effect: Allow
            Principal:
              AWS: !Sub 'arn:aws:iam::${AWS::AccountId}:root'
            Action: 'kms:*'
            Resource: '*'

  # IAM Role for Inventory Lambdas
  InventoryLambdaRole:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              Service: lambda.amazonaws.com
            Action: sts:AssumeRole
      ManagedPolicyArns:
        - arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
        - arn:aws:iam::aws:policy/AWSXRayDaemonWriteAccess
      Policies:
        - PolicyName: InventoryS3Access
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Effect: Allow
                Action:
                  - s3:GetObject
                  - s3:PutObject
                  - s3:DeleteObject
                  - s3:ListBucket
                Resource:
                  - !GetAtt ERPBucket.Arn
                  - !Sub '${ERPBucket.Arn}/*'
              - Effect: Allow
                Action:
                  - kms:Decrypt
                  - kms:Encrypt
                  - kms:GenerateDataKey
                Resource: !GetAtt ERPKMSKey.Arn
              - Effect: Allow
                Action:
                  - events:PutEvents
                Resource: !Sub 'arn:aws:events:${AWS::Region}:${AWS::AccountId}:event-bus/default'

  # 16 Lambda Functions
  InventoryReceiptFunction:
    Type: AWS::Serverless::Function
    Properties:
      FunctionName: inventory_receipt
      CodeUri: lambda/inventory_receipt/
      Handler: lambda_function.lambda_handler
      Description: Handle inventory receipts
      Role: !GetAtt InventoryLambdaRole.Arn
      Tags:
        Module: Inventory
        Operation: Receipt

  InventoryIssueFunction:
    Type: AWS::Serverless::Function
    Properties:
      FunctionName: inventory_issue
      CodeUri: lambda/inventory_issue/
      Handler: lambda_function.lambda_handler
      Description: Handle inventory issues
      Role: !GetAtt InventoryLambdaRole.Arn
      Tags:
        Module: Inventory
        Operation: Issue

  # ... (14 more functions)

  # Step Functions State Machine
  InventoryReceiptWithGLStateMachine:
    Type: AWS::Serverless::StateMachine
    Properties:
      Name: inventory-receipt-with-gl-posting
      DefinitionUri: statemachines/receipt_with_gl.asl.json
      Role: !GetAtt StepFunctionsRole.Arn
      Tags:
        Module: Inventory
        Workflow: ReceiptWithGL

  # SQS DLQ for failed GL postings
  FailedGLPostingQueue:
    Type: AWS::SQS::Queue
    Properties:
      QueueName: failed-gl-posting-queue
      MessageRetentionPeriod: 1209600  # 14 days
      VisibilityTimeout: 300

Outputs:
  ERPBucket:
    Description: ERP S3 Bucket
    Value: !Ref ERPBucket

  InventoryReceiptFunction:
    Description: Inventory Receipt Lambda ARN
    Value: !GetAtt InventoryReceiptFunction.Arn
```

**Deliverables**:
- ✅ Create SAM template with all 16 Lambdas
- ✅ Define IAM roles with least privilege
- ✅ Configure Lambda Layer
- ✅ Add Step Functions state machines
- ✅ Add monitoring (CloudWatch Alarms)

**Effort**: 2 days

---

#### **Day 28-30: Integration Testing & Deployment**

**Test Plan**:

1. **Unit Tests** (each Lambda):
   - Valid inputs
   - Invalid inputs (validation)
   - Idempotency
   - Optimistic locking
   - Error handling

2. **Integration Tests** (workflows):
   - Receipt → Balance Update
   - Issue → Balance Update → GL Posting (Step Functions)
   - Transfer (source & destination)
   - Concurrent receipts (10 simultaneous)

3. **Performance Tests**:
   - Load test: 1000 requests/minute
   - Concurrency: 100 simultaneous requests
   - Memory profiling
   - Cold start measurement

4. **Security Tests**:
   - Invalid authentication
   - SQL injection attempts (should be blocked by validation)
   - Large payload (should be rejected)

**Deployment**:
```bash
# Build and deploy
sam build
sam deploy --guided

# Verify deployment
aws lambda list-functions --query 'Functions[?starts_with(FunctionName, `inventory_`) || starts_with(FunctionName, `warehouse_`)].FunctionName'

# Run smoke tests
python tests/smoke_test.py
```

**Deliverables**:
- ✅ All 16 Lambdas deployed
- ✅ Lambda Layer deployed
- ✅ Step Functions created
- ✅ All tests passing
- ✅ Smoke test report

**Effort**: 3 days

---

# TRACK B: BUILD NEW FEATURES (Months 1-6 PARALLEL)

## PHASE B1: CYCLE COUNTING (Month 1-2, 6 Operations)

### **Operations to Build**:

1. **cycle_count_plan_create** (Week 1-2)
   - Create counting schedules (daily, weekly, monthly)
   - ABC analysis-based (A items: weekly, B: monthly, C: quarterly)
   - Zone-based counting
   - Output: Count Plan ID

2. **cycle_count_sheet_generate** (Week 2-3)
   - Generate count sheets for warehouse staff
   - Blind counting option (hide system quantity)
   - Assign to staff
   - Output: Count Sheet ID

3. **cycle_count_record** (Week 3-4)
   - Record physical count
   - Mobile-friendly API
   - Barcode support
   - Multiple recounts if variance > threshold

4. **cycle_count_variance_analyze** (Week 4)
   - Compare physical vs system
   - Calculate variance
   - Flag items for recount (>5% variance)

5. **cycle_count_approve** (Week 5)
   - Manager approval workflow
   - Create inventory adjustment if approved
   - Reject and recount if not approved

6. **physical_inventory_freeze** (Week 6)
   - Full warehouse lock for year-end count
   - Block all transactions
   - Generate full count sheets

**Data Structures**:
```json
// Cycle Count Plan
{
  "plan_id": "ccp-abc123",
  "organization_id": "org-c3ba6548",
  "plan_name": "Q1 2026 Cycle Count",
  "frequency": "WEEKLY",
  "zones": ["zone-bulk", "zone-picking"],
  "abc_classification": {
    "A_items": "WEEKLY",
    "B_items": "MONTHLY",
    "C_items": "QUARTERLY"
  },
  "next_count_date": "2026-01-15"
}

// Count Sheet
{
  "count_sheet_id": "ccs-xyz789",
  "plan_id": "ccp-abc123",
  "location_id": "loc-warehouse01",
  "zone_id": "zone-picking",
  "assigned_to": "user-123",
  "status": "ASSIGNED",
  "blind_count": true,
  "items": [
    {
      "product_id": "prd-456",
      "bin_location": "W01-A01-R02-S01-B05",
      "system_quantity": null,  // Hidden for blind count
      "counted_quantity": null,
      "count_date": null,
      "counter_notes": ""
    }
  ],
  "created_at": "2026-01-10T08:00:00Z"
}

// Count Result
{
  "count_result_id": "ccr-123",
  "count_sheet_id": "ccs-xyz789",
  "product_id": "prd-456",
  "system_quantity": 100,
  "counted_quantity": 98,
  "variance": -2,
  "variance_percentage": -2.0,
  "variance_value": -50.00,  // -2 × $25 cost
  "status": "PENDING_APPROVAL",
  "recount_required": false
}
```

**Implementation Approach**:
- Built as NEW separate Lambdas from day 1
- Use Lambda Layer (already available from Track A)
- Follow enterprise patterns (idempotency, validation, logging)

**Testing**:
- Unit tests for each operation
- Integration test: Full cycle count workflow
- Performance: 10,000 items counted

**Deliverable**: 6 new Lambda functions for cycle counting
**Effort**: 2 months (8 weeks)

---

## PHASE B2: BIN LOCATIONS (Month 2-3, 8 Operations)

### **Operations to Build**:

1. **zone_create** (Week 9)
2. **zone_list** (Week 9)
3. **bin_create** (Week 10)
4. **bin_update** (Week 10)
5. **bin_search** (Week 11)
6. **bin_assign_product** (Week 11)
7. **bin_transfer** (Week 12)
8. **bin_optimize** (slotting recommendations) (Week 12)

**Data Structures**:
```json
// Zone
{
  "zone_id": "zone-abc123",
  "warehouse_id": "loc-warehouse01",
  "zone_code": "PICK-A",
  "zone_name": "Picking Zone A",
  "zone_type": "PICKING",  // PICKING, BULK, RECEIVING, SHIPPING, QUARANTINE
  "capacity": {
    "max_bins": 1000,
    "current_bins": 450
  }
}

// Bin
{
  "bin_id": "bin-xyz789",
  "bin_code": "W01-A12-R05-S03-B02",
  "warehouse_id": "loc-warehouse01",
  "zone_id": "zone-bulk",
  "zone_name": "Bulk Storage",
  "aisle": "A12",
  "rack": "R05",
  "shelf": "S03",
  "bin": "B02",
  "bin_type": "BULK",
  "capacity": {
    "max_weight_kg": 500,
    "max_volume_m3": 2.5,
    "max_pallets": 1,
    "current_utilization_pct": 65
  },
  "current_contents": [
    {
      "product_id": "prd-123",
      "quantity": 250,
      "batch_number": "BATCH-001"
    }
  ],
  "status": "AVAILABLE",
  "barcode": "BIN-W01A12R05S03B02",
  "created_at": "2025-06-01T10:00:00Z"
}
```

**Deliverable**: 8 new Lambda functions for bin management
**Effort**: 2 months (8 weeks)

---

## PHASE B3: TASK MANAGEMENT (Month 3-5, 12 Operations)

**MOST COMPLEX MODULE - 3 months**

### **Operations to Build**:

1. **putaway_task_create** (Week 13-14)
2. **putaway_task_assign** (Week 14)
3. **putaway_task_execute** (Week 15)
4. **pick_list_create** (Week 15-16)
5. **pick_task_assign** (Week 16)
6. **pick_task_execute** (Week 17)
7. **wave_create** (Week 17-18)
8. **wave_release** (Week 18)
9. **pack_task_create** (Week 19)
10. **pack_task_execute** (Week 19)
11. **task_list** (Week 20)
12. **task_statistics** (Week 20)

**Data Structures**:
```json
// Putaway Task
{
  "task_id": "task-put-123",
  "task_type": "PUTAWAY",
  "warehouse_id": "loc-warehouse01",
  "assigned_to": "user-456",
  "status": "ASSIGNED",
  "priority": "NORMAL",
  "product_id": "prd-789",
  "quantity": 100,
  "from_location": "RECEIVING-DOCK-01",
  "to_bin": "W01-A12-R05-S03-B02",
  "batch_number": "BATCH-001",
  "created_at": "2026-03-01T09:00:00Z",
  "assigned_at": "2026-03-01T09:05:00Z",
  "completed_at": null
}

// Pick Task
{
  "task_id": "task-pick-456",
  "task_type": "PICK",
  "warehouse_id": "loc-warehouse01",
  "assigned_to": "user-789",
  "status": "IN_PROGRESS",
  "priority": "HIGH",
  "order_id": "so-12345",
  "product_id": "prd-abc",
  "quantity_requested": 50,
  "quantity_picked": 0,
  "from_bin": "W01-A01-R02-S01-B05",
  "batch_number": "BATCH-FEFO-001",
  "to_location": "STAGING-LANE-03",
  "picking_strategy": "FEFO",
  "created_at": "2026-03-15T10:00:00Z"
}

// Wave
{
  "wave_id": "wave-abc123",
  "wave_number": "WAVE-2026-03-15-001",
  "warehouse_id": "loc-warehouse01",
  "wave_type": "BATCH_PICK",
  "status": "RELEASED",
  "orders": ["so-123", "so-124", "so-125"],
  "total_lines": 45,
  "total_units": 500,
  "zone": "zone-picking-a",
  "created_at": "2026-03-15T08:00:00Z",
  "released_at": "2026-03-15T08:30:00Z"
}
```

**Deliverable**: 12 new Lambda functions for warehouse tasks
**Effort**: 3 months (12 weeks)

---

## PHASE B4: QUALITY CONTROL (Month 5-6, 8 Operations)

### **Operations to Build**:

1. **qc_inspection_create** (Week 21)
2. **qc_inspection_assign** (Week 21)
3. **qc_inspection_record** (Week 22)
4. **qc_hold_apply** (Week 22)
5. **qc_hold_release** (Week 23)
6. **quarantine_move** (Week 23)
7. **coa_upload** (Certificate of Analysis) (Week 24)
8. **qc_report** (Week 24)

**Data Structures**:
```json
// QC Inspection
{
  "inspection_id": "qci-abc123",
  "receipt_id": "rcpt-xyz789",
  "product_id": "prd-456",
  "batch_number": "BATCH-001",
  "quantity": 1000,
  "inspection_type": "INCOMING",
  "status": "IN_PROGRESS",
  "assigned_to": "qc-inspector-01",
  "checklist": [
    {
      "check_id": "chk-001",
      "check_name": "Visual Inspection",
      "result": "PASS",
      "notes": "No visible damage"
    },
    {
      "check_id": "chk-002",
      "check_name": "Temperature Log Review",
      "result": "PASS",
      "notes": "Within range 2-8°C throughout transit"
    },
    {
      "check_id": "chk-003",
      "check_name": "Certificate of Analysis",
      "result": "PENDING",
      "notes": "Awaiting CoA from supplier"
    }
  ],
  "final_result": "PENDING",
  "created_at": "2026-05-01T10:00:00Z"
}

// Quarantine Record
{
  "quarantine_id": "quar-xyz789",
  "product_id": "prd-456",
  "batch_number": "BATCH-FAIL-001",
  "quantity": 50,
  "reason": "FAILED_QC",
  "inspection_id": "qci-abc123",
  "disposition": "PENDING",  // RETURN_TO_VENDOR, SCRAP, REWORK
  "quarantine_location": "loc-quarantine-01",
  "entered_at": "2026-05-02T11:00:00Z"
}
```

**Deliverable**: 8 new Lambda functions for quality control
**Effort**: 1 month (4 weeks)

---

## PHASE B5: RETURNS MANAGEMENT (Month 6, 7 Operations)

### **Operations to Build**:

1. **rma_create** (Week 25)
2. **rma_receive** (Week 25)
3. **rma_inspect** (Week 26)
4. **rma_disposition** (Week 26)
5. **rtv_create** (Return to Vendor) (Week 26)
6. **rtv_ship** (Week 26)
7. **rma_report** (Week 26)

**Data Structures**:
```json
// RMA (Return Authorization)
{
  "rma_id": "rma-abc123",
  "rma_number": "RMA-2026-00123",
  "customer_id": "cust-456",
  "order_id": "so-12345",
  "status": "APPROVED",
  "return_reason": "DEFECTIVE",
  "items": [
    {
      "product_id": "prd-789",
      "quantity": 2,
      "serial_numbers": ["SN-001", "SN-002"],
      "reason": "Product not working",
      "disposition": "PENDING"
    }
  ],
  "restocking_fee_pct": 0,  // 0% for defective
  "created_at": "2026-06-01T09:00:00Z",
  "approved_at": "2026-06-01T09:30:00Z",
  "expires_at": "2026-06-31T23:59:59Z"
}

// RTV (Return to Vendor)
{
  "rtv_id": "rtv-xyz789",
  "rtv_number": "RTV-2026-00045",
  "vendor_id": "vendor-123",
  "vendor_rma_number": "VENDOR-RMA-456",
  "status": "IN_TRANSIT",
  "items": [
    {
      "product_id": "prd-abc",
      "quantity": 100,
      "batch_number": "BATCH-DEFECT-001",
      "reason": "QUALITY_FAILURE",
      "qc_inspection_id": "qci-fail-123"
    }
  ],
  "tracking_number": "FEDEX-123456",
  "shipped_at": "2026-06-05T14:00:00Z"
}
```

**Deliverable**: 7 new Lambda functions for returns management
**Effort**: 1 month (4 weeks)

---

# DEPLOYMENT & TESTING (Months 7-8)

## Month 7: Integration Testing

### **Week 27-28: End-to-End Workflow Tests**

**Test Scenarios**:

1. **Full Inventory Lifecycle**:
   ```
   Receipt → Putaway → Cycle Count → Pick → Pack → Ship
   ```

2. **Quality Control Workflow**:
   ```
   Receipt → QC Hold → Inspection → FAIL → Quarantine → RTV
   ```

3. **Returns Workflow**:
   ```
   Customer Return → RMA → Receive → Inspect → Restock/Scrap
   ```

4. **Bin Management**:
   ```
   Create Bins → Putaway → Replenishment → Transfer → Optimize
   ```

**Performance Testing**:
- 10,000 receipts/day
- 50,000 picks/day
- 1,000 concurrent users
- 100ms p99 latency requirement

**Deliverable**: Test report with all scenarios passing

---

### **Week 29-30: Production Deployment**

**Deployment Checklist**:

- ✅ All 57 Lambda functions deployed
- ✅ Lambda Layer deployed and attached
- ✅ Step Functions state machines created
- ✅ IAM roles configured (least privilege)
- ✅ KMS encryption enabled
- ✅ CloudWatch dashboards created
- ✅ Alarms configured (errors, latency, throttling)
- ✅ X-Ray tracing enabled
- ✅ Documentation complete
- ✅ Runbooks created

**Blue/Green Deployment Strategy**:
```
1. Deploy new "green" stack (all 57 Lambdas)
2. Route 10% traffic to green
3. Monitor for 24 hours
4. Route 50% traffic to green
5. Monitor for 24 hours
6. Route 100% traffic to green
7. Decommission "blue" stack after 1 week
```

**Deliverable**: Production deployment complete

---

## Month 8: Monitoring & Optimization

### **Week 31-32: Production Monitoring**

**Dashboards**:
- Operations dashboard (receipts, issues, picks per hour)
- Performance dashboard (latency, cold starts, errors)
- Business dashboard (inventory value, turnover, cycle count accuracy)

**Optimization**:
- Provisioned concurrency for hot Lambdas
- Memory optimization (right-sizing)
- Cost analysis and reduction

**Deliverable**: Stable production system

---

# PROJECT TIMELINE SUMMARY

```
MONTH 1-2: Track A - Fix & Split Existing
├── Week 1-2: Critical fixes (locking, idempotency, pagination)
├── Week 3-4: High-priority improvements (logging, validation)
├── Week 5-6: Split into 16 Lambdas
└── Week 7-8: Step Functions migration

MONTH 1-6: Track B - Build New Features (PARALLEL)
├── Month 1-2: Cycle Counting (6 ops)
├── Month 2-3: Bin Locations (8 ops)
├── Month 3-5: Task Management (12 ops)
├── Month 5-6: Quality Control (8 ops)
└── Month 6: Returns Management (7 ops)

MONTH 7-8: Integration & Production
├── Month 7: Integration testing
└── Month 8: Production deployment & monitoring
```

---

# RESOURCE REQUIREMENTS

## Team

**Recommended Team Size**: 1-2 developers

**Track A (Months 1-2)**: 1 developer full-time
**Track B (Months 1-6)**: 1 developer full-time (can be same or different)

**If 1 developer**:
- Work on Track A (Weeks 1-8)
- Then work on Track B (Weeks 9-26)
- Total: 26 weeks

**If 2 developers** (parallel):
- Developer 1: Track A (Weeks 1-8)
- Developer 2: Track B (Weeks 1-26)
- Total: 26 weeks (but Track A done after 8 weeks)

---

## AWS Costs

**Current (16 operations)**:
- Lambda: ~$50/month
- S3: ~$20/month
- EventBridge: ~$5/month
- **Total: ~$75/month**

**After Phase 1 (57 operations)**:
- Lambda: ~$200/month (3.7x more functions)
- S3: ~$50/month (more data)
- Step Functions: ~$25/month (10,000 transitions/month)
- X-Ray: ~$10/month (tracing)
- KMS: ~$5/month (encryption)
- ElastiCache (optional): ~$50/month (caching)
- **Total: ~$340/month** (without ElastiCache)
- **Total: ~$390/month** (with ElastiCache)

**Comparison**:
- Your system: $390/month
- NetSuite WMS: $3,000-15,000/month
- SAP EWM: $10,000-50,000/month
- **Savings**: 97-99% cheaper

---

# SUCCESS METRICS

## Technical Metrics

- ✅ All 57 Lambda functions deployed
- ✅ 100% test coverage on critical paths
- ✅ <100ms p50 latency, <500ms p99 latency
- ✅ 99.9% uptime (3 nines)
- ✅ Zero data corruption incidents
- ✅ <5% cold start rate

## Business Metrics

- ✅ Cycle count accuracy >99%
- ✅ Pick accuracy >99.5%
- ✅ Inventory turnover tracking
- ✅ Warehouse capacity utilization tracking
- ✅ Task completion time <5 minutes average

---

# RISKS & MITIGATION

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| Schedule delay | MEDIUM | MEDIUM | Buffer time in plan (8 weeks → 10 weeks) |
| Scope creep | HIGH | HIGH | Strict change control, document all additions |
| Integration issues | MEDIUM | HIGH | Early integration testing, CI/CD pipeline |
| Performance problems | LOW | HIGH | Load testing before production, monitoring |
| Data corruption | LOW | CRITICAL | Optimistic locking, idempotency, extensive testing |
| Cost overrun | LOW | MEDIUM | AWS budget alerts, cost monitoring |

---

# NEXT STEPS - THIS WEEK

## Week 1 (Starting NOW)

### **Day 1 (Today): Start Optimistic Locking Implementation**

**Task**: Implement ETag-based optimistic locking for inventory balance updates

**Files to Modify**:
- `lambda/inventory_manage/lambda_function.py:713` (update_inventory_balance)
- `lambda/inventory_manage/lambda_function.py:665` (get_inventory_balance)

**Deliverable**: Updated `update_inventory_balance()` with optimistic locking + retry logic

**Testing**: Write unit test for concurrent updates

---

### **Day 2-3: Continue Optimistic Locking**

- Apply to all inventory operations (receipt, issue, adjustment, transfer)
- Test concurrent scenarios
- Document changes

---

### **Day 4-5: Idempotency Implementation**

- Create idempotency wrapper
- Apply to all write operations
- Test duplicate request handling

---

**Are you ready to start? Which task should I begin with?**

1. **Start Day 1: Implement optimistic locking** (I'll write the code now)
2. **Review the full plan first** (any questions or changes?)
3. **Adjust the plan** (want to change priorities or timeline?)

Let me know and I'll get started immediately! 🚀
