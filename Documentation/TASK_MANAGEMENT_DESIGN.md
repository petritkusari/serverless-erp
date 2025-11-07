# Task Management Module - Design Specification

**Module**: Enterprise WMS - Task Management
**Operations**: 12 microservices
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

Task Management orchestrates warehouse workforce operations including putaway, picking, packing, and wave processing. This module enables:

- **Putaway Management**: Move received inventory to storage bins
- **Pick List Generation**: Create pick tasks from sales orders
- **Wave Picking**: Batch multiple orders for efficient picking
- **Task Assignment**: Intelligent task routing to warehouse staff
- **Mobile Execution**: Barcode-driven task completion
- **Performance Tracking**: Labor productivity analytics
- **FEFO/FIFO Strategy**: Batch rotation compliance

### Business Value

- **50% Faster Picking**: Wave-based batch picking vs order-by-order
- **Labor Optimization**: 30% improvement with intelligent task assignment
- **99.5%+ Pick Accuracy**: Barcode verification
- **Real-Time Visibility**: Live task status tracking
- **Compliance**: FEFO/FIFO batch expiry management
- **Scalability**: Support 50,000+ picks/day per warehouse

---

## Architecture

### Microservices Overview

```
┌─────────────────────────────────────────────────────────────┐
│                   TASK MANAGEMENT MODULE                     │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  PUTAWAY OPERATIONS (3 operations)                           │
│  1. putaway_task_create                                      │
│     └─> Create putaway tasks from receipts                   │
│  2. putaway_task_assign                                      │
│     └─> Assign tasks to warehouse staff                      │
│  3. putaway_task_execute                                     │
│     └─> Execute and complete putaway                         │
│                                                               │
│  PICKING OPERATIONS (3 operations)                           │
│  4. pick_list_create                                         │
│     └─> Generate pick lists from sales orders                │
│  5. pick_task_assign                                         │
│     └─> Assign pick tasks to pickers                         │
│  6. pick_task_execute                                        │
│     └─> Execute picking with FEFO/FIFO                       │
│                                                               │
│  WAVE PROCESSING (2 operations)                              │
│  7. wave_create                                              │
│     └─> Create picking waves (batch multiple orders)         │
│  8. wave_release                                             │
│     └─> Release wave and generate all pick tasks             │
│                                                               │
│  PACKING OPERATIONS (2 operations)                           │
│  9. pack_task_create                                         │
│     └─> Create packing tasks from completed picks            │
│  10. pack_task_execute                                       │
│     └─> Execute packing and generate shipping labels         │
│                                                               │
│  REPORTING (2 operations)                                    │
│  11. task_list                                               │
│     └─> List tasks by status, user, date                     │
│  12. task_statistics                                         │
│     └─> Labor productivity and performance metrics           │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

### Workflow Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                    WAREHOUSE WORKFLOW                         │
├──────────────────────────────────────────────────────────────┤
│                                                               │
│  INBOUND FLOW                                                │
│  Receipt → putaway_task_create → putaway_task_assign →       │
│  → putaway_task_execute → Inventory in Bin                   │
│                                                               │
│  OUTBOUND FLOW (Wave Picking)                                │
│  Sales Orders → wave_create → wave_release →                 │
│  → pick_task_assign → pick_task_execute →                    │
│  → pack_task_create → pack_task_execute → Ship               │
│                                                               │
│  OUTBOUND FLOW (Single Order)                                │
│  Sales Order → pick_list_create → pick_task_assign →         │
│  → pick_task_execute → pack_task_create →                    │
│  → pack_task_execute → Ship                                  │
│                                                               │
└──────────────────────────────────────────────────────────────┘
```

---

## Data Models

### 1. Putaway Task

**Purpose**: Instructions to move received inventory to storage bins

