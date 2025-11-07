# WMS Remaining Phases - Implementation Plan

**Date**: November 3, 2025
**Status**: Ready to Start
**Prerequisites**: ✅ Cycle Counting Complete (6/6 functions operational)

---

## Executive Summary

**Completed**: Phase B1 - Cycle Counting (6 operations) ✅
**Remaining**: 35 operations across 4 phases
**Estimated Time**: 4-6 months for all phases
**Recommended Approach**: Phased delivery with MVP for each module

---

## Current System Status

### Completed ✅
- **Cycle Counting**: 6 functions operational
  - cycle_count_plan_create
  - cycle_count_sheet_generate
  - cycle_count_sheet_update
  - cycle_count_sheet_complete
  - cycle_count_variance_review
  - cycle_count_report

### Foundation Ready ✅
- Lambda Layer: erp-common-utils (v5)
- X-Ray Tracing: 100% enabled
- S3 Structure: Enterprise-grade
- Step Functions: 46 workflows + integration pattern
- Documentation: Comprehensive guides

---

## Remaining Phases Overview

```
Phase B2: Bin Locations (8 ops)         - 2 months  - Foundation
Phase B3: Task Management (12 ops)      - 3 months  - Core WMS
Phase B4: Quality Control (8 ops)       - 1.5 months - Compliance
Phase B5: Returns Management (7 ops)    - 1 month   - Customer Service

Total: 35 operations, 7.5 months
```

---

## PHASE B2: BIN LOCATIONS (Month 1-2) 🔥 PRIORITY 1

**Why First**: Foundation for all warehouse operations, required by task management

### Operations to Build (8)

#### Week 1-2: Zone Management
1. **zone_create** (Week 1)
   - Create warehouse zones (PICKING, BULK, RECEIVING, SHIPPING, QUARANTINE)
   - Configuration: capacity, rules, allowed products
   - **Files**: `lambda/zone_create/lambda_function.py`
   - **S3 Path**: `warehouse/zones/{org_id}/{zone_id}.json`

2. **zone_list** (Week 1)
   - List all zones in a warehouse
   - Filter by type, status
   - **Files**: `lambda/zone_list/lambda_function.py`

3. **zone_update** (Week 2)
   - Update zone configuration
   - Capacity management
   - **Files**: `lambda/zone_update/lambda_function.py`

#### Week 3-4: Bin Management
4. **bin_create** (Week 3)
   - Create bin locations with hierarchy (Aisle-Rack-Shelf-Bin)
   - Barcode generation
   - Capacity configuration
   - **Files**: `lambda/bin_create/lambda_function.py`
   - **S3 Path**: `warehouse/bins/{org_id}/{bin_id}.json`

5. **bin_update** (Week 3)
   - Update bin properties
   - Status management (AVAILABLE, OCCUPIED, BLOCKED)
   - **Files**: `lambda/bin_update/lambda_function.py`

6. **bin_search** (Week 4)
   - Search bins by criteria
   - Find empty bins for putaway
   - Find bins with specific products
   - **Files**: `lambda/bin_search/lambda_function.py`

#### Week 5-6: Bin Operations
7. **bin_assign_product** (Week 5)
   - Assign product to bin
   - Track bin contents
   - Validate capacity
   - **Files**: `lambda/bin_assign_product/lambda_function.py`

8. **bin_optimize** (Week 6)
   - Slotting optimization recommendations
   - ABC analysis for bin placement
   - Usage analytics
   - **Files**: `lambda/bin_optimize/lambda_function.py`

### Data Structures

