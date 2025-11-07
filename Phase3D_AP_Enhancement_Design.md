# Phase 3D: Comprehensive Accounts Payable Enhancement - Design Document

**Date**: October 29, 2025
**Status**: 🔄 IN DESIGN
**Type**: Mirror of Phase 3C for Accounts Payable (Vendor Payments)

---

## Executive Summary

Enhance the Accounts Payable (AP) payment system to handle ALL real-world vendor payment scenarios, mirroring the comprehensive cash receipts system built for AR in Phase 3C.

**Goal**: Make vendor payments as sophisticated as customer receipts!

---

## Real-World AP Scenarios to Support

### 1. 🔷 Advance Payments to Vendors (Prepaid Expenses)

**Scenario**: We pay vendor $5,000 deposit before receiving goods/services

**Business Context**:
- New vendor relationship (they require deposit)
- Large custom order requiring advance payment
- Annual service contract (pay upfront for year)
- Import orders requiring prepayment

**Current Status**: ❌ Not supported

**GL Treatment**:
```
DR  Prepaid Expenses (1300)       $5,000 [Asset]
CR  Cash in Bank (1000)           $5,000
```

**Later when bill arrives**:
```
DR  Expense Account (6xxx)        $5,000
CR  Prepaid Expenses (1300)       $5,000
```

---

### 2. 🔷 Early Payment Discounts (We TAKE Discounts)

**Scenario**: Vendor bill $10,000 with "2/10 net 30" terms, we pay on day 5

**Business Context**:
- Save money by paying early (2% = $200 saved!)
- Improve vendor relationships
- Optimize cash flow timing
- Standard business practice

**Current Status**: ❌ Not supported

**Payment Terms**: "2/10 net 30"
- 2% discount if we pay within 10 days
- Otherwise full amount due in 30 days

**GL Treatment**:
```
DR  Accounts Payable (2100)       $10,000
CR  Cash in Bank (1000)           $9,800
CR  Purchase Discount (4100)      $200 [Revenue/Contra-Expense]
```

**Business Impact**: $200 saved = 2% return on cash in 10 days = ~73% annualized!

---

### 3. 🔷 Overpayments to Vendors

**Scenario**: Bill $500, we accidentally pay $600 (overpay by $100)

**Business Context**:
- Data entry error
- Currency conversion rounding
- System integration issues
- Check processing mistakes

**Current Status**: ❌ Not supported (would error)

**GL Treatment**:
```
DR  Accounts Payable (2100)       $500
DR  Vendor Credits (1350)         $100 [Asset - they owe us]
CR  Cash in Bank (1000)           $600
```

**Resolution**:
- Option A: Request refund from vendor
- Option B: Apply credit to next bill
- Option C: Write off if immaterial

---

### 4. 🔷 Payment on Account (No Specific Bill)

**Scenario**: We send $20,000 check "on account" for multiple bills

**Business Context**:
- Payment run for multiple bills
- Wire transfer covering several invoices
- AP clerk will allocate later
- Common in high-volume AP

**Current Status**: ❌ Not supported

**Initial GL**:
```
DR  Unapplied Vendor Payments (1360) [Asset - credit balance with vendor]
CR  Cash in Bank (1000)               $20,000
```

**Later allocation** (APPLY_UNAPPLIED operation):
```
DR  Accounts Payable (2100)           $20,000
CR  Unapplied Vendor Payments (1360)  $20,000
```

---

### 5. 🔷 Vendor Credits and Adjustments

**Scenario**: Vendor issues $300 credit memo for returned goods or pricing adjustment

**Business Context**:
- Returned defective goods
- Pricing disputes resolved in our favor
- Volume rebates
- Service credits

**GL Treatment** (Credit Memo):
```
DR  Accounts Payable (2100)       $300 [Reduces what we owe]
CR  Expense Account (6xxx)        $300 [Or Vendor Credits account]
```

---

### 6. 🔷 Vendor Refunds to Us

**Scenario**: Vendor refunds our overpayment or deposit

**Business Context**:
- Overpayment refund
- Cancelled order (deposit return)
- Service credit refund

**GL Treatment**:
```
DR  Cash in Bank (1000)           $500
CR  Prepaid Expenses (1300)       $500 [Or Vendor Credits]
```

---

