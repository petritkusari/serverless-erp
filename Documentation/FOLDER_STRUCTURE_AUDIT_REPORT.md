# S3 Folder Structure Audit Report

**Date**: November 2, 2025
**Purpose**: Comprehensive audit of S3 folder structure and Lambda compliance
**Status**: 🔴 CRITICAL - Most Lambdas NOT using enterprise structure

---

## 🔴 EXECUTIVE SUMMARY

### Current Status:
- **Total Lambda Functions**: 77 deployed
- **Using NEW Enterprise Structure**: 2 (2.6%)  ✅ cycle_count_plan_create, cycle_count_sheet_generate
- **Using OLD Hardcoded Paths**: ~75 (97.4%) 🔴
- **S3 Root Folders**: 17 folders (mix of old and new)

### Critical Issues:
1. **97.4% of Lambdas still use hardcoded paths** - not using s3_paths.py helper
2. **Multiple conflicting folder structures** exist simultaneously
3. **Duplicate data** in old and new locations
4. **No consistent pattern** across the codebase

---

## 📁 CURRENT S3 FOLDER STRUCTURE ANALYSIS

### ✅ NEW Enterprise Structure (CORRECT - Following Best Practices)
```
warehouse/                           # ✅ NEW - Entity-first, date-partitioned
├── cycle-counting/
│   ├── plans/{plan_id}.json
│   ├── plans/index.json
│   ├── count-sheets/{sheet_id}.json
│   └── count-sheets/index/
│       ├── by-status/{status}/
│       ├── by-plan/{plan_id}/
│       └── by-user/{user_id}/
```
**Used by**: 2 Lambdas (cycle_count_plan_create, cycle_count_sheet_generate)
**Status**: ✅ CORRECT - This is the target structure

---

### 🟡 CURRENT/LEGACY Folders (MIXED - Some OK, Some Need Migration)

#### 1. **currencies/**
- **Current Path**: `currencies/{currency_code}.json`
- **Target Path**: `shared/currencies/{currency_code}.json`
- **Status**: 🟡 NEEDS MIGRATION
- **Used by**: currency_manage, currency_list, currency_get, etc.
- **Action**: MOVE to shared/

#### 2. **accounts/**
- **Current Path**: `accounts/org-{org_id}/{account_id}.json`
- **Target Path**: `financial/chart-of-accounts/{account_id}.json`
- **Status**: 🔴 WRONG PATTERN (org-first instead of entity-first)
- **Used by**: account_create, account_list, account_update, etc.
- **Action**: MIGRATE to financial/

#### 3. **posting-queue/**
- **Current Path**: `posting-queue/{status}/{entry_id}.json`
- **Target Path**: `system/posting-queue/{status}/{entry_id}.json`
- **Status**: 🟡 NEEDS MIGRATION
- **Used by**: posting_queue_process, posting_queue_retry, etc.
- **Action**: MOVE to system/

#### 4. **sequences/**
- **Current Path**: `sequences/{sequence_name}.json`
- **Target Path**: `system/sequences/{sequence_name}.json`
- **Status**: 🟡 NEEDS MIGRATION
- **Used by**: All Lambdas generating IDs
- **Action**: MOVE to system/

#### 5. **audit-logs/** (root level)
- **Current Path**: `audit-logs/{org_id}/{event}.json`
- **Target Path**: `audit/YYYY/MM/DD/{event_type}/{event_id}.json`
- **Status**: 🔴 WRONG (no date partitioning)
- **Used by**: All Lambdas with audit trails
- **Action**: MIGRATE with date partitioning

#### 6. **inventory/**
- **Current Path**: `inventory/balances/org-{org_id}/{product_id}.json`
- **Target Path**: `inventory/balances/current/{product_id}.json`
- **Status**: 🔴 WRONG PATTERN (org-first)
- **Used by**: inventory_manage, inventory_balance, etc.
- **Action**: MIGRATE to entity-first

#### 7. **master-data/**
- **Current Path**: `master-data/products/{product_id}.json`
- **Target Path**: `master-data/products/{product_id}.json`
- **Status**: ✅ CORRECT
- **Used by**: create_product, get_product, etc.
- **Action**: KEEP AS-IS

#### 8. **transactions/**
- **Current Path**: `transactions/{transaction_type}/{transaction_id}.json`
- **Target Path**: `financial/journal-entries/YYYY/MM/DD/{entry_id}.json`
- **Status**: 🔴 WRONG (no date partitioning, wrong location)
- **Used by**: journal_entry_create, journal_entry_reverse, etc.
- **Action**: MIGRATE with date partitioning

