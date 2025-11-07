# Full Enterprise Structure Migration - Execution Plan

**Date**: November 2, 2025
**Option**: A - Full Migration
**Timeline**: 3-4 days
**Status**: 🚀 IN PROGRESS

---

## 📋 PHASE 1: PREPARATION & SAFETY (30 minutes)

### Step 1.1: Document Current State ✅
- [x] Audit completed
- [x] Report created: FOLDER_STRUCTURE_AUDIT_REPORT.md
- [x] User approval: Option A selected

### Step 1.2: Create S3 Inventory (for rollback safety)
```bash
# List all S3 objects for reference
aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/ --recursive > s3-inventory-before-migration.txt
```

### Step 1.3: Backup Critical Data (Optional but Recommended)
**Option**: Create S3 versioning OR copy to backup bucket
**Decision**: Skip for now (S3 has soft delete, we can recover)

---

## 📋 PHASE 2: CLEANUP UNUSED FOLDERS (1 hour)

### Folders to DELETE:

1. **org-c3ba6548/** - LEGACY org-first pattern
   - Contains: old cycle-count-plans, idempotency cache
   - Action: DELETE (data migrated to warehouse/)

2. **indexes/** - Should be nested under entities
   - Action: Check if empty, then DELETE

3. **organization-config/** - Not needed for single-tenant
   - Action: Check if empty, merge to system/config/ if needed, then DELETE

4. **system-config/** - Duplicate of system/config/
   - Action: Merge into system/config/, then DELETE

### Folders to KEEP (will migrate data later):
- accounts/ (will become financial/chart-of-accounts/)
- currencies/ (will become shared/currencies/)
- posting-queue/ (will become system/posting-queue/)
- sequences/ (will become system/sequences/)
- audit-logs/ (will become audit/YYYY/MM/DD/)
- inventory/ (will restructure)
- transactions/ (will become financial/journal-entries/YYYY/MM/DD/)

---

## 📋 PHASE 3: UPDATE ALL LAMBDAS (6-8 hours)

### Step 3.1: Distribute s3_paths.py to ALL Lambda Folders
```bash
# Copy s3_paths.py to all Lambda directories
for dir in lambda/*/; do
  cp lambda/common/s3_paths.py "$dir/"
done
```

### Step 3.2: Update Lambdas by Module

#### Financial Module (~15 Lambdas)
**Path Changes**:
- `accounts/{org_id}/` → `financial/chart-of-accounts/`
- `transactions/journal-entries/` → `financial/journal-entries/YYYY/MM/DD/`
- `invoices/` → `financial/invoices/YYYY/MM/`
- `bills/` → `financial/bills/YYYY/MM/`

**Lambdas to Update**:
1. account_create
2. account_list
3. account_update
4. bill_create
5. bill_create_multicurrency
6. invoice_create
7. journal_entry_create
8. journal_entry_reverse
9. payment_create
10. (+ others)

**Update Pattern**:
```python
# OLD:
account_path = f"accounts/{org_id}/{account_id}.json"

