# Phase 4: Comprehensive Bank Reconciliation Module - Design Document

**Date**: October 29, 2025
**Status**: 🔄 IN DESIGN
**Type**: Complete Banking Module (Manual, Import, API)

---

## Executive Summary

Design and implement a **comprehensive bank reconciliation module** that supports three methods:
1. ✅ **Manual Entry** - User manually matches transactions
2. ✅ **File Import** - Upload CSV/OFX/QBO bank statements
3. ✅ **Direct Connection** - Auto-sync via Plaid API

**Goal**: Eliminate manual reconciliation work, catch errors immediately, maintain accurate cash positions!

---

## Current State vs Target State

### Current State ❌
- Cash receipts recorded in ERP (what we THINK we received)
- Vendor payments recorded in ERP (what we THINK we paid)
- **No verification against actual bank transactions**
- Manual Excel reconciliation (hours per month)
- Errors discovered late
- No real-time cash visibility

### Target State ✅
- **Automatic bank statement sync** (daily or real-time)
- **AI-powered auto-matching** (95%+ accuracy)
- **Exception handling** for unmatched items
- **Real-time cash position** visibility
- **Fraud detection** within hours
- **Complete audit trail**
- **User chooses method**: Manual, Import, or API

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                    USER INTERFACE                            │
│  Choose: Manual | Import File | Connect Bank                │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│              BANK TRANSACTION INGESTION                      │
│  Manual Entry  |  CSV Parser  |  Plaid API Client          │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│         TRANSACTION NORMALIZATION ENGINE                     │
│  Standardize format regardless of source                     │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│         AUTO-MATCHING RECONCILIATION ENGINE                  │
│  ML-based matching with 8 matching rules                     │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│              EXCEPTION MANAGEMENT                            │
│  Manual review | Create entries | Mark fraud                │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│         GL POSTING & RECONCILIATION REPORT                   │
│  Post adjustments | Generate report | Lock period           │
└─────────────────────────────────────────────────────────────┘
```

---

## Module Components

### 1. Bank Account Master Data

**Lambda Functions:**
- `bank_account_create` - Register bank accounts
- `bank_account_list` - List all accounts
- `bank_account_update` - Update account details
- `bank_account_get` - Get account details
- `bank_account_balance` - Get balances

**Data Structure:**
```json
{
  "bank_account_id": "bank-acc-xxx",
  "organization_id": "org-c3ba6548",
  "account_code": "1000",
  "bank_name": "Chase Bank",
  "account_number": "****1234",
  "account_number_full": "encrypted",
  "account_type": "CHECKING",
  "currency": "USD",
  "gl_account_code": "1000",
  "routing_number": "021000021",
  "swift_code": "CHASUS33",
  "iban": null,

  "balances": {
    "book_balance": 125000.00,
    "bank_balance": 123500.00,
    "outstanding_deposits": 2000.00,
    "outstanding_checks": 500.00,
    "reconciled_balance": 123500.00,
    "last_reconciled_date": "2025-10-28",
    "last_updated": "2025-10-29T10:00:00Z"
  },

  "connection_config": {
    "method": "PLAID",
    "plaid_item_id": "item-xxx",
    "plaid_access_token": "encrypted",
    "auto_sync_enabled": true,
    "sync_frequency": "DAILY",
    "last_sync": "2025-10-29T08:00:00Z",
    "sync_status": "SUCCESS"
  },

  "reconciliation_rules": {
    "auto_match_threshold": 0.95,
    "date_tolerance_days": 3,
    "amount_tolerance_percent": 0.01,
    "auto_post_matches": true,
    "require_approval": false
  },

  "status": "ACTIVE",
  "metadata": {
    "created_by": "usr-001",
    "created_at": "2025-10-29T10:00:00Z",
    "updated_at": "2025-10-29T10:00:00Z",
    "version": 1
  }
}
```

---

### 2. Bank Transaction Ingestion

#### Method A: Manual Entry

**Lambda**: `bank_transaction_manual_create`

**Use Case**: User manually enters individual bank transactions

**Input:**
```json
{
  "operation": "MANUAL_CREATE",
  "bank_account_id": "bank-acc-xxx",
  "transaction_date": "2025-10-29",
  "description": "Wire transfer from Customer ABC",
  "amount": 5000.00,
  "transaction_type": "CREDIT",
  "reference_number": "WIRE-12345",
  "balance_after": 125000.00
}
```

**Process:**
1. User enters transaction details
2. System creates bank transaction record
3. Attempts auto-match with ERP transactions
4. If no match, flags for manual reconciliation

---

#### Method B: File Import (CSV/OFX/QBO)

**Lambda**: `bank_statement_import`

**Supported Formats:**

1. **CSV** (Most common)
   - Chase, Wells Fargo, Bank of America formats
   - Customizable column mapping
   - Date format detection

2. **OFX** (Open Financial Exchange)
   - Quicken format
   - Used by many US banks
   - XML-based

3. **QBO** (QuickBooks Online)
   - QuickBooks format
   - Web Connect format

4. **MT940** (International)
   - SWIFT standard
   - European banks

**CSV Parser Example:**
```python
def parse_csv_bank_statement(file_content, bank_config):
    """
    Parse CSV bank statement with flexible column mapping

    Common Formats:
    - Chase: Date, Description, Amount, Balance
    - Wells Fargo: Date, Amount, *, *, Description
    - BofA: Posted Date, Payee, Amount
    """

    # Auto-detect format
    format_type = detect_csv_format(file_content)

    # Parse based on format
    if format_type == 'CHASE':
        return parse_chase_format(file_content)
    elif format_type == 'WELLS_FARGO':
        return parse_wells_fargo_format(file_content)
    else:
        return parse_generic_csv(file_content, bank_config.column_mapping)
