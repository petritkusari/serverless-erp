# Quality Control Module - Design Specification

**Module**: Enterprise WMS - Quality Control
**Operations**: 8 microservices
**Enterprise Scale**: 10,000+ users, multi-tenant, compliance-critical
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

Quality Control provides inspection workflows, hold management, and quarantine processes for inventory compliance. This module enables:

- **Incoming Inspection**: QC on received goods before accepting into inventory
- **In-Process Inspection**: QC during manufacturing/assembly
- **Final Inspection**: QC before shipment to customers
- **Hold Management**: Block inventory from use until QC approved
- **Quarantine**: Segregate failed items for disposition
- **CoA Management**: Certificate of Analysis tracking
- **Compliance Reporting**: Audit trails for FDA, ISO, GMP

### Business Value

- **Regulatory Compliance**: FDA 21 CFR Part 11, ISO 9001, GMP
- **Risk Mitigation**: Prevent shipping defective products
- **Cost Reduction**: Reduce returns, recalls, warranty claims
- **Audit Readiness**: Complete QC documentation trail
- **Supplier Quality**: Track vendor quality performance
- **Customer Satisfaction**: 99.9%+ quality rate

### Regulatory Requirements

- **FDA 21 CFR Part 11**: Electronic records and signatures (pharma, medical devices)
- **ISO 9001**: Quality management systems
- **GMP**: Good Manufacturing Practices (pharma, food)
- **HACCP**: Hazard Analysis Critical Control Points (food)
- **ISO 13485**: Medical devices quality management

---

## Architecture

### Microservices Overview

```
┌─────────────────────────────────────────────────────────────┐
│                   QUALITY CONTROL MODULE                     │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  INSPECTION MANAGEMENT (3 operations)                        │
│  1. qc_inspection_create                                     │
│     └─> Create inspection for receipt/batch/shipment         │
│  2. qc_inspection_assign                                     │
│     └─> Assign inspection to QC inspector                    │
│  3. qc_inspection_record                                     │
│     └─> Record inspection results (PASS/FAIL)                │
│                                                               │
│  HOLD MANAGEMENT (2 operations)                              │
│  4. qc_hold_apply                                            │
│     └─> Apply QC hold to inventory (block usage)             │
│  5. qc_hold_release                                          │
│     └─> Release hold after approval                          │
│                                                               │
│  QUARANTINE MANAGEMENT (1 operation)                         │
│  6. quarantine_move                                          │
│     └─> Move failed items to quarantine zone                 │
│                                                               │
│  DOCUMENTATION (2 operations)                                │
│  7. coa_upload                                               │
│     └─> Upload Certificate of Analysis (CoA) from vendor     │
│  8. qc_report                                                │
│     └─> Generate QC reports and metrics                      │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

### Workflow Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                    QC INSPECTION WORKFLOW                     │
├──────────────────────────────────────────────────────────────┤
│                                                               │
│  INCOMING INSPECTION FLOW                                    │
│  Receipt → qc_hold_apply (auto) → qc_inspection_create →     │
│  → qc_inspection_assign → qc_inspection_record →             │
│  → Decision:                                                  │
│     PASS → qc_hold_release → Available for Use               │
│     FAIL → quarantine_move → Disposition                     │
│                                                               │
│  DISPOSITION OPTIONS (for failed items)                      │
│  - RETURN_TO_VENDOR (RTV)                                    │
│  - SCRAP                                                      │
│  - REWORK                                                     │
│  - USE_AS_IS (with approval)                                 │
│                                                               │
└──────────────────────────────────────────────────────────────┘
```

---

## Data Models

### 1. QC Inspection

**Purpose**: Define inspection requirements and record results

