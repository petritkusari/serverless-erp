# Comprehensive Multi-Currency System Design

**Date**: October 30, 2025
**System**: Pure Serverless ERP - Multi-Currency Module
**Integration**: All existing modules (AR, AP, Inventory, Banking, GL, Reporting)

---

## Executive Summary

This design implements a comprehensive multi-currency system that supports:
- 180+ world currencies with real-time exchange rates
- Multi-currency transactions across all modules
- Automatic currency conversion and gain/loss calculations
- Currency revaluation for month-end close
- Multi-currency reporting in base and transaction currencies
- Historical exchange rate tracking
- Unrealized and realized gain/loss accounting

---

## 1. Architecture Overview

```
┌─────────────────────────────────────────────────────────────┐
│                   MULTI-CURRENCY CORE                       │
├─────────────────────────────────────────────────────────────┤
│  1. Currency Master Data      (180+ currencies)             │
│  2. Exchange Rate Management  (Real-time API + Manual)      │
│  3. Base Currency Config      (Per organization)            │
│  4. Conversion Engine         (Rate lookup + calculation)   │
│  5. Gain/Loss Calculation     (Realized + Unrealized)       │
│  6. Revaluation Engine        (Month-end adjustments)       │
└─────────────────────────────────────────────────────────────┘
                           ↓ Integrates with ↓
┌─────────────────────────────────────────────────────────────┐
│              EXISTING MODULES (Enhanced)                    │
├─────────────────────────────────────────────────────────────┤
│  • Chart of Accounts    - Currency per account             │
│  • Customers/Vendors    - Default currency                 │
│  • Invoices/Bills       - Transaction currency             │
│  • Payments             - Multi-currency payments           │
│  • Bank Accounts        - Account currency                 │
│  • Journal Entries      - Multi-currency lines             │
│  • Inventory            - Currency conversion              │
│  • Reporting            - Base + foreign currency views    │
└─────────────────────────────────────────────────────────────┘
```

---

## 2. Data Structures

### 2.1 Currency Master Data

**S3 Location**: `master-data/currencies/{currency_code}.json`

```json
{
  "currency_code": "EUR",
  "currency_name": "Euro",
  "currency_symbol": "€",
  "decimal_places": 2,
  "minor_unit": "Cent",
  "countries": ["Austria", "Belgium", "France", "Germany", "..."],
  "is_active": true,
  "is_crypto": false,
  "metadata": {
    "created_at": "2025-10-30T00:00:00Z",
    "updated_at": "2025-10-30T00:00:00Z"
  }
}
```

**Supported Currencies** (180+):
- Major: USD, EUR, GBP, JPY, CHF, CAD, AUD, CNY
- Regional: INR, BRL, MXN, SGD, HKD, SAR, AED, etc.
- Crypto: BTC, ETH, USDT (optional)

### 2.2 Exchange Rate

**S3 Location**: `master-data/exchange-rates/{from_currency}/{to_currency}/{date}.json`

```json
{
  "exchange_rate_id": "rate-abc123",
  "from_currency": "USD",
  "to_currency": "EUR",
  "rate_date": "2025-10-30",
  "rate_type": "DAILY",
  "exchange_rate": 0.9234,
  "inverse_rate": 1.0829,
  "source": "FIXER_IO",
  "bid_rate": 0.9230,
  "ask_rate": 0.9238,
  "mid_rate": 0.9234,
  "metadata": {
    "fetched_at": "2025-10-30T10:00:00Z",
    "api_provider": "fixer.io",
    "is_manual": false
  }
}
```

**Rate Types**:
- `DAILY` - Daily market rate
- `MONTHLY_AVG` - Average for month (for consistency)
- `SPOT` - Real-time spot rate
- `MANUAL` - User-entered rate
- `FIXED` - Fixed rate (for contracts)

### 2.3 Organization Base Currency Config

**S3 Location**: `organization-config/{org_id}/currency-config.json`

```json
{
  "organization_id": "org-c3ba6548",
  "base_currency": "EUR",
  "functional_currency": "EUR",
  "presentation_currency": "EUR",
  "exchange_rate_source": "FIXER_IO",
  "api_config": {
    "provider": "FIXER_IO",
    "api_key_secret": "arn:aws:secretsmanager:...",
    "auto_fetch": true,
    "fetch_frequency": "DAILY",
    "fetch_time": "09:00:00"
  },
  "revaluation_config": {
    "frequency": "MONTHLY",
    "method": "TEMPORAL",
    "auto_post": false,
    "gain_loss_account_realized": "5300",
    "gain_loss_account_unrealized": "5310"
  },
  "supported_currencies": ["EUR", "USD", "GBP", "JPY", "CHF"],
  "metadata": {
    "created_at": "2025-10-30T00:00:00Z",
    "updated_at": "2025-10-30T00:00:00Z"
  }
}
```