### 7. 🔷 Voided Vendor Payments (Check Stop Payment)

**Scenario**: Check lost in mail, stop payment and reissue

**Current Status**: ✅ Partial support (can void, but no comprehensive tracking)

**GL Reversal**:
```
DR  Cash in Bank (1000)           $1,000 [Restore cash]
CR  Accounts Payable (2100)       $1,000 [Reinstate liability]
```

---

## New GL Accounts Required

| Account | Name | Type | Normal Balance | Purpose |
|---------|------|------|----------------|---------|
| **1300** | Prepaid Expenses | Asset | Debit | Advance payments to vendors |
| **1350** | Vendor Credits Receivable | Asset | Debit | Overpayments/credits from vendors |
| **1360** | Unapplied Vendor Payments | Asset | Debit | Payments not yet allocated to bills |
| **4100** | Purchase Discounts Taken | Revenue/Contra-Expense | Credit | Early payment discounts we take |

---

## Enhanced Payment Types

| Type | Description | Requires Bill | GL Pattern |
|------|-------------|---------------|------------|
| **PAYMENT** | Payment against bills | Yes | DR AP, CR Cash (+ discount if applicable) |
| **PREPAYMENT** | Advance payment | No | DR Prepaid Expenses, CR Cash |
| **UNAPPLIED** | Payment on account | No | DR Unapplied Vendor Payments, CR Cash |
| **CREDIT_MEMO** | Vendor credit | Yes (usually) | DR AP, CR Expense or Vendor Credits |
| **REFUND_RECEIVED** | Vendor refunds us | No | DR Cash, CR Prepaid/Vendor Credits |

---

## Operations to Implement

### 1. CREATE (Enhanced)

**Payment Against Bills** (with optional discount):
```json
{
  "operation": "CREATE",
  "payment_type": "PAYMENT",
  "organization_id": "org-c3ba6548",
  "vendor_code": "VEND-001",
  "payment_amount": 9800.00,
  "pay_account_code": "1000",
  "payment_method": "CHECK",
  "applied_to_bills": [
    {
      "bill_id": "bill-xxx",
      "bill_date": "2025-10-20",
      "applied_amount": 9800.00,
      "take_discount": true
    }
  ],
  "take_discounts": true
}
```

**Prepayment/Advance**:
```json
{
  "operation": "CREATE",
  "payment_type": "PREPAYMENT",
  "vendor_code": "VEND-001",
  "payment_amount": 5000.00,
  "pay_account_code": "1000",
  "notes": "Deposit for custom order"
}
```

**Unapplied Payment**:
```json
{
  "operation": "CREATE",
  "payment_type": "UNAPPLIED",
  "vendor_code": "VEND-001",
  "payment_amount": 20000.00,
  "notes": "Payment on account - AP will allocate"
}
```

### 2. APPLY_UNAPPLIED (New)

Apply unapplied payment to specific bills:
```json
{
  "operation": "APPLY_UNAPPLIED",
  "payment_id": "pmt-vend-xxx",
  "allocations": [
    {"bill_id": "bill-001", "bill_date": "2025-10-20", "amount": 5000.00},
    {"bill_id": "bill-002", "bill_date": "2025-10-21", "amount": 3000.00}
  ]
}
```

### 3. APPLY_PREPAYMENT (New)

Apply prepayment to bill when received:
```json
{
  "operation": "APPLY_PREPAYMENT",
  "payment_id": "pmt-vend-xxx",
  "bill_id": "bill-xxx",
  "amount": 5000.00
}
```

### 4. RECORD_VENDOR_CREDIT (New)

Record vendor credit memo:
```json
{
  "operation": "RECORD_VENDOR_CREDIT",
  "vendor_code": "VEND-001",
  "credit_amount": 300.00,
  "credit_reason": "Returned defective items",
  "applied_to_bill": "bill-xxx",
  "credit_to_account": "6100"
}
```

### 5. RECORD_VENDOR_REFUND (New)

Record refund received from vendor:
```json
{
  "operation": "RECORD_VENDOR_REFUND",
  "vendor_code": "VEND-001",
  "refund_amount": 500.00,
  "refund_source": "PREPAYMENT",
  "deposit_to_account": "1000",
  "notes": "Cancelled order refund"
}
```

### 6. VOID (Enhanced)

