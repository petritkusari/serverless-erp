"""
Sales Invoice Create Lambda Function - Enhanced
Pure S3 Serverless ERP - Phase 3B Enhanced

Comprehensive invoice management with:
- Multiple invoice types (PRODUCT, SERVICE, MIXED, EXPORT, PROFORMA)
- Multiple invoice series (STANDARD, NARCOTIC, EXPORT, SERVICE) with sequential numbering
- Service invoices (no sales order required)
- Regulatory compliance for controlled substances
- Automatic revenue recognition
- Payment tracking

Journal Entry Pattern:
DR  Accounts Receivable (1200)  $X,XXX.XX
CR  Sales Revenue (4000/4100/4200)  $X,XXX.XX
"""

import json
from s3_paths import get_invoice_path, get_sequence_path
import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

# Import standard handler for request/response formatting
from standard_handler import StandardHandler

# Initialize standard handler
handler_instance = StandardHandler("sales_invoice_create", "sales_invoice")

def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')

import os
from datetime import datetime, timedelta
from decimal import Decimal
import secrets
import time

s3_client = boto3.client('s3')
stepfunctions_client = boto3.client('stepfunctions')

BUCKET_NAME = os.environ.get('BUCKET_NAME', 'erp-serv-acc-dev-europe-frankfurt')

# Step Functions Workflow ARN
INVOICE_POSTING_WORKFLOW_ARN = os.environ.get(
    'INVOICE_POSTING_WORKFLOW_ARN',
    'arn:aws:states:eu-central-1:838559287915:stateMachine:InvoicePostingWorkflow'
)

# Invoice status constants
STATUS_DRAFT = 'DRAFT'
STATUS_POSTED = 'POSTED'
STATUS_PAID = 'PAID'
STATUS_PARTIALLY_PAID = 'PARTIALLY_PAID'
STATUS_CANCELLED = 'CANCELLED'
STATUS_OVERDUE = 'OVERDUE'
STATUS_VOIDED = 'VOIDED'

# Invoice types
INVOICE_TYPE_PRODUCT = 'PRODUCT'
INVOICE_TYPE_SERVICE = 'SERVICE'
INVOICE_TYPE_MIXED = 'MIXED'
INVOICE_TYPE_EXPORT = 'EXPORT'
INVOICE_TYPE_PROFORMA = 'PROFORMA'
INVOICE_TYPE_DEBIT_NOTE = 'DEBIT_NOTE'
INVOICE_TYPE_CREDIT_NOTE = 'CREDIT_NOTE'

# Invoice series configuration
INVOICE_SERIES = {
    'STANDARD': {
        'prefix': 'INV',
        'description': 'Standard product invoices',
        'sequential': False,
        'starting_number': 1,
        'revenue_account': '4000'  # Sales Revenue
    },
    'NARCOTIC': {
        'prefix': 'NAR',
        'description': 'Controlled substances Schedule II',
        'sequential': True,
        'starting_number': 1,
        'requires_approval': True,
        'regulatory_fields_required': ['dea_number', 'prescription_ref'],
        'revenue_account': '4000'
    },
    'PSYCHOTROPIC': {
        'prefix': 'PSY',
        'description': 'Psychotropic substances Schedule III-IV',
        'sequential': True,
        'starting_number': 1,
        'revenue_account': '4000'
    },
    'EXPORT': {
        'prefix': 'EXP',
        'description': 'Export sales invoices',
        'sequential': True,
        'starting_number': 1,
        'requires_customs_docs': True,
        'revenue_account': '4200'  # Export Revenue
    },
    'SERVICE': {
        'prefix': 'SRV',
        'description': 'Service invoices',
        'sequential': False,
        'revenue_account': '4100'  # Service Revenue
    },
    'PROFORMA': {
        'prefix': 'PRO',
        'description': 'Proforma invoices',
        'sequential': True,
        'starting_number': 1,
        'revenue_account': None  # No GL posting for proforma
    }
}

# GL Account mappings
ACCOUNTS_RECEIVABLE = '1200'
REVENUE_ACCOUNTS = {
    'PRODUCT': '4000',    # Product Sales Revenue
    'SERVICE': '4100',    # Service Revenue
    'EXPORT': '4200',     # Export Sales Revenue
    'CONSULTING': '4300'  # Consulting Revenue (future)
}

# Payment terms to days mapping
PAYMENT_TERMS_DAYS = {
    'NET_30': 30,
    'NET_60': 60,
    'NET_90': 90,
    'NET_15': 15,
    'NET_7': 7,
    'COD': 0,
    'CIA': 0,
    'DUE_ON_RECEIPT': 0
}