### 2.4 Multi-Currency Transaction

**Enhanced Transaction Structure** (applies to all transaction types):

```json
{
  "transaction_id": "inv-xyz123",
  "organization_id": "org-c3ba6548",
  "transaction_currency": "USD",
  "base_currency": "EUR",
  "exchange_rate": 0.9234,
  "exchange_rate_date": "2025-10-30",
  "exchange_rate_source": "DAILY",

  "amounts": {
    "transaction_currency": {
      "currency": "USD",
      "subtotal": 1000.00,
      "tax": 100.00,
      "total": 1100.00
    },
    "base_currency": {
      "currency": "EUR",
      "subtotal": 923.40,
      "tax": 92.34,
      "total": 1015.74,
      "exchange_rate_used": 0.9234
    }
  },

  "currency_gain_loss": {
    "realized": 0.00,
    "unrealized": 0.00,
    "revaluation_entries": []
  }
}
```

### 2.5 Currency Gain/Loss Journal Entry

```json
{
  "journal_entry_id": "je-curr-gain-001",
  "entry_type": "CURRENCY_REVALUATION",
  "revaluation_type": "UNREALIZED",
  "currency_from": "USD",
  "currency_to": "EUR",
  "period": "2025-10",
  "revaluation_date": "2025-10-31",

  "exchange_rates": {
    "original_rate": 0.9234,
    "revaluation_rate": 0.9150,
    "change_percent": -0.91
  },

  "lines": [
    {
      "account_code": "1200",
      "description": "Unrealized FX loss on USD AR",
      "debit": 84.00,
      "credit": 0.00
    },
    {
      "account_code": "5310",
      "description": "Unrealized FX loss",
      "debit": 0.00,
      "credit": 84.00
    }
  ]
}
```

---

## 3. Lambda Functions

### 3.1 currency_manage

**Purpose**: Manage currency master data

**Operations**:
- `CREATE` - Add new currency
- `UPDATE` - Update currency details
- `GET` - Get currency details
- `LIST` - List all currencies
- `ACTIVATE` / `DEACTIVATE` - Enable/disable currency

**Input**:
```json
{
  "operation": "CREATE",
  "currency_code": "EUR",
  "currency_name": "Euro",
  "currency_symbol": "€",
  "decimal_places": 2
}
```

### 3.2 exchange_rate_manage

**Purpose**: Manage exchange rates with API integration

**Operations**:
- `FETCH_RATES` - Fetch from API (Fixer.io, OpenExchangeRates, etc.)
- `SET_MANUAL` - Set manual rate
- `GET_RATE` - Get rate for date and currency pair
- `LIST_RATES` - List historical rates
- `GET_CURRENT` - Get current rate for currency pair

**API Integration**:
- Primary: Fixer.io (free tier: 100 requests/month)
- Fallback: OpenExchangeRates.org
- Alternative: ECB (European Central Bank) - Free

**Input**:
```json
{
  "operation": "FETCH_RATES",
  "base_currency": "EUR",
  "target_currencies": ["USD", "GBP", "JPY"],
  "rate_date": "2025-10-30"
}
```

**Input (Manual)**:
```json
{
  "operation": "SET_MANUAL",
  "from_currency": "USD",
  "to_currency": "EUR",
  "rate_date": "2025-10-30",
  "exchange_rate": 0.9234,
  "rate_type": "FIXED"
}
```

### 3.3 currency_convert

**Purpose**: Convert amounts between currencies

**Operations**:
- `CONVERT` - Convert amount using rate
- `CONVERT_BULK` - Convert multiple amounts
- `GET_CONVERTED` - Get converted amount for transaction

**Input**:
```json
{
  "operation": "CONVERT",
  "from_currency": "USD",
  "to_currency": "EUR",
  "amount": 1000.00,
  "rate_date": "2025-10-30",
  "rate_type": "DAILY"
}
```

**Output**:
```json
{
  "from_currency": "USD",
  "to_currency": "EUR",
  "from_amount": 1000.00,
  "to_amount": 923.40,
  "exchange_rate": 0.9234,
  "rate_date": "2025-10-30",
  "rate_source": "FIXER_IO"
}
```