```

**Import Process:**
```
1. User uploads file (CSV/OFX/QBO)
2. System detects format
3. Parse transactions
4. Validate data (dates, amounts)
5. Check for duplicates
6. Store in bank_transactions/
7. Trigger auto-matching
8. Return import summary
```

**Import API:**
```json
{
  "operation": "IMPORT_FILE",
  "bank_account_id": "bank-acc-xxx",
  "file_format": "CSV",
  "file_content_base64": "...",
  "column_mapping": {
    "date_column": 0,
    "description_column": 1,
    "amount_column": 2,
    "balance_column": 3
  },
  "date_format": "MM/DD/YYYY",
  "skip_first_row": true
}
```

---

#### Method C: Direct Bank Connection (Plaid)

**Lambda**: `bank_connection_plaid`

**What is Plaid?**
- Connects to 12,000+ financial institutions
- Secure OAuth-based authentication
- Real-time transaction sync
- Used by Venmo, Robinhood, Coinbase
- Cost: ~$0.12 per active user/month

**Plaid Integration Flow:**
```
1. User clicks "Connect Bank"
2. System generates Plaid Link token
3. User authenticates with bank (Plaid UI)
4. Plaid returns access_token + item_id
5. System stores encrypted tokens
6. Daily sync: Fetch new transactions
7. Auto-match and reconcile
```

**Plaid API Operations:**
```python
# 1. Create Link Token (start connection)
POST /link/token/create
{
  "user": {"client_user_id": "user-123"},
  "client_name": "ERP System",
  "products": ["transactions"],
  "country_codes": ["US"],
  "language": "en"
}

# 2. Exchange Public Token for Access Token
POST /item/public_token/exchange
{
  "public_token": "public-sandbox-xxx"
}

