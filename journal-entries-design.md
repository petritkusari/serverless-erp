# Journal Entries - Data Model & Implementation Design

## 1. Overview

Journal Entries are the foundation of double-entry bookkeeping. Every transaction in the system must balance (debits = credits) and update the affected account balances. This design provides a complete implementation for posting, validating, and tracking journal entries.

**Status in v6.0 Roadmap:** Week 2 - HIGH PRIORITY

## 2. Current State

**Existing:** Basic journal entry structure exists in `org-{org-id}/transactions/journal-entries/`
**Missing:**
- Full validation (debits = credits)
- Account balance updates
- Reversal entries
- Period close enforcement
- Complete CRUD operations

## 3. Proposed S3 Structure

```
/transactions/journal-entries/
  org-{org-id}/
    {YYYY}/
      {MM}/
        {DD}/
          {je-id}.json          # Individual journal entry

/transactions/account-balances/
  org-{org-id}/
    {account-code}.json         # Current balance (updated on each JE)

/transactions/periods/
  org-{org-id}/
    {YYYY}/
      {MM}/
        period.json             # Period status (open/closed)

/indexes/journal-entries-by-account/
  org-{org-id}/
    {account-code}/
      {YYYY}/{MM}/
        {je-id}.json            # JE affecting this account

/indexes/journal-entries-by-status/
  org-{org-id}/
    {status}/                   # posted/draft/reversed
      {je-id}.json
```

## 4. Journal Entry Data Model

### Journal Entry Record
**File:** `/transactions/journal-entries/org-{org-id}/{YYYY}/{MM}/{DD}/{je-id}.json`

```json
{
  "journal_entry_id": "je-abc123",
  "organization_id": "org-c3ba6548",
  "entry_date": "2025-10-27",
  "posting_date": "2025-10-27",
  "period": "2025-10",
  "description": "Invoice #INV-001 - Payment from Acme Corp",
  "reference_number": "INV-001",
  "source_type": "MANUAL",
  "status": "posted",

  "lines": [
    {
      "line_number": 1,
      "account_code": "1000",
      "account_id": "acc-xyz789",
      "account_name": "Cash and Bank",
      "debit": 1000.00,
      "credit": 0.00,
      "description": "Payment received",
      "currency_code": "EUR"
    },
    {
      "line_number": 2,
      "account_code": "1100",
      "account_id": "acc-abc456",
      "account_name": "Accounts Receivable",
      "debit": 0.00,
      "credit": 1000.00,
      "description": "Clear receivable",
      "currency_code": "EUR"
    }
  ],

  "totals": {
    "total_debit": 1000.00,
    "total_credit": 1000.00,
    "is_balanced": true,
    "currency_code": "EUR"
  },

  "reversal_info": {
    "is_reversal": false,
    "reversed_by": null,
    "reversal_entry_id": null,
    "reversal_date": null
  },

  "metadata": {
    "created_by": "user-123",
    "created_at": "2025-10-27T14:30:00Z",
    "posted_by": "user-123",
    "posted_at": "2025-10-27T14:30:05Z",
    "version": 1
  },

  "attachments": [],
  "tags": ["customer-payment", "invoice"],
  "custom_fields": {}
}
```

