# Cycle Counting Module - Design Specification

**Module**: Enterprise WMS - Cycle Counting
**Operations**: 6 microservices
**Enterprise Scale**: 10,000+ users, multi-tenant, high-volume
**Created**: 2025-11-02

---

## Table of Contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Data Models](#data-models)
4. [API Specifications](#api-specifications)
5. [S3 Storage Structure](#s3-storage-structure)
6. [Step Functions Workflows](#step-functions-workflows)
7. [Enterprise Patterns](#enterprise-patterns)
8. [CloudWatch Monitoring](#cloudwatch-monitoring)
9. [Integration Points](#integration-points)
10. [Implementation Plan](#implementation-plan)

---

## Overview

### Purpose

Cycle counting is a continuous inventory auditing process that replaces annual physical inventory counts with frequent, systematic counts of smaller subsets of inventory. This module implements:

- **ABC Analysis**: Count high-value items (A) weekly, medium-value (B) monthly, low-value (C) quarterly
- **Zone-Based Counting**: Organize counts by warehouse zones
- **Blind Counting**: Hide system quantities to ensure accurate physical counts
- **Variance Analysis**: Automatically flag discrepancies for investigation
- **Approval Workflow**: Manager review before inventory adjustments
- **Full Inventory Freeze**: Year-end/period-end complete warehouse lock

### Business Value

- **99%+ Inventory Accuracy**: Continuous auditing vs annual counts
- **Reduced Disruption**: No full warehouse shutdowns
- **Financial Compliance**: SOX-compliant audit trails
- **Real-Time Adjustments**: Immediate variance detection
- **Labor Optimization**: Systematic scheduling vs mass counting events

---

## Architecture

### Microservices Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    CYCLE COUNTING MODULE                     │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  1. cycle_count_plan_create                                  │
│     └─> Create counting schedules (ABC-based)                │
│                                                               │
│  2. cycle_count_sheet_generate                               │
│     └─> Generate count sheets for staff                      │
│                                                               │
│  3. cycle_count_record                                       │
│     └─> Record physical counts (mobile-friendly)             │
│                                                               │
│  4. cycle_count_variance_analyze                             │
│     └─> Compare physical vs system, flag variances           │
│                                                               │
│  5. cycle_count_approve                                      │
│     └─> Manager approval + create adjustment                 │
│                                                               │
│  6. physical_inventory_freeze                                │
│     └─> Full warehouse lock for year-end counts              │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

### Integration Architecture

```
API Gateway
    │
    ├─> cycle_count_plan_create (Lambda)
    │   └─> S3: cycle-count-plans/{plan_id}.json
    │
    ├─> cycle_count_sheet_generate (Lambda)
    │   ├─> Read: S3 plan
    │   ├─> Read: S3 inventory balances
    │   └─> Write: S3 count-sheets/{sheet_id}.json
    │
    ├─> cycle_count_record (Lambda)
    │   ├─> Read: S3 count sheet
    │   └─> Write: S3 count-results/{result_id}.json
    │
    ├─> cycle_count_variance_analyze (Lambda)
    │   ├─> Read: S3 count results
    │   ├─> Read: S3 inventory balances
    │   └─> Write: S3 variance-analysis/{analysis_id}.json
    │
    ├─> cycle_count_approve (Lambda)
    │   └─> Invoke: Step Function (CycleCountApprovalWorkflow)
    │       ├─> Read: S3 variance analysis
    │       ├─> Create: inventory_adjustment (Lambda)
    │       └─> Create: journal_entry (via Step Function)
    │
    └─> physical_inventory_freeze (Lambda)
        └─> Write: S3 freeze-locks/{freeze_id}.json
```

---

## Data Models

### 1. Cycle Count Plan

**Purpose**: Define counting schedule, zones, and ABC classification rules

```json
{
  "plan_id": "ccp-a1b2c3d4e5f6",
  "organization_id": "org-c3ba6548",
  "plan_name": "Q1 2026 Cycle Count Plan",
  "plan_type": "CONTINUOUS",
  "status": "ACTIVE",
  "frequency": "WEEKLY",
  "zones": [
    "zone-picking-a",
    "zone-picking-b",
    "zone-bulk"
  ],
  "abc_classification": {
    "A_items": {
      "frequency": "WEEKLY",
      "value_threshold_min": 10000,
      "description": "High-value items (>$10K annual movement)"
    },
    "B_items": {
      "frequency": "MONTHLY",
      "value_threshold_min": 1000,
      "value_threshold_max": 9999,
      "description": "Medium-value items ($1K-$10K annual movement)"
    },
    "C_items": {
      "frequency": "QUARTERLY",
      "value_threshold_max": 999,
      "description": "Low-value items (<$1K annual movement)"
    }
  },
  "next_count_date": "2026-01-15",
  "created_by": "user-abc123",
  "created_at": "2026-01-01T08:00:00Z",
  "updated_at": "2026-01-01T08:00:00Z"
}
```

**S3 Path**: `organizations/{org_id}/cycle-count-plans/{plan_id}.json`

---

### 2. Count Sheet

**Purpose**: Instructions for warehouse staff on what to count

```json
{
  "count_sheet_id": "ccs-x1y2z3a4b5c6",
  "plan_id": "ccp-a1b2c3d4e5f6",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "zone_id": "zone-picking-a",
  "zone_name": "Picking Zone A",
  "count_date": "2026-01-15",
  "assigned_to": "user-counter01",
  "assigned_to_name": "John Smith",
  "status": "ASSIGNED",
  "blind_count": true,
  "count_type": "CYCLE",
  "items": [
    {
      "line_number": 1,
      "product_id": "prd-abc123",
      "product_code": "WIDGET-001",
      "product_name": "Premium Widget",
      "bin_location": "W01-A01-R02-S01-B05",
      "system_quantity": null,
      "uom": "EA",
      "counted_quantity": null,
      "count_date": null,
      "counter_notes": ""
    },
    {
      "line_number": 2,
      "product_id": "prd-def456",
      "product_code": "GADGET-002",
      "product_name": "Super Gadget",
      "bin_location": "W01-A01-R02-S02-B03",
      "system_quantity": null,
      "uom": "EA",
      "counted_quantity": null,
      "count_date": null,
      "counter_notes": ""
    }
  ],
  "total_items": 2,
  "counted_items": 0,
  "created_at": "2026-01-14T20:00:00Z",
  "assigned_at": "2026-01-15T06:00:00Z",
  "started_at": null,
  "completed_at": null
}
```

**S3 Path**: `organizations/{org_id}/count-sheets/{sheet_id}.json`

---

### 3. Count Result

**Purpose**: Record of physical count performed by warehouse staff

```json
{
  "count_result_id": "ccr-m1n2o3p4q5r6",
  "count_sheet_id": "ccs-x1y2z3a4b5c6",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "zone_id": "zone-picking-a",
  "count_date": "2026-01-15T09:30:00Z",
  "counted_by": "user-counter01",
  "counted_by_name": "John Smith",
  "status": "COMPLETED",
  "items": [
    {
      "line_number": 1,
      "product_id": "prd-abc123",
      "bin_location": "W01-A01-R02-S01-B05",
      "counted_quantity": 98,
      "uom": "EA",
      "counter_notes": "Found 2 units damaged, excluded from count",
      "count_timestamp": "2026-01-15T09:15:00Z"
    },
    {
      "line_number": 2,
      "product_id": "prd-def456",
      "bin_location": "W01-A01-R02-S02-B03",
      "counted_quantity": 150,
      "uom": "EA",
      "counter_notes": "",
      "count_timestamp": "2026-01-15T09:25:00Z"
    }
  ],
  "total_items": 2,
  "counted_items": 2,
  "duration_minutes": 30,
  "created_at": "2026-01-15T09:00:00Z",
  "completed_at": "2026-01-15T09:30:00Z"
}
```

**S3 Path**: `organizations/{org_id}/count-results/{result_id}.json`

---

### 4. Variance Analysis

**Purpose**: Compare physical counts vs system quantities, identify discrepancies

```json
{
  "variance_analysis_id": "cva-s1t2u3v4w5x6",
  "count_result_id": "ccr-m1n2o3p4q5r6",
  "count_sheet_id": "ccs-x1y2z3a4b5c6",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "analysis_date": "2026-01-15T09:35:00Z",
  "status": "PENDING_APPROVAL",
  "analyzed_by": "SYSTEM",
  "variances": [
    {
      "line_number": 1,
      "product_id": "prd-abc123",
      "product_code": "WIDGET-001",
      "bin_location": "W01-A01-R02-S01-B05",
      "system_quantity": 100,
      "counted_quantity": 98,
      "variance": -2,
      "variance_percentage": -2.0,
      "unit_cost": 25.00,
      "currency": "USD",
      "variance_value": -50.00,
      "variance_severity": "LOW",
      "recount_required": false,
      "reason": "Physical count variance within tolerance"
    },
    {
      "line_number": 2,
      "product_id": "prd-def456",
      "product_code": "GADGET-002",
      "bin_location": "W01-A01-R02-S02-B03",
      "system_quantity": 145,
      "counted_quantity": 150,
      "variance": 5,
      "variance_percentage": 3.45,
      "unit_cost": 15.00,
      "currency": "USD",
      "variance_value": 75.00,
      "variance_severity": "LOW",
      "recount_required": false,
      "reason": "Physical count variance within tolerance"
    }
  ],
  "total_variances": 2,
  "total_variance_value": 25.00,
  "recount_items": 0,
  "auto_approve_eligible": true,
  "approval_threshold_exceeded": false,
  "created_at": "2026-01-15T09:35:00Z"
}
```

**S3 Path**: `organizations/{org_id}/variance-analysis/{analysis_id}.json`

**Variance Severity Levels**:
- **LOW**: <5% variance
- **MEDIUM**: 5-10% variance OR value >$100
- **HIGH**: >10% variance OR value >$1000
- **CRITICAL**: >20% variance OR value >$10,000

---

### 5. Inventory Freeze Lock

**Purpose**: Lock entire warehouse during full physical inventory

```json
{
  "freeze_id": "frz-y1z2a3b4c5d6",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "freeze_type": "YEAR_END",
  "status": "ACTIVE",
  "start_date": "2025-12-31T18:00:00Z",
  "end_date": "2026-01-01T06:00:00Z",
  "blocked_operations": [
    "RECEIPT",
    "ISSUE",
    "ADJUSTMENT",
    "TRANSFER"
  ],
  "allowed_operations": [
    "COUNT_RECORD",
    "COUNT_ANALYZE"
  ],
  "created_by": "user-manager01",
  "created_at": "2025-12-31T17:55:00Z",
  "released_by": null,
  "released_at": null,
  "notes": "Year-end 2025 physical inventory freeze"
}
```

**S3 Path**: `organizations/{org_id}/freeze-locks/{freeze_id}.json`
**Index Path**: `organizations/{org_id}/freeze-locks/active.json` (list of active freezes)

---

## API Specifications

### 1. Create Cycle Count Plan

**Endpoint**: `POST /cycle-count/plans`

**Lambda**: `cycle_count_plan_create`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "plan_name": "Q1 2026 Cycle Count Plan",
  "plan_type": "CONTINUOUS",
  "frequency": "WEEKLY",
  "zones": ["zone-picking-a", "zone-picking-b"],
  "abc_classification": {
    "A_items": {
      "frequency": "WEEKLY",
      "value_threshold_min": 10000
    },
    "B_items": {
      "frequency": "MONTHLY",
      "value_threshold_min": 1000,
      "value_threshold_max": 9999
    },
    "C_items": {
      "frequency": "QUARTERLY",
      "value_threshold_max": 999
    }
  },
  "start_date": "2026-01-01",
  "user_context": {
    "user_id": "user-abc123",
    "user_name": "Jane Manager"
  }
}
```

**Response** (201 Created):
```json
{
  "status": "success",
  "data": {
    "plan_id": "ccp-a1b2c3d4e5f6",
    "plan_name": "Q1 2026 Cycle Count Plan",
    "status": "ACTIVE",
    "next_count_date": "2026-01-08",
    "created_at": "2026-01-01T08:00:00Z"
  }
}
```

**Validations**:
- `organization_id`: Required, valid format
- `plan_name`: Required, 3-100 chars
- `plan_type`: Enum [CONTINUOUS, ONE_TIME]
- `frequency`: Enum [DAILY, WEEKLY, MONTHLY, QUARTERLY]
- `zones`: Required, array of valid zone IDs
- `abc_classification`: Required object with A/B/C rules

**Idempotency Key**: `SHA256(org_id + plan_name + start_date)`

---

### 2. Generate Count Sheet

**Endpoint**: `POST /cycle-count/sheets/generate`

**Lambda**: `cycle_count_sheet_generate`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "plan_id": "ccp-a1b2c3d4e5f6",
  "warehouse_id": "loc-warehouse01",
  "zone_id": "zone-picking-a",
  "count_date": "2026-01-15",
  "assigned_to": "user-counter01",
  "blind_count": true,
  "abc_filter": "A",
  "max_items": 50,
  "user_context": {
    "user_id": "user-supervisor01"
  }
}
```

**Response** (201 Created):
```json
{
  "status": "success",
  "data": {
    "count_sheet_id": "ccs-x1y2z3a4b5c6",
    "warehouse_id": "loc-warehouse01",
    "zone_id": "zone-picking-a",
    "assigned_to": "user-counter01",
    "assigned_to_name": "John Smith",
    "total_items": 45,
    "blind_count": true,
    "created_at": "2026-01-14T20:00:00Z"
  }
}
```

**Logic**:
1. Read cycle count plan
2. Query inventory balances for specified zone
3. Filter by ABC classification (if specified)
4. Select items based on:
   - Last count date (oldest first)
   - ABC frequency rules
   - Random sampling for C items
5. Hide system quantities if `blind_count: true`
6. Assign to user

**Validations**:
- `plan_id`: Must exist and be ACTIVE
- `warehouse_id`: Must exist
- `zone_id`: Must belong to warehouse
- `assigned_to`: Must be valid user
- `max_items`: 1-500 items per sheet

**Idempotency Key**: `SHA256(plan_id + zone_id + count_date + assigned_to)`

---

### 3. Record Count

**Endpoint**: `POST /cycle-count/record`

**Lambda**: `cycle_count_record`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "count_sheet_id": "ccs-x1y2z3a4b5c6",
  "items": [
    {
      "line_number": 1,
      "product_id": "prd-abc123",
      "bin_location": "W01-A01-R02-S01-B05",
      "counted_quantity": 98,
      "counter_notes": "Found 2 damaged units"
    },
    {
      "line_number": 2,
      "product_id": "prd-def456",
      "bin_location": "W01-A01-R02-S02-B03",
      "counted_quantity": 150,
      "counter_notes": ""
    }
  ],
  "user_context": {
    "user_id": "user-counter01",
    "user_name": "John Smith"
  }
}
```

**Response** (201 Created):
```json
{
  "status": "success",
  "data": {
    "count_result_id": "ccr-m1n2o3p4q5r6",
    "count_sheet_id": "ccs-x1y2z3a4b5c6",
    "status": "COMPLETED",
    "total_items": 2,
    "counted_items": 2,
    "created_at": "2026-01-15T09:30:00Z"
  }
}
```

**Validations**:
- `count_sheet_id`: Must exist and be ASSIGNED
- `items`: Required array, must match count sheet items
- `counted_quantity`: Required, >= 0
- User must match assigned user OR have supervisor role

**Idempotency Key**: `SHA256(count_sheet_id + user_id + timestamp)`

---

### 4. Analyze Variance

**Endpoint**: `POST /cycle-count/variance/analyze`

**Lambda**: `cycle_count_variance_analyze`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "count_result_id": "ccr-m1n2o3p4q5r6",
  "auto_approve_threshold_pct": 5.0,
  "auto_approve_threshold_value": 1000.00,
  "user_context": {
    "user_id": "user-supervisor01"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "variance_analysis_id": "cva-s1t2u3v4w5x6",
    "count_result_id": "ccr-m1n2o3p4q5r6",
    "status": "PENDING_APPROVAL",
    "total_variances": 2,
    "total_variance_value": 25.00,
    "recount_items": 0,
    "auto_approve_eligible": true,
    "variances": [
      {
        "product_id": "prd-abc123",
        "system_quantity": 100,
        "counted_quantity": 98,
        "variance": -2,
        "variance_percentage": -2.0,
        "variance_value": -50.00,
        "variance_severity": "LOW"
      }
    ],
    "created_at": "2026-01-15T09:35:00Z"
  }
}
```

**Logic**:
1. Read count result
2. For each counted item:
   - Fetch current system quantity from inventory balance
   - Calculate variance = counted - system
   - Calculate variance_percentage = (variance / system) × 100
   - Calculate variance_value = variance × unit_cost
   - Determine severity based on % and value
   - Flag for recount if variance > threshold
3. Determine if auto-approval eligible

**Auto-Approval Rules**:
- All variances must be <5% OR <$1000
- No HIGH or CRITICAL severity variances
- Total absolute variance value < $5000

---

### 5. Approve Count

**Endpoint**: `POST /cycle-count/approve`

**Lambda**: `cycle_count_approve`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "variance_analysis_id": "cva-s1t2u3v4w5x6",
  "approval_action": "APPROVE",
  "approval_notes": "Variances reviewed and approved",
  "create_adjustment": true,
  "user_context": {
    "user_id": "user-manager01",
    "user_name": "Jane Manager"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "variance_analysis_id": "cva-s1t2u3v4w5x6",
    "approval_action": "APPROVE",
    "adjustment_id": "adj-t1u2v3w4x5y6",
    "journal_entry_id": "je-a1b2c3d4e5f6",
    "approved_by": "user-manager01",
    "approved_at": "2026-01-15T10:00:00Z"
  }
}
```

**Approval Actions**:
- **APPROVE**: Create inventory adjustment + GL posting
- **REJECT**: Require recount (generate new count sheet)
- **HOLD**: Pending investigation, no action

**Logic**:
1. Validate user has approval authority
2. If APPROVE:
   - Invoke Step Function: `CycleCountApprovalWorkflow`
   - Step Function calls:
     a. `inventory_adjustment` Lambda (create adjustment)
     b. `journal_entry_create` Lambda (GL posting via workflow)
   - Update variance analysis status: APPROVED
3. If REJECT:
   - Generate new count sheet for recount
   - Update variance analysis status: REJECTED
4. If HOLD:
   - Update variance analysis status: PENDING_INVESTIGATION

**Step Function**: See [Step Functions Workflows](#step-functions-workflows)

---

### 6. Physical Inventory Freeze

**Endpoint**: `POST /cycle-count/freeze`

**Lambda**: `physical_inventory_freeze`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "freeze_type": "YEAR_END",
  "freeze_action": "ACTIVATE",
  "start_date": "2025-12-31T18:00:00Z",
  "end_date": "2026-01-01T06:00:00Z",
  "notes": "Year-end 2025 physical inventory",
  "user_context": {
    "user_id": "user-cfo01",
    "user_name": "CFO"
  }
}
```

**Response** (201 Created):
```json
{
  "status": "success",
  "data": {
    "freeze_id": "frz-y1z2a3b4c5d6",
    "warehouse_id": "loc-warehouse01",
    "status": "ACTIVE",
    "start_date": "2025-12-31T18:00:00Z",
    "end_date": "2026-01-01T06:00:00Z",
    "blocked_operations": ["RECEIPT", "ISSUE", "ADJUSTMENT", "TRANSFER"],
    "created_at": "2025-12-31T17:55:00Z"
  }
}
```

**Freeze Actions**:
- **ACTIVATE**: Enable freeze lock
- **RELEASE**: Disable freeze lock (end freeze)

**Blocked Operations During Freeze**:
- inventory_receipt
- inventory_issue
- inventory_adjustment
- inventory_transfer
- inventory_reserve
- inventory_release

**Allowed Operations During Freeze**:
- cycle_count_record
- cycle_count_variance_analyze
- cycle_count_approve (creates adjustments to be posted after freeze)

**Logic**:
1. Create freeze lock record
2. Write to `active.json` index for fast lookup
3. All inventory Lambdas must check for active freeze before processing
4. Return 423 Locked if operation blocked during freeze

**Authorization**: Requires MANAGER or CFO role

---

## S3 Storage Structure

```
organizations/
└── {organization_id}/
    ├── cycle-count-plans/
    │   ├── {plan_id}.json
    │   └── index.json (list of all plans)
    │
    ├── count-sheets/
    │   ├── {count_sheet_id}.json
    │   ├── by-plan/
    │   │   └── {plan_id}/
    │   │       └── {count_sheet_id}.json (symlink or copy)
    │   ├── by-user/
    │   │   └── {user_id}/
    │   │       └── {count_sheet_id}.json
    │   └── by-status/
    │       ├── ASSIGNED/
    │       ├── IN_PROGRESS/
    │       └── COMPLETED/
    │
    ├── count-results/
    │   ├── {count_result_id}.json
    │   └── by-sheet/
    │       └── {count_sheet_id}/
    │           └── {count_result_id}.json
    │
    ├── variance-analysis/
    │   ├── {variance_analysis_id}.json
    │   └── by-status/
    │       ├── PENDING_APPROVAL/
    │       ├── APPROVED/
    │       ├── REJECTED/
    │       └── PENDING_INVESTIGATION/
    │
    └── freeze-locks/
        ├── {freeze_id}.json
        └── active.json (list of currently active freezes)
```

---

## Step Functions Workflows

### CycleCountApprovalWorkflow

**Purpose**: Orchestrate inventory adjustment creation + GL posting after count approval

**State Machine Definition**:
```json
{
  "Comment": "Cycle Count Approval Workflow with inventory adjustment and GL posting",
  "StartAt": "RecordPendingApproval",
  "States": {
    "RecordPendingApproval": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:record_pending_posting",
      "Comment": "Track approval in posting-queue/pending/",
      "ResultPath": "$.approval_tracking",
      "Retry": [{
        "ErrorEquals": ["States.ALL"],
        "IntervalSeconds": 1,
        "MaxAttempts": 3,
        "BackoffRate": 2
      }],
      "Next": "CreateInventoryAdjustment"
    },
    "CreateInventoryAdjustment": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:inventory_adjustment",
      "Comment": "Create inventory adjustment for count variance",
      "Parameters": {
        "organization_id.$": "$.variance_analysis.organization_id",
        "warehouse_id.$": "$.variance_analysis.warehouse_id",
        "adjustment_type": "CYCLE_COUNT",
        "reference_type": "CYCLE_COUNT",
        "reference_id.$": "$.variance_analysis.variance_analysis_id",
        "items.$": "$.variance_analysis.variances",
        "notes.$": "$.approval_notes",
        "user_context.$": "$.user_context"
      },
      "ResultPath": "$.adjustment_result",
      "Retry": [{
        "ErrorEquals": ["States.ALL"],
        "IntervalSeconds": 2,
        "MaxAttempts": 3,
        "BackoffRate": 2
      }],
      "Catch": [{
        "ErrorEquals": ["States.ALL"],
        "ResultPath": "$.error",
        "Next": "AdjustmentFailed"
      }],
      "Next": "PostJournalEntry"
    },
    "PostJournalEntry": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:journal_entry_create",
      "Comment": "Post GL entry for inventory adjustment",
      "Parameters": {
        "organization_id.$": "$.variance_analysis.organization_id",
        "entry_date.$": "$.variance_analysis.analysis_date",
        "posting_date.$": "$.variance_analysis.analysis_date",
        "period.$": "$.period",
        "source_type": "CYCLE_COUNT",
        "reference.$": "$.adjustment_result.adjustment_id",
        "description": "Cycle count inventory adjustment",
        "currency": "USD",
        "lines.$": "$.gl_lines",
        "user_id.$": "$.user_context.user_id"
      },
      "ResultPath": "$.journal_entry_result",
      "Retry": [{
        "ErrorEquals": ["States.ALL"],
        "IntervalSeconds": 2,
        "MaxAttempts": 3,
        "BackoffRate": 2
      }],
      "Catch": [{
        "ErrorEquals": ["States.ALL"],
        "ResultPath": "$.error",
        "Next": "PostingFailed"
      }],
      "Next": "MarkApproved"
    },
    "MarkApproved": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:mark_posting_success",
      "Comment": "Mark approval as successful",
      "ResultPath": "$.approval_success",
      "Next": "Success"
    },
    "AdjustmentFailed": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:record_posting_failure",
      "Comment": "Record adjustment failure",
      "ResultPath": "$.adjustment_failure",
      "Next": "SendFailureAlert"
    },
    "PostingFailed": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:record_posting_failure",
      "Comment": "Record GL posting failure",
      "ResultPath": "$.posting_failure",
      "Next": "SendFailureAlert"
    },
    "SendFailureAlert": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sns:publish",
      "Parameters": {
        "TopicArn": "arn:aws:sns:eu-central-1:838559287915:posting-failed-critical",
        "Subject": "CRITICAL: Cycle Count Approval Failed",
        "Message": {
          "default": "Cycle count approval failed. Check posting queue for details."
        }
      },
      "ResultPath": "$.alert_result",
      "Next": "FailedButRecorded"
    },
    "FailedButRecorded": {
      "Type": "Succeed",
      "Comment": "Count recorded but approval failed - in failed queue for retry"
    },
    "Success": {
      "Type": "Succeed",
      "Comment": "Cycle count approved and posted to GL successfully"
    }
  }
}
```

---

## Enterprise Patterns

### 1. Idempotency

**Implementation**: SHA256-based idempotency keys stored in S3

**Locations**:
- `organizations/{org_id}/idempotency/{operation}/{idempotency_key}.json`
- TTL: 7 days (auto-cleanup via S3 lifecycle)

**Example** (cycle_count_plan_create):
```python
import hashlib

def generate_idempotency_key(org_id, plan_name, start_date):
    data = f"{org_id}:{plan_name}:{start_date}"
    return hashlib.sha256(data.encode()).hexdigest()

# Check for duplicate
idempotency_key = generate_idempotency_key(org_id, plan_name, start_date)
idempotency_path = f"organizations/{org_id}/idempotency/cycle_count_plan_create/{idempotency_key}.json"

try:
    existing = s3.get_object(Bucket=BUCKET_NAME, Key=idempotency_path)
    # Return existing result (duplicate request)
    return json.loads(existing['Body'].read())
except s3.exceptions.NoSuchKey:
    # New request, continue processing
    pass

# After successful creation, store result
s3.put_object(
    Bucket=BUCKET_NAME,
    Key=idempotency_path,
    Body=json.dumps({'plan_id': plan_id, 'created_at': timestamp}),
    ContentType='application/json'
)
```

---

### 2. Optimistic Locking

**Not Applicable** to most cycle counting operations (read-heavy, no concurrent updates to same record)

**Exception**: `inventory_adjustment` Lambda (called by approval workflow) DOES use optimistic locking

**Reason**: Count sheets and results are single-user operations, no concurrent modification risk

---

### 3. Pagination

**Required for**:
- Listing count sheets (could be 1000+ sheets per month)
- Listing variance analyses

**Example** (list count sheets):
```python
def list_count_sheets(org_id, status=None, limit=100, continuation_token=None):
    """List count sheets with pagination"""
    prefix = f"organizations/{org_id}/count-sheets/"
    if status:
        prefix = f"organizations/{org_id}/count-sheets/by-status/{status}/"

    params = {
        'Bucket': BUCKET_NAME,
        'Prefix': prefix,
        'MaxKeys': limit
    }

    if continuation_token:
        params['ContinuationToken'] = continuation_token

    response = s3.list_objects_v2(**params)

    sheets = []
    for obj in response.get('Contents', []):
        sheet = json.loads(s3.get_object(Bucket=BUCKET_NAME, Key=obj['Key'])['Body'].read())
        sheets.append(sheet)

    return {
        'sheets': sheets,
        'next_token': response.get('NextContinuationToken'),
        'total': len(sheets)
    }
```

---

### 4. Validation

**Input Validation Rules**:

```python
import re
from decimal import Decimal

def validate_plan_id(plan_id):
    if not re.match(r'^ccp-[a-f0-9]{12}$', plan_id):
        raise ValidationError(f"Invalid plan_id format: {plan_id}")
    return plan_id

def validate_count_sheet_id(sheet_id):
    if not re.match(r'^ccs-[a-f0-9]{12}$', sheet_id):
        raise ValidationError(f"Invalid count_sheet_id format: {sheet_id}")
    return sheet_id

def validate_counted_quantity(quantity):
    try:
        qty = Decimal(str(quantity))
    except:
        raise ValidationError(f"Invalid quantity: {quantity}")

    if qty < 0:
        raise ValidationError("Quantity cannot be negative")

    return qty

def validate_variance_threshold(threshold_pct):
    if not 0 <= threshold_pct <= 100:
        raise ValidationError("Threshold percentage must be 0-100")
    return threshold_pct
```

---

### 5. Freeze Lock Checking

**All Inventory Operations Must Check for Active Freeze**

**Implementation**:
```python
def check_freeze_lock(org_id, warehouse_id, operation_type):
    """Check if operation is blocked by active freeze"""
    freeze_index_path = f"organizations/{org_id}/freeze-locks/active.json"

    try:
        freeze_index = json.loads(s3.get_object(Bucket=BUCKET_NAME, Key=freeze_index_path)['Body'].read())
    except s3.exceptions.NoSuchKey:
        # No active freezes
        return None

    for freeze_id in freeze_index.get('active_freezes', []):
        freeze_path = f"organizations/{org_id}/freeze-locks/{freeze_id}.json"
        freeze = json.loads(s3.get_object(Bucket=BUCKET_NAME, Key=freeze_path)['Body'].read())

        if freeze['warehouse_id'] == warehouse_id and freeze['status'] == 'ACTIVE':
            if operation_type in freeze['blocked_operations']:
                return freeze  # Operation blocked

    return None  # No blocking freeze

# Usage in inventory_receipt Lambda
freeze = check_freeze_lock(org_id, location_id, 'RECEIPT')
if freeze:
    return error_response(
        'OperationBlockedError',
        f'Warehouse is frozen until {freeze["end_date"]}. Freeze: {freeze["freeze_id"]}',
        423  # HTTP 423 Locked
    )
```

**Add to Existing Lambdas**:
- inventory_receipt
- inventory_issue
- inventory_adjustment
- inventory_transfer
- inventory_reserve
- inventory_release

---

## CloudWatch Monitoring

### Alarms for Each Lambda

**Error Alarms**:
```bash
aws cloudwatch put-metric-alarm \
  --alarm-name cycle_count_plan_create-errors \
  --alarm-description "Cycle count plan creation errors" \
  --metric-name Errors \
  --namespace AWS/Lambda \
  --statistic Sum \
  --period 300 \
  --threshold 5 \
  --comparison-operator GreaterThanThreshold \
  --dimensions Name=FunctionName,Value=cycle_count_plan_create \
  --evaluation-periods 1 \
  --treat-missing-data notBreaching
```

**Duration Alarms** (p99 latency):
```bash
aws cloudwatch put-metric-alarm \
  --alarm-name cycle_count_sheet_generate-duration \
  --alarm-description "Count sheet generation slow" \
  --metric-name Duration \
  --namespace AWS/Lambda \
  --statistic "p99" \
  --period 300 \
  --threshold 3000 \
  --comparison-operator GreaterThanThreshold \
  --dimensions Name=FunctionName,Value=cycle_count_sheet_generate \
  --evaluation-periods 2
```

**Throttle Alarms**:
```bash
aws cloudwatch put-metric-alarm \
  --alarm-name cycle_count_approve-throttles \
  --alarm-description "Approval workflow throttled" \
  --metric-name Throttles \
  --namespace AWS/Lambda \
  --statistic Sum \
  --period 60 \
  --threshold 1 \
  --comparison-operator GreaterThanThreshold \
  --dimensions Name=FunctionName,Value=cycle_count_approve \
  --evaluation-periods 1
```

**Total Alarms**: 6 Lambdas × 3 alarms = **18 CloudWatch Alarms**

---

### Custom Metrics

**Business Metrics**:
```python
import boto3
cloudwatch = boto3.client('cloudwatch')

# Count accuracy metric
cloudwatch.put_metric_data(
    Namespace='ERP/CycleCounting',
    MetricData=[{
        'MetricName': 'CountAccuracy',
        'Value': accuracy_percentage,
        'Unit': 'Percent',
        'Dimensions': [
            {'Name': 'OrganizationId', 'Value': org_id},
            {'Name': 'WarehouseId', 'Value': warehouse_id}
        ]
    }]
)

# Variance value metric
cloudwatch.put_metric_data(
    Namespace='ERP/CycleCounting',
    MetricData=[{
        'MetricName': 'VarianceValue',
        'Value': abs(variance_value),
        'Unit': 'None',
        'Dimensions': [
            {'Name': 'OrganizationId', 'Value': org_id}
        ]
    }]
)
```

---

## Integration Points

### 1. Existing Inventory Operations

**inventory_adjustment**: Called by CycleCountApprovalWorkflow

**inventory_balance**: Read by variance_analyze to get system quantities

**Modification Required**: Add freeze lock checking to all inventory Lambdas

---

### 2. GL Posting

**journal_entry_create**: Called by CycleCountApprovalWorkflow

**GL Accounts**:
- Debit: Inventory Asset (1400) OR Inventory Variance Expense (5120) for shortages
- Credit: Inventory Asset (1400) OR Inventory Variance Income (4900) for overages

---

### 3. Warehouse Operations

**warehouse_get**: Used to validate warehouse_id in requests

**bin_locations** (future module): Count sheets will include bin locations

---

### 4. User Management

**User validation**: Check user exists and has appropriate role

**Required Roles**:
- COUNTER: Can record counts
- SUPERVISOR: Can generate count sheets, assign counters
- MANAGER: Can approve variances, create freezes
- CFO: Can create year-end freezes

---

## Implementation Plan

### Week 1-2: Foundation

**Day 1-2: Lambda Layer + Infrastructure**
- Use existing `erp-common` Lambda Layer (already deployed)
- Add validation functions for cycle counting IDs
- Add freeze lock checking utility

**Day 3-5: cycle_count_plan_create**
- Implement Lambda function
- Add API Gateway endpoint
- Create CloudWatch alarms
- Unit tests

**Day 6-10: cycle_count_sheet_generate**
- Implement Lambda function
- Query logic for selecting items to count
- Blind count logic
- Integration with inventory balances
- Unit + integration tests

---

### Week 3-4: Count Recording

**Day 11-13: cycle_count_record**
- Implement Lambda function
- Mobile-friendly API design
- Barcode support consideration
- Unit tests

**Day 14-18: cycle_count_variance_analyze**
- Implement Lambda function
- Variance calculation logic
- Severity determination
- Auto-approval eligibility logic
- Unit + integration tests

---

### Week 5-6: Approval Workflow

**Day 19-22: cycle_count_approve Lambda**
- Implement Lambda function
- Step Function invocation
- Approval action routing

**Day 23-25: CycleCountApprovalWorkflow**
- Create Step Functions state machine
- Integration with inventory_adjustment
- Integration with journal_entry_create
- Test approval workflow end-to-end

**Day 26-28: physical_inventory_freeze**
- Implement Lambda function
- Active freeze index management
- Add freeze checking to all inventory Lambdas

---

### Week 7-8: Testing & Deployment

**Day 29-32: Integration Testing**
- Full cycle count workflow test
- Concurrent operations test
- Freeze lock functionality test
- Performance testing (1000+ items)

**Day 33-35: Production Deployment**
- Deploy all 6 Lambdas
- Deploy Step Functions workflow
- Create CloudWatch alarms
- Update API Gateway

**Day 36-37: Documentation & Training**
- Update API documentation
- Create user guides
- Write runbooks

---

## Deliverables

### Lambda Functions (6)
- ✅ cycle_count_plan_create
- ✅ cycle_count_sheet_generate
- ✅ cycle_count_record
- ✅ cycle_count_variance_analyze
- ✅ cycle_count_approve
- ✅ physical_inventory_freeze

### Step Functions (1)
- ✅ CycleCountApprovalWorkflow

### CloudWatch Alarms (18)
- 6 Lambdas × 3 alarms (errors, duration, throttles)

### Documentation
- ✅ API specifications
- ✅ Data models
- ✅ Integration guide
- ✅ User guide
- ✅ Runbook

---

## Next Steps

Ready to begin implementation! Start with:

1. **Review this design document**
2. **Begin Week 1 implementation** (cycle_count_plan_create Lambda)
3. **Create CycleCountApprovalWorkflow.json** (Step Functions definition)
4. **Update existing inventory Lambdas** (add freeze lock checking)

**Estimated Effort**: 8 weeks (2 months) for complete cycle counting module

---

*Design completed: 2025-11-02*
*Target completion: 2026-01-02*
*Status: READY FOR IMPLEMENTATION*
