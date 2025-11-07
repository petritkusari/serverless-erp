"""
Cash Receipt Create Lambda Function - Enhanced
Pure S3 Serverless ERP - Phase 3C Enhanced

Comprehensive cash receipt and payment application with:
- Invoice payments (full/partial, single/multiple)
- Advance payments (customer deposits)
- Unapplied cash (payment on account)
- Overpayment handling
- Early payment discounts
- Refund operations
- Complete audit trail

Journal Entry Patterns:

Invoice Payment:
DR  Cash in Bank (1000)              $X,XXX.XX
CR  Accounts Receivable (1200)       $X,XXX.XX

Advance Payment (Deposit):
DR  Cash in Bank (1000)              $X,XXX.XX
CR  Customer Deposits (2300)         $X,XXX.XX

Payment with Discount:
DR  Cash in Bank (1000)              $X,XXX.XX
DR  Early Payment Discount (6100)    $XX.XX
CR  Accounts Receivable (1200)       $X,XXX.XX

Refund:
DR  Accounts Receivable (1200)       $X,XXX.XX  [or Customer Deposits]
CR  Cash in Bank (1000)              $X,XXX.XX
"""

import json
import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

# Import standard handler for request/response formatting
from standard_handler import StandardHandler

# Initialize standard handler
handler_instance = StandardHandler("cash_receipt_create", "cash_receipt")

def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')

import os
from datetime import datetime, timedelta
from decimal import Decimal
import secrets

s3_client = boto3.client('s3')
stepfunctions_client = boto3.client('stepfunctions')

BUCKET_NAME = os.environ.get('BUCKET_NAME', 'erp-serv-acc-dev-europe-frankfurt')

# Step Functions Workflow ARNs
JOURNAL_ENTRY_WORKFLOW_ARN = os.environ.get(
    'JOURNAL_ENTRY_WORKFLOW_ARN',
    'arn:aws:states:eu-central-1:838559287915:stateMachine:CashReceiptPostingWorkflow'
)

# Receipt status constants
STATUS_DRAFT = 'DRAFT'
STATUS_POSTED = 'POSTED'
STATUS_VOIDED = 'VOIDED'
STATUS_REFUNDED = 'REFUNDED'
STATUS_PARTIALLY_REFUNDED = 'PARTIALLY_REFUNDED'

# Receipt types
RECEIPT_TYPE_PAYMENT = 'PAYMENT'  # Payment against invoices
RECEIPT_TYPE_DEPOSIT = 'DEPOSIT'  # Advance payment (customer deposit)
RECEIPT_TYPE_UNAPPLIED = 'UNAPPLIED'  # Payment on account (to be allocated later)
RECEIPT_TYPE_REFUND = 'REFUND'  # Customer refund

# Payment methods
PAYMENT_METHOD_CHECK = 'CHECK'
PAYMENT_METHOD_WIRE = 'WIRE'
PAYMENT_METHOD_ACH = 'ACH'
PAYMENT_METHOD_CARD = 'CARD'
PAYMENT_METHOD_CASH = 'CASH'

# GL Account mappings
CASH_ACCOUNT = '1000'  # Cash in Bank
ACCOUNTS_RECEIVABLE = '1200'
CUSTOMER_DEPOSITS = '2300'  # Liability
UNAPPLIED_CASH = '1250'  # Asset sub-ledger
EARLY_PAYMENT_DISCOUNT = '6100'  # Expense/Contra-Revenue


@xray_recorder.capture("lambda_handler")
def handle_create_internal(event, context):
    """Main Lambda handler"""

    try:
        print(f"Received event: {json.dumps(event)}")

        operation = event.get('operation', 'CREATE')

        if operation == 'CREATE':
            return create_cash_receipt(event)
        elif operation == 'GET':
            return get_cash_receipt(event)
        elif operation == 'APPLY_UNAPPLIED':
            return apply_unapplied_cash(event)
        elif operation == 'REFUND':
            return create_refund(event)
        elif operation == 'VOID':
            return void_cash_receipt(event)
        else:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': f'Unknown operation: {operation}'})
            }

    except ValueError as e:
        print(f"Validation error: {str(e)}")
        return {
            'statusCode': 400,
            'body': json.dumps({'error': str(e), 'error_type': 'ValueError'})
        }
    except Exception as e:
        print(f"Error: {str(e)}")
        import traceback
        traceback.print_exc()
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e), 'error_type': type(e).__name__})
        }


def create_cash_receipt(data):
    """
    Create cash receipt with comprehensive payment handling

    Receipt Types:
    - PAYMENT: Against specific invoices (full/partial, single/multiple)
    - DEPOSIT: Advance payment (no invoices yet)
    - UNAPPLIED: Payment on account (allocate later)

    Features:
    - Overpayment handling (excess becomes unapplied)
    - Early payment discounts
    - Partial allocations
    """

    # Validate required fields
    organization_id = data.get('organization_id')
    if not organization_id:
        raise ValueError("organization_id is required")

    customer_id = data.get('customer_id')
    if not customer_id:
        raise ValueError("customer_id is required")

    payment_amount = Decimal(str(data.get('payment_amount', 0)))
    if payment_amount <= 0:
        raise ValueError("payment_amount must be greater than zero")

    # Get user context
    user_context = data.get('user_context', {})
    created_by = user_context.get('user_id', user_context.get('username', 'system'))

    # Extract receipt details
    receipt_date = data.get('receipt_date', get_current_date())
    payment_method = data.get('payment_method', PAYMENT_METHOD_CHECK)
    bank_account = data.get('bank_account', '1000')
    reference_number = data.get('reference_number', '')
    currency = data.get('currency', 'EUR')
    notes = data.get('notes', '')

    # Determine receipt type
    allocations = data.get('allocations', [])

    if not allocations:
        # No allocations = DEPOSIT or UNAPPLIED
        receipt_type = data.get('receipt_type', RECEIPT_TYPE_DEPOSIT)
        if receipt_type not in [RECEIPT_TYPE_DEPOSIT, RECEIPT_TYPE_UNAPPLIED]:
            raise ValueError(f"Invalid receipt_type for no allocations: {receipt_type}")

        return create_deposit_or_unapplied_receipt(
            data, receipt_type, organization_id, customer_id, payment_amount,
            receipt_date, payment_method, bank_account, reference_number,
            currency, notes, created_by, user_context
        )
    else:
        # Has allocations = PAYMENT
        return create_payment_receipt(
            data, organization_id, customer_id, payment_amount,
            receipt_date, payment_method, bank_account, reference_number,
            currency, notes, allocations, created_by, user_context
        )


