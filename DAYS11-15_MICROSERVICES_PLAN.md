# DAYS 11-15: MICROSERVICES SPLIT - PLAN

**Date**: November 2, 2025
**Duration**: ~20 hours (5 days × 4 hours)
**Status**: PLANNING 📋

---

## 🎯 OBJECTIVE

Split 2 monolithic Lambda functions into 16 dedicated microservice Lambdas, each handling a single operation.

**Why?**
- ✅ Better scalability (each function scales independently)
- ✅ Faster deployments (update one function, not the whole monolith)
- ✅ Easier debugging (smaller, focused functions)
- ✅ Better monitoring (metrics per operation)
- ✅ Lower cold starts (smaller packages = faster initialization)

---

## 📊 CURRENT STATE

### Monolithic Architecture:
```
inventory_manage (15.7 MB, 2500 lines)
├── handle_receipt()
├── handle_issue()
├── handle_adjustment()
├── handle_transfer()
├── handle_get_balance()
├── handle_reserve()
├── handle_release_reservation()
└── handle_get_expiring()

warehouse-manage (3.5 KB with layers, 350 lines)
├── handle_create()
├── handle_get()
├── handle_get_by_code()
├── handle_list()
├── handle_search()
├── handle_update()
├── handle_delete()
└── handle_statistics()
```

**Issues:**
- One function failure = all operations down
- Can't scale individual operations
- Large deployment packages (inventory_manage)
- Complex to maintain

---

## 🎯 TARGET STATE

### Microservices Architecture:
```
16 Independent Lambda Functions (3-5 KB each)

INVENTORY MICROSERVICES (8):
├── inventory-receipt           → POST /inventory/{location_id}/receipt
├── inventory-issue            → POST /inventory/{location_id}/issue
├── inventory-adjustment       → POST /inventory/{location_id}/adjustment
├── inventory-transfer         → POST /inventory/transfer
├── inventory-balance          → GET /inventory/{location_id}/{product_id}/balance
├── inventory-reserve          → POST /inventory/{location_id}/reserve
├── inventory-release          → POST /inventory/{location_id}/release-reservation
└── inventory-expiring         → GET /inventory/expiring

WAREHOUSE MICROSERVICES (8):
├── warehouse-create           → POST /warehouses
├── warehouse-get              → GET /warehouses/{location_id}
├── warehouse-get-by-code      → GET /warehouses/code/{location_code}
├── warehouse-list             → GET /warehouses
├── warehouse-search           → GET /warehouses/search
├── warehouse-update           → PUT /warehouses/{location_id}
├── warehouse-delete           → DELETE /warehouses/{location_id}
└── warehouse-statistics       → GET /warehouses/statistics
```

**Benefits:**
- Each function = 3-5 KB (100-200 lines)
- Independent scaling
- Independent deployments
- Isolated failures
- Clear ownership

---

## 🗓️ IMPLEMENTATION SCHEDULE

### Day 11 (4 hours): Foundation
1. **Migrate inventory_manage to layers** (1h)
   - Create simplified version using layers
   - Attach 3 layers (dependencies, common-utils, business-logic)
   - Deploy and test

2. **Extract first 2 microservices** (3h)
   - inventory-receipt (from inventory_manage)
   - warehouse-create (already done, just need dedicated function)

**Goal**: Prove the microservices pattern works end-to-end

---

### Day 12 (4 hours): Inventory Module Split
1. **Extract remaining inventory microservices** (3h)
   - inventory-issue
   - inventory-adjustment
   - inventory-transfer
   - inventory-balance
   - inventory-reserve
   - inventory-release

2. **Test inventory microservices** (1h)
   - Test each function individually
   - Verify API Gateway integration

**Goal**: Complete inventory module split

---

### Day 13 (4 hours): Warehouse Module Split
1. **Extract remaining warehouse microservices** (3h)
   - warehouse-get
   - warehouse-get-by-code
   - warehouse-list
   - warehouse-search
   - warehouse-update
   - warehouse-delete
   - warehouse-statistics

2. **Test warehouse microservices** (1h)

**Goal**: Complete warehouse module split

---

### Day 14 (4 hours): API Gateway & Integration
1. **Update all API Gateway integrations** (2h)
   - Point each endpoint to dedicated Lambda
   - Update method integrations
   - Deploy API Gateway

2. **End-to-end testing** (2h)
   - Test all 16 endpoints with API key
   - Verify CORS, rate limiting
   - Check CloudWatch logs

**Goal**: Full API Gateway integration

---

### Day 15 (4 hours): Optimization & Documentation
1. **Performance optimization** (2h)
   - Review CloudWatch metrics
   - Optimize slow functions
   - Adjust Lambda memory/timeout

2. **Complete documentation** (2h)
   - Document all 16 microservices
   - Update API documentation
   - Create deployment guide

**Goal**: Production-ready microservices

---

## 🏗️ MICROSERVICE TEMPLATE

Each microservice follows this pattern:

```python
"""
Microservice: inventory-receipt
Purpose: Handle inventory receipt operations
"""

import json
from aws_xray_sdk.core import xray_recorder, patch_all

# Import from layers
from erp_utils.s3_helpers import get_entity, put_entity, get_inventory_balance, put_inventory_balance, put_transaction
from erp_utils.validation import validate_required, validate_type
from erp_utils.exceptions import ValidationError, LocationNotFoundError
from erp_utils.responses import success_response, error_response
from erp_business.inventory_helpers import validate_location, validate_product, check_expiry

patch_all()

def lambda_handler(event, context):
    """Handle inventory receipt operation"""

    # Parse API Gateway event
    if 'httpMethod' in event:
        body = json.loads(event.get('body', '{}'))
        location_id = event['pathParameters']['location_id']
        user_context = body.get('user_context', {})
    else:
        # Direct invocation
        body = event.get('data', {})
        location_id = body.get('location_id')
        user_context = event.get('user_context', {})

    try:
        # Validate input
        validate_required(body, ['product_id', 'quantity'])

        # Business logic
        product_id = body['product_id']
        quantity = body['quantity']

        # Validate location and product
        location = validate_location(location_id)
        product = validate_product(product_id)

        # Process receipt
        # ... (just the receipt logic)

        return success_response({
            'transaction_id': 'txn-123',
            'balance': {...}
        })

    except ValidationError as e:
        return error_response('ValidationError', str(e), 400)
    except Exception as e:
        return error_response('InternalError', str(e), 500)
```

**Key Points:**
- ~100-200 lines (just one operation)
- Uses layers (no dependencies bundled)
- Handles both API Gateway and direct invocation
- Clear error handling

---

## 📦 DEPLOYMENT STRATEGY

### 1. Create Lambda Function
```bash
cd /c/aws/lambda/microservices/inventory-receipt

# Create function file (100-200 lines)
# Just the handler, no dependencies

# Package (tiny!)
python -m zipfile -c function.zip lambda_function.py

# Create Lambda
aws lambda create-function \
  --function-name inventory-receipt \
  --runtime python3.11 \
  --role arn:aws:iam::838559287915:role/erp-inventory-lambda-role \
  --handler lambda_function.lambda_handler \
  --zip-file fileb://function.zip \
  --timeout 30 \
  --memory-size 256 \
  --environment Variables={BUCKET_NAME=erp-serv-acc-dev-europe-frankfurt} \
  --layers \
    arn:aws:lambda:eu-central-1:838559287915:layer:erp-dependencies:1 \
    arn:aws:lambda:eu-central-1:838559287915:layer:erp-common-utils:1 \
    arn:aws:lambda:eu-central-1:838559287915:layer:erp-business-logic:1 \
  --region eu-central-1
```

### 2. Grant API Gateway Permission
```bash
aws lambda add-permission \
  --function-name inventory-receipt \
  --statement-id apigateway-invoke \
  --action lambda:InvokeFunction \
  --principal apigateway.amazonaws.com \
  --source-arn "arn:aws:execute-api:eu-central-1:838559287915:ndwhbcs8s4/*/*/*" \
  --region eu-central-1
```

### 3. Update API Gateway
```bash
# Update method integration to point to new Lambda
aws apigateway update-integration \
  --rest-api-id ndwhbcs8s4 \
  --resource-id 65j364 \
  --http-method POST \
  --patch-operations \
    op=replace,path=/uri,value=arn:aws:apigateway:eu-central-1:lambda:path/2015-03-31/functions/arn:aws:lambda:eu-central-1:838559287915:function:inventory-receipt/invocations \
  --region eu-central-1
```

### 4. Deploy API Gateway
```bash
aws apigateway create-deployment \
  --rest-api-id ndwhbcs8s4 \
  --stage-name prod \
  --description "Updated to inventory-receipt microservice" \
  --region eu-central-1
```

---

## 🎯 SUCCESS CRITERIA

### Day 11:
- [ ] inventory_manage migrated to use layers
- [ ] 2 microservices deployed and tested (inventory-receipt, warehouse-create)
- [ ] API Gateway integration working

### Days 12-13:
- [ ] All 16 microservices deployed
- [ ] Each function 3-5 KB
- [ ] All functions using layers

### Day 14:
- [ ] All API Gateway integrations updated
- [ ] All endpoints tested with API key
- [ ] CloudWatch monitoring working

### Day 15:
- [ ] Performance optimized
- [ ] Complete documentation
- [ ] Production ready

---

## 📊 EXPECTED RESULTS

### Package Sizes:
| Function | Before | After | Reduction |
|----------|--------|-------|-----------|
| inventory_manage | 15.7 MB | 3-5 KB × 8 = 40 KB | 99.97% |
| warehouse-manage | 15.8 MB | 3-5 KB × 8 = 40 KB | 99.97% |
| **Total** | 31.5 MB | 80 KB + layers | 99.7% |

### Cold Start Times:
- Before: ~1.0s (monolith)
- After: ~0.4s (microservice)
- **Improvement: 60% faster**

### Scalability:
- Before: All operations share same concurrency limit
- After: Each operation scales independently
- **Improvement: 16x better isolation**

---

## 🚀 LET'S START!

Ready to begin with Day 11?

**First steps:**
1. Migrate inventory_manage to use layers (like warehouse-manage)
2. Extract inventory-receipt microservice
3. Test end-to-end

**Estimated time**: 4 hours

---

**Project**: Enterprise WMS - Pure S3 Serverless ERP
**Current**: 2 monolithic Lambdas
**Target**: 16 microservice Lambdas
**Ready to start?** Let's do this! 🚀
