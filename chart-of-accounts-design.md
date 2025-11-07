# Chart of Accounts (COA) - Data Model & Implementation Design

## 1. Overview

The Chart of Accounts is the foundation for all accounting transactions. This design extends the current basic COA structure to support full GL (General Ledger) functionality with proper hierarchy, validation, and optimistic locking.

## 2. Current State

**Existing Structure:** `organization-config/org-{org-id}/chart-of-accounts.json`
- Contains array of accounts seeded from industry template
- Basic fields: account_code, account_name, account_type, level
- Created by `create_organization` Lambda
- No individual account management yet

## 3. Proposed S3 Structure

```
/master-data/accounts/
  org-{org-id}/
    {account-code}.json          # Individual account record

/indexes/accounts-by-type/
  org-{org-id}/
    {account-type}/
      {account-code}.json        # Index pointer

/indexes/accounts-by-status/
  org-{org-id}/
    {status}/                    # active/inactive
      {account-code}.json        # Index pointer

/indexes/accounts-by-parent/
  org-{org-id}/
    {parent-code}/
      {child-code}.json          # Hierarchy index
```

## 4. Account Data Model

### Individual Account Record
**File:** `/master-data/accounts/org-{org-id}/{account-code}.json`

```json
{
  "account_id": "acc-{uuid}",
  "organization_id": "org-c3ba6548",
  "account_code": "1000",
  "account_name": "Cash and Bank",
  "account_type": "Asset",
  "account_subtype": "Current Asset",
  "normal_balance": "Debit",
  "level": 1,
  "parent_account_code": null,
  "parent_account_id": null,
  "description": "All cash accounts and bank balances",
  "is_active": true,
  "is_system_account": false,
  "allow_manual_entries": true,
  "currency_code": "EUR",
  "supports_multi_currency": false,

  "balance": {
    "debit_balance": 0.00,
    "credit_balance": 0.00,
    "net_balance": 0.00,
    "last_updated": "2025-10-27T12:00:00Z"
  },

  "metadata": {
    "created_by": "user-123",
    "created_at": "2025-10-16T13:27:55Z",
    "updated_by": "user-123",
    "updated_at": "2025-10-27T12:00:00Z",
    "version": 1
  },

  "tags": ["banking", "cash-management"],
  "custom_fields": {}
}
```

### Field Descriptions

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `account_id` | string | Yes | Unique identifier (acc-{uuid}) |
| `organization_id` | string | Yes | Organization this account belongs to |
| `account_code` | string | Yes | Unique code within organization (e.g., "1000") |
| `account_name` | string | Yes | Display name of the account |
| `account_type` | enum | Yes | Asset, Liability, Equity, Revenue, Expense |
| `account_subtype` | string | No | More specific classification |
| `normal_balance` | enum | Yes | "Debit" or "Credit" |
| `level` | integer | Yes | Hierarchy level (1=top, 2=child, etc.) |
| `parent_account_code` | string | No | Parent account code (null for level 1) |
| `parent_account_id` | string | No | Parent account ID |
| `description` | string | No | Detailed description of account purpose |
| `is_active` | boolean | Yes | Whether account accepts new transactions |
| `is_system_account` | boolean | Yes | System-created accounts (cannot delete) |
| `allow_manual_entries` | boolean | Yes | Allow manual journal entries |
| `currency_code` | string | Yes | Primary currency (EUR, USD, etc.) |
| `supports_multi_currency` | boolean | No | For future multi-currency support |
| `balance` | object | Yes | Current account balance |
| `metadata` | object | Yes | Audit trail and version info |
| `tags` | array | No | Search/filter tags |
| `custom_fields` | object | No | Industry-specific extensions |

## 5. Account Types & Normal Balances

| Account Type | Normal Balance | Increases With | Decreases With |
|-------------|---------------|----------------|----------------|
| Asset | Debit | Debit | Credit |
| Liability | Credit | Credit | Debit |
| Equity | Credit | Credit | Debit |
| Revenue | Credit | Credit | Debit |
| Expense | Debit | Debit | Credit |

## 6. Validation Rules

### Account Code Rules
- Must be unique within organization
- Recommended format: numeric (e.g., "1000", "1100")
- No special characters except hyphen
- Max length: 20 characters

### Hierarchy Rules
- Level 1 accounts have no parent
- Child accounts must have parent_account_code
- Parent must exist and be active
- Cannot create circular references
- Max hierarchy depth: 5 levels

### Account Type Rules
- account_type must be one of: Asset, Liability, Equity, Revenue, Expense
- normal_balance must match account_type:
  - Asset → Debit
  - Liability → Credit
  - Equity → Credit
  - Revenue → Credit
  - Expense → Debit

### Delete/Deactivate Rules
- Cannot delete accounts with transactions
- Cannot delete accounts with children (must delete children first)
- System accounts (is_system_account=true) cannot be deleted
- Instead of deleting, set is_active=false

## 7. Lambda Functions to Implement

### 7.1 account_create
**Purpose:** Create new GL account