@xray_recorder.capture("lambda_handler")
def handle_create_internal(event, context):
    """
    Main Lambda handler for sales invoice operations

    Operations:
    - CREATE: Create invoice from sales order OR direct (for services)
    - POST: Post invoice to GL
    - GET: Retrieve invoice details
    - APPLY_PAYMENT: Apply customer payment
    - CANCEL: Cancel invoice
    - VOID: Void invoice (keeps in sequence)
    """

    try:
        print(f"Event received: {json.dumps(event)}")

        # Parse request
        if isinstance(event.get('body'), str):
            body = json.loads(event['body'])
        else:
            body = event.get('body', event)

        operation = body.get('operation', 'CREATE')

        if operation == 'CREATE':
            return create_invoice(body)
        elif operation == 'POST':
            return post_invoice(body)
        elif operation == 'GET':
            return get_invoice(body)
        elif operation == 'APPLY_PAYMENT':
            return apply_payment(body)
        elif operation == 'REVERSE_PAYMENT':
            return reverse_payment(body)
        elif operation == 'CANCEL':
            return cancel_invoice(body)
        elif operation == 'VOID':
            return void_invoice(body)
        else:
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'error': 'Invalid operation',
                    'valid_operations': ['CREATE', 'POST', 'GET', 'APPLY_PAYMENT', 'REVERSE_PAYMENT', 'CANCEL', 'VOID']
                })
            }

    except Exception as e:
        print(f"Error in lambda_handler: {str(e)}")
        import traceback
        traceback.print_exc()
        return {
            'statusCode': 500,
            'body': json.dumps({
                'error': str(e),
                'error_type': type(e).__name__
            })
        }


def create_invoice(data):
    """
    Create sales invoice - from sales order OR direct (for services)

    Supports:
    - Product invoices (from sales order)
    - Service invoices (direct, no sales order)
    - Mixed invoices
    - Multiple invoice series with sequential numbering
    """

    organization_id = data.get('organization_id')
    if not organization_id:
        raise ValueError("organization_id is required")

    # Determine invoice type and source
    invoice_type = data.get('invoice_type', INVOICE_TYPE_PRODUCT)
    invoice_series = data.get('invoice_series', 'STANDARD')  # User must specify series
    sales_order_id = data.get('sales_order_id')  # Optional for service invoices
    invoice_date = data.get('invoice_date', get_current_date())

    # Validate series
    if invoice_series not in INVOICE_SERIES:
        raise ValueError(f"Invalid invoice_series: {invoice_series}. Valid: {list(INVOICE_SERIES.keys())}")

    # Get user context
    user_context = data.get('user_context', {})
    created_by = user_context.get('user_id', user_context.get('username', 'system'))

    # Branch based on invoice type
    if invoice_type in [INVOICE_TYPE_SERVICE, INVOICE_TYPE_MIXED] and not sales_order_id:
        # Direct service invoice (no sales order)
        return create_direct_invoice(data, invoice_type, invoice_series, organization_id, created_by, user_context)
    elif sales_order_id:
        # Product invoice from sales order
        return create_invoice_from_order(data, invoice_type, invoice_series, organization_id, created_by, user_context)
    else:
        raise ValueError("Either sales_order_id OR direct invoice lines required")