```json
{
  "inspection_id": "qci-a1b2c3d4e5f6",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "inspection_number": "QCI-2026-00123",
  "inspection_type": "INCOMING",
  "status": "IN_PROGRESS",
  "priority": "HIGH",
  "receipt_id": "rcpt-xyz789",
  "receipt_number": "RCV-2026-0045",
  "vendor_id": "vendor-123",
  "vendor_name": "ACME Suppliers",
  "product_id": "prd-abc123",
  "product_code": "WIDGET-001",
  "product_name": "Premium Widget",
  "batch_number": "BATCH-VENDOR-001",
  "quantity": 1000,
  "uom": "EA",
  "sample_size": 50,
  "sample_method": "AQL_2.5",
  "assigned_to": "user-qc-inspector01",
  "assigned_to_name": "Dr. Jane Quality",
  "assigned_at": "2026-05-01T10:05:00Z",
  "started_at": "2026-05-01T10:15:00Z",
  "completed_at": null,
  "checklist": [
    {
      "check_id": "chk-001",
      "check_name": "Visual Inspection",
      "check_type": "VISUAL",
      "required": true,
      "result": "PASS",
      "notes": "No visible damage or defects",
      "inspector": "user-qc-inspector01",
      "completed_at": "2026-05-01T10:20:00Z"
    },
    {
      "check_id": "chk-002",
      "check_name": "Dimensional Check",
      "check_type": "MEASUREMENT",
      "required": true,
      "specification": "Length: 10.0 ± 0.5 mm",
      "measured_value": "10.2 mm",
      "tolerance_met": true,
      "result": "PASS",
      "notes": "Within tolerance",
      "inspector": "user-qc-inspector01",
      "completed_at": "2026-05-01T10:25:00Z"
    },
    {
      "check_id": "chk-003",
      "check_name": "Certificate of Analysis",
      "check_type": "DOCUMENTATION",
      "required": true,
      "result": "PENDING",
      "notes": "Awaiting CoA from supplier",
      "inspector": null,
      "completed_at": null
    }
  ],
  "defects_found": 0,
  "defect_rate_pct": 0,
  "final_result": "PENDING",
  "approval_required": true,
  "approved_by": null,
  "approved_at": null,
  "disposition": null,
  "created_by": "SYSTEM",
  "created_at": "2026-05-01T10:00:00Z",
  "updated_at": "2026-05-01T10:25:00Z"
}
```

**Inspection Types**:
- **INCOMING**: Received from vendor
- **IN_PROCESS**: During manufacturing/assembly
- **FINAL**: Before shipment to customer
- **CUSTOMER_RETURN**: Returned goods inspection
- **PERIODIC**: Scheduled product testing

**Inspection Statuses**:
- **PENDING**: Created, awaiting assignment
- **ASSIGNED**: Assigned to inspector
- **IN_PROGRESS**: Inspector working on inspection
- **PENDING_APPROVAL**: Completed, awaiting manager approval
- **APPROVED**: Approved and released
- **REJECTED**: Failed inspection, quarantined

**Check Types**:
- **VISUAL**: Visual defects inspection
- **MEASUREMENT**: Dimensional or weight checks
- **FUNCTIONAL**: Performance/functionality testing
- **DOCUMENTATION**: CoA, certifications, labels
- **ENVIRONMENTAL**: Temperature, humidity logs
- **MICROBIAL**: Lab testing (pharma, food)

**S3 Path**: `organizations/{org_id}/qc-inspections/{inspection_id}.json`

---

### 2. QC Hold

**Purpose**: Block inventory from use until QC approved

```json
{
  "hold_id": "qch-m1n2o3p4q5r6",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "hold_number": "QCH-2026-00045",
  "hold_type": "QC_INSPECTION",
  "status": "ACTIVE",
  "product_id": "prd-abc123",
  "product_code": "WIDGET-001",
  "batch_number": "BATCH-VENDOR-001",
  "quantity": 1000,
  "uom": "EA",
  "location_id": "loc-qc-hold-01",
  "location_code": "QC-HOLD-01",
  "reason": "Incoming inspection pending",
  "inspection_id": "qci-a1b2c3d4e5f6",
  "reference_type": "RECEIPT",
  "reference_id": "rcpt-xyz789",
  "applied_by": "SYSTEM",
  "applied_at": "2026-05-01T09:00:00Z",
  "released_by": null,
  "released_at": null,
  "release_reason": null,
  "created_at": "2026-05-01T09:00:00Z",
  "updated_at": "2026-05-01T09:00:00Z"
}
```

**Hold Types**:
- **QC_INSPECTION**: Pending QC inspection
- **CUSTOMER_COMPLAINT**: Hold due to customer issue
- **QUALITY_ALERT**: Vendor quality alert
- **INVESTIGATION**: Under investigation
- **REGULATORY**: Regulatory hold (FDA, etc.)

**Hold Statuses**:
- **ACTIVE**: Hold in effect, inventory blocked
- **RELEASED**: Hold released, inventory available
- **EXPIRED**: Auto-released after timeout (with approval)

**S3 Path**: `organizations/{org_id}/qc-holds/{hold_id}.json`

---

### 3. Quarantine Record