```json
{
  "task_id": "task-put-a1b2c3d4e5f6",
  "task_type": "PUTAWAY",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "status": "ASSIGNED",
  "priority": "NORMAL",
  "product_id": "prd-abc123",
  "product_code": "WIDGET-001",
  "product_name": "Premium Widget",
  "quantity": 100,
  "uom": "EA",
  "batch_number": "BATCH-2025-001",
  "expiry_date": "2027-06-30",
  "from_location": "RECEIVING-DOCK-01",
  "to_bin_id": "bin-x1y2z3a4b5c6",
  "to_bin_code": "W01-A12-R05-S03-B02",
  "reference_type": "RECEIPT",
  "reference_id": "rcpt-xyz789",
  "assigned_to": "user-456",
  "assigned_to_name": "John Worker",
  "assigned_at": "2026-03-01T09:05:00Z",
  "started_at": null,
  "completed_at": null,
  "completion_time_seconds": null,
  "notes": "",
  "created_by": "SYSTEM",
  "created_at": "2026-03-01T09:00:00Z",
  "updated_at": "2026-03-01T09:05:00Z"
}
```

**S3 Path**: `organizations/{org_id}/tasks/{task_id}.json`

**Task Statuses**:
- **PENDING**: Created, awaiting assignment
- **ASSIGNED**: Assigned to user
- **IN_PROGRESS**: User started task
- **COMPLETED**: Successfully completed
- **CANCELLED**: Cancelled by supervisor

**Task Priorities**:
- **URGENT**: Immediate attention required
- **HIGH**: Complete today
- **NORMAL**: Standard priority
- **LOW**: Fill time during slack periods

---

### 2. Pick Task

**Purpose**: Instructions to pick inventory from bins for sales orders

```json
{
  "task_id": "task-pick-m1n2o3p4q5r6",
  "task_type": "PICK",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "status": "IN_PROGRESS",
  "priority": "HIGH",
  "wave_id": "wave-abc123",
  "wave_number": "WAVE-2026-03-15-001",
  "order_id": "so-12345",
  "order_number": "SO-2026-0123",
  "line_number": 1,
  "product_id": "prd-abc123",
  "product_code": "WIDGET-001",
  "product_name": "Premium Widget",
  "quantity_requested": 50,
  "quantity_picked": 0,
  "uom": "EA",
  "from_bin_id": "bin-source123",
  "from_bin_code": "W01-A01-R02-S01-B05",
  "batch_number": "BATCH-FEFO-001",
  "expiry_date": "2026-12-31",
  "to_location": "STAGING-LANE-03",
  "picking_strategy": "FEFO",
  "assigned_to": "user-789",
  "assigned_to_name": "Jane Picker",
  "assigned_at": "2026-03-15T10:05:00Z",
  "started_at": "2026-03-15T10:10:00Z",
  "completed_at": null,
  "completion_time_seconds": null,
  "notes": "",
  "created_at": "2026-03-15T10:00:00Z",
  "updated_at": "2026-03-15T10:10:00Z"
}
```

**Picking Strategies**:
- **FEFO**: First-Expired-First-Out (for perishables)
- **FIFO**: First-In-First-Out (standard)
- **LIFO**: Last-In-First-Out (rare)
- **LOT**: Specific lot/batch number

---

### 3. Wave

**Purpose**: Batch multiple orders for efficient picking

```json
{
  "wave_id": "wave-abc123",
  "wave_number": "WAVE-2026-03-15-001",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "wave_type": "BATCH_PICK",
  "status": "RELEASED",
  "orders": [
    {
      "order_id": "so-12345",
      "order_number": "SO-2026-0123",
      "customer": "ACME Corp",
      "total_lines": 5,
      "total_units": 150
    },
    {
      "order_id": "so-12346",
      "order_number": "SO-2026-0124",
      "customer": "Widget Industries",
      "total_lines": 3,
      "total_units": 75
    }
  ],
  "total_orders": 2,
  "total_lines": 8,
  "total_units": 225,
  "zone_id": "zone-picking-a",
  "zone_code": "PICK-A",
  "picking_strategy": "FEFO",
  "release_criteria": {
    "max_orders": 10,
    "max_lines": 100,
    "max_units": 1000,
    "ship_date": "2026-03-15"
  },
  "created_by": "user-supervisor01",
  "created_at": "2026-03-15T08:00:00Z",
  "released_by": "user-supervisor01",
  "released_at": "2026-03-15T08:30:00Z",
  "completed_at": null
}
```