Void payment with comprehensive reversal:
```json
{
  "operation": "VOID",
  "payment_id": "pmt-vend-xxx",
  "reason": "Check lost in mail - stop payment"
}
```

---

## Enhanced Data Structures

### Payment Document (Enhanced)

```json
{
  "payment_id": "pmt-vend-xxx",
  "payment_number": "PMT-VEN-2025-ABC123",
  "payment_type": "PAYMENT",
  "organization_id": "org-c3ba6548",
  "vendor": {
    "vendor_id": "vend-xxx",
    "vendor_code": "VEND-001",
    "vendor_name": "Office Supplies Inc"
  },
  "payment_date": "2025-10-29",
  "payment_method": "CHECK",
  "reference_number": "CHK-5001",

  "pay_from_account": {
    "account_code": "1000",
    "account_name": "Cash in Bank"
  },

  "total_amount": 9800.00,
  "applied_amount": 10000.00,
  "discount_taken": 200.00,
  "unapplied_amount": 0.00,

  "currency_code": "USD",
  "status": "CLEARED",

  "applied_to_bills": [
    {
      "bill_id": "bill-xxx",
      "bill_number": "BILL-2025-001",
      "applied_amount": 9800.00,
      "discount_taken": 200.00,
      "total_cleared": 10000.00
    }
  ],

  "gl_posting": {
    "journal_entry_id": "je-xxx",
    "is_posted": true,
    "posted_date": "2025-10-29T10:00:00Z",
    "posted_by": "usr-001"
  },

  "metadata": {
    "created_at": "2025-10-29T10:00:00Z",
    "created_by": "usr-001",
    "version": 1
  }
}
```

---

## GL Entry Patterns

### 1. Payment with Early Discount

```
DR  Accounts Payable (2100)       $10,000
CR  Cash in Bank (1000)           $9,800
CR  Purchase Discount (4100)      $200
```

### 2. Prepayment/Advance

```
DR  Prepaid Expenses (1300)       $5,000
CR  Cash in Bank (1000)           $5,000
```

### 3. Apply Prepayment to Bill

```
DR  Expense Account (6xxx)        $5,000
CR  Prepaid Expenses (1300)       $5,000
```

### 4. Overpayment

```
DR  Accounts Payable (2100)       $500
DR  Vendor Credits (1350)         $100
CR  Cash in Bank (1000)           $600
```

### 5. Unapplied Payment

```
DR  Unapplied Vendor Payments (1360)  $20,000
CR  Cash in Bank (1000)               $20,000
```

### 6. Apply Unapplied

```
DR  Accounts Payable (2100)           $20,000
CR  Unapplied Vendor Payments (1360)  $20,000
```

### 7. Vendor Credit Memo

```
DR  Accounts Payable (2100)       $300
CR  Expense Account (6xxx)        $300
```

### 8. Vendor Refund Received

```
DR  Cash in Bank (1000)           $500
CR  Prepaid Expenses (1300)       $500
```

---

## Key Functions to Add/Enhance

### 1. create_prepayment()
- Create advance payment to vendor
- Post to Prepaid Expenses
- Track for later application

### 2. create_payment_with_discount()
- Calculate early payment discount
- Parse vendor payment terms
- Apply discount if within period

### 3. calculate_early_payment_discount()
- Parse "X/Y net Z" format
- Check if payment within discount period
- Return discount amount

### 4. create_unapplied_payment()
- Payment on account (no specific bill)
- Post to Unapplied Vendor Payments
- Available for later allocation

### 5. apply_unapplied_payment()
- Allocate unapplied payment to bills
- Update payment and bill records
- Post GL entries

### 6. apply_prepayment_to_bill()
- Apply prepaid expense to bill
- Reduce expense, reduce prepaid

### 7. record_vendor_credit()
- Record vendor credit memo
- Reduce AP
- Credit appropriate account

### 8. record_vendor_refund()
- Record refund received
- Increase cash
- Reduce prepaid or vendor credits

### 9. handle_overpayment()
- Detect overpayment
- Create vendor credit balance
- Options: refund or apply to future

### 10. post_payment_to_gl() [Enhanced]
- Support multiple GL patterns
- Handle discounts, overpayments
- Multi-line journal entries

---

## Comparison: AR vs AP