**Purpose**: Track inventory in quarantine for disposition

```json
{
  "quarantine_id": "quar-s1t2u3v4w5x6",
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "quarantine_number": "QUAR-2026-00012",
  "status": "IN_QUARANTINE",
  "product_id": "prd-abc123",
  "product_code": "WIDGET-001",
  "batch_number": "BATCH-FAIL-001",
  "quantity": 50,
  "uom": "EA",
  "reason": "FAILED_QC",
  "failure_details": "Failed dimensional check - out of tolerance",
  "inspection_id": "qci-a1b2c3d4e5f6",
  "defect_type": "DIMENSIONAL",
  "defect_severity": "MAJOR",
  "from_location": "loc-warehouse01",
  "quarantine_location": "loc-quarantine-01",
  "quarantine_bin": "QUAR-ZONE-A-01",
  "disposition": "PENDING",
  "disposition_options": [
    "RETURN_TO_VENDOR",
    "SCRAP",
    "REWORK",
    "USE_AS_IS"
  ],
  "disposition_decision": null,
  "disposition_by": null,
  "disposition_date": null,
  "disposition_notes": "",
  "vendor_id": "vendor-123",
  "vendor_name": "ACME Suppliers",
  "vendor_notified": false,
  "vendor_notified_at": null,
  "cost_impact": {
    "unit_cost": 25.00,
    "total_cost": 1250.00,
    "currency": "USD"
  },
  "entered_by": "user-qc-inspector01",
  "entered_at": "2026-05-02T11:00:00Z",
  "updated_at": "2026-05-02T11:00:00Z"
}
```

**Quarantine Statuses**:
- **IN_QUARANTINE**: Currently quarantined
- **PENDING_DISPOSITION**: Awaiting decision
- **DISPOSED**: Disposition completed
- **RELEASED**: Released back to inventory (use-as-is)

**Disposition Options**:
- **RETURN_TO_VENDOR**: Create RTV, get credit/replacement
- **SCRAP**: Destroy, write off inventory
- **REWORK**: Repair/rework to meet specifications
- **USE_AS_IS**: Accept with deviation (requires approval)

**Defect Severities**:
- **CRITICAL**: Safety hazard, must scrap
- **MAJOR**: Functional failure, unusable
- **MINOR**: Cosmetic, may use with approval

**S3 Path**: `organizations/{org_id}/quarantine/{quarantine_id}.json`

---

### 4. Certificate of Analysis (CoA)

**Purpose**: Track vendor CoA documents for batches

```json
{
  "coa_id": "coa-y1z2a3b4c5d6",
  "organization_id": "org-c3ba6548",
  "coa_number": "COA-VENDOR-2026-0123",
  "vendor_id": "vendor-123",
  "vendor_name": "ACME Suppliers",
  "product_id": "prd-abc123",
  "product_code": "WIDGET-001",
  "batch_number": "BATCH-VENDOR-001",
  "manufacturing_date": "2026-04-15",
  "expiry_date": "2028-04-15",
  "test_results": [
    {
      "test_name": "Assay",
      "specification": "98.0% - 102.0%",
      "result": "99.8%",
      "pass": true
    },
    {
      "test_name": "Impurities",
      "specification": "≤ 0.5%",
      "result": "0.2%",
      "pass": true
    },
    {
      "test_name": "Moisture Content",
      "specification": "≤ 1.0%",
      "result": "0.5%",
      "pass": true
    }
  ],
  "overall_result": "PASS",
  "tested_by": "Vendor QC Lab",
  "test_date": "2026-04-20",
  "document_url": "s3://erp-bucket/coa-documents/coa-y1z2a3b4c5d6.pdf",
  "file_name": "CoA_BATCH-VENDOR-001.pdf",
  "file_size_bytes": 524288,
  "file_hash": "sha256:abc123...",
  "inspection_id": "qci-a1b2c3d4e5f6",
  "receipt_id": "rcpt-xyz789",
  "uploaded_by": "user-qc-manager01",
  "uploaded_at": "2026-05-01T14:00:00Z",
  "verified_by": "user-qc-inspector01",
  "verified_at": "2026-05-01T14:30:00Z",
  "created_at": "2026-05-01T14:00:00Z"
}
```

**S3 Paths**:
- Metadata: `organizations/{org_id}/coa/{coa_id}.json`
- Document: `organizations/{org_id}/coa-documents/{coa_id}.pdf`

---

### 5. QC Report