**Wave Types**:
- **BATCH_PICK**: Multiple orders picked together
- **SINGLE_ORDER**: One order per wave
- **ZONE_PICK**: Orders grouped by warehouse zone
- **PRIORITY**: Urgent/rush orders

**Wave Statuses**:
- **PLANNING**: Being built, not released
- **RELEASED**: Pick tasks generated, in progress
- **PICKING**: At least one pick in progress
- **COMPLETED**: All picks completed
- **CANCELLED**: Wave cancelled

---

### 4. Pack Task

**Purpose**: Instructions to pack picked items for shipping

```json
{
  "task_id": "task-pack-s1t2u3v4w5x6",
  "task_type": "PACK",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "status": "ASSIGNED",
  "priority": "HIGH",
  "order_id": "so-12345",
  "order_number": "SO-2026-0123",
  "customer_name": "ACME Corp",
  "ship_to_address": {
    "street": "123 Main St",
    "city": "Springfield",
    "state": "IL",
    "postal_code": "62701",
    "country": "US"
  },
  "items_to_pack": [
    {
      "product_id": "prd-abc123",
      "product_code": "WIDGET-001",
      "product_name": "Premium Widget",
      "quantity": 50,
      "picked_quantity": 50,
      "batch_number": "BATCH-FEFO-001"
    }
  ],
  "total_items": 1,
  "total_units": 50,
  "staging_location": "STAGING-LANE-03",
  "shipping_method": "FedEx Ground",
  "assigned_to": "user-packer01",
  "assigned_to_name": "Mary Packer",
  "assigned_at": "2026-03-15T11:00:00Z",
  "started_at": null,
  "completed_at": null,
  "tracking_number": null,
  "box_count": 0,
  "weight_kg": 0,
  "created_at": "2026-03-15T10:50:00Z",
  "updated_at": "2026-03-15T11:00:00Z"
}
```

---

### 5. Task Statistics

**Purpose**: Labor productivity and performance metrics

```json
{
  "statistics_id": "stats-y1z2a3b4c5d6",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "report_date": "2026-03-15",
  "report_type": "DAILY",
  "putaway": {
    "total_tasks": 45,
    "completed_tasks": 42,
    "cancelled_tasks": 3,
    "avg_time_seconds": 180,
    "total_units": 4500,
    "units_per_hour": 900
  },
  "picking": {
    "total_tasks": 150,
    "completed_tasks": 148,
    "cancelled_tasks": 2,
    "avg_time_seconds": 120,
    "total_units": 3500,
    "units_per_hour": 1050,
    "pick_accuracy_pct": 99.7
  },
  "packing": {
    "total_tasks": 35,
    "completed_tasks": 34,
    "cancelled_tasks": 1,
    "avg_time_seconds": 300,
    "total_orders": 34,
    "orders_per_hour": 10.2
  },
  "by_user": [
    {
      "user_id": "user-picker01",
      "user_name": "Jane Picker",
      "task_type": "PICK",
      "completed_tasks": 52,
      "total_units": 1250,
      "avg_time_seconds": 105,
      "performance_score": 95
    }
  ],
  "generated_at": "2026-03-15T23:00:00Z"
}
```

---

## API Specifications

### 1. Create Putaway Task

**Endpoint**: `POST /warehouse/tasks/putaway`

**Lambda**: `putaway_task_create`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "product_id": "prd-abc123",
  "quantity": 100,
  "batch_number": "BATCH-2025-001",
  "expiry_date": "2027-06-30",
  "from_location": "RECEIVING-DOCK-01",
  "to_bin_id": "bin-x1y2z3a4b5c6",
  "reference_type": "RECEIPT",
  "reference_id": "rcpt-xyz789",
  "priority": "NORMAL",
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
    "task_id": "task-put-a1b2c3d4e5f6",
    "task_type": "PUTAWAY",
    "product_code": "WIDGET-001",
    "quantity": 100,
    "from_location": "RECEIVING-DOCK-01",
    "to_bin_code": "W01-A12-R05-S03-B02",
    "status": "PENDING",
    "created_at": "2026-03-01T09:00:00Z"
  }
}
```

**Auto-Bin Selection Logic** (if `to_bin_id` not provided):
1. Find product's PRIMARY bin assignment
2. Check bin capacity
3. If full, use OVERFLOW bin
4. If no assignment, recommend optimal bin (slotting algorithm)

---

### 2. Assign Putaway Task

**Endpoint**: `POST /warehouse/tasks/{task_id}/assign`

**Lambda**: `putaway_task_assign`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "task_id": "task-put-a1b2c3d4e5f6",
  "assigned_to": "user-456",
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
    "task_id": "task-put-a1b2c3d4e5f6",
    "assigned_to": "user-456",
    "assigned_to_name": "John Worker",
    "status": "ASSIGNED",
    "assigned_at": "2026-03-01T09:05:00Z"
  }
}
```