### Field Descriptions

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `journal_entry_id` | string | Yes | Unique identifier (je-{uuid}) |
| `organization_id` | string | Yes | Organization this JE belongs to |
| `entry_date` | date | Yes | Date of transaction (YYYY-MM-DD) |
| `posting_date` | date | Yes | Date posted to GL |
| `period` | string | Yes | Accounting period (YYYY-MM) |
| `description` | string | Yes | Overall description of transaction |
| `reference_number` | string | No | External reference (invoice #, receipt #) |
| `source_type` | enum | Yes | MANUAL, INVOICE, PAYMENT, ADJUSTMENT, REVERSAL |
| `status` | enum | Yes | draft, posted, reversed |
| `lines[]` | array | Yes | Journal entry lines (min 2) |
| `totals` | object | Yes | Validation totals |
| `reversal_info` | object | Yes | Reversal tracking |
| `metadata` | object | Yes | Audit trail |

### Journal Entry Line Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `line_number` | integer | Yes | Line sequence number |
| `account_code` | string | Yes | GL account code |
| `account_id` | string | Yes | GL account ID |
| `account_name` | string | Yes | Account name (for display) |
| `debit` | decimal | Yes | Debit amount (0 if credit) |
| `credit` | decimal | Yes | Credit amount (0 if debit) |
| `description` | string | No | Line-specific description |
| `currency_code` | string | Yes | Currency (EUR, USD, etc.) |

## 5. Account Balance Record

**File:** `/transactions/account-balances/org-{org-id}/{account-code}.json`

```json
{
  "account_code": "1000",
  "account_id": "acc-xyz789",
  "organization_id": "org-c3ba6548",
  "account_name": "Cash and Bank",
  "account_type": "Asset",
  "normal_balance": "Debit",

  "balance": {
    "debit_total": 15000.00,
    "credit_total": 5000.00,
    "net_balance": 10000.00,
    "last_updated": "2025-10-27T14:30:05Z",
    "last_entry_id": "je-abc123"
  },

  "period_balances": {
    "2025-10": {
      "opening_balance": 8000.00,
      "period_debits": 7000.00,
      "period_credits": 5000.00,
      "closing_balance": 10000.00
    }
  },

  "metadata": {
    "last_updated": "2025-10-27T14:30:05Z",
    "version": 5
  }
}
```

## 6. Validation Rules

### Debit/Credit Balance
```
RULE: total_debit MUST EQUAL total_credit
ERROR: "Journal entry is not balanced. Debits: {debit}, Credits: {credit}"
```

### Minimum Lines
```
RULE: lines.length >= 2
ERROR: "Journal entry must have at least 2 lines (double-entry bookkeeping)"
```

### Account Existence
```
RULE: Each line.account_code must exist in master-data/accounts
ERROR: "Account '{account_code}' not found"
```

### Account Active Status
```
RULE: Each account must have is_active = true
ERROR: "Account '{account_code}' is inactive"
```

### Period Status
```
RULE: Period must not be closed
ERROR: "Cannot post to closed period {period}"
```

### Line Validation
```
RULE: Each line must have EITHER debit > 0 OR credit > 0 (not both, not neither)
ERROR: "Line {line_number}: must have either debit or credit amount"
```

### Amount Precision
```
RULE: Amounts must have max 2 decimal places
RULE: Amounts must be positive numbers
ERROR: "Invalid amount format"
```

## 7. Lambda Functions to Implement

### 7.1 journal_entry_create

**Purpose:** Create and post journal entry with full validation

**Input:**
```json
{
  "organization_id": "org-c3ba6548",
  "entry_date": "2025-10-27",
  "description": "Invoice #INV-001 - Payment from Acme Corp",
  "reference_number": "INV-001",
  "source_type": "MANUAL",
  "lines": [
    {
      "account_code": "1000",
      "debit": 1000.00,
      "credit": 0.00,
      "description": "Payment received"
    },
    {
      "account_code": "1100",
      "debit": 0.00,
      "credit": 1000.00,
      "description": "Clear receivable"
    }
  ],
  "user_id": "user-123"
}
```

**Process:**
1. Validate required fields
2. Validate minimum 2 lines
3. Calculate total debits and credits
4. Validate debits = credits
5. Validate all accounts exist and are active
6. Validate period is open
7. Generate journal_entry_id
8. Enrich lines with account details
9. Set posting_date and period
10. Write journal entry to S3
11. **Update account balances** (critical!)
12. Create indexes
13. Create audit log

**Output:**
```json
{
  "journal_entry_id": "je-abc123",
  "status": "posted",
  "entry_date": "2025-10-27",
  "posting_date": "2025-10-27",
  "total_debit": 1000.00,
  "total_credit": 1000.00,
  "is_balanced": true,
  "accounts_updated": ["1000", "1100"],
  "s3_key": "transactions/journal-entries/org-c3ba6548/2025/10/27/je-abc123.json"
}
```

### 7.2 journal_entry_list

**Purpose:** List/search journal entries with filtering

**Input (Query Parameters):**
```
?organization_id=org-c3ba6548
&period=2025-10
&account_code=1000
&status=posted
&from_date=2025-10-01
&to_date=2025-10-31
&page=1
&page_size=50
```

**Process:**
1. Validate organization_id
2. If account_code provided, use account index
3. If period provided, filter by period folder
4. If status provided, use status index
5. Apply date range filter
6. Sort by posting_date desc
7. Paginate results

**Output:**
```json
{
  "organization_id": "org-c3ba6548",
  "total_count": 15,
  "page": 1,
  "page_size": 50,
  "total_pages": 1,
  "entries": [
    {
      "journal_entry_id": "je-abc123",
      "entry_date": "2025-10-27",
      "posting_date": "2025-10-27",
      "description": "Invoice #INV-001",
      "reference_number": "INV-001",
      "total_debit": 1000.00,
      "total_credit": 1000.00,
      "status": "posted"
    }
  ]
}
```

### 7.3 journal_entry_reverse

**Purpose:** Create reversal entry for a posted journal entry

**Input:**
```json
{
  "organization_id": "org-c3ba6548",
  "original_entry_id": "je-abc123",
  "reversal_date": "2025-10-28",
  "reversal_reason": "Correction - incorrect amount",
  "user_id": "user-123"
}
```

**Process:**
1. Validate original entry exists and is posted
2. Validate not already reversed
3. Validate reversal period is open
4. Read original entry
5. Create new entry with debits/credits swapped
6. Set is_reversal = true
7. Link to original entry
8. Post reversal entry
9. Update original entry status
10. Update account balances (reverse the effect)

**Output:**
```json
{
  "reversal_entry_id": "je-xyz789",
  "original_entry_id": "je-abc123",
  "reversal_date": "2025-10-28",
  "status": "posted",
  "accounts_updated": ["1000", "1100"]
}
```

### 7.4 account_balance_update (Internal Function)

**Purpose:** Update account balance after journal entry posting

**Input:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1000",
  "journal_entry_id": "je-abc123",
  "debit_amount": 1000.00,
  "credit_amount": 0.00,
  "entry_date": "2025-10-27",
  "period": "2025-10"
}
```

**Process:**
1. Read current account balance (or create if doesn't exist)
2. Update debit_total, credit_total, net_balance
3. Update period_balances for current period
4. Set last_updated, last_entry_id
5. Increment version
6. Write back to S3 with optimistic locking
7. Also update balance in master-data/accounts/{account-code}.json

## 8. Balance Calculation Logic

### For Debit Normal Balance Accounts (Asset, Expense)
```
net_balance = debit_total - credit_total
```
Example: Asset account
- Debit Total: 15,000
- Credit Total: 5,000
- Net Balance: 10,000 (positive = normal)

### For Credit Normal Balance Accounts (Liability, Equity, Revenue)
```
net_balance = credit_total - debit_total
```
Example: Revenue account
- Debit Total: 2,000
- Credit Total: 10,000
- Net Balance: 8,000 (positive = normal)

## 9. Posting Workflow

```
User submits journal entry
    ↓