#### 9. **idempotency-cache/** (root level)
- **Current Path**: `idempotency-cache/{operation}/{key}.json`
- **Target Path**: `system/idempotency-cache/{operation}/{key}.json`
- **Status**: 🟡 NEEDS MIGRATION
- **Used by**: Most Lambdas
- **Action**: MOVE to system/

#### 10. **org-c3ba6548/** (LEGACY)
- **Current Path**: `org-c3ba6548/{entity}/...`
- **Target Path**: Various (entity-first)
- **Status**: 🔴 DEPRECATED - org-first pattern
- **Contains**: cycle-count-plans (old), idempotency (old), audit-logs, transactions
- **Action**: DELETE after migration

---

### ❌ FOLDERS TO DELETE (Unused or Deprecated)

#### 1. **indexes/** (root level)
- **Reason**: Should be nested under each entity (e.g., `master-data/products/index/`)
- **Action**: DELETE if empty, otherwise migrate indexes to entity folders

#### 2. **organization-config/**
- **Reason**: Single-tenant architecture doesn't need this
- **Action**: DELETE if empty, otherwise move to `system/config/`

#### 3. **system-config/**
- **Reason**: Duplicate of `system/config/`
- **Action**: MERGE into `system/config/` and DELETE

#### 4. **reports/** (root level)
- **Reason**: Should be date-partitioned: `reports/YYYY/MM/DD/{report_id}.pdf`
- **Action**: MIGRATE to date-partitioned structure

#### 5. **imports/** (root level)
- **Reason**: Should be date-partitioned: `imports/YYYY/MM/DD/{import_id}/`
- **Action**: MIGRATE to date-partitioned structure

#### 6. **industry-templates/**
- **Current Path**: `industry-templates/{template_id}.json`
- **Target Path**: `shared/industry-templates/{template_id}.json`
- **Action**: MOVE to shared/

#### 7. **org-c3ba6548/** (entire folder)
- **Reason**: Old org-first pattern, replaced by entity-first
- **Action**: MIGRATE data, then DELETE

---

## 🎯 TARGET ENTERPRISE STRUCTURE

### Final Structure (All Lambdas Should Use This)
```
s3://erp-serv-acc-dev-europe-frankfurt/

├── warehouse/                       # Warehouse Management
│   ├── cycle-counting/
│   │   ├── plans/
│   │   ├── count-sheets/
│   │   ├── count-results/YYYY/MM/DD/
│   │   └── variance-analysis/YYYY/MM/DD/
│   ├── locations/
│   │   ├── zones/
│   │   └── bins/
│   ├── tasks/
│   └── quality-control/
│
├── financial/                       # Financial Accounting
│   ├── chart-of-accounts/
│   ├── journal-entries/YYYY/MM/DD/
│   ├── account-balances/YYYY/MM/
│   ├── invoices/YYYY/MM/
│   ├── bills/YYYY/MM/
│   └── payments/YYYY/MM/DD/
│
├── inventory/                       # Inventory Management
│   ├── balances/
│   │   ├── current/
│   │   └── snapshots/YYYY/MM/DD/
│   └── transactions/YYYY/MM/DD/
│
├── master-data/                     # Master Data
│   ├── products/
│   │   └── index/
│   ├── parties/
│   │   ├── customers/
│   │   ├── vendors/
│   │   └── employees/
│   └── locations/
│
├── shared/                          # Shared Reference Data
│   ├── currencies/
│   ├── exchange-rates/YYYY/MM/DD/
│   ├── country-data/
│   └── industry-templates/
│
├── system/                          # Platform/System Data
│   ├── config/
│   ├── sequences/
│   ├── idempotency-cache/
│   └── posting-queue/
│       ├── pending/
│       ├── failed/
│       ├── posted/
│       └── retrying/
│
├── audit/                           # Audit Trails
│   └── YYYY/MM/DD/{event_type}/
│
├── reports/                         # Generated Reports
│   └── YYYY/MM/DD/
│
└── imports/                         # Data Imports
    └── YYYY/MM/DD/{import_id}/
```

---

## 📋 LAMBDA MIGRATION STATUS

### ✅ Compliant (2 Lambdas)
- cycle_count_plan_create - Using s3_paths.py ✅
- cycle_count_sheet_generate - Using s3_paths.py ✅

### 🔴 Non-Compliant (~75 Lambdas) - Hardcoded Paths

**Financial Module** (needs migration to `financial/`):
- account_create
- account_list
- account_update
- bill_create
- bill_create_multicurrency
- invoice_create
- journal_entry_create
- journal_entry_reverse
- payment_create