def create_invoice_from_order(data, invoice_type, invoice_series, organization_id, created_by, user_context):
    """Create invoice from sales order (existing logic enhanced)"""

    sales_order_id = data.get('sales_order_id')
    invoice_date = data.get('invoice_date', get_current_date())

    # Get sales order
    sales_order = get_sales_order(sales_order_id)

    print(f"Creating {invoice_series} invoice for sales order: {sales_order['order_number']}")

    # Generate invoice number with sequential support
    invoice_id = f"inv-{secrets.token_hex(6)}"
    invoice_number = generate_invoice_number(organization_id, invoice_series)

    # Extract details from sales order
    customer_id = sales_order['customer_id']
    currency = sales_order['currency']
    payment_terms = sales_order.get('payment_terms', 'NET_30')
    due_date = calculate_due_date(invoice_date, payment_terms)

    # Process invoice lines
    invoice_lines_input = data.get('lines', [])

    # If no lines specified, invoice all fulfilled lines from sales order
    if not invoice_lines_input:
        invoice_lines_input = []
        for so_line in sales_order['lines']:
            qty_fulfilled = Decimal(so_line['quantity_fulfilled'])
            if qty_fulfilled > 0:
                invoice_lines_input.append({
                    'line_number': so_line['line_number'],
                    'quantity_invoiced': float(qty_fulfilled)
                })

    if not invoice_lines_input:
        raise ValueError("No lines to invoice. Sales order has no fulfilled quantities.")

    # Process each invoice line
    processed_lines = []
    subtotal = Decimal('0')
    total_discount = Decimal('0')
    total_tax = Decimal('0')

    for inv_line in invoice_lines_input:
        # Find matching sales order line
        so_line = next(
            (l for l in sales_order['lines'] if l['line_number'] == inv_line['line_number']),
            None
        )

        if not so_line:
            raise ValueError(f"Line {inv_line['line_number']} not found in sales order")

        # Get quantity to invoice
        qty_invoiced = Decimal(str(inv_line['quantity_invoiced']))
        qty_fulfilled = Decimal(so_line['quantity_fulfilled'])

        if qty_invoiced > qty_fulfilled:
            raise ValueError(
                f"Line {inv_line['line_number']}: Cannot invoice {qty_invoiced} units. "
                f"Only {qty_fulfilled} units fulfilled."
            )

        # Calculate line amounts
        unit_price = Decimal(so_line['unit_price'])
        discount_pct = Decimal(so_line['discount_percentage'])
        tax_rate = Decimal(so_line['tax_rate'])

        line_total_before_discount = (qty_invoiced * unit_price).quantize(Decimal('0.01'))
        line_discount = (line_total_before_discount * discount_pct / Decimal('100')).quantize(Decimal('0.01'))
        line_total = line_total_before_discount - line_discount
        line_tax = (line_total * tax_rate).quantize(Decimal('0.01'))
        line_total_with_tax = line_total + line_tax

        # Build invoice line
        invoice_line = {
            'line_number': inv_line['line_number'],
            'line_type': 'PRODUCT',
            'product_id': so_line['product_id'],
            'product_code': so_line.get('product_code', ''),
            'description': so_line['description'],
            'quantity_invoiced': str(qty_invoiced),
            'unit_price': str(unit_price),
            'unit_of_measure': 'EA',
            'discount_percentage': str(discount_pct),
            'discount_amount': str(line_discount),
            'line_total': str(line_total),
            'tax_code': so_line['tax_code'],
            'tax_rate': str(tax_rate),
            'tax_amount': str(line_tax),
            'line_total_with_tax': str(line_total_with_tax)
        }

        processed_lines.append(invoice_line)

        subtotal += line_total
        total_discount += line_discount
        total_tax += line_tax

    total_amount = subtotal + total_tax

    # Get goods issue IDs from sales order
    goods_issue_ids = sales_order.get('fulfillment', {}).get('goods_issue_ids', [])

    # Get revenue account for this series
    revenue_account = INVOICE_SERIES[invoice_series].get('revenue_account', '4000')

    # Build invoice document
    invoice = build_invoice_document(
        invoice_id, invoice_number, invoice_series, invoice_type,
        organization_id, customer_id, sales_order_id, goods_issue_ids,
        invoice_date, due_date, payment_terms, currency,
        processed_lines, subtotal, total_discount, total_tax, total_amount,
        revenue_account, created_by, data
    )

    # Auto-post if requested
    auto_post = data.get('auto_post', True)
    if auto_post and invoice_type != INVOICE_TYPE_PROFORMA:
        journal_entry_id = post_invoice_to_gl(invoice, user_context)
        invoice['status'] = STATUS_POSTED
        invoice['gl_posting']['is_posted'] = True
        invoice['gl_posting']['journal_entry_id'] = journal_entry_id
        invoice['gl_posting']['posted_date'] = get_current_timestamp()
        invoice['gl_posting']['posted_by'] = created_by

    # Save to S3
    save_invoice(invoice)

    print(f"Invoice created: {invoice_number} ({invoice_series}) - Status: {invoice['status']}")

    return {
        'statusCode': 201,
        'body': json.dumps({
            'message': f'Invoice {invoice_number} created successfully',
            'invoice_id': invoice_id,
            'invoice_number': invoice_number,
            'invoice_series': invoice_series,
            'invoice_type': invoice_type,
            'status': invoice['status'],
            'total_amount': str(total_amount.quantize(Decimal('0.01'))),
            'currency': currency,
            'invoice': invoice
        }, default=str)
    }