def create_deposit_or_unapplied_receipt(data, receipt_type, organization_id, customer_id,
                                         payment_amount, receipt_date, payment_method,
                                         bank_account, reference_number, currency, notes,
                                         created_by, user_context):
    """
    Create advance payment (DEPOSIT) or unapplied cash (UNAPPLIED) receipt

    DEPOSIT: Customer deposit (liability) - future orders/invoices
    UNAPPLIED: Payment on account - to be allocated by AR clerk later
    """

    receipt_id = f"rcpt-{secrets.token_hex(6)}"
    receipt_number = generate_receipt_number(organization_id, receipt_date)

    print(f"Creating {receipt_type} receipt: {receipt_number} for {payment_amount}")

    # Build receipt document
    cash_receipt = {
        'receipt_id': receipt_id,
        'receipt_number': receipt_number,
        'receipt_type': receipt_type,
        'organization_id': organization_id,
        'customer_id': customer_id,
        'receipt_date': receipt_date,
        'payment_method': payment_method,
        'bank_account': bank_account,
        'reference_number': reference_number,
        'currency': currency,
        'payment_amount': str(payment_amount.quantize(Decimal('0.01'))),
        'unapplied_amount': str(payment_amount.quantize(Decimal('0.01'))),
        'status': STATUS_DRAFT,
        'notes': notes,
        'allocations': [],
        'gl_posting': {
            'is_posted': False,
            'journal_entry_id': None,
            'posted_date': None,
            'posted_by': None
        },
        'metadata': {
            'created_at': get_current_timestamp(),
            'created_by': created_by,
            'updated_at': get_current_timestamp(),
            'updated_by': created_by,
            'version': 1
        }
    }

    # Auto-post if requested
    auto_post = data.get('auto_post', True)
    if auto_post:
        journal_entry_id = post_deposit_to_gl(cash_receipt, receipt_type, user_context)
        cash_receipt['status'] = STATUS_POSTED
        cash_receipt['gl_posting']['is_posted'] = True
        cash_receipt['gl_posting']['journal_entry_id'] = journal_entry_id
        cash_receipt['gl_posting']['posted_date'] = get_current_timestamp()
        cash_receipt['gl_posting']['posted_by'] = created_by

    # Save to S3
    save_cash_receipt(cash_receipt)

    print(f"{receipt_type} receipt created: {receipt_number} - {payment_amount} unapplied")

    return {
        'statusCode': 201,
        'body': json.dumps({
            'message': f'{receipt_type} receipt {receipt_number} created successfully',
            'receipt_id': receipt_id,
            'receipt_number': receipt_number,
            'receipt_type': receipt_type,
            'status': cash_receipt['status'],
            'payment_amount': str(payment_amount.quantize(Decimal('0.01'))),
            'unapplied_amount': str(payment_amount.quantize(Decimal('0.01'))),
            'currency': currency,
            'receipt': cash_receipt
        }, default=str)
    }