**Auto-Assignment Logic** (if `assigned_to` not provided):
1. Find available users in warehouse
2. Check current workload (active tasks per user)
3. Assign to user with fewest active tasks
4. Consider user location (zone proximity)

---

### 3. Execute Putaway Task

**Endpoint**: `POST /warehouse/tasks/{task_id}/execute`

**Lambda**: `putaway_task_execute`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "task_id": "task-put-a1b2c3d4e5f6",
  "action": "COMPLETE",
  "actual_bin_id": "bin-x1y2z3a4b5c6",
  "actual_quantity": 100,
  "notes": "Putaway completed successfully",
  "user_context": {
    "user_id": "user-456"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "task_id": "task-put-a1b2c3d4e5f6",
    "status": "COMPLETED",
    "completion_time_seconds": 180,
    "started_at": "2026-03-01T09:10:00Z",
    "completed_at": "2026-03-01T09:13:00Z"
  }
}
```

**Actions**:
- **START**: Mark task as IN_PROGRESS
- **COMPLETE**: Complete task, update inventory
- **CANCEL**: Cancel task (with reason)

**Logic (COMPLETE)**:
1. Validate user matches assigned user
2. Validate actual_bin_id matches to_bin_id OR get supervisor approval
3. Call inventory_transfer (move from receiving to bin)
4. Update bin contents
5. Record completion time
6. Update task status to COMPLETED

---

### 4. Create Pick List

**Endpoint**: `POST /warehouse/tasks/pick-list`

**Lambda**: `pick_list_create`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "order_id": "so-12345",
  "picking_strategy": "FEFO",
  "priority": "HIGH",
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
    "order_id": "so-12345",
    "order_number": "SO-2026-0123",
    "pick_tasks_created": 5,
    "task_ids": [
      "task-pick-m1n2o3p4q5r6",
      "task-pick-n2o3p4q5r6s7",
      "task-pick-o3p4q5r6s7t8",
      "task-pick-p4q5r6s7t8u9",
      "task-pick-q5r6s7t8u9v0"
    ],
    "total_units": 225,
    "created_at": "2026-03-15T10:00:00Z"
  }
}
```

**Logic**:
1. Read sales order from S3
2. For each order line:
   - Find inventory with sufficient quantity
   - Apply picking strategy (FEFO: earliest expiry first)
   - Find bin location
   - Create pick task
3. Return list of created tasks

---

### 5. Assign Pick Task

**Endpoint**: `POST /warehouse/tasks/{task_id}/assign`

**Lambda**: `pick_task_assign`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "task_id": "task-pick-m1n2o3p4q5r6",
  "assigned_to": "user-789",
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
    "task_id": "task-pick-m1n2o3p4q5r6",
    "assigned_to": "user-789",
    "assigned_to_name": "Jane Picker",
    "status": "ASSIGNED",
    "assigned_at": "2026-03-15T10:05:00Z"
  }
}
```

---

### 6. Execute Pick Task

**Endpoint**: `POST /warehouse/tasks/{task_id}/execute`

**Lambda**: `pick_task_execute`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "task_id": "task-pick-m1n2o3p4q5r6",
  "action": "COMPLETE",
  "actual_quantity_picked": 50,
  "actual_bin_id": "bin-source123",
  "actual_batch_number": "BATCH-FEFO-001",
  "to_location": "STAGING-LANE-03",
  "notes": "",
  "user_context": {
    "user_id": "user-789"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "task_id": "task-pick-m1n2o3p4q5r6",
    "status": "COMPLETED",
    "quantity_picked": 50,
    "completion_time_seconds": 90,
    "completed_at": "2026-03-15T10:15:00Z"
  }
}
```