Validate entry
    ├─ Check debits = credits ✓
    ├─ Check min 2 lines ✓
    ├─ Check accounts exist ✓
    ├─ Check period open ✓
    └─ Check line amounts ✓
    ↓
Generate entry_id
    ↓
Enrich with account details
    ↓
Write to S3
    ↓
FOR EACH line:
    ├─ Read account balance
    ├─ Update debit/credit totals
    ├─ Calculate new net balance
    └─ Write updated balance
    ↓
Create indexes
    ↓
Create audit log
    ↓
Return success
```

## 10. Example Scenarios

### Scenario 1: Record Cash Sale

**Transaction:** Sold product for 500 EUR cash

**Journal Entry:**
```json
{
  "description": "Cash sale - Product XYZ",
  "reference_number": "SALE-001",
  "lines": [
    {
      "account_code": "1000",  // Cash
      "debit": 500.00,
      "credit": 0.00,
      "description": "Cash received"
    },
    {
      "account_code": "4000",  // Sales Revenue
      "debit": 0.00,
      "credit": 500.00,
      "description": "Product sale"
    }
  ]
}
```

**Account Updates:**
- Cash (1000): +500 debit → Balance increases
- Revenue (4000): +500 credit → Revenue increases

### Scenario 2: Pay Supplier Invoice

**Transaction:** Paid supplier 1,000 EUR from bank

**Journal Entry:**
```json
{
  "description": "Payment to supplier - Invoice SUP-123",
  "reference_number": "SUP-123",
  "lines": [
    {
      "account_code": "2000",  // Accounts Payable
      "debit": 1000.00,
      "credit": 0.00,
      "description": "Clear payable"
    },
    {
      "account_code": "1000",  // Cash
      "debit": 0.00,
      "credit": 1000.00,
      "description": "Payment made"
    }
  ]
}
```

**Account Updates:**
- Payable (2000): +1000 debit → Liability decreases
- Cash (1000): +1000 credit → Asset decreases

### Scenario 3: Record Expense

**Transaction:** Paid rent 1,500 EUR

**Journal Entry:**
```json
{
  "description": "Monthly rent payment - October",
  "reference_number": "RENT-10-2025",
  "lines": [
    {
      "account_code": "6100",  // Rent Expense
      "debit": 1500.00,
      "credit": 0.00,
      "description": "October rent"
    },
    {
      "account_code": "1000",  // Cash
      "debit": 0.00,
      "credit": 1500.00,
      "description": "Payment"
    }
  ]
}
```

**Account Updates:**
- Rent Expense (6100): +1500 debit → Expense increases
- Cash (1000): +1500 credit → Asset decreases

## 11. Error Cases & Handling

### Unbalanced Entry
```json
{
  "lines": [
    {"account_code": "1000", "debit": 1000, "credit": 0},
    {"account_code": "4000", "debit": 0, "credit": 900}
  ]
}
```
**Error:** 400 Bad Request
**Message:** "Journal entry is not balanced. Debits: 1000.00, Credits: 900.00"

### Non-Existent Account
```json
{
  "lines": [
    {"account_code": "9999", "debit": 1000, "credit": 0},
    {"account_code": "4000", "debit": 0, "credit": 1000}
  ]
}
```
**Error:** 404 Not Found
**Message:** "Account '9999' not found"

### Closed Period
```json
{
  "entry_date": "2025-09-15",
  "period": "2025-09"  // Closed period
}
```
**Error:** 400 Bad Request
**Message:** "Cannot post to closed period 2025-09"

## 12. Testing Scenarios

1. **Simple Two-Line Entry**
   - Debit Cash 1000, Credit Revenue 1000
   - Verify balances updated correctly

2. **Multi-Line Entry**
   - Split payment across multiple accounts
   - Verify all balances updated

3. **Unbalanced Entry (Error)**
   - Attempt to post unbalanced entry
   - Verify 400 error returned

4. **Invalid Account (Error)**
   - Reference non-existent account
   - Verify 404 error returned

5. **Reversal Entry**
   - Post original entry
   - Reverse it
   - Verify balances return to original state

6. **Period Close Enforcement**
   - Close a period
   - Attempt to post to closed period
   - Verify error returned

7. **Concurrent Balance Updates**
   - Two journal entries affecting same account
   - Verify optimistic locking prevents corruption

## 13. Implementation Timeline

**Day 1-2:**
- Design complete ✓ (this document)
- Implement journal_entry_create Lambda
- Implement balance update logic
- Test basic posting

**Day 3:**
- Implement journal_entry_list Lambda
- Implement filtering and search
- Test queries

**Day 4:**
- Implement journal_entry_reverse Lambda
- Test reversal logic
- Test balance corrections

**Day 5:**
- Integration testing
- Period close implementation
- Trial balance report

## 14. Next Steps After Journal Entries

1. **Trial Balance Report**
   - Sum all account balances
   - Verify total debits = total credits

2. **Profit & Loss Statement**
   - Sum Revenue - Expenses
   - Show net profit/loss

3. **Balance Sheet**
   - Assets = Liabilities + Equity

4. **Invoice Integration**
   - Auto-create journal entries from invoices

5. **Payment Integration**
   - Auto-create journal entries from payments

---

**Implementation Status:** Ready to Begin
**Priority:** HIGH (Week 2 of v6.0 Roadmap)