### 3.4 currency_revaluation

**Purpose**: Month-end currency revaluation

**Operations**:
- `REVALUE_AR` - Revalue accounts receivable
- `REVALUE_AP` - Revalue accounts payable
- `REVALUE_BANK` - Revalue bank accounts
- `REVALUE_ALL` - Revalue all foreign currency balances
- `POST_REVALUATION` - Post revaluation journal entries

**Process**:
1. Identify all open foreign currency balances (AR, AP, Bank)
2. Get current exchange rate
3. Calculate unrealized gain/loss vs original rate
4. Create revaluation journal entry
5. Update balance records with revaluation info

**Input**:
```json
{
  "operation": "REVALUE_ALL",
  "organization_id": "org-c3ba6548",
  "revaluation_date": "2025-10-31",
  "base_currency": "EUR",
  "post_immediately": false
}
```

### 3.5 multicurrency_report

**Purpose**: Generate multi-currency reports

**Operations**:
- `BALANCE_SHEET_MC` - Balance sheet in multiple currencies
- `PL_STATEMENT_MC` - P&L in multiple currencies
- `CURRENCY_EXPOSURE` - Currency exposure report
- `FX_GAIN_LOSS` - FX gain/loss report
- `RATE_HISTORY` - Exchange rate history

---

## 4. Integration with Existing Modules

### 4.1 Chart of Accounts

**Enhancement**: Add currency field to accounts

```json
{
  "account_code": "1200",
  "account_name": "Accounts Receivable - USD",
  "currency_code": "USD",
  "is_multi_currency": true,
  "allowed_currencies": ["USD", "CAD", "MXN"]
}
```

### 4.2 Customers/Vendors

**Enhancement**: Add default currency

```json
{
  "customer_code": "CUST-001",
  "customer_name": "Acme Corp USA",
  "default_currency": "USD",
  "ar_account_code": "1200"
}
```

### 4.3 Invoices/Bills

**Enhancement**: Multi-currency support

- Store amounts in both transaction and base currency
- Record exchange rate used
- Track rate source and date
- Calculate gain/loss on payment

**Modified invoice_create**:
```python
# Get exchange rate
if transaction_currency != base_currency:
    rate = get_exchange_rate(transaction_currency, base_currency, invoice_date)
    base_amount = transaction_amount * rate
else:
    rate = 1.0
    base_amount = transaction_amount

# Store both currencies
invoice['amounts'] = {
    'transaction_currency': {
        'currency': transaction_currency,
        'total': transaction_amount
    },
    'base_currency': {
        'currency': base_currency,
        'total': base_amount,
        'exchange_rate': rate
    }
}
```

### 4.4 Payments

**Enhancement**: Handle currency gain/loss

**Scenarios**:

**Scenario 1: Payment in same currency as invoice**
- Invoice: $1,000 USD @ 0.9234 EUR = €923.40
- Payment: $1,000 USD @ 0.9150 EUR = €915.00
- **Realized Loss**: €8.40

**Scenario 2: Payment in different currency**
- Invoice: $1,000 USD
- Payment: €915.00 EUR @ 1.0929 USD = $1,000
- **Realized Gain/Loss**: Calculate difference

**JE for Realized Loss**:
```
DR Cash                  €915.00
DR FX Loss (Realized)    €8.40
   CR Accounts Receivable       €923.40
```

### 4.5 Bank Accounts

**Enhancement**: Multi-currency bank accounts

```json
{
  "bank_account_id": "bank-acc-001",
  "account_currency": "USD",
  "gl_account_code": "1010",
  "balances": {
    "account_currency": {
      "currency": "USD",
      "balance": 10000.00
    },
    "base_currency": {
      "currency": "EUR",
      "balance": 9150.00,
      "exchange_rate": 0.9150,
      "unrealized_gain_loss": -84.00
    }
  }
}
```

### 4.6 Journal Entries

**Enhancement**: Multi-currency lines

```json
{
  "journal_entry_id": "je-123",
  "base_currency": "EUR",
  "lines": [
    {
      "account_code": "1200",
      "transaction_currency": "USD",
      "transaction_debit": 1000.00,
      "exchange_rate": 0.9234,
      "base_debit": 923.40,
      "base_credit": 0.00
    }
  ]
}
```

---

## 5. GL Accounts for Currency Operations