**Logic (COMPLETE)**:
1. Validate user matches assigned user
2. Validate actual_quantity_picked <= quantity_requested
3. Call inventory_issue (remove from bin, reserve for order)
4. Update bin contents
5. Record pick to staging location
6. Update task status to COMPLETED
7. Check if all picks for order completed → trigger pack_task_create

---

### 7. Create Wave

**Endpoint**: `POST /warehouse/waves`

**Lambda**: `wave_create`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "wave_type": "BATCH_PICK",
  "zone_id": "zone-picking-a",
  "picking_strategy": "FEFO",
  "release_criteria": {
    "max_orders": 10,
    "max_lines": 100,
    "max_units": 1000,
    "ship_date": "2026-03-15"
  },
  "order_ids": ["so-12345", "so-12346", "so-12347"],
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
    "wave_id": "wave-abc123",
    "wave_number": "WAVE-2026-03-15-001",
    "wave_type": "BATCH_PICK",
    "total_orders": 3,
    "total_lines": 12,
    "total_units": 350,
    "status": "PLANNING",
    "created_at": "2026-03-15T08:00:00Z"
  }
}
```

**Auto-Order Selection** (if `order_ids` not provided):
1. Query all orders with status: CONFIRMED, ship_date: today
2. Group by zone
3. Sort by priority (URGENT > HIGH > NORMAL)
4. Add orders until release criteria met

---

### 8. Release Wave

**Endpoint**: `POST /warehouse/waves/{wave_id}/release`

**Lambda**: `wave_release`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "wave_id": "wave-abc123",
  "assign_tasks": true,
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
    "wave_id": "wave-abc123",
    "wave_number": "WAVE-2026-03-15-001",
    "status": "RELEASED",
    "pick_tasks_created": 45,
    "task_ids": ["task-pick-..."],
    "released_at": "2026-03-15T08:30:00Z"
  }
}
```

**Logic**:
1. Read wave and all orders
2. For each order line:
   - Apply picking strategy (FEFO/FIFO)
   - Find inventory location
   - Create pick task
3. If `assign_tasks: true`:
   - Auto-assign tasks to available pickers
4. Update wave status: RELEASED
5. Send notifications to pickers

---

### 9. Create Pack Task

**Endpoint**: `POST /warehouse/tasks/pack`

**Lambda**: `pack_task_create`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "order_id": "so-12345",
  "staging_location": "STAGING-LANE-03",
  "shipping_method": "FedEx Ground",
  "priority": "HIGH",
  "user_context": {
    "user_id": "SYSTEM"
  }
}
```

**Response** (201 Created):
```json
{
  "status": "success",
  "data": {
    "task_id": "task-pack-s1t2u3v4w5x6",
    "task_type": "PACK",
    "order_id": "so-12345",
    "order_number": "SO-2026-0123",
    "total_items": 5,
    "total_units": 225,
    "status": "PENDING",
    "created_at": "2026-03-15T10:50:00Z"
  }
}
```

**Trigger**: Called automatically when all pick tasks for an order are COMPLETED

---

### 10. Execute Pack Task

**Endpoint**: `POST /warehouse/tasks/{task_id}/execute`

**Lambda**: `pack_task_execute`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "task_id": "task-pack-s1t2u3v4w5x6",
  "action": "COMPLETE",
  "boxes": [
    {
      "box_number": 1,
      "weight_kg": 15.5,
      "dimensions": {
        "length_cm": 40,
        "width_cm": 30,
        "height_cm": 20
      },
      "tracking_number": "FEDEX-123456789"
    }
  ],
  "notes": "Packed and ready to ship",
  "user_context": {
    "user_id": "user-packer01"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "task_id": "task-pack-s1t2u3v4w5x6",
    "status": "COMPLETED",
    "box_count": 1,
    "total_weight_kg": 15.5,
    "tracking_numbers": ["FEDEX-123456789"],
    "completed_at": "2026-03-15T11:30:00Z"
  }
}
```