def create_payment_receipt(data, organization_id, customer_id, payment_amount,
                           receipt_date, payment_method, bank_account, reference_number,
                           currency, notes, allocations, created_by, user_context):
    """
    Create payment receipt with invoice allocations

    Features:
    - Full/partial payments
    - Single/multiple invoices
    - Early payment discounts
    - Overpayment handling (excess becomes unapplied)
    """

    receipt_id = f"rcpt-{secrets.token_hex(6)}"
    receipt_number = generate_receipt_number(organization_id, receipt_date)

    print(f"Creating PAYMENT receipt: {receipt_number} for {payment_amount}")

    # Process allocations with discount support
    processed_allocations = []
    total_allocated = Decimal('0')
    total_discount = Decimal('0')

    for alloc in allocations:
        invoice_id = alloc.get('invoice_id')
        amount_to_apply = Decimal(str(alloc.get('amount', 0)))

        if amount_to_apply <= 0:
            raise ValueError(f"Allocation amount must be greater than zero for invoice {invoice_id}")

        # Get invoice
        invoice = get_invoice(invoice_id)

        # Check for early payment discount
        discount_amount = Decimal('0')
        if alloc.get('apply_discount', False) or data.get('apply_discounts', False):
            discount_amount = calculate_early_payment_discount(invoice, receipt_date)
            if discount_amount > 0:
                print(f"Early payment discount applied: {discount_amount} on invoice {invoice['invoice_number']}")

        # Validate allocation (after discount)
        amount_due = Decimal(str(invoice['totals']['amount_due']))
        net_payment = amount_to_apply + discount_amount  # Total applied to invoice

        if net_payment > amount_due:
            raise ValueError(f"Cannot apply {net_payment} (payment {amount_to_apply} + discount {discount_amount}) to invoice {invoice['invoice_number']} - only {amount_due} due")

        processed_allocations.append({
            'invoice_id': invoice_id,
            'invoice_number': invoice['invoice_number'],
            'invoice_series': invoice.get('invoice_series', 'STANDARD'),
            'amount_applied': str(amount_to_apply.quantize(Decimal('0.01'))),
            'discount_taken': str(discount_amount.quantize(Decimal('0.01'))),
            'total_applied': str(net_payment.quantize(Decimal('0.01'))),
            'invoice_total': str(Decimal(str(invoice['totals']['total_amount'])).quantize(Decimal('0.01'))),
            'previous_amount_paid': str(Decimal(str(invoice['totals']['amount_paid'])).quantize(Decimal('0.01'))),
            'remaining_balance': str((amount_due - net_payment).quantize(Decimal('0.01')))
        })

        total_allocated += amount_to_apply
        total_discount += discount_amount

    # Handle overpayment
    overpayment_handling = data.get('overpayment_handling', 'UNAPPLIED')  # UNAPPLIED, ERROR, REFUND
    unapplied_amount = payment_amount - total_allocated

    if unapplied_amount < 0:
        raise ValueError(f"Total allocated ({total_allocated}) exceeds payment amount ({payment_amount})")
    elif unapplied_amount > 0:
        if overpayment_handling == 'ERROR':
            raise ValueError(f"Total allocated ({total_allocated}) does not equal payment amount ({payment_amount}). Overpayment: {unapplied_amount}")
        else:
            print(f"Overpayment detected: {unapplied_amount} will be kept as unapplied cash")

    # Build receipt document
    cash_receipt = {
        'receipt_id': receipt_id,
        'receipt_number': receipt_number,
        'receipt_type': RECEIPT_TYPE_PAYMENT,
        'organization_id': organization_id,
        'customer_id': customer_id,
        'receipt_date': receipt_date,
        'payment_method': payment_method,
        'bank_account': bank_account,
        'reference_number': reference_number,
        'currency': currency,
        'payment_amount': str(payment_amount.quantize(Decimal('0.01'))),
        'allocated_amount': str(total_allocated.quantize(Decimal('0.01'))),
        'discount_amount': str(total_discount.quantize(Decimal('0.01'))),
        'unapplied_amount': str(unapplied_amount.quantize(Decimal('0.01'))),
        'status': STATUS_DRAFT,
        'notes': notes,
        'allocations': processed_allocations,
        'gl_posting': {
            'is_posted': False,
            'journal_entry_id': None,
            'posted_date': None,
            'posted_by': None
        },
        'metadata': {
            'created_at': get_current_timestamp(),
            'created_by': created_by,
            'updated_at': get_current_timestamp(),
            'updated_by': created_by,
            'version': 1
        }
    }

    # Auto-post if requested
    auto_post = data.get('auto_post', True)
    if auto_post:
        # Post to GL
        journal_entry_id = post_payment_to_gl(cash_receipt, user_context)
        cash_receipt['status'] = STATUS_POSTED
        cash_receipt['gl_posting']['is_posted'] = True
        cash_receipt['gl_posting']['journal_entry_id'] = journal_entry_id
        cash_receipt['gl_posting']['posted_date'] = get_current_timestamp()
        cash_receipt['gl_posting']['posted_by'] = created_by

        # Apply payments to invoices
        apply_payments_to_invoices(cash_receipt, user_context)

    # Save to S3
    save_cash_receipt(cash_receipt)

    print(f"Payment receipt created: {receipt_number} - Allocated: {total_allocated}, Unapplied: {unapplied_amount}")

    return {
        'statusCode': 201,
        'body': json.dumps({
            'message': f'Cash receipt {receipt_number} created successfully',
            'receipt_id': receipt_id,
            'receipt_number': receipt_number,
            'receipt_type': RECEIPT_TYPE_PAYMENT,
            'status': cash_receipt['status'],
            'payment_amount': str(payment_amount.quantize(Decimal('0.01'))),
            'allocated_amount': str(total_allocated.quantize(Decimal('0.01'))),
            'discount_amount': str(total_discount.quantize(Decimal('0.01'))),
            'unapplied_amount': str(unapplied_amount.quantize(Decimal('0.01'))),
            'currency': currency,
            'allocations': processed_allocations,
            'receipt': cash_receipt
        }, default=str)
    }