**Purpose**: Quality metrics and compliance reporting

```json
{
  "report_id": "qcr-t1u2v3w4x5y6",
  "organization_id": "org-c3ba6548",
  "report_type": "MONTHLY_SUMMARY",
  "report_period": {
    "start_date": "2026-05-01",
    "end_date": "2026-05-31"
  },
  "inspections": {
    "total_inspections": 125,
    "by_type": {
      "INCOMING": 85,
      "IN_PROCESS": 20,
      "FINAL": 20
    },
    "by_result": {
      "PASS": 120,
      "FAIL": 5
    },
    "pass_rate_pct": 96.0,
    "avg_inspection_time_minutes": 45
  },
  "defects": {
    "total_defects_found": 12,
    "by_type": {
      "VISUAL": 5,
      "DIMENSIONAL": 4,
      "FUNCTIONAL": 3
    },
    "by_severity": {
      "CRITICAL": 0,
      "MAJOR": 5,
      "MINOR": 7
    }
  },
  "quarantine": {
    "total_quarantined": 5,
    "total_units": 250,
    "total_value": 6250.00,
    "by_disposition": {
      "RETURN_TO_VENDOR": 3,
      "SCRAP": 1,
      "REWORK": 1
    }
  },
  "vendor_quality": [
    {
      "vendor_id": "vendor-123",
      "vendor_name": "ACME Suppliers",
      "total_receipts": 15,
      "passed_receipts": 14,
      "failed_receipts": 1,
      "quality_score": 93.3,
      "trend": "STABLE"
    }
  ],
  "generated_by": "SYSTEM",
  "generated_at": "2026-06-01T00:00:00Z"
}
```

**Report Types**:
- **DAILY_SUMMARY**: Daily inspection activity
- **WEEKLY_SUMMARY**: Weekly quality metrics
- **MONTHLY_SUMMARY**: Monthly compliance report
- **VENDOR_PERFORMANCE**: Vendor quality scorecard
- **AUDIT_TRAIL**: Compliance audit trail

**S3 Path**: `organizations/{org_id}/qc-reports/{report_id}.json`

---

## API Specifications

### 1. Create QC Inspection

**Endpoint**: `POST /qc/inspections`

**Lambda**: `qc_inspection_create`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "inspection_type": "INCOMING",
  "receipt_id": "rcpt-xyz789",
  "vendor_id": "vendor-123",
  "product_id": "prd-abc123",
  "batch_number": "BATCH-VENDOR-001",
  "quantity": 1000,
  "sample_size": 50,
  "sample_method": "AQL_2.5",
  "priority": "HIGH",
  "checklist_template": "incoming-inspection-standard",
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
    "inspection_id": "qci-a1b2c3d4e5f6",
    "inspection_number": "QCI-2026-00123",
    "inspection_type": "INCOMING",
    "product_code": "WIDGET-001",
    "batch_number": "BATCH-VENDOR-001",
    "quantity": 1000,
    "status": "PENDING",
    "created_at": "2026-05-01T10:00:00Z"
  }
}
```

**Sample Methods**:
- **AQL_1.0**: Acceptable Quality Level 1.0% (strict)
- **AQL_2.5**: Acceptable Quality Level 2.5% (standard)
- **AQL_4.0**: Acceptable Quality Level 4.0% (relaxed)
- **100_PCT**: 100% inspection (critical items)
- **SKIP_LOT**: Skip lot sampling (high confidence vendors)

**Checklist Templates** (predefined in S3):
- `incoming-inspection-standard`
- `incoming-inspection-pharma`
- `final-inspection-electronics`
- Custom templates per organization

---

### 2. Assign QC Inspection

**Endpoint**: `POST /qc/inspections/{inspection_id}/assign`

**Lambda**: `qc_inspection_assign`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "inspection_id": "qci-a1b2c3d4e5f6",
  "assigned_to": "user-qc-inspector01",
  "user_context": {
    "user_id": "user-qc-supervisor01"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "inspection_id": "qci-a1b2c3d4e5f6",
    "assigned_to": "user-qc-inspector01",
    "assigned_to_name": "Dr. Jane Quality",
    "status": "ASSIGNED",
    "assigned_at": "2026-05-01T10:05:00Z"
  }
}
```

---

### 3. Record QC Inspection

**Endpoint**: `POST /qc/inspections/{inspection_id}/record`