# 3. Fetch Transactions
POST /transactions/sync
{
  "access_token": "access-sandbox-xxx"
}
```

**Lambda Functions:**
- `plaid_create_link_token` - Start connection
- `plaid_exchange_token` - Complete connection
- `plaid_sync_transactions` - Fetch new transactions
- `plaid_disconnect` - Remove connection
- `plaid_refresh_connection` - Re-authenticate

**Sync Schedule:**
```python
# CloudWatch Event Rule
every(1.day).at("08:00 UTC").do(lambda:
    invoke_lambda("plaid_sync_transactions")
)
```

---

### 3. Transaction Normalization

**Purpose**: Convert all transactions (manual, CSV, Plaid) to standard format

**Normalized Transaction:**
```json
{
  "bank_transaction_id": "btxn-xxx",
  "bank_account_id": "bank-acc-xxx",
  "organization_id": "org-c3ba6548",

  "source": "PLAID",
  "source_id": "plaid-txn-xxx",
  "import_batch_id": "batch-xxx",

  "transaction_date": "2025-10-29",
  "posted_date": "2025-10-29",
  "description": "WIRE TRANSFER FROM ACME CORP",
  "description_normalized": "acme corp",

  "amount": 5000.00,
  "transaction_type": "CREDIT",
  "currency": "USD",

  "reference_number": "WIRE-12345",
  "check_number": null,
  "bank_category": "TRANSFER",

  "running_balance": 125000.00,

  "reconciliation_status": "UNMATCHED",
  "matched_erp_transaction_id": null,
  "matched_erp_transaction_type": null,
  "match_confidence": null,
  "match_method": null,
  "matched_by": null,
  "matched_at": null,

  "reconciliation_action": null,
  "reconciliation_notes": "",

  "metadata": {
    "imported_at": "2025-10-29T10:00:00Z",
    "imported_by": "usr-001"
  }
}
```

---

### 4. Auto-Matching Reconciliation Engine

**Core Algorithm**: Multi-rule matching with confidence scoring

#### Matching Rules (Priority Order)

**Rule 1: Exact Match** (Confidence: 100%)
```python
def rule_exact_match(bank_txn, erp_txn):
    return (
        bank_txn.amount == erp_txn.amount and
        bank_txn.date == erp_txn.date and
        bank_txn.reference in erp_txn.reference
    )
```

**Rule 2: Amount + Date Range** (Confidence: 95%)
```python
def rule_amount_date_range(bank_txn, erp_txn):
    date_diff = abs((bank_txn.date - erp_txn.date).days)
    return (
        bank_txn.amount == erp_txn.amount and
        date_diff <= 3
    )
```

**Rule 3: Amount + Description Match** (Confidence: 90%)
```python
def rule_amount_description(bank_txn, erp_txn):
    bank_desc = normalize_description(bank_txn.description)
    erp_party = normalize_name(erp_txn.party_name)

    return (
        bank_txn.amount == erp_txn.amount and
        erp_party in bank_desc
    )
```

**Rule 4: Check Number Match** (Confidence: 98%)
```python
def rule_check_number(bank_txn, erp_txn):
    return (
        bank_txn.check_number and
        bank_txn.check_number == erp_txn.check_number
    )
```

**Rule 5: Reference Number Match** (Confidence: 95%)
```python
def rule_reference_match(bank_txn, erp_txn):
    return (
        bank_txn.reference_number and
        bank_txn.reference_number in erp_txn.reference_number
    )
```

**Rule 6: Amount Range + Party** (Confidence: 85%)
```python
def rule_amount_range_party(bank_txn, erp_txn):
    amount_diff = abs(bank_txn.amount - erp_txn.amount)
    tolerance = erp_txn.amount * 0.01  # 1% tolerance

    party_match = (
        normalize_name(erp_txn.party_name) in
        normalize_description(bank_txn.description)
    )

    return (
        amount_diff <= tolerance and
        party_match
    )
```

**Rule 7: Multiple ERP Transactions** (Confidence: 80%)
```python
def rule_multiple_match(bank_txn, erp_txns):
    """Bank deposit might be multiple invoices/receipts"""
    total = sum(t.amount for t in erp_txns)
    return abs(total - bank_txn.amount) < 0.01
