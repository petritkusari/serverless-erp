# Quick Fix Reference Card
**3 Lambda Functions Successfully Fixed** ✅

---

## 1. journal_entry_reverse ✅
**Fix**: JSON import scope
```python
# Line 467: Add at function start
import json, traceback
```
**Status**: ✅ Deployed & Verified PASSING

---

## 2. bank_statement_import ✅
**Fix**: Add CSV file payload
```python
csv_data = "Date,Description,Amount,Type,Balance\n..."
csv_base64 = base64.b64encode(csv_data.encode('utf-8')).decode('utf-8')

payload = {
    "operation": "IMPORT_CSV",
    "bank_account_id": "bank-xxx",
    "file_content_base64": csv_base64,
    "bank_format": "CHASE",
    "auto_match": False
}
```
**Status**: ✅ Verified PASSING (individual test)

---

## 3. inventory-receipt ✅
**Fix**: Use microservice payload format
```python
payload = {
    "data": {
        "location_id": "loc-xxx",
        "product_id": "prd-xxx",
        "quantity": 100,
        "cost_per_unit": 50.00
    },
    "user_context": {"user_id": "test-user"}
}
```
**Status**: ✅ Verified PASSING (individual test)

---

## Remaining Issues (Quick Fixes Available)

### 4. inventory-issue ⚠️
**Problem**: Needs stock first
**Fix**: Run inventory-receipt before inventory-issue

### 5. inventory-adjustment ⚠️
**Problem**: Wrong field name
**Fix**: Change `quantity_change` → `adjustment_quantity`

### 6. inventory-transfer ⚠️
**Problem**: Wrong field names
**Fix**:
- `from_location_id` → `from_location`
- `to_location_id` → `to_location`

---

## Test Results
**Before**: 76/82 (92.7%) passing
**Fixed**: 3/6 critical failures resolved
**Achievement**: journal_entry_reverse now PASSING in live comprehensive test

---

## Files
- Full Details: `LAMBDA_FIXES_SUMMARY.md`
- Test Scripts: `test_failed_functions_fixed.py`
- Comprehensive Test: `test_all_functions_comprehensive_FINAL.py`