def create_direct_invoice(data, invoice_type, invoice_series, organization_id, created_by, user_context):
    """
    Create direct invoice without sales order (for services)

    User provides all invoice details directly
    """

    print(f"Creating direct {invoice_type} invoice ({invoice_series})")

    # Generate invoice number
    invoice_id = f"inv-{secrets.token_hex(6)}"
    invoice_number = generate_invoice_number(organization_id, invoice_series)

    # Extract invoice details
    customer_id = data.get('customer_id')
    if not customer_id:
        raise ValueError("customer_id is required for direct invoices")

    invoice_date = data.get('invoice_date', get_current_date())
    payment_terms = data.get('payment_terms', 'NET_30')
    currency = data.get('currency', 'EUR')
    due_date = calculate_due_date(invoice_date, payment_terms)

    # Process direct invoice lines
    lines_input = data.get('lines', [])
    if not lines_input:
        raise ValueError("lines are required for direct invoices")

    processed_lines = []
    subtotal = Decimal('0')
    total_discount = Decimal('0')
    total_tax = Decimal('0')

    for idx, line in enumerate(lines_input):
        line_number = line.get('line_number', idx + 1)
        line_type = line.get('line_type', 'SERVICE')  # SERVICE or PRODUCT

        # For services: hours, days, etc.
        # For products: EA, KG, etc.
        quantity = Decimal(str(line.get('quantity', 1)))
        unit_price = Decimal(str(line.get('unit_price', 0)))
        unit_of_measure = line.get('unit_of_measure', 'EA' if line_type == 'PRODUCT' else 'HR')

        # Discount
        discount_pct = Decimal(str(line.get('discount_percentage', 0)))
        line_total_before_discount = (quantity * unit_price).quantize(Decimal('0.01'))
        line_discount = (line_total_before_discount * discount_pct / Decimal('100')).quantize(Decimal('0.01'))
        line_total = line_total_before_discount - line_discount

        # Tax
        tax_code = line.get('tax_code', 'VAT_20')
        tax_rate = get_tax_rate(tax_code)
        line_tax = (line_total * tax_rate).quantize(Decimal('0.01'))
        line_total_with_tax = line_total + line_tax

        # Build invoice line
        invoice_line = {
            'line_number': line_number,
            'line_type': line_type,
            'product_id': line.get('product_id'),
            'service_code': line.get('service_code'),
            'description': line.get('description', ''),
            'quantity_invoiced': str(quantity),
            'unit_price': str(unit_price),
            'unit_of_measure': unit_of_measure,
            'discount_percentage': str(discount_pct),
            'discount_amount': str(line_discount),
            'line_total': str(line_total),
            'tax_code': tax_code,
            'tax_rate': str(tax_rate),
            'tax_amount': str(line_tax),
            'line_total_with_tax': str(line_total_with_tax)
        }

        processed_lines.append(invoice_line)

        subtotal += line_total
        total_discount += line_discount
        total_tax += line_tax

    total_amount = subtotal + total_tax

    # Get revenue account for this series
    revenue_account = INVOICE_SERIES[invoice_series].get('revenue_account', '4100')

    # Build invoice document
    invoice = build_invoice_document(
        invoice_id, invoice_number, invoice_series, invoice_type,
        organization_id, customer_id, None, [],
        invoice_date, due_date, payment_terms, currency,
        processed_lines, subtotal, total_discount, total_tax, total_amount,
        revenue_account, created_by, data
    )

    # Auto-post if requested
    auto_post = data.get('auto_post', True)
    if auto_post and invoice_type != INVOICE_TYPE_PROFORMA:
        user_context = data.get('user_context', {})
        journal_entry_id = post_invoice_to_gl(invoice, user_context)
        invoice['status'] = STATUS_POSTED
        invoice['gl_posting']['is_posted'] = True
        invoice['gl_posting']['journal_entry_id'] = journal_entry_id
        invoice['gl_posting']['posted_date'] = get_current_timestamp()
        invoice['gl_posting']['posted_by'] = created_by

    # Save to S3
    save_invoice(invoice)

    print(f"Direct invoice created: {invoice_number} ({invoice_series}) - Status: {invoice['status']}")

    return {
        'statusCode': 201,
        'body': json.dumps({
            'message': f'Invoice {invoice_number} created successfully',
            'invoice_id': invoice_id,
            'invoice_number': invoice_number,
            'invoice_series': invoice_series,
            'invoice_type': invoice_type,
            'status': invoice['status'],
            'total_amount': str(total_amount.quantize(Decimal('0.01'))),
            'currency': currency,
            'invoice': invoice
        }, default=str)
    }