Create these accounts:

```
5300 - Foreign Exchange Gain (Realized) - Revenue
5310 - Foreign Exchange Loss (Realized) - Expense
5320 - Foreign Exchange Gain (Unrealized) - Revenue
5330 - Foreign Exchange Loss (Unrealized) - Expense
```

**Usage**:
- **Realized** - When payment is made/received
- **Unrealized** - Month-end revaluation (reversed next month)

---

## 6. Exchange Rate API Integration

### 6.1 Fixer.io (Recommended for Free Tier)

**Free Tier**: 100 requests/month
**Endpoint**: `https://api.fixer.io/latest`
**Base**: EUR
**Currencies**: 170+

```python
import requests

def fetch_fixer_rates(api_key, base='EUR', symbols=['USD', 'GBP']):
    url = f"https://api.fixer.io/latest?base={base}&symbols={','.join(symbols)}"
    headers = {'apikey': api_key}
    response = requests.get(url, headers=headers)
    data = response.json()

    return {
        'base': data['base'],
        'date': data['date'],
        'rates': data['rates']
    }
```

### 6.2 European Central Bank (Free, No API Key)

**Endpoint**: `https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml`
**Base**: EUR only
**Currencies**: 30+ major currencies

```python
import requests
import xml.etree.ElementTree as ET

def fetch_ecb_rates():
    url = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
    response = requests.get(url)
    root = ET.fromstring(response.content)

    rates = {}
    for cube in root.findall('.//{http://www.ecb.int/vocabulary/2002-08-01/eurofxref}Cube[@currency]'):
        rates[cube.get('currency')] = float(cube.get('rate'))

    return rates
```

### 6.3 Rate Caching Strategy

- Fetch rates once daily at configured time
- Cache in S3 for quick lookup
- Fall back to previous day if API fails
- Allow manual override for specific dates

---

## 7. Revaluation Process (Month-End)

### 7.1 Identify Foreign Currency Balances

```sql
# Pseudo-code
foreign_currency_balances = []

# AR in foreign currency
for invoice in open_invoices:
    if invoice.currency != base_currency:
        foreign_currency_balances.append({
            'type': 'AR',
            'id': invoice.id,
            'currency': invoice.currency,
            'original_amount': invoice.balance,
            'original_rate': invoice.exchange_rate,
            'original_base_amount': invoice.base_balance
        })

# AP in foreign currency
for bill in open_bills:
    if bill.currency != base_currency:
        foreign_currency_balances.append({
            'type': 'AP',
            'id': bill.id,
            'currency': bill.currency,
            'original_amount': bill.balance,
            'original_rate': bill.exchange_rate,
            'original_base_amount': bill.base_balance
        })

# Bank accounts in foreign currency
for bank_account in bank_accounts:
    if bank_account.currency != base_currency:
        foreign_currency_balances.append({
            'type': 'BANK',
            'id': bank_account.id,
            'currency': bank_account.currency,
            'original_amount': bank_account.balance,
            'original_rate': bank_account.exchange_rate,
            'original_base_amount': bank_account.base_balance
        })
```

### 7.2 Calculate Revaluation

```python
for balance in foreign_currency_balances:
    # Get current rate
    current_rate = get_exchange_rate(
        balance['currency'],
        base_currency,
        revaluation_date
    )

    # Calculate current base amount
    current_base_amount = balance['original_amount'] * current_rate

    # Calculate gain/loss
    gain_loss = current_base_amount - balance['original_base_amount']

    if gain_loss != 0:
        create_revaluation_entry(balance, gain_loss, current_rate)
```

### 7.3 Revaluation Journal Entry

```python
def create_revaluation_entry(balance, gain_loss, new_rate):
    """
    Create unrealized FX gain/loss journal entry
    """
    if balance['type'] == 'AR':
        if gain_loss > 0:  # Gain
            lines = [
                {'account': '1200', 'debit': gain_loss, 'credit': 0},
                {'account': '5320', 'debit': 0, 'credit': gain_loss}
            ]
        else:  # Loss
            lines = [
                {'account': '5330', 'debit': abs(gain_loss), 'credit': 0},
                {'account': '1200', 'debit': 0, 'credit': abs(gain_loss)}
            ]

    # Post JE
    post_journal_entry(lines, 'CURRENCY_REVALUATION')
```

---

## 8. Reporting Enhancements

### 8.1 Multi-Currency Balance Sheet

