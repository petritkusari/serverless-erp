# Remaining 3 Functions: Backend Issues

## Issue: S3 Path Bug in Inventory Microservices

### Problem
All 3 remaining functions fail due to a backend S3 path bug where the organization ID is duplicated.

### Evidence
```bash
# Actual S3 path (WRONG):
inventory/balances/org-c3ba6548/org-c3ba6548/loc-xxx/prd-xxx.json
                              ^^^^^^^^^^^^
                              Duplicate!

# Expected path (CORRECT):
inventory/balances/org-c3ba6548/loc-xxx/prd-xxx.json
```

### Verification
```bash
$ aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/inventory/ --recursive | grep "loc-6c327792cc5e"
2025-11-07 13:45:57  386  inventory/balances/org-c3ba6548/org-c3ba6548/loc-6c327792cc5e/prd-03fb06974dda.json

$ aws lambda invoke --function-name inventory-balance \
  --payload '{"data":{"location_id":"loc-6c327792cc5e","product_id":"prd-03fb06974dda"}}'
Status: 200 OK
Balance: 200 units on hand ✅

$ aws lambda invoke --function-name inventory-issue \
  --payload '{"data":{"location_id":"loc-6c327792cc5e","product_id":"prd-03fb06974dda","quantity":10}}'
Status: 400 Bad Request
Error: "No inventory found" ❌
```

## Functions Affected

### 1. inventory-issue
- **Status**: InsufficientStockError
- **Reason**: Looks for balance at wrong S3 path
- **Fix**: Correct S3 path helper function

### 2. inventory-adjustment
- **Status**: InternalError (500)
- **Reason**: Backend implementation error
- **Fix**: Debug and fix S3 operations

### 3. inventory-transfer
- **Status**: InternalError (500)
- **Reason**: Backend implementation error
- **Fix**: Debug and fix S3 operations

## Root Cause

During the Day 11-12 microservices refactor when splitting the monolithic `inventory_manage` function (15.7 MB) into 8 microservices (18.8 KB total), the S3 path construction function was incorrectly implemented, causing duplicate organization IDs.

## Solution

### Option 1: Fix the Backend Code
Update the S3 path helper in inventory microservices:

```python
# CURRENT (WRONG):
def get_inventory_path(org_id, location_id, product_id):
    return f"inventory/balances/{org_id}/{org_id}/{location_id}/{product_id}.json"
                                         ^^^^^^^^^^
                                         Remove this

# SHOULD BE:
def get_inventory_path(org_id, location_id, product_id):
    return f"inventory/balances/{org_id}/{location_id}/{product_id}.json"
```

### Option 2: Use Existing Correct Path
Since inventory-balance and inventory-receipt can read/write correctly, use their path construction:

```python
from erp_utils.s3_helpers import s3_path

# This apparently works:
key = s3_path(f'inventory/balances/{ORG_ID}', location_id, f"{product_id}.json")
```

## Estimated Fix Time

- **Code changes**: 15-20 minutes
- **Testing**: 10-15 minutes
- **Deployment**: 5 minutes
- **Verification**: 10 minutes
- **Total**: ~40-60 minutes

## Priority

**HIGH** - These are critical inventory operations. The bug prevents:
- Issuing inventory (affects order fulfillment)
- Adjusting inventory (affects stock corrections)
- Transferring inventory (affects warehouse operations)