def build_invoice_document(invoice_id, invoice_number, invoice_series, invoice_type,
                           organization_id, customer_id, sales_order_id, goods_issue_ids,
                           invoice_date, due_date, payment_terms, currency,
                           lines, subtotal, total_discount, total_tax, total_amount,
                           revenue_account, created_by, data):
    """Build complete invoice document structure"""

    invoice = {
        'invoice_id': invoice_id,
        'invoice_number': invoice_number,
        'invoice_series': invoice_series,
        'invoice_type': invoice_type,
        'organization_id': organization_id,
        'customer_id': customer_id,
        'sales_order_id': sales_order_id,
        'sales_order_number': None,
        'goods_issue_ids': goods_issue_ids,
        'invoice_date': invoice_date,
        'due_date': due_date,
        'payment_terms': payment_terms,
        'currency': currency,
        'status': STATUS_DRAFT,
        'notes': data.get('notes', ''),

        'lines': lines,

        'totals': {
            'subtotal': str(subtotal.quantize(Decimal('0.01'))),
            'total_discount': str(total_discount.quantize(Decimal('0.01'))),
            'total_tax': str(total_tax.quantize(Decimal('0.01'))),
            'total_amount': str(total_amount.quantize(Decimal('0.01'))),
            'amount_paid': '0.00',
            'amount_due': str(total_amount.quantize(Decimal('0.01')))
        },

        'payment_tracking': {
            'payment_ids': [],
            'last_payment_date': None,
            'payment_history': []
        },

        'gl_posting': {
            'is_posted': False,
            'journal_entry_id': None,
            'revenue_account': revenue_account,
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

    # Add regulatory compliance fields if required
    if INVOICE_SERIES[invoice_series].get('requires_approval'):
        invoice['regulatory_compliance'] = {
            'controlled_substance': True,
            'dea_registration': data.get('dea_number'),
            'pharmacist_license': data.get('pharmacist_license'),
            'prescription_reference': data.get('prescription_ref'),
            'special_declarations': data.get('special_declarations', []),
            'approved_by': data.get('approved_by'),
            'approval_date': data.get('approval_date')
        }

    # Add export fields if needed
    if invoice_series == 'EXPORT':
        invoice['export_details'] = {
            'incoterms': data.get('incoterms'),
            'port_of_loading': data.get('port_of_loading'),
            'port_of_discharge': data.get('port_of_discharge'),
            'shipping_method': data.get('shipping_method'),
            'customs_declaration': data.get('customs_declaration'),
            'export_license': data.get('export_license')
        }

    return invoice


def post_invoice(data):
    """Post invoice to general ledger"""

    invoice_id = data.get('invoice_id')
    if not invoice_id:
        raise ValueError("invoice_id is required")

    invoice = get_invoice_document(invoice_id)

    if invoice['gl_posting']['is_posted']:
        raise ValueError(f"Invoice {invoice['invoice_number']} is already posted")

    if invoice['status'] == STATUS_CANCELLED:
        raise ValueError("Cannot post cancelled invoice")

    if invoice['invoice_type'] == INVOICE_TYPE_PROFORMA:
        raise ValueError("Cannot post proforma invoice")

    user_context = data.get('user_context', {})
    posted_by = user_context.get('user_id', user_context.get('username', 'system'))

    # Post to GL
    journal_entry_id = post_invoice_to_gl(invoice, user_context)

    # Update invoice
    invoice['status'] = STATUS_POSTED
    invoice['gl_posting']['is_posted'] = True
    invoice['gl_posting']['journal_entry_id'] = journal_entry_id
    invoice['gl_posting']['posted_date'] = get_current_timestamp()
    invoice['gl_posting']['posted_by'] = posted_by
    invoice['metadata']['updated_at'] = get_current_timestamp()
    invoice['metadata']['updated_by'] = posted_by

    save_invoice(invoice)

    print(f"Invoice posted: {invoice['invoice_number']} → JE: {journal_entry_id}")

    return {
        'statusCode': 200,
        'body': json.dumps({
            'message': 'Invoice posted to GL',
            'invoice_number': invoice['invoice_number'],
            'journal_entry_id': journal_entry_id,
            'invoice': invoice
        }, default=str)
    }


def post_invoice_to_gl(invoice, user_context):
    """Create journal entry for invoice posting"""

    total_amount = Decimal(invoice['totals']['total_amount'])
    revenue_account = invoice['gl_posting']['revenue_account']

    print(f"Posting invoice {invoice['invoice_number']} to GL: Amount = {total_amount}, Revenue Account = {revenue_account}")

    je_lines = [
        {
            'line_number': 1,
            'account_code': ACCOUNTS_RECEIVABLE,
            'account_name': 'Accounts Receivable',
            'debit': float(total_amount),
            'credit': 0.0,
            'description': f"Invoice {invoice['invoice_number']} - {invoice['customer_id']}"
        },
        {
            'line_number': 2,
            'account_code': revenue_account,
            'account_name': get_revenue_account_name(revenue_account),
            'debit': 0.0,
            'credit': float(total_amount),
            'description': f"Revenue - Invoice {invoice['invoice_number']}"
        }
    ]

    je_payload = {
        'organization_id': invoice['organization_id'],
        'entry_date': invoice['invoice_date'],
        'entry_type': 'SALES_INVOICE',
        'reference_type': 'SALES_INVOICE',
        'reference_id': invoice['invoice_id'],
        'reference_number': invoice['invoice_number'],
        'description': f"Revenue recognition - Invoice {invoice['invoice_number']} ({invoice['invoice_series']})",
        'lines': je_lines,
        'auto_post': True,
        'user_context': user_context
    }

    try:
        execution = stepfunctions_client.start_execution(
            stateMachineArn=INVOICE_POSTING_WORKFLOW_ARN,
            name=f'sales-invoice-{invoice["invoice_id"]}-{int(time.time())}',
            input=json.dumps(je_payload)
        )

        execution_arn = execution['executionArn']

        print(f"Journal entry workflow started: {execution_arn}")
        return execution_arn

    except Exception as e:
        print(f"Error creating journal entry: {str(e)}")
        raise


def void_invoice(data):
    """
    Void invoice (keeps in sequence for regulatory compliance)
    Used for controlled substances where sequence must be preserved
    """

    invoice_id = data.get('invoice_id')
    if not invoice_id:
        raise ValueError("invoice_id is required")

    invoice = get_invoice_document(invoice_id)

    if invoice['status'] == STATUS_PAID:
        raise ValueError("Cannot void paid invoice. Refund payment first.")

    if invoice['status'] == STATUS_PARTIALLY_PAID:
        raise ValueError("Cannot void partially paid invoice. Refund payment first.")

    # Update status
    invoice['status'] = STATUS_VOIDED
    invoice['metadata']['updated_at'] = get_current_timestamp()
    invoice['metadata']['void_reason'] = data.get('reason', 'Not specified')
    invoice['metadata']['voided_by'] = data.get('user_context', {}).get('username', 'system')
    invoice['metadata']['voided_at'] = get_current_timestamp()

    save_invoice(invoice)

    print(f"Invoice voided: {invoice['invoice_number']} (kept in sequence)")

    return {
        'statusCode': 200,
        'body': json.dumps({
            'message': 'Invoice voided (kept in sequence)',
            'invoice_number': invoice['invoice_number'],
            'invoice': invoice
        }, default=str)
    }


def apply_payment(data):
    """Apply customer payment to invoice"""

    invoice_id = data.get('invoice_id')
    payment_id = data.get('payment_id')
    payment_amount = Decimal(str(data.get('payment_amount', 0)))

    if not invoice_id or not payment_id:
        raise ValueError("invoice_id and payment_id are required")

    invoice = get_invoice_document(invoice_id)

    if not invoice['gl_posting']['is_posted']:
        raise ValueError("Cannot apply payment to unposted invoice")

    amount_paid = Decimal(invoice['totals']['amount_paid'])
    amount_due = Decimal(invoice['totals']['amount_due'])

    if payment_amount > amount_due:
        raise ValueError(f"Payment amount ({payment_amount}) exceeds amount due ({amount_due})")

    # Update payment tracking
    new_amount_paid = amount_paid + payment_amount
    new_amount_due = amount_due - payment_amount

    invoice['totals']['amount_paid'] = str(new_amount_paid.quantize(Decimal('0.01')))
    invoice['totals']['amount_due'] = str(new_amount_due.quantize(Decimal('0.01')))

    # Update status
    if new_amount_due == 0:
        invoice['status'] = STATUS_PAID
    else:
        invoice['status'] = STATUS_PARTIALLY_PAID

    # Add to payment history
    payment_record = {
        'payment_id': payment_id,
        'payment_date': get_current_timestamp(),
        'payment_amount': str(payment_amount),
        'payment_method': data.get('payment_method', 'UNKNOWN')
    }

    invoice['payment_tracking']['payment_ids'].append(payment_id)
    invoice['payment_tracking']['payment_history'].append(payment_record)
    invoice['payment_tracking']['last_payment_date'] = get_current_timestamp()

    invoice['metadata']['updated_at'] = get_current_timestamp()

    save_invoice(invoice)

    print(f"Payment applied: {invoice['invoice_number']} - {payment_amount} (Status: {invoice['status']})")

    return {
        'statusCode': 200,
        'body': json.dumps({
            'message': 'Payment applied successfully',
            'invoice_number': invoice['invoice_number'],
            'payment_amount': str(payment_amount),
            'amount_paid': str(new_amount_paid),
            'amount_due': str(new_amount_due),
            'status': invoice['status'],
            'invoice': invoice
        }, default=str)
    }


def reverse_payment(data):
    """Reverse customer payment from invoice (when voiding receipt)"""

    invoice_id = data.get('invoice_id')
    payment_id = data.get('payment_id')
    payment_amount = Decimal(str(data.get('payment_amount', 0)))

    if not invoice_id or not payment_id:
        raise ValueError("invoice_id and payment_id are required")

    invoice = get_invoice_document(invoice_id)

    # Verify payment exists
    if payment_id not in invoice['payment_tracking']['payment_ids']:
        raise ValueError(f"Payment {payment_id} not found on invoice {invoice['invoice_number']}")

    amount_paid = Decimal(invoice['totals']['amount_paid'])
    amount_due = Decimal(invoice['totals']['amount_due'])

    if payment_amount > amount_paid:
        raise ValueError(f"Reversal amount ({payment_amount}) exceeds amount paid ({amount_paid})")

    # Update payment tracking
    new_amount_paid = amount_paid - payment_amount
    new_amount_due = amount_due + payment_amount

    invoice['totals']['amount_paid'] = str(new_amount_paid.quantize(Decimal('0.01')))
    invoice['totals']['amount_due'] = str(new_amount_due.quantize(Decimal('0.01')))

    # Update status
    if new_amount_paid == 0:
        invoice['status'] = STATUS_POSTED  # Back to posted, no payments
    else:
        invoice['status'] = STATUS_PARTIALLY_PAID

    # Remove from payment IDs (or mark as reversed in history)
    if payment_id in invoice['payment_tracking']['payment_ids']:
        invoice['payment_tracking']['payment_ids'].remove(payment_id)

    # Add reversal to payment history
    reversal_record = {
        'payment_id': payment_id,
        'reversal_date': get_current_timestamp(),
        'reversal_amount': str(payment_amount),
        'reason': 'Receipt voided'
    }

    invoice['payment_tracking']['payment_history'].append(reversal_record)

    invoice['metadata']['updated_at'] = get_current_timestamp()

    save_invoice(invoice)

    print(f"Payment reversed: {invoice['invoice_number']} - {payment_amount} (Status: {invoice['status']})")

    return {
        'statusCode': 200,
        'body': json.dumps({
            'message': 'Payment reversed successfully',
            'invoice_number': invoice['invoice_number'],
            'reversal_amount': str(payment_amount),
            'amount_paid': str(new_amount_paid),
            'amount_due': str(new_amount_due),
            'status': invoice['status']
        }, default=str)
    }


def cancel_invoice(data):
    """Cancel invoice"""

    invoice_id = data.get('invoice_id')
    if not invoice_id:
        raise ValueError("invoice_id is required")

    invoice = get_invoice_document(invoice_id)

    if invoice['status'] == STATUS_PAID:
        raise ValueError("Cannot cancel paid invoice. Create credit memo instead.")

    if invoice['status'] == STATUS_PARTIALLY_PAID:
        raise ValueError("Cannot cancel partially paid invoice. Refund payment first.")

    invoice['status'] = STATUS_CANCELLED
    invoice['metadata']['updated_at'] = get_current_timestamp()
    invoice['metadata']['cancellation_reason'] = data.get('reason', 'Not specified')

    save_invoice(invoice)

    print(f"Invoice cancelled: {invoice['invoice_number']}")

    return {
        'statusCode': 200,
        'body': json.dumps({
            'message': 'Invoice cancelled',
            'invoice_number': invoice['invoice_number'],
            'invoice': invoice
        }, default=str)
    }


def get_invoice(data):
    """Retrieve invoice by ID"""

    invoice_id = data.get('invoice_id')
    if not invoice_id:
        raise ValueError("invoice_id is required")

    invoice = get_invoice_document(invoice_id)

    return {
        'statusCode': 200,
        'body': json.dumps({
            'invoice': invoice
        }, default=str)
    }


# ==================== SEQUENTIAL NUMBERING ====================

def generate_invoice_number(organization_id, invoice_series):
    """
    Generate invoice number based on series configuration
    Supports sequential and random numbering
    """

    series_config = INVOICE_SERIES[invoice_series]
    prefix = series_config['prefix']
    year = datetime.utcnow().strftime('%Y')

    if series_config['sequential']:
        # Get sequential number with retry for concurrency
        max_retries = 5
        for attempt in range(max_retries):
            try:
                seq_num = get_next_sequential_number(organization_id, invoice_series, year)
                # Format: NAR-2025-000001 (6 digits, zero-padded)
                return f"{prefix}-{year}-{seq_num:06d}"
            except s3_client.exceptions.PreconditionFailed:
                # ETag mismatch - another Lambda got this number, retry
                print(f"Concurrency conflict, retrying... (attempt {attempt + 1}/{max_retries})")
                time.sleep(0.1 * (attempt + 1))  # Exponential backoff
                continue

        raise Exception(f"Failed to get sequential number after {max_retries} attempts")
    else:
        # Random for non-critical invoices
        random_part = secrets.token_hex(3).upper()
        return f"{prefix}-{year}-{random_part}"


def get_next_sequential_number(organization_id, series, year):
    """
    Get next sequential number for a series using S3 with ETag-based locking
    Thread-safe with optimistic locking
    """

    sequence_key = f"system/sequences/{organization_id}/{series}/{year}/counter.json"

    try:
        # Get current counter with ETag for optimistic locking
        response = s3_client.get_object(
            Bucket=BUCKET_NAME,
            Key=sequence_key
        )

        counter_data = json.loads(response['Body'].read().decode('utf-8'))
        current = counter_data['current_number']
        etag = response['ETag'].strip('"')  # Remove quotes from ETag

        # Increment
        next_number = current + 1
        counter_data['current_number'] = next_number
        counter_data['last_used'] = get_current_timestamp()
        counter_data['last_invoice_number'] = f"{INVOICE_SERIES[series]['prefix']}-{year}-{next_number:06d}"

        # Atomic update with ETag check (optimistic locking)
        s3_client.put_object(
            Bucket=BUCKET_NAME,
            Key=sequence_key,
            Body=json.dumps(counter_data, indent=2),
            ContentType='application/json',
            IfMatch=etag  # Only update if ETag matches
        )

        print(f"Sequential number allocated: {series}-{year}-{next_number:06d}")
        return next_number

    except s3_client.exceptions.NoSuchKey:
        # Initialize counter
        series_config = INVOICE_SERIES[series]
        initial = series_config['starting_number']

        counter_data = {
            'series': series,
            'year': year,
            'current_number': initial,
            'created_at': get_current_timestamp(),
            'last_used': get_current_timestamp(),
            'last_invoice_number': f"{series_config['prefix']}-{year}-{initial:06d}"
        }

        try:
            s3_client.put_object(
                Bucket=BUCKET_NAME,
                Key=sequence_key,
                Body=json.dumps(counter_data, indent=2),
                ContentType='application/json'
            )

            print(f"Counter initialized: {series}-{year} starting at {initial}")
            return initial

        except Exception as e:
            # Another Lambda might have just initialized it, retry
            print(f"Counter initialization conflict, retrying: {str(e)}")
            raise s3_client.exceptions.PreconditionFailed({}, 'Initialization race')


# ==================== HELPER FUNCTIONS ====================

def get_sales_order(sales_order_id):
    """Get sales order from S3 directly (no Lambda call)"""

    try:
        # Read sales order directly from S3
        # Path: transactions/sales-orders/org-{org_id}/{sales_order_id}.json
        # For simplicity, assuming org_id from environment or extracting from context
        org_id = os.environ.get('ORG_ID', 'org-c3ba6548')

        sales_order_key = f"transactions/sales-orders/{org_id}/{sales_order_id}.json"

        response = s3_client.get_object(
            Bucket=BUCKET_NAME,
            Key=sales_order_key
        )

        sales_order = json.loads(response['Body'].read().decode('utf-8'))
        return sales_order

    except s3_client.exceptions.NoSuchKey:
        raise Exception(f"Sales order not found: {sales_order_id}")
    except Exception as e:
        print(f"Error getting sales order {sales_order_id}: {str(e)}")
        raise


def get_invoice_document(invoice_id):
    """Retrieve invoice document from S3"""

    try:
        prefix = "transactions/sales-invoices/"
        paginator = s3_client.get_paginator('list_objects_v2')

        for page in paginator.paginate(Bucket=BUCKET_NAME, Prefix=prefix):
            for obj in page.get('Contents', []):
                if invoice_id in obj['Key']:
                    response = s3_client.get_object(Bucket=BUCKET_NAME, Key=obj['Key'])
                    return json.loads(response['Body'].read().decode('utf-8'))

        raise ValueError(f"Invoice not found: {invoice_id}")

    except Exception as e:
        print(f"Error retrieving invoice {invoice_id}: {str(e)}")
        raise


def save_invoice(invoice):
    """Save invoice document to S3"""

    invoice_id = invoice['invoice_id']
    organization_id = invoice['organization_id']
    invoice_date = invoice['invoice_date']

    year, month, day = invoice_date.split('-')[:3]

    key = f"transactions/sales-invoices/{organization_id}/{year}/{month}/{invoice_id}.json"

    s3_client.put_object(
        Bucket=BUCKET_NAME,
        Key=key,
        Body=json.dumps(invoice, indent=2, default=str),
        ContentType='application/json'
    )

    print(f"Invoice saved to S3: {key}")


def get_tax_rate(tax_code):
    """Get tax rate from tax code"""

    TAX_RATES = {
        'VAT_20': Decimal('0.20'),
        'VAT_19': Decimal('0.19'),
        'VAT_10': Decimal('0.10'),
        'VAT_5': Decimal('0.05'),
        'VAT_0': Decimal('0.00'),
        'EXEMPT': Decimal('0.00'),
        'REVERSE_CHARGE': Decimal('0.00'),
        'NONE': Decimal('0.00')
    }

    return TAX_RATES.get(tax_code, Decimal('0.20'))


def get_revenue_account_name(account_code):
    """Get revenue account name"""

    names = {
        '4000': 'Sales Revenue',
        '4100': 'Service Revenue',
        '4200': 'Export Sales Revenue',
        '4300': 'Consulting Revenue'
    }

    return names.get(account_code, 'Revenue')


def calculate_due_date(invoice_date, payment_terms):
    """Calculate invoice due date based on payment terms"""

    days = PAYMENT_TERMS_DAYS.get(payment_terms, 30)

    invoice_date_obj = datetime.strptime(invoice_date, '%Y-%m-%d')
    due_date_obj = invoice_date_obj + timedelta(days=days)

    return due_date_obj.strftime('%Y-%m-%d')


def get_current_date():
    """Get current date in YYYY-MM-DD format"""
    return datetime.utcnow().strftime('%Y-%m-%d')


def get_current_timestamp():
    """Get current timestamp in ISO format"""
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


# For local testing
if __name__ == '__main__':
    test_event = {
        "operation": "CREATE",
        "organization_id": "org-c3ba6548",
        "invoice_type": "SERVICE",
        "invoice_series": "SERVICE",
        "customer_id": "cust-test-001",
        "invoice_date": "2025-10-28",
        "payment_terms": "NET_30",
        "currency": "EUR",
        "lines": [{
            "line_type": "SERVICE",
            "description": "Consulting services - 10 hours",
            "quantity": 10,
            "unit_price": 150.00,
            "unit_of_measure": "HR",
            "tax_code": "VAT_20"
        }],
        "auto_post": True,
        "user_context": {
            "username": "test_user@example.com"
        }
    }

    result = lambda_handler(test_event, None)
    print(json.dumps(result, indent=2, default=str))


def lambda_handler(event, context):
    """Standard format wrapper"""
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