Show balances in:
- Base currency
- Original transaction currencies
- Optional: User-selected presentation currency

```
BALANCE SHEET - Multi-Currency View
Base Currency: EUR | As of: 2025-10-31

ASSETS                    Transaction       Base Currency
                         Currency          (EUR)
Cash in Bank - EUR       €10,000          €10,000
Cash in Bank - USD       $15,000          €13,725  @ 0.9150
Accounts Receivable
  - EUR                  €5,000           €5,000
  - USD                  $10,000          €9,150   @ 0.9150
  - GBP                  £2,000           €2,340   @ 1.1700
Total Assets                              €40,215
```

### 8.2 Currency Exposure Report

```
CURRENCY EXPOSURE REPORT
Organization: org-c3ba6548 | Base Currency: EUR
As of: 2025-10-31

Currency    Asset        Liability    Net Position   Net (EUR)   Exposure
USD         $50,000      $30,000      $20,000       €18,300     Long
GBP         £10,000      £15,000      -£5,000       -€5,850     Short
JPY         ¥0           ¥1,000,000   -¥1,000,000   -€6,100     Short

Total Exposure (EUR):                                €6,350
```

### 8.3 FX Gain/Loss Report

```
FX GAIN/LOSS REPORT
Period: October 2025 | Base Currency: EUR

Type          Transaction      Amount    Gain/Loss
Realized:
INV-001       USD Payment      $1,000    -€8.40 Loss
INV-002       GBP Payment      £500      €15.30 Gain
Subtotal Realized                        €6.90 Gain

Unrealized:
AR Balance    USD              $10,000   -€84.00 Loss
AP Balance    GBP              -£5,000   €58.50 Gain
Subtotal Unrealized                      -€25.50 Loss

Total FX Impact                          -€18.60 Loss
```

---

## 9. Implementation Priority

### Phase 1: Core Currency Infrastructure (Today)
1. Create `currency_manage` Lambda
2. Create `exchange_rate_manage` Lambda with API integration
3. Set up currency GL accounts
4. Load initial currency master data (180+ currencies)
5. Configure organization base currency

### Phase 2: Transaction Integration (Tomorrow)
6. Enhance `invoice_create` for multi-currency
7. Enhance `payment_receive` for currency gain/loss
8. Enhance `bill_create` for multi-currency
9. Enhance `payment_make` for currency gain/loss

### Phase 3: Revaluation & Reporting (Day 3)
10. Create `currency_revaluation` Lambda
11. Create `multicurrency_report` Lambda
12. Test end-to-end scenarios
13. Generate multi-currency reports

---

## 10. Testing Scenarios

### Scenario 1: USD Invoice with EUR Payment

```
1. Create customer (CUST-USA) with USD currency
2. Create invoice for $1,000 @ rate 0.9234 = €923.40
3. Wait (simulate rate change to 0.9150)
4. Receive payment $1,000 @ rate 0.9150 = €915.00
5. Expected: Realized FX Loss of €8.40
```

### Scenario 2: Multi-Currency Bank Reconciliation

```
1. Bank account in USD
2. Import statement with USD transactions
3. Match against EUR base currency transactions
4. Calculate FX differences
5. Post FX gain/loss journal entries
```

### Scenario 3: Month-End Revaluation

```
1. Open AR: $10,000 @ 0.9234 = €9,234
2. Open AP: £5,000 @ 1.1700 = €5,850
3. Month-end rates: USD @ 0.9150, GBP @ 1.1800
4. Revalue: AR = €9,150 (loss €84), AP = €5,900 (loss €50)
5. Post unrealized loss JE: €134
```

---

## 11. Performance Considerations

- **Rate Lookup**: Cache rates in memory (Lambda warm start)
- **Bulk Conversion**: Process multiple conversions in single Lambda call
- **Historical Rates**: Index by date for fast retrieval
- **API Quotas**: Monitor usage, implement fallback to manual rates

---

## 12. Security Considerations

- Store API keys in AWS Secrets Manager
- Encrypt sensitive exchange rate data
- Audit trail for manual rate entries
- Role-based access for rate management

---

## 13. Success Criteria

✅ Support 180+ world currencies
✅ Real-time exchange rate integration
✅ Multi-currency transactions in all modules
✅ Automatic gain/loss calculation
✅ Month-end revaluation process
✅ Multi-currency reporting
✅ Historical rate tracking
✅ Zero data loss during conversion

---

**Next Steps**: Begin implementation with currency_manage Lambda function.

