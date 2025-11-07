# Accounts Receivable (AR) & Accounts Payable (AP) - Design Document

**Project:** Pure S3 Serverless ERP Accounting v6.0
**Module:** AR/AP - Customer & Vendor Management
**Date:** October 27, 2025
**Status:** Design Phase

---

## Table of Contents

1. [Overview](#overview)
2. [Module Architecture](#module-architecture)
3. [Master Data - Customers & Vendors](#master-data)
4. [Invoices - Sales & Purchase](#invoices)
5. [Payments](#payments)
6. [Journal Entry Integration](#journal-entry-integration)
7. [S3 Structure](#s3-structure)
8. [Lambda Functions](#lambda-functions)
9. [Aging Reports](#aging-reports)
10. [Implementation Order](#implementation-order)

---

## Overview

### Purpose

Build integrated AR (Accounts Receivable) and AP (Accounts Payable) modules that:
- Manage customers and vendors
- Create and track invoices/bills
- Process payments
- Automatically create journal entries for accounting integration
- Generate aging reports for collections and payment management

### Design Philosophy

**Unified Design Pattern:**
- AR and AP are mirror images with same structure
- Customers and Vendors share similar data models
- Sales Invoices and Purchase Bills use same invoice structure
- Customer Payments and Vendor Payments use same payment structure
- Reduces code duplication, increases consistency

**Key Principles:**
1. **Automatic JE Creation** - Every invoice and payment auto-creates journal entries
2. **Optimistic Locking** - Prevent concurrent modification issues
3. **Aging Tracking** - Track outstanding amounts by age buckets
4. **Audit Trail** - Complete history of all changes
5. **Flexible Terms** - Support various payment terms (Net 30, Net 60, etc.)

---

## Module Architecture

### AR (Accounts Receivable) - Customer Side

```
Customer Master Data
  ↓
Sales Invoice Created
  ↓
Auto-create Journal Entry:
  Debit: Accounts Receivable (Asset)
  Credit: Revenue
  ↓
Payment Received
  ↓
Auto-create Journal Entry:
  Debit: Cash/Bank (Asset)
  Credit: Accounts Receivable
```

### AP (Accounts Payable) - Vendor Side

```
Vendor Master Data
  ↓
Purchase Bill Created
  ↓
Auto-create Journal Entry:
  Debit: Expense/Inventory (Asset or Expense)
  Credit: Accounts Payable (Liability)
  ↓
Payment Made
  ↓
Auto-create Journal Entry:
  Debit: Accounts Payable
  Credit: Cash/Bank (Asset)
```

---

## Master Data

### Customer Data Model

**S3 Path:** `master-data/customers/{org-id}/{customer-code}.json`

```json
{
  "customer_id": "cust-abc123",
  "organization_id": "org-c3ba6548",
  "customer_code": "CUST-001",
  "customer_name": "Acme Corporation",
  "customer_type": "Business",

  "contact_info": {
    "email": "billing@acme.com",
    "phone": "+1-555-0100",
    "website": "https://acme.com"
  },

  "addresses": {
    "billing": {
      "street": "123 Main St",
      "city": "New York",
      "state": "NY",
      "postal_code": "10001",
      "country": "US"
    },
    "shipping": {
      "street": "456 Warehouse Rd",
      "city": "Newark",
      "state": "NJ",
      "postal_code": "07102",
      "country": "US"
    }
  },

  "payment_terms": {
    "term_type": "Net30",
    "days": 30,
    "discount_percent": 0.0,
    "discount_days": 0
  },

  "credit_limit": 50000.00,
  "currency_code": "USD",

  "ar_account": {
    "account_code": "1200",
    "account_name": "Accounts Receivable"
  },

  "balance": {
    "total_outstanding": 0.0,
    "current": 0.0,
    "days_1_30": 0.0,
    "days_31_60": 0.0,
    "days_61_90": 0.0,
    "days_over_90": 0.0,
    "last_updated": "2025-10-27T10:00:00Z"
  },

  "status": "active",

  "tax_info": {
    "tax_id": "12-3456789",
    "tax_exempt": false
  },

  "metadata": {
    "created_by": "user-123",
    "created_at": "2025-10-27T10:00:00Z",
    "updated_at": "2025-10-27T10:00:00Z",
    "version": 1
  },

  "custom_fields": {}
}
```

### Vendor Data Model

**S3 Path:** `master-data/vendors/{org-id}/{vendor-code}.json`

```json
{
  "vendor_id": "vend-xyz789",
  "organization_id": "org-c3ba6548",
  "vendor_code": "VEND-001",
  "vendor_name": "Office Supplies Inc",
  "vendor_type": "Supplier",

  "contact_info": {
    "email": "accounts@officesupplies.com",
    "phone": "+1-555-0200",
    "website": "https://officesupplies.com"
  },

  "address": {
    "street": "789 Supplier Ave",
    "city": "Chicago",
    "state": "IL",
    "postal_code": "60601",
    "country": "US"
  },

  "payment_terms": {
    "term_type": "Net30",
    "days": 30,
    "discount_percent": 2.0,
    "discount_days": 10
  },

  "currency_code": "USD",

  "ap_account": {
    "account_code": "2100",
    "account_name": "Accounts Payable"
  },

  "balance": {
    "total_outstanding": 0.0,
    "current": 0.0,
    "days_1_30": 0.0,
    "days_31_60": 0.0,
    "days_61_90": 0.0,
    "days_over_90": 0.0,
    "last_updated": "2025-10-27T10:00:00Z"
  },

  "status": "active",

  "tax_info": {
    "tax_id": "98-7654321",
    "w9_on_file": true
  },

  "bank_account": {
    "bank_name": "First National Bank",
    "account_number": "****1234",
    "routing_number": "123456789",
    "swift_code": "FNBAUS33"
  },

  "metadata": {
    "created_by": "user-123",
    "created_at": "2025-10-27T10:00:00Z",
    "updated_at": "2025-10-27T10:00:00Z",
    "version": 1
  },

  "custom_fields": {}
}
```

**Key Differences:**
- Customer has `credit_limit`, Vendor doesn't
- Customer has separate billing/shipping addresses
- Vendor has `bank_account` for payments
- Both have `balance` tracking with aging buckets

---

## Invoices

### Sales Invoice (AR)

**S3 Path:** `transactions/invoices/sales/{org-id}/{yyyy}/{mm}/{invoice-id}.json`

```json
{
  "invoice_id": "inv-abc123",
  "invoice_type": "sales",
  "organization_id": "org-c3ba6548",

  "invoice_number": "INV-2025-001",
  "invoice_date": "2025-10-27",
  "due_date": "2025-11-26",
  "period": "2025-10",

  "customer": {
    "customer_id": "cust-abc123",
    "customer_code": "CUST-001",
    "customer_name": "Acme Corporation"
  },

  "billing_address": {
    "street": "123 Main St",
    "city": "New York",
    "state": "NY",
    "postal_code": "10001",
    "country": "US"
  },

  "shipping_address": {
    "street": "456 Warehouse Rd",
    "city": "Newark",
    "state": "NJ",
    "postal_code": "07102",
    "country": "US"
  },

  "lines": [
    {
      "line_number": 1,
      "item_code": "PROD-001",
      "description": "Widget Type A",
      "quantity": 10,
      "unit_price": 100.00,
      "line_total": 1000.00,
      "revenue_account": {
        "account_code": "4100",
        "account_name": "Product Sales Revenue"
      }
    },
    {
      "line_number": 2,
      "item_code": "SERV-001",
      "description": "Installation Service",
      "quantity": 1,
      "unit_price": 250.00,
      "line_total": 250.00,
      "revenue_account": {
        "account_code": "4200",
        "account_name": "Service Revenue"
      }
    }
  ],

  "totals": {
    "subtotal": 1250.00,
    "tax_amount": 125.00,
    "discount_amount": 0.00,
    "total_amount": 1375.00,
    "paid_amount": 0.00,
    "balance_due": 1375.00,
    "currency_code": "USD"
  },

  "payment_info": {
    "payment_terms": "Net30",
    "due_days": 30
  },

  "status": "open",

  "journal_entry": {
    "journal_entry_id": "je-inv-abc123",
    "posted": true,
    "posted_at": "2025-10-27T10:00:00Z"
  },

  "payments": [],

  "metadata": {
    "created_by": "user-123",
    "created_at": "2025-10-27T10:00:00Z",
    "updated_at": "2025-10-27T10:00:00Z",
    "version": 1
  },

  "attachments": [],
  "notes": "",
  "custom_fields": {}
}
```

### Purchase Bill (AP)

**S3 Path:** `transactions/invoices/purchase/{org-id}/{yyyy}/{mm}/{bill-id}.json`

```json
{
  "bill_id": "bill-xyz789",
  "invoice_type": "purchase",
  "organization_id": "org-c3ba6548",

  "bill_number": "BILL-2025-001",
  "vendor_invoice_number": "VEND-INV-5678",
  "bill_date": "2025-10-27",
  "due_date": "2025-11-26",
  "period": "2025-10",

  "vendor": {
    "vendor_id": "vend-xyz789",
    "vendor_code": "VEND-001",
    "vendor_name": "Office Supplies Inc"
  },

  "lines": [
    {
      "line_number": 1,
      "item_code": "OFFICE-001",
      "description": "Office Supplies",
      "quantity": 100,
      "unit_price": 5.00,
      "line_total": 500.00,
      "expense_account": {
        "account_code": "6100",
        "account_name": "Office Supplies Expense"
      }
    }
  ],

  "totals": {
    "subtotal": 500.00,
    "tax_amount": 50.00,
    "discount_amount": 0.00,
    "total_amount": 550.00,
    "paid_amount": 0.00,
    "balance_due": 550.00,
    "currency_code": "USD"
  },

  "payment_info": {
    "payment_terms": "Net30",
    "due_days": 30,
    "discount_available": 11.00,
    "discount_date": "2025-11-06"
  },

  "status": "open",

  "journal_entry": {
    "journal_entry_id": "je-bill-xyz789",
    "posted": true,
    "posted_at": "2025-10-27T10:00:00Z"
  },

  "payments": [],

  "metadata": {
    "created_by": "user-123",
    "created_at": "2025-10-27T10:00:00Z",
    "updated_at": "2025-10-27T10:00:00Z",
    "version": 1
  },

  "attachments": [],
  "notes": "",
  "custom_fields": {}
}
```

**Status Values:**
- `draft` - Created but not posted
- `open` - Posted, awaiting payment
- `partial` - Partially paid
- `paid` - Fully paid
- `overdue` - Past due date
- `cancelled` - Cancelled/voided

---

## Payments

### Customer Payment (AR)

**S3 Path:** `transactions/payments/customer/{org-id}/{yyyy}/{mm}/{payment-id}.json`

```json
{
  "payment_id": "pmt-cust-123",
  "payment_type": "customer",
  "organization_id": "org-c3ba6548",

  "payment_number": "PMT-2025-001",
  "payment_date": "2025-10-27",
  "period": "2025-10",

  "customer": {
    "customer_id": "cust-abc123",
    "customer_code": "CUST-001",
    "customer_name": "Acme Corporation"
  },

  "payment_method": "check",
  "reference_number": "CHK-5678",

  "deposit_to_account": {
    "account_code": "1100",
    "account_name": "Cash - Operating Account"
  },

  "total_amount": 1375.00,
  "currency_code": "USD",

  "applied_to_invoices": [
    {
      "invoice_id": "inv-abc123",
      "invoice_number": "INV-2025-001",
      "applied_amount": 1375.00,
      "invoice_total": 1375.00,
      "remaining_balance": 0.00
    }
  ],

  "unapplied_amount": 0.00,

  "status": "cleared",

  "journal_entry": {
    "journal_entry_id": "je-pmt-cust-123",
    "posted": true,
    "posted_at": "2025-10-27T10:00:00Z"
  },

  "metadata": {
    "created_by": "user-123",
    "created_at": "2025-10-27T10:00:00Z",
    "updated_at": "2025-10-27T10:00:00Z",
    "version": 1
  },

  "notes": "",
  "attachments": []
}
```

### Vendor Payment (AP)

**S3 Path:** `transactions/payments/vendor/{org-id}/{yyyy}/{mm}/{payment-id}.json`

```json
{
  "payment_id": "pmt-vend-456",
  "payment_type": "vendor",
  "organization_id": "org-c3ba6548",

  "payment_number": "PMT-VEN-2025-001",
  "payment_date": "2025-10-27",
  "period": "2025-10",

  "vendor": {
    "vendor_id": "vend-xyz789",
    "vendor_code": "VEND-001",
    "vendor_name": "Office Supplies Inc"
  },

  "payment_method": "ach",
  "reference_number": "ACH-9012",

  "pay_from_account": {
    "account_code": "1100",
    "account_name": "Cash - Operating Account"
  },

  "total_amount": 550.00,
  "currency_code": "USD",

  "applied_to_bills": [
    {
      "bill_id": "bill-xyz789",
      "bill_number": "BILL-2025-001",
      "applied_amount": 550.00,
      "bill_total": 550.00,
      "remaining_balance": 0.00
    }
  ],

  "unapplied_amount": 0.00,

  "status": "cleared",

  "journal_entry": {
    "journal_entry_id": "je-pmt-vend-456",
    "posted": true,
    "posted_at": "2025-10-27T10:00:00Z"
  },

  "metadata": {
    "created_by": "user-123",
    "created_at": "2025-10-27T10:00:00Z",
    "updated_at": "2025-10-27T10:00:00Z",
    "version": 1
  },

  "notes": "",
  "attachments": []
}
```

**Payment Methods:**
- `cash` - Cash payment
- `check` - Check
- `ach` - ACH/Bank transfer
- `wire` - Wire transfer
- `credit_card` - Credit card
- `other` - Other method

**Payment Status:**
- `pending` - Payment recorded but not cleared
- `cleared` - Payment cleared
- `cancelled` - Payment cancelled
- `bounced` - Check bounced (customer payments only)

---

## Journal Entry Integration

### Sales Invoice → Journal Entry

**When invoice is created (status: open):**

```
Debit:  Accounts Receivable (1200)  $1,375.00
Credit: Product Sales Revenue (4100)  $1,000.00
Credit: Service Revenue (4200)        $250.00
Credit: Sales Tax Payable (2300)      $125.00
```

**Implementation:**
- Call `journal_entry_create` Lambda
- Link JE ID to invoice.journal_entry.journal_entry_id
- Description: "Sales Invoice INV-2025-001 - Acme Corporation"

### Customer Payment → Journal Entry

**When payment is received:**

```
Debit:  Cash - Operating Account (1100)  $1,375.00
Credit: Accounts Receivable (1200)        $1,375.00
```

**Implementation:**
- Call `journal_entry_create` Lambda
- Link JE ID to payment.journal_entry.journal_entry_id
- Description: "Customer Payment PMT-2025-001 - Acme Corporation"

### Purchase Bill → Journal Entry

**When bill is created (status: open):**

```
Debit:  Office Supplies Expense (6100)  $500.00
Debit:  Sales Tax Receivable (1400)     $50.00
Credit: Accounts Payable (2100)          $550.00
```

### Vendor Payment → Journal Entry

**When payment is made:**

```
Debit:  Accounts Payable (2100)          $550.00
Credit: Cash - Operating Account (1100)  $550.00
```

---

## S3 Structure

```
master-data/
  ├── customers/{org-id}/
  │   ├── CUST-001.json
  │   ├── CUST-002.json
  │   └── ...
  │
  └── vendors/{org-id}/
      ├── VEND-001.json
      ├── VEND-002.json
      └── ...

transactions/
  ├── invoices/
  │   ├── sales/{org-id}/{yyyy}/{mm}/
  │   │   ├── inv-abc123.json
  │   │   └── ...
  │   │
  │   └── purchase/{org-id}/{yyyy}/{mm}/
  │       ├── bill-xyz789.json
  │       └── ...
  │
  └── payments/
      ├── customer/{org-id}/{yyyy}/{mm}/
      │   ├── pmt-cust-123.json
      │   └── ...
      │
      └── vendor/{org-id}/{yyyy}/{mm}/
          ├── pmt-vend-456.json
          └── ...

indexes/
  ├── invoices-by-customer/{org-id}/{customer-code}/
  │   ├── inv-abc123.json (reference)
  │   └── ...
  │
  ├── invoices-by-vendor/{org-id}/{vendor-code}/
  │   ├── bill-xyz789.json (reference)
  │   └── ...
  │
  ├── invoices-by-status/{org-id}/{status}/
  │   ├── sales/ (open, paid, overdue, etc.)
  │   └── purchase/
  │
  ├── payments-by-customer/{org-id}/{customer-code}/
  │   └── ...
  │
  └── payments-by-vendor/{org-id}/{vendor-code}/
      └── ...
```

---

## Lambda Functions

### AR Functions (Accounts Receivable)

| Function | Purpose | Input | Output |
|----------|---------|-------|--------|
| **customer_create** | Create customer | Customer data | Customer ID |
| **customer_update** | Update customer | Customer code + updates | Success |
| **customer_list** | List/search customers | Filters | Customer list |
| **invoice_create** | Create sales invoice | Invoice data | Invoice ID + JE ID |
| **invoice_list** | List invoices | Filters (customer, status, date) | Invoice list |
| **payment_receive** | Record customer payment | Payment + invoice links | Payment ID + JE ID |
| **customer_aging** | AR aging report | Organization ID | Aging buckets |

### AP Functions (Accounts Payable)

| Function | Purpose | Input | Output |
|----------|---------|-------|--------|
| **vendor_create** | Create vendor | Vendor data | Vendor ID |
| **vendor_update** | Update vendor | Vendor code + updates | Success |
| **vendor_list** | List/search vendors | Filters | Vendor list |
| **bill_create** | Create purchase bill | Bill data | Bill ID + JE ID |
| **bill_list** | List bills | Filters (vendor, status, date) | Bill list |
| **payment_make** | Record vendor payment | Payment + bill links | Payment ID + JE ID |
| **vendor_aging** | AP aging report | Organization ID | Aging buckets |

### Total: 14 Lambda Functions
- 7 for AR
- 7 for AP (mirror of AR)

---

## Aging Reports

### AR Aging (Customer)

**S3 Path:** `reports/ar-aging/{org-id}/{yyyy-mm-dd}.json`

```json
{
  "report_type": "ar_aging",
  "organization_id": "org-c3ba6548",
  "as_of_date": "2025-10-27",

  "summary": {
    "total_outstanding": 15000.00,
    "current": 5000.00,
    "days_1_30": 4000.00,
    "days_31_60": 3000.00,
    "days_61_90": 2000.00,
    "days_over_90": 1000.00
  },

  "customers": [
    {
      "customer_code": "CUST-001",
      "customer_name": "Acme Corporation",
      "total_outstanding": 5000.00,
      "current": 2000.00,
      "days_1_30": 3000.00,
      "days_31_60": 0.00,
      "days_61_90": 0.00,
      "days_over_90": 0.00,
      "invoices": [
        {
          "invoice_number": "INV-2025-001",
          "invoice_date": "2025-10-27",
          "due_date": "2025-11-26",
          "days_outstanding": 0,
          "amount": 2000.00,
          "bucket": "current"
        }
      ]
    }
  ]
}
```

### AP Aging (Vendor)

Same structure as AR Aging, but for vendors and bills.

---

## Implementation Order

### Phase 1: AR (Accounts Receivable) - Week 3
1. **Customer Master Data** (30 min)
   - customer_create
   - customer_update
   - customer_list

2. **Sales Invoices** (45 min)
   - invoice_create (with JE integration)
   - invoice_list

3. **Customer Payments** (30 min)
   - payment_receive (with JE integration)

4. **Testing** (30 min)
   - Create customer
   - Create invoice
   - Verify JE created
   - Record payment
   - Verify balance updates

**Total: ~2.5 hours**

### Phase 2: AP (Accounts Payable) - Week 4
1. **Vendor Master Data** (20 min)
   - vendor_create (copy customer pattern)
   - vendor_update
   - vendor_list

2. **Purchase Bills** (30 min)
   - bill_create (copy invoice pattern)
   - bill_list

3. **Vendor Payments** (20 min)
   - payment_make (copy customer payment pattern)

4. **Testing** (20 min)
   - Create vendor
   - Create bill
   - Make payment

**Total: ~1.5 hours** (faster due to code reuse)

### Phase 3: Reports & Enhancements - Week 5
1. **Aging Reports**
   - customer_aging
   - vendor_aging

2. **Dashboards**
   - Cash flow forecast
   - Outstanding AR/AP summary

---

## Validation Rules

### Invoice Validation
- ✅ Customer/Vendor must exist and be active
- ✅ At least 1 line item required
- ✅ Revenue/Expense accounts must exist
- ✅ Line totals must match invoice total
- ✅ Due date must be >= invoice date
- ✅ Currency code must match customer/vendor currency

### Payment Validation
- ✅ Customer/Vendor must exist
- ✅ Deposit/Pay account must exist (Cash/Bank account)
- ✅ Applied amounts must not exceed invoice/bill balance
- ✅ Total applied + unapplied must equal payment amount
- ✅ Payment date must be valid
- ✅ Cannot apply payment to already-paid invoice

### Balance Update Rules
- ✅ Customer/Vendor balance updated when invoice created
- ✅ Balance decreased when payment applied
- ✅ Aging buckets recalculated based on invoice date
- ✅ Optimistic locking on all balance updates

---

## Technical Notes

### Invoice Numbering
- Auto-generated sequence: INV-{YEAR}-{SEQUENCE}
- Stored in: `sequences/{org-id}/invoice-number.json`
- Atomic increment using optimistic locking

### Payment Application
- Multiple invoices can be paid with one payment
- Unapplied amounts stored as credit on customer account
- FIFO (First In First Out) application recommended

### Journal Entry Error Handling
- If JE creation fails, invoice/payment creation should fail
- Transaction should be atomic (all or nothing)
- Retry logic with exponential backoff

### Multi-Currency Support (Future)
- Store base currency in organization config
- Convert foreign currency invoices to base currency
- Store exchange rate on invoice/payment

---

## Success Metrics

### AR Module Success Criteria
- ✅ Create customer with full address info
- ✅ Create sales invoice with multiple lines
- ✅ Verify JE auto-created (Debit AR, Credit Revenue)
- ✅ Record payment and apply to invoice
- ✅ Verify JE auto-created (Debit Cash, Credit AR)
- ✅ Verify customer balance updated correctly
- ✅ List invoices by customer, status, date range
- ✅ Calculate aging report

### AP Module Success Criteria
- ✅ Create vendor with bank info
- ✅ Create purchase bill
- ✅ Verify JE auto-created (Debit Expense, Credit AP)
- ✅ Make payment and apply to bill
- ✅ Verify JE auto-created (Debit AP, Credit Cash)
- ✅ Verify vendor balance updated correctly
- ✅ List bills by vendor, status
- ✅ Calculate aging report

---

**Next Step:** Implement AR (Customer → Invoice → Payment) using this design.
