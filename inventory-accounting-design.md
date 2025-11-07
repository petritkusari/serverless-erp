# Phase 2: Inventory Accounting Integration Design
**Date:** 2025-10-28
**Organization:** org-c3ba6548
**Status:** Implementation in Progress

---

## Executive Summary

Phase 2 integrates the existing Inventory Management system with the GL Accounting modules to enable:
- **Purchase Orders (PO)** - Track purchase commitments
- **Goods Receipt (GR)** - Receive inventory with automatic GL posting
- **Inventory Valuation** - FIFO/LIFO/Weighted Average costing
- **Goods Issue** - Issue inventory with COGS posting
- **Stock Adjustments** - Adjust quantities with GL impact

---

## GL Account Structure for Inventory

### Required GL Accounts

| Account | Type | Description | Normal Balance |
|---------|------|-------------|----------------|
| 1300 | Asset | Inventory - Raw Materials | Debit |
| 1310 | Asset | Inventory - Finished Goods | Debit |
| 1320 | Asset | Inventory - In Transit | Debit |
| 2110 | Liability | Accrued Inventory Purchases | Credit |
| 5100 | Expense | Cost of Goods Sold (COGS) | Debit |
| 5110 | Expense | Inventory Adjustments | Debit |
| 5120 | Expense | Inventory Shrinkage | Debit |

### Journal Entry Patterns

#### 1. Goods Receipt (with Bill)
```
DR  Inventory (1300/1310)          $XXX
    CR  Accounts Payable (2100)            $XXX
```

#### 2. Goods Receipt (without Bill - Accrual)
```
DR  Inventory (1300/1310)          $XXX
    CR  Accrued Inventory (2110)           $XXX
```

#### 3. Goods Issue / Sales
```
DR  Cost of Goods Sold (5100)      $XXX
    CR  Inventory (1300/1310)              $XXX
```

#### 4. Stock Adjustment (Increase)
```
DR  Inventory (1300/1310)          $XXX
    CR  Inventory Adjustments (5110)       $XXX
```

#### 5. Stock Adjustment (Decrease)
```
DR  Inventory Adjustments (5110)   $XXX
    CR  Inventory (1300/1310)              $XXX
```

---

## Data Structures

### Purchase Order
```json
{
  "po_id": "po-xxxxx",
  "po_number": "PO-2025-XXXXX",
  "organization_id": "org-c3ba6548",
  "vendor": {
    "vendor_id": "vend-xxx",
    "vendor_code": "VEND-001",
    "vendor_name": "Supplier Inc"
  },
  "po_date": "2025-10-28",
  "delivery_date": "2025-11-15",
  "status": "open|partially_received|fully_received|cancelled",
  "lines": [
    {
      "line_number": 1,
      "product_id": "prd-xxx",
      "sku": "SKU-001",
      "description": "Product Name",
      "quantity_ordered": 100,
      "quantity_received": 0,
      "quantity_remaining": 100,
      "unit_price": 10.00,
      "line_total": 1000.00,
      "inventory_account_code": "1300"
    }
  ],
  "totals": {
    "subtotal": 1000.00,
    "tax": 100.00,
    "total": 1100.00
  },
  "receipts": [],
  "metadata": {}
}
```

### Goods Receipt
```json
{
  "gr_id": "gr-xxxxx",
  "gr_number": "GR-2025-XXXXX",
  "organization_id": "org-c3ba6548",
  "receipt_date": "2025-10-28",
  "receipt_type": "PURCHASE|TRANSFER|ADJUSTMENT|RETURN",
  "po_id": "po-xxxxx",
  "po_number": "PO-2025-XXXXX",
  "vendor": {},
  "location_id": "loc-xxx",
  "lines": [
    {
      "line_number": 1,
      "product_id": "prd-xxx",
      "sku": "SKU-001",
      "quantity_received": 100,
      "unit_cost": 10.00,
      "line_total": 1000.00,
      "inventory_account_code": "1300",
      "batch_number": "BATCH-001",
      "expiry_date": "2026-10-28"
    }
  ],
  "totals": {
    "total_quantity": 100,
    "total_value": 1000.00
  },
  "journal_entry": {
    "journal_entry_id": "je-xxx",
    "posted": true
  },
  "inventory_transactions": ["txn-xxx", "txn-yyy"],
  "status": "posted|draft|cancelled"
}
```

---

## Function Implementations

### 1. purchase_order_create
**Purpose:** Create purchase orders
**Key Features:**
- Validate vendor exists
- Validate products exist
- Calculate totals
- Store in S3: `transactions/purchase-orders/{org_id}/{yyyy}/{mm}/{po_id}.json`
- Create indexes by vendor, status
- **No GL posting** (commitment only)