def apply_unapplied_cash(data):
    """
    Apply previously unapplied cash to invoices

    Scenario: Customer sent payment on account, now allocate to specific invoices
    """

    receipt_id = data.get('receipt_id')
    if not receipt_id:
        raise ValueError("receipt_id is required")

    allocations = data.get('allocations', [])
    if not allocations:
        raise ValueError("At least one allocation is required")

    user_context = data.get('user_context', {})

    # Get receipt
    receipt = get_receipt_document(receipt_id)

    if receipt['status'] != STATUS_POSTED:
        raise ValueError(f"Can only apply unapplied cash from posted receipts. Current status: {receipt['status']}")

    unapplied_available = Decimal(receipt['unapplied_amount'])
    if unapplied_available <= 0:
        raise ValueError(f"No unapplied cash available on receipt {receipt['receipt_number']}")

    print(f"Applying unapplied cash from receipt {receipt['receipt_number']}: {unapplied_available} available")

    # Process allocations
    processed_allocations = []
    total_to_apply = Decimal('0')

    for alloc in allocations:
        invoice_id = alloc.get('invoice_id')
        amount_to_apply = Decimal(str(alloc.get('amount', 0)))

        if amount_to_apply <= 0:
            raise ValueError(f"Allocation amount must be greater than zero for invoice {invoice_id}")

        # Get invoice
        invoice = get_invoice(invoice_id)
        amount_due = Decimal(str(invoice['totals']['amount_due']))

        if amount_to_apply > amount_due:
            raise ValueError(f"Cannot apply {amount_to_apply} to invoice {invoice['invoice_number']} - only {amount_due} due")

        processed_allocations.append({
            'invoice_id': invoice_id,
            'invoice_number': invoice['invoice_number'],
            'amount_applied': str(amount_to_apply.quantize(Decimal('0.01')))
        })

        total_to_apply += amount_to_apply

    if total_to_apply > unapplied_available:
        raise ValueError(f"Total to apply ({total_to_apply}) exceeds unapplied cash available ({unapplied_available})")

    # Apply payments to invoices via PaymentApplicationWorkflow
    for alloc in processed_allocations:
        invoice_id = alloc['invoice_id']
        amount_to_apply = Decimal(alloc['amount_applied'])

        # ✅ COMPLIANT: Use PaymentApplicationWorkflow Step Functions
        import time as time_module
        try:
            execution = stepfunctions_client.start_execution(
                stateMachineArn='arn:aws:states:eu-central-1:838559287915:stateMachine:PaymentApplicationWorkflow',
                name=f'payment-app-{receipt_id}-{invoice_id}-{int(time_module.time())}-{secrets.token_hex(3)}',
                input=json.dumps({
                    'invoice_id': invoice_id,
                    'payment_id': receipt_id,
                    'payment_amount': float(amount_to_apply),
                    'payment_date': get_current_date(),
                    'payment_method': receipt['payment_method'],
                    'payment_reference': receipt['receipt_number'],
                    'discount_taken': 0.0,
                    'user_context': user_context
                })
            )
            print(f"✅ Started PaymentApplicationWorkflow: {execution['executionArn']}")
        except Exception as e:
            print(f"⚠️ Failed to start PaymentApplicationWorkflow: {str(e)}")
            # Continue with other allocations even if one fails
            raise

    # Update receipt
    new_unapplied = unapplied_available - total_to_apply
    receipt['unapplied_amount'] = str(new_unapplied.quantize(Decimal('0.01')))
    receipt['allocations'].extend(processed_allocations)
    receipt['metadata']['updated_at'] = get_current_timestamp()

    save_cash_receipt(receipt)

    print(f"Applied {total_to_apply} to invoices, {new_unapplied} remaining unapplied")

    return {
        'statusCode': 200,
        'body': json.dumps({
            'message': f'Unapplied cash applied successfully',
            'receipt_number': receipt['receipt_number'],
            'amount_applied': str(total_to_apply.quantize(Decimal('0.01'))),
            'unapplied_remaining': str(new_unapplied.quantize(Decimal('0.01'))),
            'allocations': processed_allocations
        }, default=str)
    }


def create_refund(data):
    """
    Create customer refund

    Scenarios:
    - Refund overpayment
    - Refund deposit
    - Refund for returned goods (with credit memo)
    """

    organization_id = data.get('organization_id')
    customer_id = data.get('customer_id')
    refund_amount = Decimal(str(data.get('refund_amount', 0)))

    if not organization_id or not customer_id:
        raise ValueError("organization_id and customer_id are required")

    if refund_amount <= 0:
        raise ValueError("refund_amount must be greater than zero")

    user_context = data.get('user_context', {})
    created_by = user_context.get('user_id', user_context.get('username', 'system'))

    refund_date = data.get('refund_date', get_current_date())
    payment_method = data.get('payment_method', PAYMENT_METHOD_CHECK)
    bank_account = data.get('bank_account', '1000')
    reference_number = data.get('reference_number', '')
    currency = data.get('currency', 'EUR')
    reason = data.get('reason', 'Customer refund')
    refund_source = data.get('refund_source', 'AR')  # AR, DEPOSIT, UNAPPLIED

    receipt_id = f"rfnd-{secrets.token_hex(6)}"
    receipt_number = generate_refund_number(organization_id, refund_date)

    print(f"Creating REFUND: {receipt_number} for {refund_amount} from {refund_source}")

    # Build refund document
    refund = {
        'receipt_id': receipt_id,
        'receipt_number': receipt_number,
        'receipt_type': RECEIPT_TYPE_REFUND,
        'organization_id': organization_id,
        'customer_id': customer_id,
        'receipt_date': refund_date,
        'payment_method': payment_method,
        'bank_account': bank_account,
        'reference_number': reference_number,
        'currency': currency,
        'payment_amount': str(-refund_amount.quantize(Decimal('0.01'))),  # Negative for refund
        'refund_amount': str(refund_amount.quantize(Decimal('0.01'))),
        'refund_source': refund_source,
        'status': STATUS_DRAFT,
        'notes': reason,
        'gl_posting': {
            'is_posted': False,
            'journal_entry_id': None,
            'posted_date': None,
            'posted_by': None
        },
        'metadata': {
            'created_at': get_current_timestamp(),
            'created_by': created_by,
            'updated_at': get_current_timestamp(),
            'updated_by': created_by,
            'version': 1
        }
    }

    # Auto-post if requested
    auto_post = data.get('auto_post', True)
    if auto_post:
        journal_entry_id = post_refund_to_gl(refund, user_context)
        refund['status'] = STATUS_POSTED
        refund['gl_posting']['is_posted'] = True
        refund['gl_posting']['journal_entry_id'] = journal_entry_id
        refund['gl_posting']['posted_date'] = get_current_timestamp()
        refund['gl_posting']['posted_by'] = created_by

    # Save to S3
    save_cash_receipt(refund)

    print(f"Refund created: {receipt_number} - {refund_amount}")

    return {
        'statusCode': 201,
        'body': json.dumps({
            'message': f'Refund {receipt_number} created successfully',
            'receipt_id': receipt_id,
            'receipt_number': receipt_number,
            'receipt_type': RECEIPT_TYPE_REFUND,
            'status': refund['status'],
            'refund_amount': str(refund_amount.quantize(Decimal('0.01'))),
            'refund_source': refund_source,
            'currency': currency,
            'refund': refund
        }, default=str)
    }