**Logic (COMPLETE)**:
1. Validate all items packed match order
2. Generate shipping labels (integration with carrier API)
3. Update order status: PACKED
4. Create shipment record
5. Update task status: COMPLETED
6. Trigger invoice creation (if configured)

---

### 11. List Tasks

**Endpoint**: `GET /warehouse/tasks?status={status}&assigned_to={user}&task_type={type}&limit=100`

**Lambda**: `task_list`

**Query Parameters**:
- `warehouse_id` (required): Filter by warehouse
- `status` (optional): Filter by status
- `assigned_to` (optional): Filter by assigned user
- `task_type` (optional): PUTAWAY, PICK, PACK
- `date_from` (optional): Filter by creation date
- `date_to` (optional): Filter by creation date
- `limit` (optional): Default 100, max 500
- `continuation_token` (optional): For pagination

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "tasks": [
      {
        "task_id": "task-pick-m1n2o3p4q5r6",
        "task_type": "PICK",
        "product_code": "WIDGET-001",
        "quantity_requested": 50,
        "status": "IN_PROGRESS",
        "assigned_to_name": "Jane Picker",
        "created_at": "2026-03-15T10:00:00Z"
      }
    ],
    "total": 1,
    "next_token": null
  }
}
```

---

### 12. Task Statistics

**Endpoint**: `GET /warehouse/tasks/statistics?report_date={date}&report_type={type}`

**Lambda**: `task_statistics`

**Query Parameters**:
- `warehouse_id` (required): Filter by warehouse
- `report_date` (required): Date for report (YYYY-MM-DD)
- `report_type` (required): DAILY, WEEKLY, MONTHLY
- `user_id` (optional): Filter by specific user

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "report_date": "2026-03-15",
    "report_type": "DAILY",
    "putaway": {
      "total_tasks": 45,
      "completed_tasks": 42,
      "avg_time_seconds": 180,
      "units_per_hour": 900
    },
    "picking": {
      "total_tasks": 150,
      "completed_tasks": 148,
      "avg_time_seconds": 120,
      "units_per_hour": 1050,
      "pick_accuracy_pct": 99.7
    },
    "packing": {
      "total_tasks": 35,
      "completed_tasks": 34,
      "orders_per_hour": 10.2
    },
    "by_user": [
      {
        "user_id": "user-picker01",
        "user_name": "Jane Picker",
        "task_type": "PICK",
        "completed_tasks": 52,
        "performance_score": 95
      }
    ]
  }
}
```

**Calculated Metrics**:
- **Units per hour**: Total units / total hours worked
- **Pick accuracy**: Correct picks / total picks × 100
- **Performance score**: (Actual productivity / Expected productivity) × 100
- **Avg time per task**: Total time / number of tasks

---

## S3 Storage Structure

```
organizations/
└── {organization_id}/
    ├── tasks/
    │   ├── {task_id}.json
    │   ├── by-type/
    │   │   ├── PUTAWAY/
    │   │   ├── PICK/
    │   │   └── PACK/
    │   ├── by-status/
    │   │   ├── PENDING/
    │   │   ├── ASSIGNED/
    │   │   ├── IN_PROGRESS/
    │   │   ├── COMPLETED/
    │   │   └── CANCELLED/
    │   ├── by-user/
    │   │   └── {user_id}/
    │   │       └── {task_id}.json
    │   └── by-date/
    │       └── {YYYY-MM-DD}/
    │           └── {task_id}.json
    │
    ├── waves/
    │   ├── {wave_id}.json
    │   ├── by-status/
    │   │   ├── PLANNING/
    │   │   ├── RELEASED/
    │   │   ├── PICKING/
    │   │   ├── COMPLETED/
    │   │   └── CANCELLED/
    │   └── by-date/
    │       └── {YYYY-MM-DD}/
    │           └── {wave_id}.json
    │
    └── task-statistics/
        ├── daily/
        │   └── {YYYY-MM-DD}.json
        ├── weekly/
        │   └── {YYYY-WW}.json
        └── monthly/
            └── {YYYY-MM}.json
```

---

## Step Functions Workflows

### BinTransferWorkflow (for bin_transfer called by putaway_task_execute)

Already defined in Bin Locations module - used for inventory moves during putaway.

---

### PickToPackWorkflow (Optional)