```json
// Zone
{
  "zone_id": "zone-abc123",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "zone_code": "PICK-A",
  "zone_name": "Picking Zone A",
  "zone_type": "PICKING",  // PICKING, BULK, RECEIVING, SHIPPING, QUARANTINE
  "status": "ACTIVE",
  "capacity": {
    "max_bins": 1000,
    "current_bins": 450,
    "utilization_pct": 45.0
  },
  "rules": {
    "allow_mixed_products": true,
    "allow_mixed_batches": false,
    "max_bin_weight_kg": 500,
    "fifo_required": true
  },
  "created_at": "2025-11-05T10:00:00Z",
  "updated_at": "2025-11-05T10:00:00Z"
}

// Bin
{
  "bin_id": "bin-xyz789",
  "organization_id": "org-c3ba6548",
  "bin_code": "W01-A12-R05-S03-B02",
  "warehouse_id": "loc-warehouse01",
  "zone_id": "zone-bulk",
  "zone_name": "Bulk Storage",
  "hierarchy": {
    "aisle": "A12",
    "rack": "R05",
    "shelf": "S03",
    "bin": "B02"
  },
  "bin_type": "BULK",
  "status": "AVAILABLE",  // AVAILABLE, OCCUPIED, FULL, BLOCKED, MAINTENANCE
  "capacity": {
    "max_weight_kg": 500,
    "max_volume_m3": 2.5,
    "max_pallets": 1,
    "current_weight_kg": 325,
    "current_utilization_pct": 65
  },
  "current_contents": [
    {
      "product_id": "prd-123",
      "product_code": "WIDGET-001",
      "quantity": 250,
      "batch_number": "BATCH-001",
      "expiry_date": "2026-12-31"
    }
  ],
  "barcode": "BIN-W01A12R05S03B02",
  "qr_code": "https://erp.example.com/bin/bin-xyz789",
  "picking_sequence": 125,  // For optimal picking routes
  "metadata": {
    "created_at": "2025-06-01T10:00:00Z",
    "updated_at": "2025-11-05T14:30:00Z",
    "created_by": "user-admin01",
    "version": 3
  }
}
```

### S3 Structure

```
warehouse/
├── zones/
│   └── {org_id}/
│       └── {zone_id}.json
├── bins/
│   └── {org_id}/
│       ├── {bin_id}.json
│       └── barcode-index/
│           └── {barcode}.json -> {bin_id}
└── indexes/
    ├── bins-by-zone/
    │   └── {org_id}/
    │       └── {zone_id}/
    │           └── {bin_id}
    ├── bins-by-status/
    │   └── {org_id}/
    │       └── {status}/
    │           └── {bin_id}
    └── empty-bins/
        └── {org_id}/
            └── {zone_id}/
                └── {bin_id}
```

### Testing Strategy
1. **Unit Tests**: Each function with valid/invalid inputs
2. **Integration Tests**:
   - Create zone → Create bins → Assign products → Search → Optimize
3. **Performance Tests**:
   - 10,000 bins per warehouse
   - Search with various filters (<100ms)
   - Bulk bin creation (100 bins in 1 request)

### Deliverables
- ✅ 8 Lambda functions
- ✅ S3 data structures
- ✅ API documentation
- ✅ Test suite
- ✅ Barcode generation
- ✅ Migration scripts (if needed)

**Estimated Effort**: 2 months (8 weeks)
**Priority**: 🔥 HIGH - Foundation for task management

---

## PHASE B3: TASK MANAGEMENT (Month 3-5) 🔥 PRIORITY 2

**Why Second**: Core WMS functionality, depends on bin locations

**MOST COMPLEX MODULE - 3 months**

### Operations to Build (12)

#### Month 3: Putaway Tasks (Weeks 9-12)
1. **putaway_task_create** (Week 9-10)
   - Generate putaway tasks from receipts
   - Suggest optimal bins (ABC, FEFO, capacity)
   - Support bulk task creation
   - **Integration**: Triggered after inventory_receipt

2. **putaway_task_assign** (Week 10)
   - Assign tasks to warehouse workers
   - Load balancing
   - Priority-based assignment

3. **putaway_task_execute** (Week 11)
   - Record task completion
   - Update bin contents
   - Update inventory balance
   - Scan verification (barcode/QR)

4. **putaway_task_list** (Week 11)
   - List tasks by worker, status, priority
   - Mobile-friendly API

#### Month 4: Pick Tasks (Weeks 13-16)
5. **pick_list_create** (Week 13-14)
   - Generate pick lists from orders
   - Batch picking support
   - Pick path optimization
   - **Integration**: From sales orders

6. **pick_task_assign** (Week 14)
   - Assign to pickers
   - Zone-based assignment
   - Workload balancing

7. **pick_task_execute** (Week 15)
   - Record picks
   - Update inventory
   - Short pick handling
   - **Integration**: Triggers inventory_issue

8. **wave_create** (Week 15-16)
   - Create pick waves (batch picking)
   - Group orders by zone, priority, shipping
   - Wave optimization algorithms

9. **wave_release** (Week 16)
   - Release wave for picking
   - Generate all pick tasks
   - Lock inventory

#### Month 5: Pack & Analytics (Weeks 17-20)
10. **pack_task_create** (Week 17)
    - Generate packing tasks
    - Packing materials calculation
    - Shipping label generation

