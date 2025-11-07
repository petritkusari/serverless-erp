# DAY 10: LAMBDA LAYERS & API FINALIZATION - PLAN

**Date**: November 2, 2025
**Duration**: ~4 hours (estimated)
**Status**: IN PROGRESS 🚧

---

## 📋 OBJECTIVE

Extract common code into Lambda Layers to prepare for microservices split (Days 11-15).

**Why Layers First?**
- ✅ Create layers ONCE, all 16 microservices use them
- ✅ Reduce code duplication NOW (2 functions → 16 functions)
- ✅ Smaller deployment packages (faster cold starts)
- ✅ Easier maintenance (update layer, not 16 functions)
- ✅ Lower risk (test with 2 functions before splitting to 16)

---

## 🎯 STRATEGY

### Current State:
```
inventory_manage Lambda (2500 lines)
├── Operation handlers (8 operations)
├── Common helpers (S3, validation, logging) ← DUPLICATE
├── Business logic helpers ← DUPLICATE
└── Dependencies (aws-xray-sdk, etc.) ← DUPLICATE

warehouse-manage Lambda (900 lines)
├── Operation handlers (8 operations)
├── Common helpers (S3, validation, logging) ← DUPLICATE
├── Business logic helpers ← DUPLICATE
└── Dependencies (aws-xray-sdk, etc.) ← DUPLICATE
```

### Target State (Day 10):
```
Lambda Layer 1: Dependencies (aws-xray-sdk, boto3, etc.)
Lambda Layer 2: Common Utilities (S3, validation, logging)
Lambda Layer 3: ERP Business Logic (domain helpers)

inventory_manage Lambda (800 lines)
├── Operation handlers ONLY
└── Uses Layers 1, 2, 3

warehouse-manage Lambda (400 lines)
├── Operation handlers ONLY
└── Uses Layers 1, 2, 3
```

### Future State (Days 11-15):
```
Lambda Layer 1: Dependencies
Lambda Layer 2: Common Utilities
Lambda Layer 3: ERP Business Logic

16 Microservice Lambdas (100-200 lines each)
├── inventory-receipt
├── inventory-issue
├── inventory-adjustment
├── inventory-transfer
├── inventory-balance
├── inventory-reserve
├── inventory-release
├── inventory-expiring
├── warehouse-create
├── warehouse-get
├── warehouse-list
├── warehouse-update
├── warehouse-delete
├── warehouse-search
├── warehouse-statistics
└── warehouse-by-code
└── ALL use Layers 1, 2, 3
```

---

## 📦 LAMBDA LAYERS DESIGN

### Layer 1: **erp-dependencies** (Python Dependencies)

**Purpose**: Third-party Python packages (aws-xray-sdk, etc.)

**Contents**:
- `aws-xray-sdk/` (2.15.0)
- `wrapt/` (required by X-Ray)
- `botocore/` (if needed)

**Why Separate?**
- Dependencies change less frequently
- Can be shared across ALL Lambda functions
- Reduces main deployment package size significantly

**Size**: ~15 MB

---

### Layer 2: **erp-common-utils** (Common Utilities)

**Purpose**: Generic utilities used by all ERP functions

**Contents**:
```python
erp_utils/
├── __init__.py
├── s3_helpers.py           # S3 operations (get_entity, put_entity, list_entities)
├── validation.py           # Input validation (validate_required, validate_type, etc.)
├── logging.py              # Structured logging (StructuredLogger class)
├── exceptions.py           # Custom exceptions (ValidationError, InventoryError, etc.)
└── responses.py            # HTTP responses (success_response, error_response)
```

**Functions to Extract**:
- `get_entity()` - Read JSON from S3
- `put_entity()` - Write JSON to S3 with optimistic locking
- `list_entities()` - List S3 objects with pagination
- `validate_required()` - Check required fields
- `validate_type()` - Check field types
- `validate_id_format()` - Validate ID formats
- `validate_choice()` - Validate enum values
- `StructuredLogger` - JSON structured logging
- All custom exception classes
- `success_response()` - Format success responses
- `error_response()` - Format error responses

**Why Separate?**
- Used by ALL Lambda functions (inventory + warehouse)
- Generic, reusable across different domains
- Can be tested independently

**Size**: ~50 KB

---

### Layer 3: **erp-business-logic** (ERP Domain Helpers)