**Lambda**: `qc_inspection_record`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "inspection_id": "qci-a1b2c3d4e5f6",
  "checklist_results": [
    {
      "check_id": "chk-001",
      "result": "PASS",
      "notes": "No visible damage or defects"
    },
    {
      "check_id": "chk-002",
      "result": "PASS",
      "measured_value": "10.2 mm",
      "tolerance_met": true,
      "notes": "Within tolerance"
    }
  ],
  "defects_found": 0,
  "final_result": "PASS",
  "notes": "All checks passed",
  "user_context": {
    "user_id": "user-qc-inspector01"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "inspection_id": "qci-a1b2c3d4e5f6",
    "final_result": "PASS",
    "defects_found": 0,
    "defect_rate_pct": 0,
    "status": "PENDING_APPROVAL",
    "completed_at": "2026-05-01T11:00:00Z"
  }
}
```

**Logic**:
1. Validate all required checks completed
2. Calculate defect rate: (defects / sample_size) × 100
3. Determine final_result:
   - PASS: defect_rate < AQL threshold
   - FAIL: defect_rate >= AQL threshold
4. If FAIL: Auto-apply qc_hold, create quarantine_move task
5. If PASS & approval_required: status = PENDING_APPROVAL
6. If PASS & no approval: Auto-release hold

---

### 4. Apply QC Hold

**Endpoint**: `POST /qc/holds`

**Lambda**: `qc_hold_apply`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "hold_type": "QC_INSPECTION",
  "product_id": "prd-abc123",
  "batch_number": "BATCH-VENDOR-001",
  "quantity": 1000,
  "location_id": "loc-qc-hold-01",
  "reason": "Incoming inspection pending",
  "inspection_id": "qci-a1b2c3d4e5f6",
  "reference_type": "RECEIPT",
  "reference_id": "rcpt-xyz789",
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
    "hold_id": "qch-m1n2o3p4q5r6",
    "hold_number": "QCH-2026-00045",
    "product_code": "WIDGET-001",
    "batch_number": "BATCH-VENDOR-001",
    "quantity": 1000,
    "status": "ACTIVE",
    "applied_at": "2026-05-01T09:00:00Z"
  }
}
```

**Logic**:
1. Create hold record
2. Update inventory balance: `qc_hold_quantity` += quantity
3. Add to hold index for fast lookup
4. All inventory operations check holds before allowing usage

**Inventory Operations Blocked**:
- inventory_issue (cannot pick held inventory)
- inventory_transfer (cannot move held inventory)
- inventory_reserve (cannot reserve held inventory)

**Allowed Operations**:
- inventory_adjustment (with QC approval)
- quarantine_move (move to quarantine)

---

### 5. Release QC Hold

**Endpoint**: `POST /qc/holds/{hold_id}/release`

**Lambda**: `qc_hold_release`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "hold_id": "qch-m1n2o3p4q5r6",
  "release_reason": "Inspection passed, approved for use",
  "user_context": {
    "user_id": "user-qc-manager01"
  }
}
```

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "hold_id": "qch-m1n2o3p4q5r6",
    "status": "RELEASED",
    "released_by": "user-qc-manager01",
    "released_at": "2026-05-01T15:00:00Z"
  }
}
```

**Logic**:
1. Validate hold exists and is ACTIVE
2. Validate user has approval authority
3. Update hold status: RELEASED
4. Update inventory balance: `qc_hold_quantity` -= quantity, `available_quantity` += quantity
5. Remove from active holds index
6. Send notification to warehouse team

---

### 6. Move to Quarantine

**Endpoint**: `POST /qc/quarantine`

**Lambda**: `quarantine_move`

**Request Body**:
```json
{
  "organization_id": "org-c3ba6548",
  "warehouse_id": "loc-warehouse01",
  "product_id": "prd-abc123",
  "batch_number": "BATCH-FAIL-001",
  "quantity": 50,
  "reason": "FAILED_QC",
  "failure_details": "Failed dimensional check - out of tolerance",
  "inspection_id": "qci-a1b2c3d4e5f6",
  "defect_type": "DIMENSIONAL",
  "defect_severity": "MAJOR",
  "from_location": "loc-qc-hold-01",
  "quarantine_location": "loc-quarantine-01",
  "vendor_id": "vendor-123",
  "user_context": {
    "user_id": "user-qc-inspector01"
  }
}
```