**Purpose**: Orchestrate pick → pack → ship workflow

**Trigger**: When all pick tasks for an order are completed

**States**:
1. CheckAllPicksCompleted
2. CreatePackTask
3. NotifyPacker
4. Success

*Note: This is optional - can be handled by direct Lambda invocations*

---

## Enterprise Patterns

### 1. Idempotency

**Implementation**: SHA256-based keys for create operations

**Example** (putaway_task_create):
```python
def generate_idempotency_key(org_id, reference_type, reference_id, product_id):
    data = f"{org_id}:{reference_type}:{reference_id}:{product_id}"
    return hashlib.sha256(data.encode()).hexdigest()
```

---

### 2. Optimistic Locking

**Not Required**: Tasks are single-user operations (no concurrent updates)

**Exception**: Wave release uses locking to prevent double-release

---

### 3. Pagination

**Required for**: task_list, task_statistics (by-user breakdowns)

**Example**:
```python
def list_tasks(warehouse_id, filters, limit=100, continuation_token=None):
    prefix = f"organizations/{org_id}/tasks/by-warehouse/{warehouse_id}/"

    params = {
        'Bucket': BUCKET_NAME,
        'Prefix': prefix,
        'MaxKeys': limit
    }

    if continuation_token:
        params['ContinuationToken'] = continuation_token

    response = s3.list_objects_v2(**params)

    tasks = []
    for obj in response.get('Contents', []):
        task = json.loads(s3.get_object(Bucket=BUCKET_NAME, Key=obj['Key'])['Body'].read())
        if apply_filters(task, filters):
            tasks.append(task)

    return {
        'tasks': tasks,
        'next_token': response.get('NextContinuationToken'),
        'total': len(tasks)
    }
```

---

### 4. Validation

```python
def validate_task_id(task_id):
    if not re.match(r'^task-(put|pick|pack)-[a-f0-9]{12}$', task_id):
        raise ValidationError(f"Invalid task_id format: {task_id}")
    return task_id

def validate_quantity(quantity):
    try:
        qty = Decimal(str(quantity))
    except:
        raise ValidationError(f"Invalid quantity: {quantity}")

    if qty <= 0:
        raise ValidationError("Quantity must be positive")

    return qty

def validate_picking_strategy(strategy):
    valid_strategies = ['FEFO', 'FIFO', 'LIFO', 'LOT']
    if strategy not in valid_strategies:
        raise ValidationError(f"picking_strategy must be one of: {', '.join(valid_strategies)}")
    return strategy
```

---

### 5. FEFO/FIFO Logic

**Implementation**:
```python
def select_inventory_for_pick(product_id, quantity_needed, picking_strategy):
    """Select inventory batches based on picking strategy"""
    # Read all inventory balances for product
    balances = get_inventory_balances(product_id)

    if picking_strategy == 'FEFO':
        # Sort by expiry date (earliest first)
        sorted_balances = sorted(balances, key=lambda x: x.get('expiry_date', '9999-12-31'))
    elif picking_strategy == 'FIFO':
        # Sort by receipt date (oldest first)
        sorted_balances = sorted(balances, key=lambda x: x.get('received_date'))
    elif picking_strategy == 'LIFO':
        # Sort by receipt date (newest first)
        sorted_balances = sorted(balances, key=lambda x: x.get('received_date'), reverse=True)
    elif picking_strategy == 'LOT':
        # Specific lot number (from order line)
        sorted_balances = [b for b in balances if b.get('batch_number') == required_lot]

    # Allocate quantity across batches
    picks = []
    remaining = quantity_needed

    for balance in sorted_balances:
        if remaining <= 0:
            break

        available = balance['quantity']
        to_pick = min(available, remaining)

        picks.append({
            'bin_id': balance['bin_id'],
            'bin_code': balance['bin_code'],
            'batch_number': balance['batch_number'],
            'expiry_date': balance.get('expiry_date'),
            'quantity': to_pick
        })

        remaining -= to_pick

    if remaining > 0:
        raise InsufficientInventoryError(f"Not enough inventory. Need {remaining} more units.")

    return picks
```

---

## CloudWatch Monitoring

### Alarms