```

**Rule 8: ML-Based Fuzzy Match** (Confidence: 70-90%)
```python
def rule_ml_fuzzy(bank_txn, erp_txns):
    """
    Machine learning model trained on historical matches
    Features:
    - Amount similarity
    - Date proximity
    - Description similarity (TF-IDF)
    - Party name matching
    - Transaction patterns
    """
    features = extract_features(bank_txn, erp_txns)
    confidence = ml_model.predict_match_probability(features)
    return confidence
```

---

### 5. Reconciliation Workflow

```
┌─────────────────────────────────────────┐
│  Bank Transactions Imported              │
│  (Manual/CSV/Plaid)                      │
└─────────────────────────────────────────┘
                ↓
┌─────────────────────────────────────────┐
│  Auto-Matching Engine                    │
│  Try all 8 matching rules                │
└─────────────────────────────────────────┘
                ↓
    ┌───────────┴────────────┐
    ↓                        ↓
┌─────────────┐      ┌──────────────────┐
│  MATCHED    │      │  UNMATCHED       │
│  (95%+)     │      │  (5%-)           │
└─────────────┘      └──────────────────┘
    ↓                        ↓
┌─────────────┐      ┌──────────────────┐
│ Auto-Post   │      │ Manual Review    │
│ if enabled  │      │ Required         │
└─────────────┘      └──────────────────┘
                             ↓
              ┌──────────────┴───────────────┐
              ↓              ↓                ↓
    ┌─────────────┐  ┌─────────────┐  ┌─────────────┐
    │ Bank Fee    │  │ New Entry   │  │ Mark Fraud  │
    │ (DR Exp)    │  │ (Create)    │  │ (Alert)     │
    └─────────────┘  └─────────────┘  └─────────────┘
                             ↓
              ┌──────────────┴───────────────┐
              ↓                              ↓
    ┌─────────────────┐         ┌──────────────────┐
    │ Post GL Entry   │         │ Update Balances  │
    └─────────────────┘         └──────────────────┘
                             ↓
              ┌──────────────┴───────────────┐
              ↓                              ↓
    ┌─────────────────┐         ┌──────────────────┐
    │ Generate Report │         │ Lock Period      │
    └─────────────────┘         └──────────────────┘
```

---

### 6. Exception Handling

**Unmatched Transaction Types:**

#### Type 1: Bank Fees/Charges
```json
{
  "bank_txn": "Monthly service fee -$25",
  "action": "CREATE_JOURNAL_ENTRY",
  "gl_entry": {
    "DR": "7200 Bank Fees Expense $25",
    "CR": "1000 Cash $25"
  }
}
```

#### Type 2: Bank Interest
```json
{
  "bank_txn": "Interest earned +$15",
  "action": "CREATE_JOURNAL_ENTRY",
  "gl_entry": {
    "DR": "1000 Cash $15",
    "CR": "4200 Interest Income $15"
  }
}
```

#### Type 3: Wire Fees
```json
{
  "bank_txn": "Wire transfer fee -$30",
  "action": "CREATE_JOURNAL_ENTRY",
  "gl_entry": {
    "DR": "7210 Wire Transfer Fees $30",
    "CR": "1000 Cash $30"
  }
}
```

#### Type 4: NSF (Bounced Check)
```json
{
  "bank_txn": "Returned check -$1000",
  "action": "REVERSE_RECEIPT",
  "original_receipt_id": "rcpt-xxx",
  "fee": "$35 NSF fee"
}
```

#### Type 5: Errors in ERP
```json
{
  "bank_txn": "$5000 received",
  "erp_txn": "$5500 recorded",
  "action": "CORRECT_ERP_ENTRY",
  "adjustment": "-$500"
}
```

#### Type 6: Fraud/Unknown
```json
{
  "bank_txn": "Unknown withdrawal -$10000",
  "action": "FLAG_FRAUD",
  "alert": "Immediate investigation required",
  "freeze_account": true
}
```

---

### 7. Reconciliation Report

**Components:**

```
┌─────────────────────────────────────────┐
│  BANK RECONCILIATION REPORT              │
│  Chase Checking ****1234                 │
│  Period: October 1-31, 2025              │
└─────────────────────────────────────────┘