### 2. purchase_order_list
**Purpose:** List and filter POs
**Filters:** vendor, status, date range

### 3. goods_receipt_create
**Purpose:** Receive inventory against PO
**Key Features:**
- Validate PO exists and is open
- Validate location exists
- Create inventory transactions (using existing inventory_manage)
- **Auto-create Journal Entry:**
  - If bill_id provided: DR Inventory, CR AP
  - If no bill: DR Inventory, CR Accrued Inventory
- Update PO quantities received
- Update PO status (open → partially_received → fully_received)
- Support FIFO/LIFO batching

### 4. goods_issue_create
**Purpose:** Issue inventory (sales, consumption)
**Key Features:**
- Validate inventory availability
- Pick batches by strategy (FEFO/FIFO/LIFO)
- Calculate COGS from batch costs
- **Auto-create Journal Entry:**
  - DR COGS, CR Inventory
- Create inventory transactions (issue type)
- Link to sales invoice if applicable

### 5. inventory_adjustment_create
**Purpose:** Adjust inventory quantities
**Key Features:**
- Physical count adjustments
- Shrinkage/damage
- **Auto-create Journal Entry:**
  - Increase: DR Inventory, CR Adjustment Income
  - Decrease: DR Adjustment Expense, CR Inventory
- Create inventory transactions (adjustment type)

---

## S3 Structure Additions

```
transactions/purchase-orders/
  └── {org_id}/
      └── {yyyy}/{mm}/
          └── {po_id}.json

transactions/goods-receipts/
  └── {org_id}/
      └── {yyyy}/{mm}/
          └── {gr_id}.json

transactions/goods-issues/
  └── {org_id}/
      └── {yyyy}/{mm}/
          └── {gi_id}.json

indexes/pos-by-vendor/
  └── {org_id}/
      └── {vendor_code}/
          └── {po_id}.json

indexes/pos-by-status/
  └── {org_id}/
      └── {status}/
          └── {po_id}.json
```

---

## Integration with Existing Functions

### Inventory Valuation Methods

**FIFO (First In, First Out):**
- Use oldest batches first for issue/COGS
- Already supported by inventory_manage function

**LIFO (Last In, First Out):**
- Use newest batches first
- Supported via picking_strategy parameter

**Weighted Average:**
- Calculate average cost from all batches
- New calculation needed

### Bill Integration

When vendor bill is created (bill_create):
- If GR already posted with accrual:
  - Reverse accrual: DR Accrued Inventory, CR AP
  - **OR** handle in bill_create to check for accrued GRs

---

## Implementation Priority

### Phase 2A (High Priority) ✅ START HERE
1. Create GL accounts for inventory
2. Implement purchase_order_create
3. Implement goods_receipt_create with GL posting
4. Test PO → GR → GL flow

### Phase 2B (Medium Priority)
5. Implement goods_issue_create with COGS posting
6. Link to sales invoice workflow
7. Test complete procure-to-sell cycle

### Phase 2C (Low Priority)
8. Implement inventory_adjustment_create
9. Implement inventory valuation reports
10. Multi-currency support for inventory

---

## Testing Scenarios

### Test 1: Purchase Order → Goods Receipt → Bill
1. Create PO for 100 units @ $10 = $1,000
2. Receive 100 units (GR with accrual)
   - JE: DR Inventory $1,000, CR Accrued Inventory $1,000
3. Create vendor bill for $1,000
   - JE: DR Accrued Inventory $1,000, CR AP $1,000
4. Verify: Inventory balance = $1,000, AP = $1,000

### Test 2: Goods Receipt with Bill
1. Create PO for 50 units @ $20 = $1,000
2. Receive 50 units with bill_id
   - JE: DR Inventory $1,000, CR AP $1,000
3. Verify: Inventory balance = $1,000, AP = $1,000

### Test 3: Goods Issue (FIFO)
1. Have inventory: Batch1 (100 units @ $10), Batch2 (50 units @ $12)
2. Issue 120 units
   - COGS: (100 × $10) + (20 × $12) = $1,240
   - JE: DR COGS $1,240, CR Inventory $1,240
3. Verify: Inventory = $360 (30 units @ $12)

---

## Next Steps

1. ✅ Create GL accounts (1300, 1310, 1320, 2110, 5100, 5110, 5120)
2. ✅ Implement purchase_order_create Lambda
3. ✅ Implement goods_receipt_create Lambda with GL integration
4. Test complete workflow
5. Document and deploy

---

**Status:** Ready to implement
**Estimated LOC:** ~1,500 lines (3 new functions)
**Dependencies:** Existing journal_entry_create, bill_create, inventory_manage