def calculate_early_payment_discount(invoice, payment_date):
    """
    Calculate early payment discount if applicable

    Payment terms format: "2/10 net 30" = 2% discount if paid within 10 days
    """

    payment_terms = invoice.get('payment_terms', 'NET_30')

    # Parse discount terms (e.g., "2/10 net 30")
    if '/' not in payment_terms:
        return Decimal('0')  # No discount available

    try:
        parts = payment_terms.split()
        discount_part = parts[0]  # "2/10"
        discount_pct, discount_days = discount_part.split('/')

        discount_pct = Decimal(discount_pct) / Decimal('100')  # Convert to decimal
        discount_days = int(discount_days)

        # Check if payment is within discount period
        invoice_date = datetime.strptime(invoice['invoice_date'], '%Y-%m-%d').date()
        payment_dt = datetime.strptime(payment_date, '%Y-%m-%d').date()
        days_diff = (payment_dt - invoice_date).days

        if days_diff <= discount_days:
            # Calculate discount on amount due
            amount_due = Decimal(str(invoice['totals']['amount_due']))
            discount_amount = amount_due * discount_pct
            print(f"Early payment discount: {discount_pct*100}% on {amount_due} = {discount_amount}")
            return discount_amount.quantize(Decimal('0.01'))
        else:
            print(f"Payment after discount period ({days_diff} days > {discount_days} days)")
            return Decimal('0')

    except Exception as e:
        print(f"Error calculating discount: {e}")
        return Decimal('0')


def post_deposit_to_gl(receipt, receipt_type, user_context):
    """
    Post deposit/unapplied cash to GL

    DEPOSIT:
    DR  Cash in Bank (1000)          $XXX
    CR  Customer Deposits (2300)     $XXX [Liability]

    UNAPPLIED:
    DR  Cash in Bank (1000)          $XXX
    CR  Unapplied Cash (1250)        $XXX [Asset sub-ledger]
    """

    payment_amount = Decimal(receipt['payment_amount'])
    credit_account = CUSTOMER_DEPOSITS if receipt_type == RECEIPT_TYPE_DEPOSIT else UNAPPLIED_CASH

    journal_entry_payload = {
        'operation': 'CREATE',
        'organization_id': receipt['organization_id'],
        'entry_date': receipt['receipt_date'],
        'description': f"{receipt_type} receipt - {receipt['receipt_number']}",
        'reference_number': receipt['receipt_number'],
        'lines': [
            {
                'account_code': receipt['bank_account'],
                'debit': float(payment_amount),
                'credit': 0.0,
                'description': f"{receipt_type} received - Customer {receipt['customer_id']} - {receipt['payment_method']}"
            },
            {
                'account_code': credit_account,
                'debit': 0.0,
                'credit': float(payment_amount),
                'description': f"{receipt_type} - Receipt {receipt['receipt_number']}"
            }
        ],
        'user_context': user_context
    }

    print(f"Posting {receipt_type} to GL: DR Cash {payment_amount}, CR {credit_account} {payment_amount}")

    # Start Step Functions workflow for journal entry creation
    import time as time_module
    execution = stepfunctions_client.start_execution(
        stateMachineArn=JOURNAL_ENTRY_WORKFLOW_ARN,
        name=f'cash-receipt-je-{int(time_module.time())}-{secrets.token_hex(4)}',
        input=json.dumps(journal_entry_payload)
    )

    # Store execution ARN instead of journal_entry_id (async execution)
    execution_arn = execution['executionArn']
    print(f"[INFO] Started journal entry workflow: {execution_arn}")

    # Return execution ARN (async - no journal_entry_id available yet)
    return execution_arn