11. **pack_task_execute** (Week 18)
    - Record packing completion
    - Weight/dimensions capture
    - Shipping manifest

12. **task_statistics** (Week 19-20)
    - Worker productivity metrics
    - Task completion rates
    - Bottleneck analysis
    - Heat maps

### Data Structures

```json
// Putaway Task
{
  "task_id": "task-put-123",
  "organization_id": "org-c3ba6548",
  "task_type": "PUTAWAY",
  "warehouse_id": "loc-warehouse01",
  "assigned_to": "user-456",
  "assigned_to_name": "John Worker",
  "status": "ASSIGNED",  // PENDING, ASSIGNED, IN_PROGRESS, COMPLETED, CANCELLED
  "priority": "NORMAL",  // LOW, NORMAL, HIGH, URGENT

  "product_id": "prd-789",
  "product_code": "WIDGET-001",
  "quantity": 100,
  "uom": "EA",

  "from_location": "RECEIVING-DOCK-01",
  "to_bin": "W01-A12-R05-S03-B02",
  "suggested_bins": ["W01-A12-R05-S03-B02", "W01-A12-R05-S03-B03"],

  "batch_number": "BATCH-001",
  "serial_numbers": [],
  "lpn": "LP-12345",  // License Plate Number

  "created_at": "2026-03-01T09:00:00Z",
  "assigned_at": "2026-03-01T09:05:00Z",
  "started_at": null,
  "completed_at": null,

  "reference": {
    "reference_type": "RECEIPT",
    "reference_id": "rcpt-xyz789"
  },

  "notes": "Fragile - handle with care"
}

// Pick Task
{
  "task_id": "task-pick-456",
  "organization_id": "org-c3ba6548",
  "task_type": "PICK",
  "warehouse_id": "loc-warehouse01",
  "assigned_to": "user-789",
  "status": "IN_PROGRESS",
  "priority": "HIGH",

  "order_id": "so-12345",
  "order_line_number": 1,
  "wave_id": "wave-abc123",

  "product_id": "prd-abc",
  "product_code": "GADGET-002",
  "quantity_requested": 50,
  "quantity_picked": 25,  // Partial pick
  "quantity_short": 0,
  "uom": "EA",

  "from_bin": "W01-A01-R02-S01-B05",
  "batch_number": "BATCH-FEFO-001",
  "to_location": "STAGING-LANE-03",

  "picking_strategy": "FEFO",  // FIFO, FEFO, LIFO, NEAREST
  "pick_sequence": 5,  // Order in pick route

  "created_at": "2026-03-15T10:00:00Z",
  "started_at": "2026-03-15T10:05:00Z",
  "completed_at": null
}

// Wave
{
  "wave_id": "wave-abc123",
  "organization_id": "org-c3ba6548",
  "wave_number": "WAVE-2026-03-15-001",
  "warehouse_id": "loc-warehouse01",
  "wave_type": "BATCH_PICK",  // BATCH_PICK, ZONE_PICK, SINGLE_ORDER
  "status": "RELEASED",  // CREATED, RELEASED, IN_PROGRESS, COMPLETED

  "orders": ["so-123", "so-124", "so-125"],
  "total_orders": 3,
  "total_lines": 45,
  "total_units": 500,

  "zone": "zone-picking-a",
  "priority": "NORMAL",

  "created_at": "2026-03-15T08:00:00Z",
  "released_at": "2026-03-15T08:30:00Z",
  "completed_at": null,

  "picking_strategy": {
    "method": "BATCH",
    "sort_by": "SEQUENCE",
    "consolidation": "BY_ORDER"
  },

  "assigned_workers": ["user-picker01", "user-picker02"],

  "performance": {
    "expected_duration_minutes": 45,
    "actual_duration_minutes": null,
    "lines_per_hour": 60
  }
}
```

### S3 Structure

```
warehouse/
└── tasks/
    └── {org_id}/
        ├── putaway/
        │   ├── {task_id}.json
        │   └── by-date/
        │       └── {yyyy-mm-dd}/
        │           └── {task_id}
        ├── pick/
        │   ├── {task_id}.json
        │   └── by-wave/
        │       └── {wave_id}/
        │           └── {task_id}
        ├── pack/
        │   └── {task_id}.json
        ├── waves/
        │   └── {wave_id}.json
        └── indexes/
            ├── by-worker/
            │   └── {user_id}/
            │       └── {status}/
            │           └── {task_id}
            ├── by-status/
            │   └── {status}/
            │       └── {task_id}
            └── by-priority/
                └── {priority}/
                    └── {task_id}
```

