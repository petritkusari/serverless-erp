# Bin Locations Module - Design Specification

**Module**: Enterprise WMS - Bin Locations
**Operations**: 8 microservices
**Enterprise Scale**: 10,000+ users, multi-tenant, high-volume
**Created**: 2025-11-02

---

## Table of Contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Data Models](#data-models)
4. [API Specifications](#api-specifications)
5. [S3 Storage Structure](#s3-storage-structure)
6. [Enterprise Patterns](#enterprise-patterns)
7. [CloudWatch Monitoring](#cloudwatch-monitoring)
8. [Integration Points](#integration-points)
9. [Implementation Plan](#implementation-plan)

---

## Overview

### Purpose

Bin location management provides multi-level warehouse location hierarchy for precise inventory tracking. This module enables:

- **Multi-Level Hierarchy**: Warehouse → Zone → Aisle → Rack → Shelf → Bin
- **Capacity Management**: Track weight, volume, pallet capacity
- **Slotting Optimization**: Recommend optimal product placement
- **Barcode Integration**: QR code/barcode for mobile scanning
- **Occupancy Tracking**: Real-time utilization monitoring
- **Zone-Based Organization**: Picking zones, bulk zones, receiving, shipping, quarantine

### Business Value

- **Picking Efficiency**: 40% faster with optimized bin assignments
- **Space Utilization**: 30% improvement with slotting optimization
- **Inventory Accuracy**: 99.5%+ with precise bin tracking
- **Warehouse Scalability**: Support 100,000+ bin locations
- **Mobile Workforce**: Barcode-driven warehouse operations

---

## Architecture

### Microservices Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    BIN LOCATIONS MODULE                      │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  1. zone_create                                              │
│     └─> Create warehouse zones (picking, bulk, etc.)         │
│                                                               │
│  2. zone_list                                                │
│     └─> List zones with capacity stats                       │
│                                                               │
│  3. bin_create                                               │
│     └─> Create bin with hierarchy + capacity                 │
│                                                               │
│  4. bin_update                                               │
│     └─> Update bin properties (capacity, status)             │
│                                                               │
│  5. bin_search                                               │
│     └─> Search bins (by code, zone, product, status)         │
│                                                               │
│  6. bin_assign_product                                       │
│     └─> Assign product to bin (primary/overflow locations)   │
│                                                               │
│  7. bin_transfer                                             │
│     └─> Move inventory from bin A to bin B                   │
│                                                               │
│  8. bin_optimize                                             │
│     └─> Slotting recommendations (ABC-based)                 │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

### Integration Architecture

```
API Gateway
    │
    ├─> zone_create (Lambda)
    │   └─> S3: zones/{zone_id}.json
    │
    ├─> zone_list (Lambda)
    │   └─> Read: S3 zones index
    │
    ├─> bin_create (Lambda)
    │   ├─> Read: S3 zone
    │   └─> Write: S3 bins/{bin_id}.json
    │
    ├─> bin_update (Lambda)
    │   └─> Update: S3 bin (with optimistic locking)
    │
    ├─> bin_search (Lambda)
    │   └─> Read: S3 bin indexes
    │
    ├─> bin_assign_product (Lambda)
    │   ├─> Read: S3 bin + product
    │   └─> Update: S3 bin contents
    │
    ├─> bin_transfer (Lambda)
    │   └─> Invoke: Step Function (BinTransferWorkflow)
    │       ├─> Update source bin
    │       ├─> Update destination bin
    │       └─> Create transfer transaction
    │
    └─> bin_optimize (Lambda)
        ├─> Read: S3 inventory movement history
        ├─> Read: S3 bins + products
        └─> Return: Slotting recommendations
```

---

## Data Models

### 1. Zone

**Purpose**: Logical warehouse area grouping (picking, bulk, receiving, shipping)

```json
{
  "zone_id": "zone-a1b2c3d4e5f6",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "warehouse_code": "WH-01",
  "warehouse_name": "Main Distribution Center",
  "zone_code": "PICK-A",
  "zone_name": "Picking Zone A",
  "zone_type": "PICKING",
  "description": "Fast-moving SKUs for order picking",
  "capacity": {
    "max_bins": 1000,
    "current_bins": 450,
    "utilization_pct": 45.0
  },
  "dimensions": {
    "length_m": 50,
    "width_m": 30,
    "height_m": 6
  },
  "status": "ACTIVE",
  "created_by": "user-manager01",
  "created_at": "2025-06-01T10:00:00Z",
  "updated_at": "2025-11-01T14:30:00Z"
}
```

**Zone Types**:
- **PICKING**: High-turnover items for order picking
- **BULK**: Pallet storage for reserve inventory
- **RECEIVING**: Inbound staging area
- **SHIPPING**: Outbound staging/packing area
- **QUARANTINE**: Quality hold items
- **RETURNS**: RMA/RTV processing area
- **HAZMAT**: Hazardous materials storage

**S3 Path**: `organizations/{org_id}/zones/{zone_id}.json`

---

### 2. Bin

**Purpose**: Physical storage location with precise coordinates

```json
{
  "bin_id": "bin-x1y2z3a4b5c6",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "warehouse_code": "WH-01",
  "zone_id": "zone-a1b2c3d4e5f6",
  "zone_code": "PICK-A",
  "zone_name": "Picking Zone A",
  "bin_code": "W01-A12-R05-S03-B02",
  "bin_type": "SHELF",
  "hierarchy": {
    "warehouse": "WH-01",
    "zone": "PICK-A",
    "aisle": "A12",
    "rack": "R05",
    "shelf": "S03",
    "bin": "B02"
  },
  "capacity": {
    "max_weight_kg": 50,
    "max_volume_m3": 0.5,
    "max_pallets": 0,
    "max_units": 100,
    "current_utilization_pct": 65
  },
  "dimensions": {
    "length_m": 1.0,
    "width_m": 0.5,
    "height_m": 1.0
  },
  "current_contents": [
    {
      "product_id": "prd-abc123",
      "product_code": "WIDGET-001",
      "quantity": 65,
      "uom": "EA",
      "batch_number": "BATCH-001",
      "weight_kg": 32.5,
      "last_updated": "2025-11-01T10:00:00Z"
    }
  ],
  "assigned_products": [
    {
      "product_id": "prd-abc123",
      "assignment_type": "PRIMARY",
      "assigned_at": "2025-06-15T08:00:00Z"
    }
  ],
  "status": "AVAILABLE",
  "barcode": "BIN-W01A12R05S03B02",
  "qr_code": "https://erp.example.com/bin/W01-A12-R05-S03-B02",
  "location_coordinates": {
    "x": 12.5,
    "y": 25.3,
    "z": 3.0
  },
  "picking_sequence": 125,
  "created_by": "user-warehouse-admin",
  "created_at": "2025-06-01T10:00:00Z",
  "updated_at": "2025-11-01T10:00:00Z",
  "etag": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
}
```

**Bin Types**:
- **SHELF**: Standard shelf location
- **FLOOR**: Floor storage (pallets)
- **PALLET**: Pallet rack position
- **BULK**: Bulk storage bay
- **STAGING**: Temporary staging location
- **QUARANTINE**: QC hold location

**Bin Statuses**:
- **AVAILABLE**: Ready for use, can receive inventory
- **OCCUPIED**: Contains inventory
- **FULL**: At capacity
- **DAMAGED**: Physical damage, do not use
- **RESERVED**: Reserved for specific purpose
- **INACTIVE**: Not in use

**S3 Path**: `organizations/{org_id}/bins/{bin_id}.json`

---

### 3. Product-Bin Assignment

**Purpose**: Define primary/overflow bin assignments for products

```json
{
  "assignment_id": "pba-m1n2o3p4q5r6",
  "organization_id": "org-c3ba6548",
  "product_id": "prd-abc123",
  "product_code": "WIDGET-001",
  "warehouse_id": "loc-warehouse01",
  "assignments": [
    {
      "bin_id": "bin-primary123",
      "bin_code": "W01-A01-R02-S01-B05",
      "assignment_type": "PRIMARY",
      "priority": 1,
      "assigned_at": "2025-06-01T10:00:00Z"
    },
    {
      "bin_id": "bin-overflow456",
      "bin_code": "W01-B15-R10-S02-B03",
      "assignment_type": "OVERFLOW",
      "priority": 2,
      "assigned_at": "2025-07-15T14:00:00Z"
    }
  ],
  "created_at": "2025-06-01T10:00:00Z",
  "updated_at": "2025-07-15T14:00:00Z"
}
```

**Assignment Types**:
- **PRIMARY**: Main picking location (fast-moving zone)
- **OVERFLOW**: Secondary location for excess inventory
- **BULK**: Reserve/pallet storage location

**S3 Path**: `organizations/{org_id}/product-bin-assignments/{product_id}-{warehouse_id}.json`

---

### 4. Slotting Recommendation

**Purpose**: Optimize bin assignments based on product velocity

```json
{
  "recommendation_id": "slr-s1t2u3v4w5x6",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "analysis_date": "2025-11-01T08:00:00Z",
  "analysis_period_days": 90,
  "recommendations": [
    {
      "product_id": "prd-abc123",
      "product_code": "WIDGET-001",
      "current_bin_code": "W01-B15-R10-S02-B03",
      "current_zone": "BULK",
      "recommended_bin_code": "W01-A01-R02-S01-B05",
      "recommended_zone": "PICKING",
      "reason": "HIGH_VELOCITY",
      "metrics": {
        "picks_per_day": 25,
        "pick_distance_m": 120,
        "estimated_savings_pct": 35
      },
      "priority": "HIGH"
    },
    {
      "product_id": "prd-def456",
      "product_code": "GADGET-002",
      "current_bin_code": "W01-A01-R01-S01-B01",
      "current_zone": "PICKING",
      "recommended_bin_code": "W01-B20-R15-S03-B10",
      "recommended_zone": "BULK",
      "reason": "LOW_VELOCITY",
      "metrics": {
        "picks_per_day": 0.5,
        "pick_distance_m": 15,
        "space_savings_m3": 1.2
      },
      "priority": "MEDIUM"
    }
  ],
  "total_recommendations": 2,
  "estimated_labor_savings_pct": 20,
  "estimated_space_savings_m3": 50,
  "status": "PENDING_REVIEW",
  "created_at": "2025-11-01T08:00:00Z"
}
```

**S3 Path**: `organizations/{org_id}/slotting-recommendations/{recommendation_id}.json`

---

## API Specifications

### 1. Create Zone

**Endpoint**: `POST /warehouse/zones`

**Lambda**: `zone_create`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "zone_code": "PICK-A",
  "zone_name": "Picking Zone A",
  "zone_type": "PICKING",
  "description": "Fast-moving SKUs for order picking",
  "capacity": {
    "max_bins": 1000
  },
  "dimensions": {
    "length_m": 50,
    "width_m": 30,
    "height_m": 6
  },
  "user_context": {
    "user_id": "user-manager01"
  }
}
```

**Response** (201 Created):
```json
{
  "status": "success",
  "data": {
    "zone_id": "zone-a1b2c3d4e5f6",
    "zone_code": "PICK-A",
    "zone_name": "Picking Zone A",
    "zone_type": "PICKING",
    "status": "ACTIVE",
    "created_at": "2025-06-01T10:00:00Z"
  }
}
```

**Validations**:
- `warehouse_id`: Must exist
- `zone_code`: Unique within warehouse, 2-20 chars, alphanumeric
- `zone_type`: Enum [PICKING, BULK, RECEIVING, SHIPPING, QUARANTINE, RETURNS, HAZMAT]
- `max_bins`: 1-100,000

**Idempotency Key**: `SHA256(org_id + warehouse_id + zone_code)`

---

### 2. List Zones

**Endpoint**: `GET /warehouse/zones?warehouse_id={id}&status={status}&limit=100`

**Lambda**: `zone_list`

**Query Parameters**:
- `warehouse_id` (required): Filter by warehouse
- `status` (optional): Filter by status [ACTIVE, INACTIVE]
- `limit` (optional): Default 100, max 500
- `continuation_token` (optional): For pagination

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "zones": [
      {
        "zone_id": "zone-a1b2c3d4e5f6",
        "zone_code": "PICK-A",
        "zone_name": "Picking Zone A",
        "zone_type": "PICKING",
        "capacity": {
          "max_bins": 1000,
          "current_bins": 450,
          "utilization_pct": 45.0
        },
        "status": "ACTIVE"
      }
    ],
    "total": 1,
    "next_token": null
  }
}
```

---

### 3. Create Bin

**Endpoint**: `POST /warehouse/bins`

**Lambda**: `bin_create`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "zone_id": "zone-a1b2c3d4e5f6",
  "bin_code": "W01-A12-R05-S03-B02",
  "bin_type": "SHELF",
  "hierarchy": {
    "aisle": "A12",
    "rack": "R05",
    "shelf": "S03",
    "bin": "B02"
  },
  "capacity": {
    "max_weight_kg": 50,
    "max_volume_m3": 0.5,
    "max_units": 100
  },
  "dimensions": {
    "length_m": 1.0,
    "width_m": 0.5,
    "height_m": 1.0
  },
  "picking_sequence": 125,
  "user_context": {
    "user_id": "user-warehouse-admin"
  }
}
```

**Response** (201 Created):
```json
{
  "status": "success",
  "data": {
    "bin_id": "bin-x1y2z3a4b5c6",
    "bin_code": "W01-A12-R05-S03-B02",
    "zone_code": "PICK-A",
    "barcode": "BIN-W01A12R05S03B02",
    "qr_code": "https://erp.example.com/bin/W01-A12-R05-S03-B02",
    "status": "AVAILABLE",
    "created_at": "2025-06-01T10:00:00Z"
  }
}
```

**Validations**:
- `warehouse_id`: Must exist
- `zone_id`: Must exist and belong to warehouse
- `bin_code`: Unique within warehouse, 5-50 chars
- `bin_type`: Enum [SHELF, FLOOR, PALLET, BULK, STAGING, QUARANTINE]
- `hierarchy`: All fields required (aisle, rack, shelf, bin)
- `capacity.max_weight_kg`: 0-10,000 kg
- `capacity.max_volume_m3`: 0-100 m³

**Auto-Generated**:
- `barcode`: "BIN-{bin_code}"
- `qr_code`: URL with bin_code

**Idempotency Key**: `SHA256(org_id + warehouse_id + bin_code)`

---

### 4. Update Bin

**Endpoint**: `PUT /warehouse/bins/{bin_id}`

**Lambda**: `bin_update`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "bin_id": "bin-x1y2z3a4b5c6",
  "capacity": {
    "max_weight_kg": 75,
    "max_units": 150
  },
  "status": "AVAILABLE",
  "etag": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "user_context": {
    "user_id": "user-warehouse-admin"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "bin_id": "bin-x1y2z3a4b5c6",
    "bin_code": "W01-A12-R05-S03-B02",
    "capacity": {
      "max_weight_kg": 75,
      "max_units": 150
    },
    "status": "AVAILABLE",
    "updated_at": "2025-11-01T10:00:00Z",
    "etag": "new-etag-value"
  }
}
```

**Updatable Fields**:
- `capacity`: All capacity fields
- `status`: Enum [AVAILABLE, OCCUPIED, FULL, DAMAGED, RESERVED, INACTIVE]
- `picking_sequence`: Integer

**Optimistic Locking**: Required (must provide correct ETag)

**Not Updatable**:
- `bin_code`, `warehouse_id`, `zone_id`, `hierarchy`, `barcode`

---

### 5. Search Bins

**Endpoint**: `GET /warehouse/bins/search?query={query}&zone_id={zone}&status={status}&limit=100`

**Lambda**: `bin_search`

**Query Parameters**:
- `warehouse_id` (required): Filter by warehouse
- `query` (optional): Search by bin_code (partial match)
- `zone_id` (optional): Filter by zone
- `product_id` (optional): Find bins containing product
- `status` (optional): Filter by status
- `limit` (optional): Default 100, max 500
- `continuation_token` (optional): For pagination

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "bins": [
      {
        "bin_id": "bin-x1y2z3a4b5c6",
        "bin_code": "W01-A12-R05-S03-B02",
        "zone_code": "PICK-A",
        "status": "OCCUPIED",
        "capacity": {
          "current_utilization_pct": 65
        },
        "current_contents": [
          {
            "product_id": "prd-abc123",
            "product_code": "WIDGET-001",
            "quantity": 65
          }
        ]
      }
    ],
    "total": 1,
    "next_token": null
  }
}
```

**Search Logic**:
- `query`: Partial match on bin_code (e.g., "A12" matches all bins in aisle A12)
- `product_id`: Search `current_contents` array
- Combine filters with AND logic

---

### 6. Assign Product to Bin

**Endpoint**: `POST /warehouse/bins/assign-product`

**Lambda**: `bin_assign_product`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "product_id": "prd-abc123",
  "warehouse_id": "loc-warehouse01",
  "bin_id": "bin-x1y2z3a4b5c6",
  "assignment_type": "PRIMARY",
  "user_context": {
    "user_id": "user-warehouse-admin"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "assignment_id": "pba-m1n2o3p4q5r6",
    "product_id": "prd-abc123",
    "product_code": "WIDGET-001",
    "bin_id": "bin-x1y2z3a4b5c6",
    "bin_code": "W01-A12-R05-S03-B02",
    "assignment_type": "PRIMARY",
    "assigned_at": "2025-06-01T10:00:00Z"
  }
}
```

**Assignment Rules**:
- Product can have 1 PRIMARY + multiple OVERFLOW + multiple BULK bins
- Cannot assign PRIMARY if another PRIMARY exists (must remove first)
- Bin must have sufficient capacity

**Validations**:
- `product_id`: Must exist
- `bin_id`: Must exist and be AVAILABLE or OCCUPIED
- `assignment_type`: Enum [PRIMARY, OVERFLOW, BULK]

---

### 7. Bin Transfer

**Endpoint**: `POST /warehouse/bins/transfer`

**Lambda**: `bin_transfer`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "product_id": "prd-abc123",
  "quantity": 50,
  "from_bin_id": "bin-source123",
  "to_bin_id": "bin-dest456",
  "batch_number": "BATCH-001",
  "reason": "REPLENISHMENT",
  "notes": "Moving to picking zone",
  "user_context": {
    "user_id": "user-warehouse-staff"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "transfer_id": "xfr-t1u2v3w4x5y6",
    "product_id": "prd-abc123",
    "quantity": 50,
    "from_bin_code": "W01-B15-R10-S02-B03",
    "to_bin_code": "W01-A01-R02-S01-B05",
    "status": "COMPLETED",
    "created_at": "2025-11-01T10:00:00Z"
  }
}
```

**Logic**:
1. Validate source bin has sufficient quantity
2. Validate destination bin has capacity
3. Invoke Step Function: `BinTransferWorkflow`
4. Step Function:
   - Update source bin (remove quantity)
   - Update destination bin (add quantity)
   - Create transfer transaction record
5. Return result

**Transfer Reasons**:
- REPLENISHMENT: Moving from bulk to picking
- CONSOLIDATION: Combining partial pallets
- RELOCATION: Moving to different zone
- CYCLE_COUNT: Moving for physical count

---

### 8. Bin Optimization (Slotting)

**Endpoint**: `POST /warehouse/bins/optimize`

**Lambda**: `bin_optimize`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "analysis_period_days": 90,
  "min_picks_threshold": 5,
  "user_context": {
    "user_id": "user-warehouse-manager"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "recommendation_id": "slr-s1t2u3v4w5x6",
    "warehouse_id": "loc-warehouse01",
    "analysis_date": "2025-11-01T08:00:00Z",
    "recommendations": [
      {
        "product_id": "prd-abc123",
        "product_code": "WIDGET-001",
        "current_bin_code": "W01-B15-R10-S02-B03",
        "recommended_bin_code": "W01-A01-R02-S01-B05",
        "reason": "HIGH_VELOCITY",
        "priority": "HIGH",
        "estimated_savings_pct": 35
      }
    ],
    "total_recommendations": 1,
    "estimated_labor_savings_pct": 20,
    "created_at": "2025-11-01T08:00:00Z"
  }
}
```

**Analysis Logic**:
1. Query inventory transactions (last 90 days)
2. Calculate picks per day for each product
3. Classify products:
   - **High Velocity**: >10 picks/day → Picking zone (close to packing)
   - **Medium Velocity**: 2-10 picks/day → Forward pick zone
   - **Low Velocity**: <2 picks/day → Bulk zone
4. Recommend moves based on:
   - Product velocity vs current zone
   - Pick distance optimization
   - Space utilization
5. Prioritize by potential savings

**ABC Classification**:
- **A Items** (top 20% by picks): Primary picking zones, eye-level shelves
- **B Items** (next 30% by picks): Secondary picking zones
- **C Items** (bottom 50% by picks): Bulk storage, high shelves

---

## S3 Storage Structure

```
organizations/
└── {organization_id}/
    ├── zones/
    │   ├── {zone_id}.json
    │   ├── by-warehouse/
    │   │   └── {warehouse_id}/
    │   │       └── {zone_id}.json
    │   └── index.json
    │
    ├── bins/
    │   ├── {bin_id}.json
    │   ├── by-warehouse/
    │   │   └── {warehouse_id}/
    │   │       └── {bin_id}.json
    │   ├── by-zone/
    │   │   └── {zone_id}/
    │   │       └── {bin_id}.json
    │   ├── by-status/
    │   │   ├── AVAILABLE/
    │   │   ├── OCCUPIED/
    │   │   ├── FULL/
    │   │   └── DAMAGED/
    │   └── by-barcode/
    │       └── {barcode}.json (reference to bin_id)
    │
    ├── product-bin-assignments/
    │   ├── {product_id}-{warehouse_id}.json
    │   └── by-product/
    │       └── {product_id}/
    │           └── {warehouse_id}.json
    │
    ├── bin-transfers/
    │   ├── {transfer_id}.json
    │   └── by-date/
    │       └── {YYYY-MM-DD}/
    │           └── {transfer_id}.json
    │
    └── slotting-recommendations/
        ├── {recommendation_id}.json
        └── latest/
            └── {warehouse_id}.json
```

---

## Enterprise Patterns

### 1. Idempotency

**Implementation**: SHA256-based keys for create operations

**Example** (bin_create):
```python
def generate_idempotency_key(org_id, warehouse_id, bin_code):
    data = f"{org_id}:{warehouse_id}:{bin_code}"
    return hashlib.sha256(data.encode()).hexdigest()

# Check for duplicate
idempotency_key = generate_idempotency_key(org_id, warehouse_id, bin_code)
idempotency_path = f"organizations/{org_id}/idempotency/bin_create/{idempotency_key}.json"

try:
    existing = s3.get_object(Bucket=BUCKET_NAME, Key=idempotency_path)
    return json.loads(existing['Body'].read())  # Return existing bin
except s3.exceptions.NoSuchKey:
    pass  # New bin, continue

# After creation
s3.put_object(
    Bucket=BUCKET_NAME,
    Key=idempotency_path,
    Body=json.dumps({'bin_id': bin_id, 'created_at': timestamp}),
    ContentType='application/json'
)
```

---

### 2. Optimistic Locking

**Required for**: `bin_update` (concurrent capacity updates)

**Implementation**:
```python
def update_bin(bin_id, updates, provided_etag):
    """Update bin with optimistic locking"""
    # Read current bin
    bin_path = f"organizations/{org_id}/bins/{bin_id}.json"
    response = s3.get_object(Bucket=BUCKET_NAME, Key=bin_path)
    bin_data = json.loads(response['Body'].read())
    current_etag = response['ETag'].strip('"')

    # Check ETag match
    if current_etag != provided_etag:
        raise ConcurrentModificationError(
            f"Bin has been modified. Please refresh and try again. "
            f"Expected ETag: {provided_etag}, Current ETag: {current_etag}"
        )

    # Apply updates
    bin_data.update(updates)
    bin_data['updated_at'] = get_current_timestamp()

    # Write with new ETag
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=bin_path,
        Body=json.dumps(bin_data),
        ContentType='application/json'
    )

    # Return updated bin with new ETag
    new_response = s3.get_object(Bucket=BUCKET_NAME, Key=bin_path)
    return json.loads(new_response['Body'].read()), new_response['ETag'].strip('"')
```

---

### 3. Pagination

**Required for**: `zone_list`, `bin_search`

**Example**:
```python
def search_bins(warehouse_id, filters, limit=100, continuation_token=None):
    """Search bins with pagination"""
    prefix = f"organizations/{org_id}/bins/by-warehouse/{warehouse_id}/"

    params = {
        'Bucket': BUCKET_NAME,
        'Prefix': prefix,
        'MaxKeys': limit
    }

    if continuation_token:
        params['ContinuationToken'] = continuation_token

    response = s3.list_objects_v2(**params)

    bins = []
    for obj in response.get('Contents', []):
        bin_data = json.loads(s3.get_object(Bucket=BUCKET_NAME, Key=obj['Key'])['Body'].read())

        # Apply filters
        if apply_filters(bin_data, filters):
            bins.append(bin_data)

    return {
        'bins': bins,
        'next_token': response.get('NextContinuationToken'),
        'total': len(bins)
    }
```

---

### 4. Validation

```python
import re

def validate_bin_code(bin_code):
    """Validate bin code format"""
    if not re.match(r'^[A-Z0-9]{2,3}-[A-Z0-9]{2,5}-[A-Z0-9]{2,5}-[A-Z0-9]{2,5}-[A-Z0-9]{2,5}$', bin_code):
        raise ValidationError(f"Invalid bin_code format: {bin_code}")
    return bin_code

def validate_capacity(capacity):
    """Validate capacity constraints"""
    if capacity.get('max_weight_kg', 0) < 0 or capacity.get('max_weight_kg', 0) > 10000:
        raise ValidationError("max_weight_kg must be 0-10,000 kg")

    if capacity.get('max_volume_m3', 0) < 0 or capacity.get('max_volume_m3', 0) > 100:
        raise ValidationError("max_volume_m3 must be 0-100 m³")

    return capacity

def validate_zone_type(zone_type):
    """Validate zone type"""
    valid_types = ['PICKING', 'BULK', 'RECEIVING', 'SHIPPING', 'QUARANTINE', 'RETURNS', 'HAZMAT']
    if zone_type not in valid_types:
        raise ValidationError(f"zone_type must be one of: {', '.join(valid_types)}")
    return zone_type
```

---

### 5. Capacity Tracking

**Auto-Calculate Utilization**:
```python
def calculate_bin_utilization(bin_data):
    """Calculate current bin utilization"""
    total_weight = sum(item.get('weight_kg', 0) for item in bin_data.get('current_contents', []))
    total_units = sum(item.get('quantity', 0) for item in bin_data.get('current_contents', []))

    max_weight = bin_data['capacity'].get('max_weight_kg', 0)
    max_units = bin_data['capacity'].get('max_units', 0)

    utilization_pct = 0
    if max_weight > 0:
        utilization_pct = (total_weight / max_weight) * 100
    elif max_units > 0:
        utilization_pct = (total_units / max_units) * 100

    return round(utilization_pct, 2)

# Update bin status based on utilization
def update_bin_status(bin_data):
    """Auto-update bin status based on contents"""
    utilization = calculate_bin_utilization(bin_data)

    if utilization >= 100:
        bin_data['status'] = 'FULL'
    elif utilization > 0:
        bin_data['status'] = 'OCCUPIED'
    else:
        bin_data['status'] = 'AVAILABLE'

    bin_data['capacity']['current_utilization_pct'] = utilization
    return bin_data
```

---

## CloudWatch Monitoring

### Alarms

**Error Alarms** (8 Lambdas):
```bash
for func in zone_create zone_list bin_create bin_update bin_search bin_assign_product bin_transfer bin_optimize; do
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

**Duration Alarms**:
```bash
for func in zone_create zone_list bin_create bin_update bin_search bin_assign_product bin_transfer bin_optimize; do
  aws cloudwatch put-metric-alarm \
    --alarm-name ${func}-duration \
    --metric-name Duration \
    --namespace AWS/Lambda \
    --statistic p99 \
    --period 300 \
    --threshold 3000 \
    --comparison-operator GreaterThanThreshold \
    --dimensions Name=FunctionName,Value=${func} \
    --evaluation-periods 2
done
```

**Total Alarms**: 8 Lambdas × 3 alarms = **24 CloudWatch Alarms**

---

### Custom Metrics

```python
import boto3
cloudwatch = boto3.client('cloudwatch')

# Bin utilization metric
cloudwatch.put_metric_data(
    Namespace='ERP/Warehouse',
    MetricData=[{
        'MetricName': 'BinUtilization',
        'Value': utilization_pct,
        'Unit': 'Percent',
        'Dimensions': [
            {'Name': 'OrganizationId', 'Value': org_id},
            {'Name': 'WarehouseId', 'Value': warehouse_id},
            {'Name': 'ZoneId', 'Value': zone_id}
        ]
    }]
)
```

---

## Integration Points

### 1. Inventory Operations

**inventory_receipt**: Must specify `bin_id` for putaway
**inventory_transfer**: Uses `bin_transfer` for bin-to-bin moves
**inventory_balance**: Enhanced with bin location tracking

---

### 2. Task Management (Future Module)

**putaway_task_create**: Creates tasks to move inventory to bins
**pick_task_create**: Creates tasks to pick from specific bins

---

### 3. Cycle Counting

**cycle_count_sheet_generate**: Includes bin locations in count sheets
**cycle_count_record**: Records count by bin location

---

## Implementation Plan

### Week 9: Zone Management

**Day 1-2: zone_create**
- Implement Lambda function
- S3 storage structure
- Validation + idempotency

**Day 3-4: zone_list**
- Implement Lambda function
- Pagination support
- Capacity aggregation

**Day 5: Testing + Deployment**
- Unit tests
- Integration tests
- Deploy + create alarms

---

### Week 10: Bin CRUD

**Day 6-8: bin_create**
- Implement Lambda function
- Barcode/QR code generation
- Hierarchy validation

**Day 9-10: bin_update**
- Implement Lambda function
- Optimistic locking
- Status management

---

### Week 11: Bin Search & Assignment

**Day 11-13: bin_search**
- Implement Lambda function
- Multi-criteria search
- Pagination

**Day 14-15: bin_assign_product**
- Implement Lambda function
- Assignment rules (PRIMARY/OVERFLOW/BULK)
- Capacity validation

---

### Week 12: Transfer & Optimization

**Day 16-18: bin_transfer**
- Implement Lambda function
- Create BinTransferWorkflow (Step Functions)
- Integration with inventory

**Day 19-20: bin_optimize**
- Implement Lambda function
- Slotting analysis algorithm
- ABC classification logic

---

### Week 13: Testing & Deployment

**Day 21-23: Integration Testing**
- Full workflow tests
- Performance testing (100,000 bins)
- Capacity tracking accuracy

**Day 24-25: Production Deployment**
- Deploy all 8 Lambdas
- Deploy BinTransferWorkflow
- Create CloudWatch alarms
- Update API Gateway

---

## Deliverables

### Lambda Functions (8)
- ✅ zone_create
- ✅ zone_list
- ✅ bin_create
- ✅ bin_update
- ✅ bin_search
- ✅ bin_assign_product
- ✅ bin_transfer
- ✅ bin_optimize

### Step Functions (1)
- ✅ BinTransferWorkflow

### CloudWatch Alarms (24)
- 8 Lambdas × 3 alarms

### Documentation
- ✅ API specifications
- ✅ Data models
- ✅ Integration guide
- ✅ Slotting algorithm documentation

---

**Estimated Effort**: 5 weeks for complete bin locations module

---

*Design completed: 2025-11-02*
*Target completion: 2026-02-15*
*Status: READY FOR IMPLEMENTATION*