def post_payment_to_gl(receipt, user_context):
    """
    Post payment receipt to GL with discount support

    No Discount:
    DR  Cash in Bank (1000)              $XXX
    CR  Accounts Receivable (1200)       $XXX

    With Discount:
    DR  Cash in Bank (1000)              $XXX
    DR  Early Payment Discount (6100)    $XX
    CR  Accounts Receivable (1200)       $XXX
    """

    payment_amount = Decimal(receipt['payment_amount'])
    allocated_amount = Decimal(receipt['allocated_amount'])
    discount_amount = Decimal(receipt['discount_amount'])
    unapplied_amount = Decimal(receipt['unapplied_amount'])

    lines = [
        {
            'account_code': receipt['bank_account'],
            'debit': float(payment_amount),
            'credit': 0.0,
            'description': f"Payment received - Customer {receipt['customer_id']} - {receipt['payment_method']}"
        }
    ]

    # Add discount line if applicable
    if discount_amount > 0:
        lines.append({
            'account_code': EARLY_PAYMENT_DISCOUNT,
            'debit': float(discount_amount),
            'credit': 0.0,
            'description': f"Early payment discount - Receipt {receipt['receipt_number']}"
        })

    # Credit AR for allocated amount + discount
    ar_credit = allocated_amount + discount_amount
    if ar_credit > 0:
        lines.append({
            'account_code': ACCOUNTS_RECEIVABLE,
            'debit': 0.0,
            'credit': float(ar_credit),
            'description': f"AR clearing - Receipt {receipt['receipt_number']}"
        })

    # Credit unapplied cash if overpayment
    if unapplied_amount > 0:
        lines.append({
            'account_code': UNAPPLIED_CASH,
            'debit': 0.0,
            'credit': float(unapplied_amount),
            'description': f"Unapplied cash - Receipt {receipt['receipt_number']}"
        })

    journal_entry_payload = {
        'operation': 'CREATE',
        'organization_id': receipt['organization_id'],
        'entry_date': receipt['receipt_date'],
        'description': f"Cash receipt - {receipt['receipt_number']}",
        'reference_number': receipt['receipt_number'],
        'lines': lines,
        'user_context': user_context
    }

    print(f"Posting payment to GL: DR Cash {payment_amount}, CR AR {ar_credit}, Discount {discount_amount}, Unapplied {unapplied_amount}")

    # Start Step Functions workflow for journal entry creation
    import time as time_module
    execution = stepfunctions_client.start_execution(
        stateMachineArn=JOURNAL_ENTRY_WORKFLOW_ARN,
        name=f'cash-receipt-payment-je-{int(time_module.time())}-{secrets.token_hex(4)}',
        input=json.dumps(journal_entry_payload)
    )

    # Return execution ARN (async - no journal_entry_id available yet)
    execution_arn = execution['executionArn']
    print(f"[INFO] Started journal entry workflow: {execution_arn}")
    return execution_arn


def post_refund_to_gl(refund, user_context):
    """
    Post refund to GL

    DR  Accounts Receivable (1200)       $XXX  [or Customer Deposits/Unapplied Cash]
    CR  Cash in Bank (1000)              $XXX
    """

    refund_amount = Decimal(refund['refund_amount'])
    refund_source = refund['refund_source']

    # Determine debit account based on source
    debit_account_map = {
        'AR': ACCOUNTS_RECEIVABLE,
        'DEPOSIT': CUSTOMER_DEPOSITS,
        'UNAPPLIED': UNAPPLIED_CASH
    }
    debit_account = debit_account_map.get(refund_source, ACCOUNTS_RECEIVABLE)

    journal_entry_payload = {
        'operation': 'CREATE',
        'organization_id': refund['organization_id'],
        'entry_date': refund['receipt_date'],
        'description': f"Customer refund - {refund['receipt_number']}",
        'reference_number': refund['receipt_number'],
        'lines': [
            {
                'account_code': debit_account,
                'debit': float(refund_amount),
                'credit': 0.0,
                'description': f"Refund from {refund_source} - {refund['notes']}"
            },
            {
                'account_code': refund['bank_account'],
                'debit': 0.0,
                'credit': float(refund_amount),
                'description': f"Refund paid - {refund['receipt_number']}"
            }
        ],
        'user_context': user_context
    }

    print(f"Posting refund to GL: DR {debit_account} {refund_amount}, CR Cash {refund_amount}")

    # Start Step Functions workflow for journal entry creation
    import time as time_module
    execution = stepfunctions_client.start_execution(
        stateMachineArn=JOURNAL_ENTRY_WORKFLOW_ARN,
        name=f'cash-refund-je-{int(time_module.time())}-{secrets.token_hex(4)}',
        input=json.dumps(journal_entry_payload)
    )

    # Return execution ARN (async - no journal_entry_id available yet)
    execution_arn = execution['executionArn']
    print(f"[INFO] Started journal entry workflow: {execution_arn}")
    return execution_arn


def apply_payments_to_invoices(receipt, user_context):
    """Apply payment allocations to invoices with discount support"""

    for allocation in receipt['allocations']:
        invoice_id = allocation['invoice_id']
        amount_applied = Decimal(allocation['amount_applied'])
        discount_taken = Decimal(allocation.get('discount_taken', '0'))

        print(f"Applying {amount_applied} (+ discount {discount_taken}) to invoice {allocation['invoice_number']}")

        # ✅ COMPLIANT: Use PaymentApplicationWorkflow Step Functions
        import time as time_module
        try:
            execution = stepfunctions_client.start_execution(
                stateMachineArn='arn:aws:states:eu-central-1:838559287915:stateMachine:PaymentApplicationWorkflow',
                name=f'payment-app-{receipt["receipt_id"]}-{invoice_id}-{int(time_module.time())}-{secrets.token_hex(3)}',
                input=json.dumps({
                    'invoice_id': invoice_id,
                    'payment_id': receipt['receipt_id'],
                    'payment_amount': float(amount_applied + discount_taken),  # Total applied to invoice
                    'discount_taken': float(discount_taken),
                    'payment_date': receipt['receipt_date'],
                    'payment_method': receipt['payment_method'],
                    'payment_reference': receipt['receipt_number'],
                    'user_context': user_context
                })
            )
            print(f"✅ Started PaymentApplicationWorkflow: {execution['executionArn']}")
        except Exception as e:
            print(f"⚠️ Failed to start PaymentApplicationWorkflow for invoice {allocation['invoice_number']}: {str(e)}")
            raise


def get_cash_receipt(data):
    """Retrieve cash receipt details"""

    receipt_id = data.get('receipt_id')
    if not receipt_id:
        raise ValueError("receipt_id is required")

    receipt = get_receipt_document(receipt_id)

    return {
        'statusCode': 200,
        'body': json.dumps({
            'receipt': receipt
        }, default=str)
    }