**Error Alarms** (12 Lambdas):
```bash
for func in putaway_task_create putaway_task_assign putaway_task_execute \
            pick_list_create pick_task_assign pick_task_execute \
            wave_create wave_release \
            pack_task_create pack_task_execute \
            task_list task_statistics; do
  aws cloudwatch put-metric-alarm \
    --alarm-name ${func}-errors \
    --metric-name Errors \
    --namespace AWS/Lambda \
    --statistic Sum \
    --period 300 \
    --threshold 5 \
    --comparison-operator GreaterThanThreshold \
    --dimensions Name=FunctionName,Value=${func} \
    --evaluation-periods 1
done
```

**Total Alarms**: 12 Lambdas × 3 alarms = **36 CloudWatch Alarms**

---

### Custom Metrics

```python
import boto3
cloudwatch = boto3.client('cloudwatch')

# Pick accuracy metric
cloudwatch.put_metric_data(
    Namespace='ERP/Warehouse',
    MetricData=[{
        'MetricName': 'PickAccuracy',
        'Value': accuracy_pct,
        'Unit': 'Percent',
        'Dimensions': [
            {'Name': 'OrganizationId', 'Value': org_id},
            {'Name': 'WarehouseId', 'Value': warehouse_id}
        ]
    }]
)

# Units per hour metric
cloudwatch.put_metric_data(
    Namespace='ERP/Warehouse',
    MetricData=[{
        'MetricName': 'UnitsPerHour',
        'Value': units_per_hour,
        'Unit': 'None',
        'Dimensions': [
            {'Name': 'TaskType', 'Value': 'PICK'},
            {'Name': 'UserId', 'Value': user_id}
        ]
    }]
)
```

---

## Integration Points

### 1. Inventory Operations

**inventory_transfer**: Called by putaway_task_execute, pick_task_execute
**inventory_reserve**: Called by pick_task_execute to reserve picked inventory
**inventory_balance**: Read to determine available inventory for picks

---

### 2. Bin Locations

**bin_search**: Find optimal bins for putaway
**bin_update**: Update bin contents after putaway/pick
**bin_assign_product**: Assign products to primary pick locations

---

### 3. Sales Orders

**Read sales orders from S3**: `organizations/{org_id}/sales-orders/{order_id}.json`
**Update order status**: CONFIRMED → PICKING → PACKED → SHIPPED

---

### 4. Shipping (Future Integration)

**Generate shipping labels**: Integrate with FedEx/UPS/USPS APIs
**Create shipments**: Track shipments in S3

---

## Implementation Plan

### Month 3 - Putaway Operations

**Week 13-14: putaway_task_create + putaway_task_assign**
**Week 15: putaway_task_execute**

---

### Month 4 - Picking Operations

**Week 15-16: pick_list_create**
**Week 16: pick_task_assign**
**Week 17: pick_task_execute + FEFO/FIFO logic**

---

### Month 5 - Wave & Pack Operations

**Week 17-18: wave_create + wave_release**
**Week 19: pack_task_create + pack_task_execute**

---

### Month 5 - Reporting

**Week 20: task_list + task_statistics**

---

### Week 20: Testing & Deployment

- Integration testing (full workflow)
- Performance testing (1000+ picks/hour)
- Deploy all 12 Lambdas
- Create CloudWatch alarms
- Update API Gateway

---

## Deliverables

### Lambda Functions (12)
- ✅ putaway_task_create
- ✅ putaway_task_assign
- ✅ putaway_task_execute
- ✅ pick_list_create
- ✅ pick_task_assign
- ✅ pick_task_execute
- ✅ wave_create
- ✅ wave_release
- ✅ pack_task_create
- ✅ pack_task_execute
- ✅ task_list
- ✅ task_statistics

### CloudWatch Alarms (36)
- 12 Lambdas × 3 alarms

### Documentation
- ✅ API specifications
- ✅ FEFO/FIFO algorithm
- ✅ Wave picking strategy
- ✅ Labor productivity calculations

---

**Estimated Effort**: 12 weeks (3 months) for complete task management module

---

*Design completed: 2025-11-02*
*Target completion: 2026-05-31*
*Status: READY FOR IMPLEMENTATION*