**Response** (201 Created):
```json
{
  "status": "success",
  "data": {
    "quarantine_id": "quar-s1t2u3v4w5x6",
    "quarantine_number": "QUAR-2026-00012",
    "product_code": "WIDGET-001",
    "batch_number": "BATCH-FAIL-001",
    "quantity": 50,
    "quarantine_location": "QUAR-ZONE-A-01",
    "status": "IN_QUARANTINE",
    "entered_at": "2026-05-02T11:00:00Z"
  }
}
```

**Logic**:
1. Create quarantine record
2. Call inventory_transfer (move from hold location to quarantine)
3. Update inventory balance: `quarantine_quantity` += quantity
4. Send alert to QC manager for disposition decision
5. Optionally notify vendor

---

### 7. Upload Certificate of Analysis

**Endpoint**: `POST /qc/coa`

**Lambda**: `coa_upload`

**Request Body** (multipart/form-data):
```
organization_id: org-c3ba6548
vendor_id: vendor-123
product_id: prd-abc123
batch_number: BATCH-VENDOR-001
manufacturing_date: 2026-04-15
expiry_date: 2028-04-15
coa_number: COA-VENDOR-2026-0123
inspection_id: qci-a1b2c3d4e5f6
receipt_id: rcpt-xyz789
file: [binary PDF data]
user_id: user-qc-manager01
```

**Response** (201 Created):
```json
{
  "status": "success",
  "data": {
    "coa_id": "coa-y1z2a3b4c5d6",
    "coa_number": "COA-VENDOR-2026-0123",
    "product_code": "WIDGET-001",
    "batch_number": "BATCH-VENDOR-001",
    "file_name": "CoA_BATCH-VENDOR-001.pdf",
    "file_size_bytes": 524288,
    "document_url": "https://erp.example.com/coa/coa-y1z2a3b4c5d6",
    "uploaded_at": "2026-05-01T14:00:00Z"
  }
}
```

**Logic**:
1. Validate file is PDF, < 10 MB
2. Calculate SHA256 hash
3. Upload to S3: `organizations/{org_id}/coa-documents/{coa_id}.pdf`
4. Create metadata record
5. Update inspection status (mark CoA check as PASS)
6. Generate pre-signed URL for viewing (1 hour expiry)

---

### 8. Generate QC Report

**Endpoint**: `GET /qc/reports?report_type={type}&start_date={date}&end_date={date}`

**Lambda**: `qc_report`

**Query Parameters**:
- `organization_id` (required): Organization filter
- `warehouse_id` (optional): Warehouse filter
- `report_type` (required): DAILY_SUMMARY, WEEKLY_SUMMARY, MONTHLY_SUMMARY, VENDOR_PERFORMANCE
- `start_date` (required): Start date (YYYY-MM-DD)
- `end_date` (required): End date (YYYY-MM-DD)

**Response** (200 OK):
```json
{
  "status": "success",
  "data": {
    "report_id": "qcr-t1u2v3w4x5y6",
    "report_type": "MONTHLY_SUMMARY",
    "report_period": {
      "start_date": "2026-05-01",
      "end_date": "2026-05-31"
    },
    "inspections": {
      "total_inspections": 125,
      "pass_rate_pct": 96.0
    },
    "defects": {
      "total_defects_found": 12
    },
    "quarantine": {
      "total_quarantined": 5,
      "total_value": 6250.00
    },
    "vendor_quality": [...],
    "generated_at": "2026-06-01T00:00:00Z"
  }
}
```

**Logic**:
1. Query all inspections in date range
2. Aggregate by type, result, vendor
3. Calculate pass rates, defect rates
4. Calculate vendor quality scores
5. Generate PDF report (optional)
6. Cache result in S3

---

## S3 Storage Structure