**Inventory Module** (needs migration to `inventory/`):
- inventory_manage
- inventory_balance
- goods_receipt_create
- goods_issue_create
- inventory_adjustment
- inventory_transfer

**Master Data Module** (mostly OK, some need index migration):
- create_product
- create_party
- customer_create
- get_product
- get_party

**Currency Module** (needs migration to `shared/`):
- currency_manage
- currency_list
- currency_get
- exchange_rate_manage

**System Module** (needs migration to `system/`):
- posting_queue_process
- posting_queue_retry
- posting_queue_monitor

**Organization Module** (needs refactoring):
- create_organization
- get_organization

---

## 🚨 CRITICAL RECOMMENDATIONS

### Immediate Actions Required:

1. **DO NOT create any new Lambdas with hardcoded paths**
   - All new Lambdas MUST use s3_paths.py helper library

2. **Migration Priority**:
   - **Phase 1** (CRITICAL): Migrate system folders (sequences, idempotency, posting-queue)
     - These affect ALL Lambdas
   - **Phase 2** (HIGH): Migrate financial module (highest transaction volume)
   - **Phase 3** (MEDIUM): Migrate inventory and master data
   - **Phase 4** (LOW): Migrate legacy org-c3ba6548 data

3. **Folder Cleanup** (can do immediately):
   - Delete empty folders: indexes/, organization-config/
   - Merge system-config/ into system/config/
   - Move industry-templates/ to shared/

4. **Lambda Update Strategy**:
   - **Option A**: Update all 75 Lambdas to include s3_paths.py (2-3 days work)
   - **Option B**: Gradual migration - update as we touch each Lambda
   - **Recommendation**: Option A - Do it once, do it right

---

## 📊 FOLDER STRUCTURE HEALTH SCORE

| Category | Score | Status |
|----------|-------|--------|
| **Structure Consistency** | 15/100 | 🔴 CRITICAL |
| **Lambda Compliance** | 2.6/100 | 🔴 CRITICAL |
| **Date Partitioning** | 5/100 | 🔴 CRITICAL |
| **Entity-First Pattern** | 10/100 | 🔴 CRITICAL |
| **Documentation** | 80/100 | ✅ GOOD |
| **Overall Health** | 22/100 | 🔴 FAILING |

---

## ✅ WHAT IS LARGE-SCALE ENTERPRISE READY?

Your current structure is **NOT** enterprise-ready. Here's why:

### ❌ Current Problems:
1. **No Consistent Pattern**: 17 different folder patterns
2. **No Date Partitioning**: Will be slow with millions of records
3. **Mixed Org-First and Entity-First**: Confusing and error-prone
4. **97% Non-Compliant Lambdas**: Tech debt bomb
5. **No Centralized Path Management**: Every Lambda has hardcoded paths

### ✅ What Enterprise-Ready Looks Like:
1. **Single Path Pattern**: All Lambdas use s3_paths.py
2. **Date Partitioning**: All time-series data partitioned by YYYY/MM/DD
3. **Entity-First**: Logical grouping by business domain
4. **Scalable**: Can handle 10M+ objects per folder
5. **Maintainable**: Change a path in ONE place (s3_paths.py)

---

## 🎯 RECOMMENDED ACTION PLAN

### Decision Required From You:

**OPTION A: Full Migration Now** (Recommended)
- Time: 3-4 days
- Update all 75 Lambdas to use s3_paths.py
- Migrate all S3 data to new structure
- Delete legacy folders
- Result: 100% enterprise-ready

**OPTION B: Incremental Migration**
- Time: Ongoing (weeks/months)
- Update Lambdas as we work on them
- Keep both structures running
- Result: Complexity continues

**OPTION C: Hybrid (Quick Win)**
- Time: 1 day
- Keep existing paths AS-IS for deployed Lambdas
- All NEW Lambdas must use s3_paths.py and new structure
- Gradually migrate old Lambdas over time
- Result: Stop bleeding, gradual improvement

---

## 🔧 NEXT STEPS

If you choose **Option A** (Full Migration):

1. **Day 1**: Update system folders (sequences, idempotency, posting-queue)
   - Copy s3_paths.py to all Lambda folders
   - Update all Lambdas to import from s3_paths
   - Redeploy all Lambdas

2. **Day 2**: Migrate S3 data
   - Run migration scripts to move data to new structure
   - Verify no data loss

3. **Day 3**: Clean up
   - Delete old folders
   - Update all documentation
   - Final testing

4. **Day 4**: Validation
   - Test all critical workflows
   - Monitor CloudWatch for errors
   - Rollback plan ready

---

**Decision Point**: Which option do you want to proceed with?