| Feature | AR (Phase 3C) | AP (Phase 3D) |
|---------|---------------|---------------|
| **Advance Payments** | Customer Deposits (Liability) | Prepaid Expenses (Asset) |
| **Discounts** | We GIVE discount (Expense) | We TAKE discount (Revenue/Contra-Expense) |
| **Overpayments** | Unapplied Cash (Asset) | Vendor Credits (Asset - they owe us) |
| **On Account** | Unapplied Cash | Unapplied Vendor Payments |
| **Refunds** | We refund customer | Vendor refunds us |
| **Cash Flow** | Cash IN | Cash OUT |
| **GL Credit** | AR (reduce receivable) | AP (reduce payable) |
| **GL Debit** | Cash (receive) | Cash (pay) |

**Key Insight**: AP is the mirror image of AR!
- AR: DR Cash → CR AR
- AP: DR AP → CR Cash

---

## Implementation Priority

### Phase 3D-A: Core Enhancements (MUST HAVE)
1. ✅ Early payment discounts (highest ROI)
2. ✅ Prepayments/advances
3. ✅ Overpayment handling

### Phase 3D-B: Advanced Features
4. ✅ Unapplied payments
5. ✅ Vendor credits
6. ✅ Vendor refunds received

### Phase 3D-C: Additional
7. ✅ Enhanced void
8. ✅ Payment allocation tools
9. ✅ Vendor credit tracking

---

## Success Criteria

### Functional
- ✅ Support all 7 real-world AP scenarios
- ✅ Maintain GL integrity across all payment types
- ✅ Proper audit trail for all transactions
- ✅ Handle edge cases (overpay, underpay, credits)

### Technical
- ✅ Enhanced payment_make function (+70% code)
- ✅ 4 new GL accounts
- ✅ 6 operations supported
- ✅ Comprehensive error handling

### Business Value
- ✅ Save money through early payment discounts
- ✅ Handle advance payments professionally
- ✅ Track vendor credits accurately
- ✅ Provide AP clerks with complete toolset

---

## Testing Scenarios

### Test 1: Early Payment Discount
- Create bill $10,000 with "2/10 net 30"
- Pay on day 5 with $9,800
- Verify: AP reduced by $10,000, Cash reduced by $9,800, Purchase Discount $200

### Test 2: Prepayment
- Pay vendor $5,000 advance
- Verify: DR Prepaid Expenses $5,000, CR Cash $5,000
- Later apply to bill
- Verify: DR Expense $5,000, CR Prepaid Expenses $5,000

### Test 3: Overpayment
- Bill $500, pay $600
- Verify: AP reduced $500, Vendor Credits $100, Cash reduced $600

### Test 4: Unapplied Payment
- Pay $20,000 on account
- Verify: DR Unapplied $20,000, CR Cash $20,000
- Later allocate to 3 bills
- Verify: AP reduced $20,000, Unapplied reduced $20,000

### Test 5: Vendor Credit
- Receive $300 credit memo
- Verify: AP reduced $300, Expense credited $300

### Test 6: Vendor Refund
- Vendor refunds $500 deposit
- Verify: Cash increased $500, Prepaid reduced $500

---

## Risk Mitigation

### Risk: Discount calculation errors
**Mitigation**: Comprehensive date logic testing, parse payment terms carefully

### Risk: Prepayment tracking loss
**Mitigation**: Clear S3 structure, proper indexing, regular reconciliation

### Risk: GL imbalance
**Mitigation**: Double-entry validation, automated testing, audit reports

### Risk: Vendor credit confusion
**Mitigation**: Clear documentation, proper credit memo handling, status tracking

---

## Next Steps

1. ✅ Complete design review
2. ⏳ Create new GL accounts
3. ⏳ Implement enhanced payment_make function
4. ⏳ Deploy and test all scenarios
5. ⏳ Create comprehensive documentation
6. ⏳ Train AP team on new features

---

**Design Status**: ✅ COMPLETE - Ready for Implementation

**Expected Implementation Time**: 2-3 hours

**Expected Code Size**: payment_make enhanced from ~430 lines to ~1,200 lines (+177%)

**Business Impact**: MASSIVE - Save money on discounts, handle all real-world AP scenarios!

---

**Designed by**: Claude Code + User
**Architecture**: Pure S3 Serverless ERP
**Next Phase**: Phase 3D Implementation