Book Balance (ERP):              $125,000.00

Add: Outstanding Deposits
  - Receipt RCPT-2025-001             $2,000.00
  - Receipt RCPT-2025-002               $500.00
                                    ───────────
                                      $2,500.00

Less: Outstanding Checks
  - Check PMT-001                      -$300.00
  - Check PMT-002                      -$200.00
                                    ───────────
                                       -$500.00

Add: Bank Credits Not in Books
  - Interest earned                      $15.00
  - Customer payment (not recorded)   $1,000.00
                                    ───────────
                                      $1,015.00

Less: Bank Debits Not in Books
  - Service charge                      -$25.00
  - Wire fee                            -$30.00
                                    ───────────
                                        -$55.00
                                    ───────────
Bank Balance:                      $127,960.00

Bank Statement Balance:            $127,960.00
Difference:                             $0.00 ✓
                                    ===========

Status: BALANCED ✓
Reconciled by: John Doe
Date: 2025-10-31
Approved by: Jane Smith
```

---

## Lambda Functions to Build

### Bank Accounts (5 functions)
1. `bank_account_create` - Create bank account
2. `bank_account_list` - List accounts
3. `bank_account_update` - Update account
4. `bank_account_get` - Get account details
5. `bank_account_balance` - Get balances

### Transaction Ingestion (4 functions)
6. `bank_transaction_manual` - Manual entry
7. `bank_statement_import` - CSV/OFX/QBO import
8. `bank_statement_parser` - Parse various formats
9. `bank_transaction_list` - List transactions

### Plaid Integration (5 functions)
10. `plaid_create_link_token` - Start connection
11. `plaid_exchange_token` - Complete connection
12. `plaid_sync_transactions` - Fetch transactions
13. `plaid_disconnect` - Remove connection
14. `plaid_webhook_handler` - Handle Plaid webhooks

### Reconciliation (6 functions)
15. `reconciliation_auto_match` - Auto-match engine
16. `reconciliation_manual_match` - Manual matching
17. `reconciliation_create_entry` - Create GL entry for unmatched
18. `reconciliation_confirm` - Confirm and lock period
19. `reconciliation_report` - Generate report
20. `reconciliation_status` - Get status

---

## New GL Accounts Needed

| Account | Name | Type | Purpose |
|---------|------|------|---------|
| **7200** | Bank Service Charges | Expense | Monthly fees, account fees |
| **7210** | Wire Transfer Fees | Expense | Wire fees, ACH fees |
| **7220** | NSF Fees | Expense | Bounced check fees |
| **4200** | Interest Income | Revenue | Bank interest earned |
| **1050** | Undeposited Funds | Asset | Cash not yet deposited |
| **1090** | Reconciliation Adjustments | Asset | Temporary differences |

---

## Data Storage Structure

```
s3://erp-bucket/
├── master-data/
│   └── bank-accounts/
│       └── org-c3ba6548/
│           └── bank-acc-xxx.json
│
├── transactions/
│   └── bank-transactions/
│       └── org-c3ba6548/
│           └── bank-acc-xxx/
│               └── 2025/
│                   └── 10/
│                       ├── btxn-001.json
│                       ├── btxn-002.json
│                       └── ...
│
├── reconciliations/
│   └── org-c3ba6548/
│       └── bank-acc-xxx/
│           └── 2025/
│               └── 10/
│                   ├── recon-2025-10.json
│                   └── recon-report-2025-10.pdf
│
└── imports/
    └── bank-statements/
        └── org-c3ba6548/
            └── batch-xxx/
                ├── metadata.json
                ├── original-file.csv
                └── parsed-transactions.json