### Deliverables
- ✅ 12 Lambda functions
- ✅ Mobile-optimized APIs
- ✅ Pick path optimization algorithm
- ✅ Wave management
- ✅ Worker productivity dashboard
- ✅ Barcode scanning support
- ✅ Complete test suite

**Estimated Effort**: 3 months (12 weeks)
**Priority**: 🔥 CRITICAL - Core WMS functionality

---

## PHASE B4: QUALITY CONTROL (Month 6-7) 🟡 PRIORITY 3

**Why Third**: Compliance and quality management, supports receiving workflow

### Operations to Build (8)

#### Month 6: QC Inspection (Weeks 21-23)
1. **qc_inspection_create** (Week 21)
   - Create inspection for receipts
   - Checklist templates
   - Sampling rules
   - **Integration**: Triggered on inventory_receipt

2. **qc_inspection_assign** (Week 21)
   - Assign to QC inspectors
   - Priority-based routing

3. **qc_inspection_record** (Week 22)
   - Record inspection results
   - Pass/Fail per checklist item
   - Photos and attachments
   - **Files**: `lambda/qc_inspection_record/lambda_function.py`

4. **qc_hold_apply** (Week 22)
   - Place inventory on QC hold
   - Block from picking
   - **Integration**: Update inventory status

5. **qc_hold_release** (Week 23)
   - Release from QC hold
   - Make available for picking
   - **Integration**: Update inventory status

#### Month 7: Quarantine & Reporting (Weeks 24)
6. **quarantine_move** (Week 24)
   - Move failed items to quarantine
   - Track disposition (RETURN, SCRAP, REWORK)
   - **Integration**: Inventory transfer

7. **coa_upload** (Week 24)
   - Upload Certificate of Analysis
   - Link to batch/lot
   - Compliance tracking
   - **Files**: `lambda/coa_upload/lambda_function.py`

8. **qc_report** (Week 24)
   - QC metrics and trends
   - Vendor quality scores
   - Defect analysis
   - **Files**: `lambda/qc_report/lambda_function.py`

### Data Structures

```json
// QC Inspection
{
  "inspection_id": "qci-abc123",
  "organization_id": "org-c3ba6548",
  "receipt_id": "rcpt-xyz789",
  "product_id": "prd-456",
  "product_code": "MEDICINE-A",
  "batch_number": "BATCH-001",
  "quantity": 1000,
  "sample_size": 100,  // 10% sampling

  "inspection_type": "INCOMING",  // INCOMING, IN_PROCESS, FINAL, PERIODIC
  "status": "IN_PROGRESS",  // PENDING, IN_PROGRESS, COMPLETED, FAILED
  "assigned_to": "qc-inspector-01",

  "checklist": [
    {
      "check_id": "chk-001",
      "check_name": "Visual Inspection",
      "category": "PHYSICAL",
      "result": "PASS",  // PASS, FAIL, N/A, PENDING
      "notes": "No visible damage",
      "inspector": "qc-inspector-01",
      "inspected_at": "2026-05-01T10:15:00Z"
    },
    {
      "check_id": "chk-002",
      "check_name": "Temperature Log Review",
      "category": "DOCUMENTATION",
      "result": "PASS",
      "notes": "Within range 2-8°C throughout transit",
      "inspector": "qc-inspector-01",
      "inspected_at": "2026-05-01T10:20:00Z"
    },
    {
      "check_id": "chk-003",
      "check_name": "Certificate of Analysis",
      "category": "DOCUMENTATION",
      "result": "PENDING",
      "notes": "Awaiting CoA from supplier",
      "inspector": null,
      "inspected_at": null
    }
  ],

  "final_result": "PENDING",  // PASS, FAIL, PENDING, CONDITIONAL
  "decision": null,  // ACCEPT, REJECT, CONDITIONAL_ACCEPT, RETURN
  "decision_by": null,
  "decision_at": null,
  "decision_notes": "",

  "attachments": [
    {
      "attachment_id": "att-001",
      "type": "PHOTO",
      "filename": "inspection-photo-001.jpg",
      "s3_key": "attachments/qc/qci-abc123/photo-001.jpg",
      "uploaded_at": "2026-05-01T10:25:00Z"
    }
  ],

  "created_at": "2026-05-01T10:00:00Z",
  "completed_at": null
}

// Quarantine Record
{
  "quarantine_id": "quar-xyz789",
  "organization_id": "org-c3ba6548",
  "product_id": "prd-456",
  "product_code": "MEDICINE-A",
  "batch_number": "BATCH-FAIL-001",
  "quantity": 50,
  "uom": "EA",

  "reason": "FAILED_QC",  // FAILED_QC, EXPIRED, DAMAGED, RECALL
  "inspection_id": "qci-abc123",
  "failure_details": "Failed visual inspection - visible contamination",

  "disposition": "PENDING",  // PENDING, RETURN_TO_VENDOR, SCRAP, REWORK, DESTROY
  "disposition_by": null,
  "disposition_at": null,
  "disposition_notes": "",

  "quarantine_location": "loc-quarantine-01",
  "quarantine_bin": "Q-ZONE-01-BIN-05",

  "entered_at": "2026-05-02T11:00:00Z",
  "released_at": null,

  "value": {
    "cost_per_unit": 25.50,
    "total_value": 1275.00,
    "currency": "USD"
  },

  "notifications": [
    {
      "sent_to": "purchasing@example.com",
      "sent_at": "2026-05-02T11:05:00Z",
      "type": "QC_FAILURE"
    }
  ]
}
```