def void_cash_receipt(data):
    """
    Void cash receipt (reverses GL posting and invoice payments)
    """

    receipt_id = data.get('receipt_id')
    if not receipt_id:
        raise ValueError("receipt_id is required")

    reason = data.get('reason', 'No reason provided')
    user_context = data.get('user_context', {})

    # Get receipt
    receipt = get_receipt_document(receipt_id)

    if receipt['status'] == STATUS_VOIDED:
        raise ValueError(f"Receipt {receipt['receipt_number']} is already voided")

    if receipt['status'] != STATUS_POSTED:
        raise ValueError(f"Can only void posted receipts. Current status: {receipt['status']}")

    print(f"Voiding receipt: {receipt['receipt_number']}")

    # Reverse invoice payments if applicable
    if receipt.get('allocations'):
        reverse_invoice_payments(receipt, user_context)

    # Create reversing journal entry
    if receipt['gl_posting']['is_posted']:
        reversing_je_id = create_reversing_journal_entry(receipt, user_context)
        receipt['gl_posting']['reversed_by'] = reversing_je_id

    # Update receipt status
    receipt['status'] = STATUS_VOIDED
    receipt['metadata']['void_reason'] = reason
    receipt['metadata']['voided_by'] = user_context.get('username', 'system')
    receipt['metadata']['voided_at'] = get_current_timestamp()
    receipt['metadata']['updated_at'] = get_current_timestamp()

    # Save updated receipt
    save_cash_receipt(receipt)

    return {
        'statusCode': 200,
        'body': json.dumps({
            'message': f'Receipt {receipt["receipt_number"]} voided successfully',
            'receipt_id': receipt_id,
            'receipt_number': receipt['receipt_number'],
            'status': receipt['status']
        }, default=str)
    }


def reverse_invoice_payments(receipt, user_context):
    """Reverse payment applications when voiding receipt"""

    for allocation in receipt['allocations']:
        invoice_id = allocation['invoice_id']
        amount_applied = Decimal(allocation['amount_applied'])
        discount_taken = Decimal(allocation.get('discount_taken', '0'))

        print(f"Reversing {amount_applied} payment from invoice {allocation['invoice_number']}")

        # ✅ COMPLIANT: Use ReversalWorkflow Step Functions
        import time as time_module
        try:
            execution = stepfunctions_client.start_execution(
                stateMachineArn='arn:aws:states:eu-central-1:838559287915:stateMachine:ReversalWorkflow',
                name=f'payment-reverse-{receipt["receipt_id"]}-{invoice_id}-{int(time_module.time())}-{secrets.token_hex(3)}',
                input=json.dumps({
                    'operation': 'REVERSE_PAYMENT',
                    'invoice_id': invoice_id,
                    'payment_id': receipt['receipt_id'],
                    'payment_amount': float(amount_applied + discount_taken),
                    'reversal_reason': 'RECEIPT_VOID',
                    'reversal_date': get_current_date(),
                    'user_context': user_context
                })
            )
            print(f"✅ Started ReversalWorkflow: {execution['executionArn']}")
        except Exception as e:
            print(f"⚠️ Failed to start ReversalWorkflow for invoice {allocation['invoice_number']}: {str(e)}")
            raise


def create_reversing_journal_entry(receipt, user_context):
    """Create reversing journal entry when voiding receipt"""

    # This is complex because we need to reverse the original entry structure
    # For now, simplified version that reverses based on receipt type

    receipt_type = receipt.get('receipt_type', RECEIPT_TYPE_PAYMENT)
    payment_amount = Decimal(receipt['payment_amount'])

    if receipt_type == RECEIPT_TYPE_DEPOSIT:
        # Reverse: DR Customer Deposits, CR Cash
        lines = [
            {
                'account_code': CUSTOMER_DEPOSITS,
                'debit': float(payment_amount),
                'credit': 0.0,
                'description': f"Void deposit - {receipt['receipt_number']}"
            },
            {
                'account_code': receipt['bank_account'],
                'debit': 0.0,
                'credit': float(payment_amount),
                'description': f"Cash reversal - Voided {receipt['receipt_number']}"
            }
        ]
    elif receipt_type == RECEIPT_TYPE_PAYMENT:
        # Reverse: DR AR (+ unapplied if any), CR Cash (+ discount if any)
        allocated = Decimal(receipt.get('allocated_amount', '0'))
        discount = Decimal(receipt.get('discount_amount', '0'))
        unapplied = Decimal(receipt.get('unapplied_amount', '0'))

        lines = []

        # Debit AR for allocated + discount
        ar_debit = allocated + discount
        if ar_debit > 0:
            lines.append({
                'account_code': ACCOUNTS_RECEIVABLE,
                'debit': float(ar_debit),
                'credit': 0.0,
                'description': f"AR reinstatement - Voided {receipt['receipt_number']}"
            })

        # Debit unapplied cash if any
        if unapplied > 0:
            lines.append({
                'account_code': UNAPPLIED_CASH,
                'debit': float(unapplied),
                'credit': 0.0,
                'description': f"Unapplied cash reversal - Voided {receipt['receipt_number']}"
            })

        # Credit cash
        lines.append({
            'account_code': receipt['bank_account'],
            'debit': 0.0,
            'credit': float(payment_amount),
            'description': f"Cash reversal - Voided {receipt['receipt_number']}"
        })

        # Credit discount back if taken
        if discount > 0:
            lines.append({
                'account_code': EARLY_PAYMENT_DISCOUNT,
                'debit': 0.0,
                'credit': float(discount),
                'description': f"Discount reversal - Voided {receipt['receipt_number']}"
            })
    else:
        # Generic reversal
        lines = [
            {
                'account_code': ACCOUNTS_RECEIVABLE,
                'debit': float(payment_amount),
                'credit': 0.0,
                'description': f"Reversal - Voided {receipt['receipt_number']}"
            },
            {
                'account_code': receipt['bank_account'],
                'debit': 0.0,
                'credit': float(payment_amount),
                'description': f"Cash reversal - Voided {receipt['receipt_number']}"
            }
        ]

    journal_entry_payload = {
        'operation': 'CREATE',
        'organization_id': receipt['organization_id'],
        'entry_date': get_current_date(),
        'description': f"REVERSAL - {receipt_type} receipt {receipt['receipt_number']}",
        'reference_number': f"REV-{receipt['receipt_number']}",
        'lines': lines,
        'user_context': user_context
    }

    # Start Step Functions workflow for journal entry creation
    import time as time_module
    execution = stepfunctions_client.start_execution(
        stateMachineArn=JOURNAL_ENTRY_WORKFLOW_ARN,
        name=f'cash-receipt-void-je-{int(time_module.time())}-{secrets.token_hex(4)}',
        input=json.dumps(journal_entry_payload)
    )

    # Return execution ARN (async - no journal_entry_id available yet)
    execution_arn = execution['executionArn']
    print(f"[INFO] Started journal entry workflow: {execution_arn}")
    return execution_arn