# NEW:
from s3_paths import get_account_path
account_path = get_account_path(account_id)
```

#### Inventory Module (~10 Lambdas)
**Path Changes**:
- `inventory/balances/org-{org_id}/` → `inventory/balances/current/`
- (Add date partitioning for transactions)

**Lambdas to Update**:
1. inventory_manage
2. inventory_balance
3. goods_receipt_create
4. goods_issue_create
5. inventory_adjustment
6. inventory_transfer
7. (+ others)

#### Currency Module (~8 Lambdas)
**Path Changes**:
- `currencies/` → `shared/currencies/`
- `exchange-rates/` → `shared/exchange-rates/YYYY/MM/DD/`

**Lambdas to Update**:
1. currency_manage
2. currency_list
3. currency_get
4. exchange_rate_manage
5. (+ others)

#### System Module (~10 Lambdas)
**Path Changes**:
- `sequences/` → `system/sequences/`
- `idempotency-cache/` → `system/idempotency-cache/`
- `posting-queue/` → `system/posting-queue/`

**Lambdas to Update**:
1. posting_queue_process
2. posting_queue_retry
3. (+ all Lambdas using sequences and idempotency)

#### Master Data Module (~10 Lambdas)
**Path Changes**:
- `master-data/products/` → (KEEP AS-IS) ✅
- Add proper index structure

**Lambdas to Update**:
1. create_product
2. create_party
3. customer_create
4. vendor_create
5. (+ others)

#### Warehouse Module (~8 Lambdas)
**Status**: ✅ DONE (microservices already compliant)

#### Other Modules (~15 Lambdas)
**Lambdas to Update**:
1. create_organization
2. get_organization
3. bank_account_create
4. bank_statement_import
5. (+ others)

---

## 📋 PHASE 4: MIGRATE S3 DATA (2-3 hours)

### Step 4.1: System Folders (CRITICAL - affects all Lambdas)

**sequences/ → system/sequences/**
```bash
aws s3 cp s3://bucket/sequences/ s3://bucket/system/sequences/ --recursive
# Verify
# Delete old
```

**idempotency-cache/ → system/idempotency-cache/**
```bash
aws s3 cp s3://bucket/idempotency-cache/ s3://bucket/system/idempotency-cache/ --recursive
```

**posting-queue/ → system/posting-queue/**
```bash
aws s3 cp s3://bucket/posting-queue/ s3://bucket/system/posting-queue/ --recursive
```

### Step 4.2: Shared Data

**currencies/ → shared/currencies/**
```bash
aws s3 cp s3://bucket/currencies/ s3://bucket/shared/currencies/ --recursive
```

**industry-templates/ → shared/industry-templates/**
```bash
aws s3 cp s3://bucket/industry-templates/ s3://bucket/shared/industry-templates/ --recursive
```

### Step 4.3: Financial Data (with date partitioning)

**accounts/ → financial/chart-of-accounts/**
- Need to flatten org-id structure
- Script required

**transactions/ → financial/journal-entries/YYYY/MM/DD/**
- Need to add date partitioning
- Script required

### Step 4.4: Inventory Data

**inventory/balances/org-{org_id}/ → inventory/balances/current/**
- Need to flatten org-id structure
- Script required

---

## 📋 PHASE 5: REDEPLOY ALL LAMBDAS (2-3 hours)

### Strategy: Batch Deployment

**Batch 1: System Lambdas** (must go first)
- All Lambdas using sequences, idempotency, posting-queue
- Deploy and verify before continuing

**Batch 2: Financial Lambdas**
- All financial module Lambdas
- Test critical workflows

**Batch 3: Inventory Lambdas**
- All inventory module Lambdas
- Test critical workflows

**Batch 4: Master Data Lambdas**
- All master data Lambdas
- Test critical workflows

**Batch 5: Remaining Lambdas**
- Currency, warehouse, other modules

### Deployment Command Pattern:
```bash
cd lambda/{function_name}
python -m zipfile -c function.zip lambda_function.py s3_paths.py
aws lambda update-function-code --function-name {function_name} --zip-file fileb://function.zip --region eu-central-1
```

---

## 📋 PHASE 6: VERIFICATION & TESTING (2-3 hours)

### Step 6.1: Smoke Tests
- Test 1 Lambda from each module
- Verify S3 paths are correct
- Check CloudWatch logs for errors

### Step 6.2: Critical Workflow Tests
- Create journal entry (financial)
- Create inventory transaction (inventory)
- Create product (master data)
- Process posting queue (system)

### Step 6.3: Monitor CloudWatch
- Check error alarms
- Monitor duration metrics
- Verify no throttling

### Step 6.4: Delete OLD Folders (after verification)
```bash
# Only after 100% verification
aws s3 rm s3://bucket/org-c3ba6548/ --recursive
aws s3 rm s3://bucket/accounts/ --recursive  # After data migrated
aws s3 rm s3://bucket/currencies/ --recursive  # After data migrated
# (etc. for all migrated folders)
```

---

## 📋 PHASE 7: DOCUMENTATION UPDATE (1 hour)

### Update These Files:
1. START_HERE.md - Update structure section ✅ (partially done)
2. All design documents - Update path examples
3. Create MIGRATION_COMPLETE.md - Document what was done

---

## 🚨 ROLLBACK PLAN

### If Migration Fails:

**Option 1: Revert Lambda Code**
- Keep old Lambda versions
- Use AWS Lambda version rollback

**Option 2: Restore S3 Data**
- Old folders still exist until Phase 6.4
- Simply redeploy old Lambda code

**Option 3: S3 Versioning**
- Enable if not already on
- Can restore deleted objects

---

## ✅ SUCCESS CRITERIA

Migration is complete when:
- [  ] All 77 Lambdas use s3_paths.py
- [  ] All S3 data in new structure
- [  ] Old folders deleted
- [  ] All smoke tests pass
- [  ] No CloudWatch errors
- [  ] Documentation updated
- [  ] Health Score: 95+/100

---

## 📊 TIME ESTIMATE

| Phase | Time | Status |
|-------|------|--------|
| Phase 1: Preparation | 30 min | ⏳ STARTING |
| Phase 2: Cleanup | 1 hour | PENDING |
| Phase 3: Update Lambdas | 6-8 hours | PENDING |
| Phase 4: Migrate Data | 2-3 hours | PENDING |
| Phase 5: Redeploy | 2-3 hours | PENDING |
| Phase 6: Verify | 2-3 hours | PENDING |
| Phase 7: Docs | 1 hour | PENDING |
| **TOTAL** | **15-20 hours** | **~3 days** |

---

## 🎯 STARTING NOW

Let's begin with Phase 1 & 2: Cleanup