### S3 Structure

```
warehouse/
└── quality-control/
    └── {org_id}/
        ├── inspections/
        │   ├── {inspection_id}.json
        │   └── by-batch/
        │       └── {batch_number}/
        │           └── {inspection_id}
        ├── quarantine/
        │   ├── {quarantine_id}.json
        │   └── by-disposition/
        │       └── {disposition}/
        │           └── {quarantine_id}
        ├── certificates/
        │   └── {batch_number}/
        │       └── coa-{date}.pdf
        └── attachments/
            └── {inspection_id}/
                └── {filename}
```

### Deliverables
- ✅ 8 Lambda functions
- ✅ QC checklist templates
- ✅ Photo/document upload
- ✅ Quarantine workflow
- ✅ Compliance reporting
- ✅ Vendor quality scoring

**Estimated Effort**: 1.5 months (6 weeks)
**Priority**: 🟡 MEDIUM - Important for regulated industries

---

## PHASE B5: RETURNS MANAGEMENT (Month 7-8) 🟢 PRIORITY 4

**Why Last**: Customer service enhancement, builds on previous modules

### Operations to Build (7)

#### Week 25-26: RMA (Return Authorization)
1. **rma_create** (Week 25)
   - Create return authorization
   - Reason codes
   - Restocking fee calculation
   - **Integration**: From sales orders

2. **rma_receive** (Week 25)
   - Receive returned items
   - Verify against RMA
   - **Integration**: Inventory receipt

3. **rma_inspect** (Week 26)
   - Inspect returned items
   - Determine disposition
   - **Integration**: QC inspection

4. **rma_disposition** (Week 26)
   - Process disposition (RESTOCK, SCRAP, REPAIR)
   - Update inventory
   - **Integration**: Inventory adjustment

#### Week 26: RTV (Return to Vendor)
5. **rtv_create** (Week 26)
   - Create return to vendor
   - Link to failed QC
   - **Integration**: From quarantine

6. **rtv_ship** (Week 26)
   - Ship back to vendor
   - Track shipping
   - **Integration**: Inventory issue

7. **rma_report** (Week 26)
   - Return analytics
   - Reason code analysis
   - Customer return trends
   - **Files**: `lambda/rma_report/lambda_function.py`

### Data Structures