def generate_receipt_number(organization_id, receipt_date):
    """Generate receipt number: RCPT-YYYY-XXXXXX"""
    year = receipt_date.split('-')[0]
    random_part = secrets.token_hex(3).upper()
    return f"RCPT-{year}-{random_part}"


def generate_refund_number(organization_id, refund_date):
    """Generate refund number: RFND-YYYY-XXXXXX"""
    year = refund_date.split('-')[0]
    random_part = secrets.token_hex(3).upper()
    return f"RFND-{year}-{random_part}"


def get_invoice(invoice_id):
    """
    ✅ COMPLIANT - Retrieve invoice directly from S3

    Reads invoice document directly from S3 storage without Lambda-to-Lambda calls.
    """
    print(f"Looking for invoice: {invoice_id}")

    try:
        # Search for invoice in S3
        paginator = s3_client.get_paginator('list_objects_v2')
        prefix = 'transactions/invoices/sales/'

        for page in paginator.paginate(Bucket=BUCKET_NAME, Prefix=prefix):
            if 'Contents' not in page:
                continue

            for obj in page['Contents']:
                if invoice_id in obj['Key']:
                    response = s3_client.get_object(Bucket=BUCKET_NAME, Key=obj['Key'])
                    invoice = json.loads(response['Body'].read().decode('utf-8'))
                    if invoice.get('invoice_id') == invoice_id:
                        return invoice

        raise ValueError(f"Invoice {invoice_id} not found")

    except Exception as e:
        raise ValueError(f"Error retrieving invoice {invoice_id}: {str(e)}")


def get_receipt_document(receipt_id):
    """Get cash receipt document from S3"""

    try:
        paginator = s3_client.get_paginator('list_objects_v2')
        prefix = 'transactions/cash-receipts/'

        for page in paginator.paginate(Bucket=BUCKET_NAME, Prefix=prefix):
            if 'Contents' not in page:
                continue

            for obj in page['Contents']:
                if receipt_id in obj['Key']:
                    response = s3_client.get_object(Bucket=BUCKET_NAME, Key=obj['Key'])
                    receipt = json.loads(response['Body'].read().decode('utf-8'))
                    if receipt['receipt_id'] == receipt_id:
                        return receipt

        raise ValueError(f"Receipt {receipt_id} not found")

    except Exception as e:
        raise ValueError(f"Error retrieving receipt {receipt_id}: {str(e)}")


def save_cash_receipt(receipt):
    """Save cash receipt to S3"""

    receipt_id = receipt['receipt_id']
    organization_id = receipt['organization_id']
    receipt_date = receipt['receipt_date']

    year, month, day = receipt_date.split('-')[:3]

    key = f"transactions/cash-receipts/{organization_id}/{year}/{month}/{receipt_id}.json"

    s3_client.put_object(
        Bucket=BUCKET_NAME,
        Key=key,
        Body=json.dumps(receipt, indent=2, default=str),
        ContentType='application/json'
    )

    print(f"Cash receipt saved to S3: {key}")


def get_current_date():
    """Get current date in YYYY-MM-DD format"""
    return datetime.utcnow().strftime('%Y-%m-%d')


def get_current_timestamp():
    """Get current timestamp in ISO 8601 format"""
    return datetime.utcnow().isoformat() + 'Z'


def lambda_handler(event, context):
    """Standard format wrapper for cash_receipt_create"""
    try:
        if 'operation' in event and 'data' in event:
            internal_event = {
                'organization_id': event.get('organization_id'),
                **event.get('data', {}),
                'user_context': event.get('user_context', {})
            }
        else:
            internal_event = event

        result = handle_create_internal(internal_event, context)

        if isinstance(result, dict) and 'body' in result:
            import json
            body = result.get('body')
            if isinstance(body, str):
                body = json.loads(body)
            if isinstance(body, dict) and 'ok' not in body:
                return {
                    'statusCode': result.get('statusCode', 200),
                    'body': json.dumps({
                        'ok': result.get('statusCode', 200) < 400,
                        'data': body,
                        'metadata': {'timestamp': iso()}
                    }, default=str)
                }
        return result
    except Exception as e:
        import json, traceback
        traceback.print_exc()
        return {
            'statusCode': 500,
            'body': json.dumps({
                'ok': False,
                'error': {'code': 'INTERNAL_ERROR', 'message': str(e)},
                'metadata': {'timestamp': iso()}
            })
        }