```
organizations/
└── {organization_id}/
    ├── qc-inspections/
    │   ├── {inspection_id}.json
    │   ├── by-type/
    │   │   ├── INCOMING/
    │   │   ├── IN_PROCESS/
    │   │   └── FINAL/
    │   ├── by-status/
    │   │   ├── PENDING/
    │   │   ├── ASSIGNED/
    │   │   ├── IN_PROGRESS/
    │   │   ├── PENDING_APPROVAL/
    │   │   └── APPROVED/
    │   └── by-date/
    │       └── {YYYY-MM-DD}/
    │
    ├── qc-holds/
    │   ├── {hold_id}.json
    │   ├── active/
    │   │   └── {hold_id}.json
    │   └── by-product/
    │       └── {product_id}-{batch_number}.json
    │
    ├── quarantine/
    │   ├── {quarantine_id}.json
    │   ├── by-status/
    │   │   ├── IN_QUARANTINE/
    │   │   ├── PENDING_DISPOSITION/
    │   │   └── DISPOSED/
    │   └── by-vendor/
    │       └── {vendor_id}/
    │
    ├── coa/
    │   ├── {coa_id}.json (metadata)
    │   └── by-batch/
    │       └── {product_id}-{batch_number}.json
    │
    ├── coa-documents/
    │   └── {coa_id}.pdf (actual PDF files)
    │
    ├── qc-reports/
    │   ├── {report_id}.json
    │   ├── daily/
    │   │   └── {YYYY-MM-DD}.json
    │   ├── monthly/
    │   │   └── {YYYY-MM}.json
    │   └── vendor-performance/
    │       └── {vendor_id}-{YYYY-MM}.json
    │
    └── qc-checklist-templates/
        └── {template_id}.json
```

---

## Step Functions Workflows

### QCInspectionWorkflow

**Purpose**: Orchestrate inspection → hold release OR quarantine workflow

**Trigger**: qc_inspection_record (when final_result determined)

**State Machine**:
```json
{
  "Comment": "QC Inspection Result Workflow",
  "StartAt": "CheckInspectionResult",
  "States": {
    "CheckInspectionResult": {
      "Type": "Choice",
      "Choices": [
        {
          "Variable": "$.final_result",
          "StringEquals": "PASS",
          "Next": "ReleaseHold"
        },
        {
          "Variable": "$.final_result",
          "StringEquals": "FAIL",
          "Next": "MoveToQuarantine"
        }
      ]
    },
    "ReleaseHold": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:qc_hold_release",
      "Next": "NotifyWarehouse"
    },
    "MoveToQuarantine": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:quarantine_move",
      "Next": "NotifyQCManager"
    },
    "NotifyWarehouse": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sns:publish",
      "Parameters": {
        "TopicArn": "arn:aws:sns:eu-central-1:838559287915:qc-approved",
        "Subject": "QC Approved - Inventory Released",
        "Message": {
          "default": "Inspection passed. Inventory released for use."
        }
      },
      "Next": "Success"
    },
    "NotifyQCManager": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sns:publish",
      "Parameters": {
        "TopicArn": "arn:aws:sns:eu-central-1:838559287915:qc-failed",
        "Subject": "CRITICAL: QC Failed - Quarantine Action Required",
        "Message": {
          "default": "Inspection failed. Items quarantined. Disposition required."
        }
      },
      "Next": "FailedButQuarantined"
    },
    "Success": {
      "Type": "Succeed"
    },
    "FailedButQuarantined": {
      "Type": "Succeed"
    }
  }
}
```

---

## Enterprise Patterns

### 1. Idempotency

**Implementation**: SHA256-based keys for inspection creation

```python
def generate_idempotency_key(org_id, receipt_id, product_id, batch_number):
    data = f"{org_id}:{receipt_id}:{product_id}:{batch_number}"
    return hashlib.sha256(data.encode()).hexdigest()
```

---

### 2. Hold Checking

**All Inventory Operations Must Check QC Holds**

```python
def check_qc_hold(org_id, product_id, batch_number):
    """Check if inventory is on QC hold"""
    hold_key = f"{product_id}-{batch_number}"
    hold_path = f"organizations/{org_id}/qc-holds/by-product/{hold_key}.json"

    try:
        hold = json.loads(s3.get_object(Bucket=BUCKET_NAME, Key=hold_path)['Body'].read())
        if hold['status'] == 'ACTIVE':
            return hold  # Inventory on hold
    except s3.exceptions.NoSuchKey:
        pass  # No hold

    return None  # Not on hold

# Usage in inventory_issue Lambda
hold = check_qc_hold(org_id, product_id, batch_number)
if hold:
    return error_response(
        'QCHoldError',
        f'Inventory is on QC hold: {hold["hold_number"]}. Reason: {hold["reason"]}',
        423  # HTTP 423 Locked
    )
```

**Add to Existing Lambdas**:
- inventory_issue
- inventory_transfer
- inventory_reserve

---

### 3. Validation