```

---

## Security Considerations

### 1. Sensitive Data Encryption
```python
# Encrypt bank account numbers
from cryptography.fernet import Fernet

def encrypt_account_number(account_number, key):
    f = Fernet(key)
    return f.encrypt(account_number.encode())

# Store only encrypted version
bank_account['account_number_full_encrypted'] = encrypt_account_number(
    account_number,
    kms_key
)
bank_account['account_number_masked'] = f"****{account_number[-4:]}"
```

### 2. Plaid Token Security
- Store access tokens in AWS Secrets Manager
- Rotate tokens regularly
- Never log tokens
- Use IAM roles for access

### 3. Audit Trail
- Log all reconciliation actions
- Track who matched what
- Timestamp all changes
- Immutable transaction records

### 4. Access Control
- Role-based permissions
- Separation of duties
- Approval workflows for large amounts
- Multi-factor authentication for Plaid connection

---

## Implementation Priority

### Phase 4A: Foundation (Week 1)
✅ Bank account master data
✅ Manual transaction entry
✅ Basic auto-matching (rules 1-3)
✅ Manual reconciliation UI
✅ Simple report

### Phase 4B: File Import (Week 2)
✅ CSV parser (Chase, Wells Fargo, BofA)
✅ OFX parser
✅ QBO parser
✅ Duplicate detection
✅ Batch import management

### Phase 4C: Plaid Integration (Week 3)
✅ Plaid account setup
✅ Link token creation
✅ Token exchange
✅ Daily transaction sync
✅ Webhook handling

### Phase 4D: Advanced Features (Week 4)
✅ ML-based matching (rule 8)
✅ Multi-transaction matching (rule 7)
✅ Exception workflows
✅ Approval workflows
✅ Advanced reporting

---

## Success Metrics

### Efficiency
- **Time savings**: 95% reduction in reconciliation time
- **Frequency**: Daily vs monthly reconciliation
- **Staff time**: From 8 hours/month to 30 minutes/month

### Accuracy
- **Auto-match rate**: 95%+ transactions matched automatically
- **Error detection**: Same-day error discovery
- **Fraud detection**: Within hours vs weeks

### Financial Control
- **Cash visibility**: Real-time vs month-end
- **Float management**: Optimize outstanding items
- **Audit readiness**: Always ready for audit

---

## Cost Analysis

### Development
- Lambda functions: Free tier sufficient
- S3 storage: < $5/month
- Development time: 4 weeks

### Operational Costs

**Option 1: Manual Only**
- Cost: $0/month
- Time: 2 hours/month
- Best for: <100 transactions/month

**Option 2: File Import**
- Cost: $0/month (no APIs)
- Time: 30 minutes/month
- Best for: 100-500 transactions/month

**Option 3: Plaid Integration**
- Cost: ~$0.12/user/month + $500 minimum
- Time: 5 minutes/month (review exceptions)
- Best for: 500+ transactions/month or multiple banks

---

## Next Steps

1. ✅ Review and approve design
2. ⏳ Implement Phase 4A (Foundation)
3. ⏳ Implement Phase 4B (File Import)
4. ⏳ Implement Phase 4C (Plaid)
5. ⏳ Test all three methods
6. ⏳ Create documentation
7. ⏳ Train users

---

**Design Status**: ✅ COMPLETE - Ready for Implementation

**Expected Timeline**: 4 weeks for complete implementation

**Business Impact**: MASSIVE
- Save 8+ hours per month
- Catch errors same day
- Real-time cash visibility
- Professional financial controls

---

**Designed by**: Claude Code + User
**Architecture**: Pure S3 Serverless ERP
**Next**: Implementation Phase 4A