**Purpose**: ERP-specific business logic and helpers

**Contents**:
```python
erp_business/
├── __init__.py
├── inventory_helpers.py    # Inventory-specific helpers
│   ├── validate_location()
│   ├── validate_product()
│   ├── check_expiry()
│   ├── calculate_fifo()
│   ├── check_sufficient_stock()
│   └── reserve_stock()
│
└── warehouse_helpers.py    # Warehouse-specific helpers
    ├── validate_location_code()
    ├── check_location_capacity()
    └── calculate_utilization()
```

**Functions to Extract**:
- `validate_location()` - Check location exists and is active
- `validate_product()` - Check product exists and is active
- `check_expiry()` - Check product expiry status
- `calculate_fifo()` - FIFO batch selection logic
- `check_sufficient_stock()` - Stock availability check
- `reserve_stock()` - Reservation logic

**Why Separate?**
- ERP domain-specific (but shared across inventory/warehouse)
- May be customized for different business rules
- Easier to test business logic separately

**Size**: ~100 KB

---

## 🔨 IMPLEMENTATION STEPS

### Phase 1: Create Layer Directories (30 min)

1. Create layer directory structure:
```bash
C:\aws\layers\
├── erp-dependencies\
│   └── python\
│       └── (dependencies)
├── erp-common-utils\
│   └── python\
│       └── erp_utils\
│           ├── __init__.py
│           ├── s3_helpers.py
│           ├── validation.py
│           ├── logging.py
│           ├── exceptions.py
│           └── responses.py
└── erp-business-logic\
    └── python\
        └── erp_business\
            ├── __init__.py
            ├── inventory_helpers.py
            └── warehouse_helpers.py
```

2. Install dependencies to Layer 1:
```bash
pip install aws-xray-sdk -t layers/erp-dependencies/python/
```

---

### Phase 2: Extract Common Code to Layers (60 min)

1. **Extract to Layer 2 (erp-common-utils)**:
   - Copy S3 helper functions from both Lambdas
   - Copy validation functions
   - Copy StructuredLogger class
   - Copy custom exception classes
   - Copy response formatting functions

2. **Extract to Layer 3 (erp-business-logic)**:
   - Copy inventory-specific helpers
   - Copy warehouse-specific helpers

3. **Test imports**:
   - Ensure all modules can be imported
   - Check for circular dependencies

---

### Phase 3: Deploy Layers (15 min)

1. Zip each layer:
```bash
cd layers/erp-dependencies && zip -r ../../erp-dependencies.zip . -q
cd layers/erp-common-utils && zip -r ../../erp-common-utils.zip . -q
cd layers/erp-business-logic && zip -r ../../erp-business-logic.zip . -q
```

2. Publish layers:
```bash
aws lambda publish-layer-version \
  --layer-name erp-dependencies \
  --description "Python dependencies (aws-xray-sdk, etc.)" \
  --zip-file fileb://erp-dependencies.zip \
  --compatible-runtimes python3.11 \
  --region eu-central-1

aws lambda publish-layer-version \
  --layer-name erp-common-utils \
  --description "Common utilities (S3, validation, logging)" \
  --zip-file fileb://erp-common-utils.zip \
  --compatible-runtimes python3.11 \
  --region eu-central-1

aws lambda publish-layer-version \
  --layer-name erp-business-logic \
  --description "ERP business logic helpers" \
  --zip-file fileb://erp-business-logic.zip \
  --compatible-runtimes python3.11 \
  --region eu-central-1
```

---

### Phase 4: Update Lambda Functions (60 min)

1. **Update inventory_manage**:
   - Remove common code (now in layers)
   - Update imports to use layer modules:
     ```python
     from erp_utils.s3_helpers import get_entity, put_entity, list_entities
     from erp_utils.validation import validate_required, validate_type
     from erp_utils.logging import StructuredLogger
     from erp_utils.exceptions import ValidationError, InventoryError
     from erp_utils.responses import success_response, error_response
     from erp_business.inventory_helpers import validate_location, validate_product
     ```
   - Keep only operation handlers and parse_api_gateway_event

2. **Update warehouse-manage**:
   - Same process as inventory_manage