```python
def validate_inspection_result(result):
    valid_results = ['PASS', 'FAIL', 'PENDING']
    if result not in valid_results:
        raise ValidationError(f"result must be one of: {', '.join(valid_results)}")
    return result

def validate_disposition(disposition):
    valid_dispositions = ['RETURN_TO_VENDOR', 'SCRAP', 'REWORK', 'USE_AS_IS']
    if disposition not in valid_dispositions:
        raise ValidationError(f"disposition must be one of: {', '.join(valid_dispositions)}")
    return disposition

def validate_defect_severity(severity):
    valid_severities = ['CRITICAL', 'MAJOR', 'MINOR']
    if severity not in valid_severities:
        raise ValidationError(f"severity must be one of: {', '.join(valid_severities)}")
    return severity
```

---

### 4. File Upload Security

```python
import magic

def validate_coa_file(file_content, file_name):
    """Validate CoA file upload"""
    # Check file size (max 10 MB)
    if len(file_content) > 10 * 1024 * 1024:
        raise ValidationError("File size must be < 10 MB")

    # Check file type (must be PDF)
    mime_type = magic.from_buffer(file_content, mime=True)
    if mime_type != 'application/pdf':
        raise ValidationError("File must be PDF format")

    # Check file extension
    if not file_name.lower().endswith('.pdf'):
        raise ValidationError("File must have .pdf extension")

    return True
```

---

## CloudWatch Monitoring

### Alarms

**Error Alarms** (8 Lambdas):
```bash
for func in qc_inspection_create qc_inspection_assign qc_inspection_record \
            qc_hold_apply qc_hold_release \
            quarantine_move coa_upload qc_report; do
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

**Total Alarms**: 8 Lambdas × 3 alarms = **24 CloudWatch Alarms**

---

### Custom Metrics

```python
import boto3
cloudwatch = boto3.client('cloudwatch')

# QC pass rate metric
cloudwatch.put_metric_data(
    Namespace='ERP/QualityControl',
    MetricData=[{
        'MetricName': 'InspectionPassRate',
        'Value': pass_rate_pct,
        'Unit': 'Percent',
        'Dimensions': [
            {'Name': 'OrganizationId', 'Value': org_id},
            {'Name': 'InspectionType', 'Value': inspection_type}
        ]
    }]
)

# Quarantine value metric
cloudwatch.put_metric_data(
    Namespace='ERP/QualityControl',
    MetricData=[{
        'MetricName': 'QuarantineValue',
        'Value': total_quarantine_value,
        'Unit': 'None',
        'Dimensions': [
            {'Name': 'OrganizationId', 'Value': org_id}
        ]
    }]
)
```

---

## Integration Points

### 1. Inventory Operations

**inventory_transfer**: Called by quarantine_move
**inventory_receipt**: Triggers qc_inspection_create for incoming goods
**inventory_issue**: Blocked by QC holds

---

### 2. Purchasing

**Receipt QC**: Auto-create inspection on receipt (configurable per vendor/product)
**Vendor Performance**: Track vendor quality scores

---

### 3. Returns Management (Future)

**RTV (Return to Vendor)**: Created from quarantine disposition
**Customer Returns**: Trigger inspection on RMA receipt

---

## Implementation Plan

### Month 5 - Inspection Management

**Week 21: qc_inspection_create + qc_inspection_assign**
**Week 22: qc_inspection_record + QCInspectionWorkflow**

---

### Month 6 - Hold & Quarantine Management

**Week 22: qc_hold_apply**
**Week 23: qc_hold_release + quarantine_move**

---

### Month 6 - Documentation & Reporting

**Week 24: coa_upload + qc_report**

---

### Week 24: Testing & Deployment

- Integration testing (full QC workflow)
- Compliance testing (audit trail verification)
- Deploy all 8 Lambdas + Step Functions
- Create CloudWatch alarms
- Update API Gateway

---

## Deliverables

### Lambda Functions (8)
- ✅ qc_inspection_create
- ✅ qc_inspection_assign
- ✅ qc_inspection_record
- ✅ qc_hold_apply
- ✅ qc_hold_release
- ✅ quarantine_move
- ✅ coa_upload
- ✅ qc_report

### Step Functions (1)
- ✅ QCInspectionWorkflow

### CloudWatch Alarms (24)
- 8 Lambdas × 3 alarms

### Documentation
- ✅ API specifications
- ✅ Compliance audit trail
- ✅ Vendor quality scoring
- ✅ QC checklist templates

---

**Estimated Effort**: 4 weeks (1 month) for complete quality control module

---

*Design completed: 2025-11-02*
*Target completion: 2026-06-30*
*Status: READY FOR IMPLEMENTATION*