**Input:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1110",
  "account_name": "Petty Cash",
  "account_type": "Asset",
  "account_subtype": "Current Asset",
  "parent_account_code": "1000",
  "description": "Small cash on hand for minor expenses",
  "currency_code": "EUR"
}
```

**Process:**
1. Validate organization exists
2. Validate account_code is unique
3. Validate parent exists (if provided)
4. Generate account_id (acc-{uuid})
5. Set normal_balance based on account_type
6. Initialize balance to zero
7. Write to `/master-data/accounts/org-{org-id}/{account-code}.json`
8. Create indexes (by-type, by-status, by-parent)
9. Write audit log

**Output:**
```json
{
  "account_id": "acc-abc123",
  "account_code": "1110",
  "message": "Account created successfully",
  "s3_key": "master-data/accounts/org-c3ba6548/1110.json"
}
```

### 7.2 account_update
**Purpose:** Update existing account (with optimistic locking)

**Input:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1110",
  "version": 1,
  "updates": {
    "account_name": "Petty Cash - Main Office",
    "description": "Updated description",
    "is_active": false
  }
}
```

**Process:**
1. Read current account with ETag
2. Verify version matches (optimistic locking)
3. Validate updates
4. Cannot change: account_id, organization_id, account_code, account_type
5. Update metadata (updated_by, updated_at, version++)
6. Write with IfMatch=ETag
7. Update indexes if needed
8. Write audit log

**Output:**
```json
{
  "account_id": "acc-abc123",
  "account_code": "1110",
  "version": 2,
  "message": "Account updated successfully"
}
```

### 7.3 account_list
**Purpose:** List/search accounts with filters

**Input (Query Parameters):**
```
?organization_id=org-c3ba6548
&account_type=Asset
&is_active=true
&parent_account_code=1000
&search=cash
```

**Process:**
1. Validate organization_id
2. If account_type provided, use /indexes/accounts-by-type/
3. If parent_account_code provided, use /indexes/accounts-by-parent/
4. Apply filters (is_active, search)
5. Return paginated results

**Output:**
```json
{
  "organization_id": "org-c3ba6548",
  "total_count": 45,
  "accounts": [
    {
      "account_id": "acc-abc123",
      "account_code": "1000",
      "account_name": "Cash and Bank",
      "account_type": "Asset",
      "normal_balance": "Debit",
      "is_active": true,
      "balance": {
        "net_balance": 15000.00
      }
    }
  ]
}
```

### 7.4 account_get (Single Account)
**Purpose:** Get single account details

**Input:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1000"
}
```

**Process:**
1. Read `/master-data/accounts/org-{org-id}/{account-code}.json`
2. Optionally include child accounts
3. Return full account details

## 8. Industry-Specific Standard COA

Each industry template should include a standard chart of accounts:

### Pharmacy Distribution (Current)
- Already exists in `industry-templates/pharma-distribution.json`
- 19 accounts covering pharmaceuticals, cold chain, GDP compliance

### Retail
- To be added: `industry-templates/retail.json`
- Accounts for: Inventory, Sales, Returns, Gift Cards, etc.

### Restaurant
- To be added: `industry-templates/restaurant.json`
- Accounts for: Food Inventory, Beverage Inventory, Tips, etc.

## 9. Migration from Current Structure

**Current:** Chart of Accounts is just an array in organization config
**New:** Individual account records with full metadata

**Migration Steps:**
1. Read existing `organization-config/org-{org-id}/chart-of-accounts.json`
2. For each account in the array:
   - Generate account_id
   - Set is_system_account=true (seeded accounts)
   - Set normal_balance based on account_type
   - Create individual account file
   - Create indexes
3. Keep original file for reference

## 10. Multi-Currency Consideration (Future)

Fields already included for future multi-currency support:
- `currency_code`: Primary currency for the account
- `supports_multi_currency`: Boolean flag
- Future: Add `balance.currency_balances[]` for multi-currency accounts

Example multi-currency balance:
```json
{
  "balance": {
    "primary_currency": "EUR",
    "debit_balance": 10000.00,
    "credit_balance": 0.00,
    "net_balance": 10000.00,
    "currency_balances": [
      {
        "currency_code": "USD",
        "debit_balance": 5000.00,
        "credit_balance": 0.00,
        "net_balance": 5000.00,
        "exchange_rate": 1.10,
        "base_currency_equivalent": 4545.45
      }
    ]
  }
}
```

## 11. Testing Scenarios

1. **Create Top-Level Account**
   - Asset account with no parent
   - Verify normal_balance set correctly

2. **Create Child Account**
   - Sub-account under existing parent
   - Verify hierarchy indexes

3. **Update Account Name**
   - With correct version
   - Verify optimistic locking

4. **Concurrent Update**
   - Two simultaneous updates
   - One should succeed, one should fail with 409 Conflict

5. **List Accounts**
   - Filter by type
   - Filter by parent
   - Search by name

6. **Deactivate Account**
   - Set is_active=false
   - Verify no longer appears in active list

7. **Delete Validation**
   - Cannot delete account with children
   - Cannot delete account with transactions
   - Cannot delete system accounts

## 12. Implementation Timeline

**Day 1-2:**
- Create account_create Lambda
- Implement validation rules
- Test account creation

**Day 3:**
- Create account_update Lambda
- Implement optimistic locking
- Test concurrent updates

**Day 4:**
- Create account_list Lambda
- Implement filtering and search
- Test pagination

**Day 5:**
- Migration script for existing COA
- Integration testing
- Documentation

## 13. Next Steps After COA

Once Chart of Accounts is complete:
1. **Journal Entries** - Post debits/credits to accounts
2. **Account Balances** - Update balances from journal entries
3. **Trial Balance Report** - Verify debits = credits
4. **Multi-Currency** - Add currency conversion support