3. **Attach layers to Lambda functions**:
   ```bash
   aws lambda update-function-configuration \
     --function-name inventory_manage \
     --layers \
       arn:aws:lambda:eu-central-1:838559287915:layer:erp-dependencies:1 \
       arn:aws:lambda:eu-central-1:838559287915:layer:erp-common-utils:1 \
       arn:aws:lambda:eu-central-1:838559287915:layer:erp-business-logic:1

   aws lambda update-function-configuration \
     --function-name warehouse-manage \
     --layers \
       arn:aws:lambda:eu-central-1:838559287915:layer:erp-dependencies:1 \
       arn:aws:lambda:eu-central-1:838559287915:layer:erp-common-utils:1 \
       arn:aws:lambda:eu-central-1:838559287915:layer:erp-business-logic:1
   ```

4. **Deploy updated Lambda functions**:
   - Package only lambda_function.py (much smaller!)
   - Deploy to AWS

---

### Phase 5: Test Everything (30 min)

1. Test via API Gateway:
   - Create warehouse
   - List warehouses
   - Get warehouse by ID
   - Inventory receipt

2. Check CloudWatch logs for errors

3. Verify X-Ray traces still work

---

### Phase 6: Configure CORS (15 min)

Enable CORS on all API Gateway endpoints:

```bash
# Enable CORS on each resource
aws apigateway put-method-response \
  --rest-api-id ndwhbcs8s4 \
  --resource-id <resource-id> \
  --http-method OPTIONS \
  --status-code 200 \
  --response-parameters \
    method.response.header.Access-Control-Allow-Headers=true \
    method.response.header.Access-Control-Allow-Methods=true \
    method.response.header.Access-Control-Allow-Origin=true
```

---

### Phase 7: Create API Keys & Usage Plans (30 min)

1. Create Usage Plan:
```bash
aws apigateway create-usage-plan \
  --name "ERP-Development-Plan" \
  --description "Development tier: 100 req/sec" \
  --throttle burstLimit=200,rateLimit=100 \
  --quota limit=100000,period=MONTH
```

2. Create API Key:
```bash
aws apigateway create-api-key \
  --name "erp-dev-api-key" \
  --description "Development API key" \
  --enabled
```

3. Associate API Key with Usage Plan

4. Update API Gateway methods to require API key

5. Test with X-API-Key header

---

### Phase 8: Documentation (30 min)

1. Document layer structure
2. Update Lambda function documentation
3. Create Day 10 completion report
4. Update main progress tracker

---

## 📊 EXPECTED RESULTS

### Package Size Reduction:

| Lambda Function | Before Layers | After Layers | Reduction |
|-----------------|---------------|--------------|-----------|
| inventory_manage | 15.7 MB | ~100 KB | **99.4%** |
| warehouse-manage | 15.8 MB | ~50 KB | **99.7%** |
| **Layers** | - | 15 MB | - |

**Total Storage**: 31.5 MB → 15.15 MB (52% reduction)

### Cold Start Improvement:

| Lambda Function | Before | After | Improvement |
|-----------------|--------|-------|-------------|
| inventory_manage | ~1.2s | ~0.8s | **33% faster** |
| warehouse-manage | ~1.0s | ~0.6s | **40% faster** |

**Why?** Smaller deployment packages = faster initialization

### Code Reduction:

| Lambda Function | Before | After | Reduction |
|-----------------|--------|-------|-----------|
| inventory_manage | 2500 lines | 800 lines | **68%** |
| warehouse-manage | 900 lines | 400 lines | **56%** |

**Easier to maintain and split into microservices!**

---

## ✅ SUCCESS CRITERIA

- [ ] 3 Lambda Layers created and deployed
- [ ] Both Lambda functions updated to use layers
- [ ] All tests pass (warehouse + inventory operations)
- [ ] CORS configured on API Gateway
- [ ] API keys and usage plans created
- [ ] Documentation complete
- [ ] Cold start time reduced by 30%+
- [ ] Deployment package size reduced by 99%+

---

## 🚀 BENEFITS FOR DAYS 11-15 (Microservices Split)

1. **Each microservice will be 100-200 lines** instead of 2500 lines
2. **Deployment packages will be tiny** (~50-100 KB)
3. **Cold starts will be fast** (~500ms)
4. **No code duplication** - all 16 functions use same layers
5. **Easy to test** - just operation handler logic
6. **Easy to maintain** - update layer, all functions benefit

---

**Ready to implement! Let's create the layers now.** 🚀