```json
// RMA (Return Authorization)
{
  "rma_id": "rma-abc123",
  "organization_id": "org-c3ba6548",
  "rma_number": "RMA-2026-00123",
  "customer_id": "cust-456",
  "customer_name": "ACME Corp",
  "order_id": "so-12345",
  "invoice_id": "inv-67890",

  "status": "APPROVED",  // REQUESTED, APPROVED, REJECTED, RECEIVED, COMPLETED, CANCELLED
  "return_reason": "DEFECTIVE",  // DEFECTIVE, WRONG_ITEM, DAMAGED, UNWANTED, WARRANTY

  "items": [
    {
      "rma_line_number": 1,
      "product_id": "prd-789",
      "product_code": "GADGET-002",
      "quantity": 2,
      "serial_numbers": ["SN-001", "SN-002"],
      "reason": "Product not working - screen issues",
      "disposition": "PENDING",  // PENDING, RESTOCK, SCRAP, REPAIR, REPLACE
      "restocking_fee": 0.00,
      "refund_amount": 199.98
    }
  ],

  "totals": {
    "total_items": 2,
    "subtotal": 199.98,
    "restocking_fee": 0.00,
    "refund_total": 199.98
  },

  "restocking_fee_pct": 0,  // 0% for defective, 15% for unwanted

  "created_at": "2026-06-01T09:00:00Z",
  "requested_by": "customer-service-01",
  "approved_at": "2026-06-01T09:30:00Z",
  "approved_by": "manager-01",
  "expires_at": "2026-06-31T23:59:59Z",  // 30 days

  "shipping": {
    "return_address": "Returns Dept, 123 Warehouse St",
    "tracking_number": null,
    "carrier": null,
    "received_at": null
  },

  "refund": {
    "method": "CREDIT_CARD",  // CREDIT_CARD, STORE_CREDIT, EXCHANGE
    "processed": false,
    "processed_at": null,
    "reference_id": null
  }
}

// RTV (Return to Vendor)
{
  "rtv_id": "rtv-xyz789",
  "organization_id": "org-c3ba6548",
  "rtv_number": "RTV-2026-00045",
  "vendor_id": "vendor-123",
  "vendor_name": "Supplier Co",
  "vendor_rma_number": "VENDOR-RMA-456",

  "status": "IN_TRANSIT",  // PENDING, APPROVED, SHIPPED, IN_TRANSIT, RECEIVED, CREDITED

  "items": [
    {
      "line_number": 1,
      "product_id": "prd-abc",
      "product_code": "DEFECT-WIDGET",
      "quantity": 100,
      "batch_number": "BATCH-DEFECT-001",
      "reason": "QUALITY_FAILURE",
      "qc_inspection_id": "qci-fail-123",
      "original_po": "PO-2025-789",
      "cost_per_unit": 15.50,
      "total_cost": 1550.00
    }
  ],

  "totals": {
    "total_items": 100,
    "total_cost": 1550.00,
    "expected_credit": 1550.00
  },

  "shipping": {
    "carrier": "FEDEX",
    "service": "GROUND",
    "tracking_number": "FEDEX-123456",
    "shipped_at": "2026-06-05T14:00:00Z"
  },

  "created_at": "2026-06-04T10:00:00Z",
  "approved_at": "2026-06-04T15:00:00Z",
  "completed_at": null,

  "credit": {
    "received": false,
    "credit_memo_number": null,
    "credited_at": null,
    "amount": 0.00
  }
}
```

### S3 Structure

```
warehouse/
└── returns/
    └── {org_id}/
        ├── rma/
        │   ├── {rma_id}.json
        │   └── by-status/
        │       └── {status}/
        │           └── {rma_id}
        ├── rtv/
        │   ├── {rtv_id}.json
        │   └── by-vendor/
        │       └── {vendor_id}/
        │           └── {rtv_id}
        └── indexes/
            ├── by-customer/
            │   └── {customer_id}/
            │       └── {rma_id}
            └── by-date/
                └── {yyyy-mm}/
                    └── {rma_id}
```

### Deliverables
- ✅ 7 Lambda functions
- ✅ RMA workflow
- ✅ RTV workflow
- ✅ Return analytics
- ✅ Customer portal integration
- ✅ Automated refund processing

**Estimated Effort**: 1 month (4 weeks)
**Priority**: 🟢 LOW - Nice to have, customer service enhancement

---

## Implementation Approach

### Build Strategy
1. **MVP First**: Basic functionality for each operation
2. **Iterate**: Add advanced features in subsequent releases
3. **Test Continuously**: Unit + integration tests
4. **Document As You Go**: API docs, user guides

### Lambda Pattern (Already Established)
```python
# Standard Lambda structure
from erp_common import get_s3_client, success_response, error_response
from erp_common.validation import validate_inputs
from erp_common.idempotency import with_idempotency
from aws_xray_sdk.core import xray_recorder

s3 = get_s3_client()

@xray_recorder.capture("lambda_handler")
@with_idempotency(operation='zone_create')
def lambda_handler(event, context):
    """Zone Create Lambda"""
    try:
        # Validate inputs
        inputs = validate_inputs(event)

        # Business logic
        result = create_zone(inputs)

        # Return success
        return success_response(result, 201)
    except ValidationError as e:
        return error_response('ValidationError', str(e), 400)
    except Exception as e:
        return error_response('InternalError', str(e), 500)
```

### Testing Strategy (Per Phase)
1. **Unit Tests**: Each Lambda with pytest
2. **Integration Tests**: End-to-end workflows
3. **Performance Tests**: Load testing with realistic data
4. **User Acceptance**: Real warehouse scenarios

---

## Resource Requirements

### Team
**Option 1: Solo Developer**
- Phase B2: 2 months (full-time)
- Phase B3: 3 months (full-time)
- Phase B4: 1.5 months (full-time)
- Phase B5: 1 month (full-time)
- **Total**: 7.5 months

**Option 2: 2 Developers (Parallel)**
- Dev 1: Phases B2 + B4 (3.5 months)
- Dev 2: Phases B3 + B5 (4 months)
- **Total**: 4 months (with overlap)

### AWS Costs (Additional)
**Current**: ~$340/month (with cycle counting)

**After All Phases**:
- Lambda: ~$450/month (+35 functions)
- S3: ~$75/month (more data)
- Step Functions: ~$30/month
- X-Ray: ~$15/month
- **Total**: ~$570/month

**Still 97% cheaper than commercial WMS**

---

## Success Metrics

### Technical
- ✅ All 35 Lambda functions deployed
- ✅ <100ms p50 latency
- ✅ 99.9% uptime
- ✅ 100% X-Ray coverage
- ✅ Zero data corruption

### Business
- ✅ Putaway efficiency >80%
- ✅ Pick accuracy >99.5%
- ✅ Task completion <5 min avg
- ✅ Bin utilization >75%
- ✅ QC pass rate tracking
- ✅ RMA turnaround <48 hours

---

## Quick Start - Next Steps

### This Week: Start Phase B2 (Bin Locations)

**Day 1-2: Setup**
1. Create lambda directories for 8 functions
2. Set up test data (sample zones, bins)
3. Define S3 structure

**Day 3-5: Zone Management**
4. Implement zone_create
5. Implement zone_list
6. Unit tests

**Day 6-10: Bin Management**
7. Implement bin_create
8. Implement bin_update
9. Implement bin_search
10. Integration tests

**Week 2-8: Continue implementation...**

---

## Recommended Priority

🔥 **Start with Phase B2 (Bin Locations)** - Foundation for everything else

**Rationale**:
1. Required by task management
2. Relatively simple (8 operations)
3. Builds on cycle counting patterns
4. Immediate business value (better organization)
5. Can demo quickly (2 months)

---

## Files to Create

### Documentation
- ✅ `WMS_REMAINING_PHASES_PLAN.md` (this file)
- `WMS_PHASE_B2_BIN_LOCATIONS.md` (detailed design)
- `WMS_PHASE_B3_TASK_MANAGEMENT.md` (detailed design)
- `WMS_API_REFERENCE.md` (all endpoints)

### Lambda Functions (35 total)
```
lambda/
├── zone_create/
├── zone_list/
├── zone_update/
├── bin_create/
├── bin_update/
├── bin_search/
├── bin_assign_product/
├── bin_optimize/
├── putaway_task_create/
├── putaway_task_assign/
├── putaway_task_execute/
├── putaway_task_list/
├── pick_list_create/
├── pick_task_assign/
├── pick_task_execute/
├── wave_create/
├── wave_release/
├── pack_task_create/
├── pack_task_execute/
├── task_statistics/
├── qc_inspection_create/
├── qc_inspection_assign/
├── qc_inspection_record/
├── qc_hold_apply/
├── qc_hold_release/
├── quarantine_move/
├── coa_upload/
├── qc_report/
├── rma_create/
├── rma_receive/
├── rma_inspect/
├── rma_disposition/
├── rtv_create/
├── rtv_ship/
└── rma_report/
```

---

## Summary

**Completed**: ✅ Cycle Counting (6 ops)
**Remaining**: 35 operations across 4 phases
**Time**: 7.5 months (solo) or 4 months (team of 2)
**Next Step**: Phase B2 - Bin Locations (2 months)

**Ready to start Phase B2?** 🚀

---

**Last Updated**: November 3, 2025
**Status**: Plan Complete, Ready for Implementation
**Current System Health**: 92/100
