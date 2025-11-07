import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

# Import standard handler for request/response formatting
from standard_handler import StandardHandler

# Initialize standard handler
handler_instance = StandardHandler("sales_invoice_create_multicurrency", "sales_invoice")

def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


"""
Enhanced Sales Invoice Create with Multi-Currency Support
Supports invoicing in any currency with automatic conversion to base currency
Tracks exchange rates and prepares for FX gain/loss calculations
"""

import json, os, uuid, datetime, boto3
from s3_paths import get_account_path, get_invoice_path
from decimal import Decimal
from botocore.exceptions import ClientError

# ---------- ENV ----------
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")

# ---------- CLIENTS ----------
s3 = boto3.client("s3", region_name=REGION)
stepfunctions_client = boto3.client("stepfunctions", region_name=REGION)

# Step Functions Workflow ARN
INVOICE_POSTING_WORKFLOW_ARN = os.environ.get(
    "INVOICE_POSTING_WORKFLOW_ARN",
    "arn:aws:states:eu-central-1:838559287915:stateMachine:MultiCurrencySalesInvoicePostingWorkflow"
)

# ---------- CONSTANTS ----------
STATUS_DRAFT = "draft"
STATUS_OPEN = "open"
BASE_CURRENCY = "EUR"  # Should be fetched from org config

# ---------- UTILS ----------
def _now():
    return datetime.datetime.utcnow()

def _iso():
    return _now().isoformat() + "Z"

def _period_from_date(date_str):
    """Extract period (YYYY-MM) from date (YYYY-MM-DD)"""
    return date_str[:7]

def _get_json(key):
    """Read and parse JSON from S3"""
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
        return json.loads(obj["Body"].read().decode("utf-8"))
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise

def _get_json_with_etag(key):
    """Read JSON from S3 and return data with ETag"""
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
        data = json.loads(obj["Body"].read().decode("utf-8"))
        etag = obj.get("ETag", "").strip('"')
        return data, etag
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None, None
        raise

def _put_json(key, data):
    """Write JSON to S3"""
    resp = s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=json.dumps(data, ensure_ascii=False, indent=2, default=str).encode("utf-8"),
        ContentType="application/json"
    )
    return resp.get("ETag", "").strip('"')

def _put_json_with_etag(key, data, if_match_etag):
    """Write JSON to S3 with optimistic locking"""
    try:
        resp = s3.put_object(
            Bucket=BUCKET,
            Key=key,
            Body=json.dumps(data, ensure_ascii=False, indent=2, default=str).encode("utf-8"),
            ContentType="application/json",
            IfMatch=if_match_etag
        )
        return resp.get("ETag", "").strip('"')
    except ClientError as e:
        if e.response["Error"]["Code"] == "PreconditionFailed":
            raise ValueError("Concurrent modification detected. Please retry.")
        raise

def get_exchange_rate(from_currency, to_currency, rate_date):
    """Get exchange rate by reading directly from S3 (NO Lambda-to-Lambda calls)"""

    # Same currency, rate is 1.0
    if from_currency == to_currency:
        return {
            "exchange_rate": 1.0,
            "inverse_rate": 1.0,
            "rate_date": rate_date,
            "source": "SAME_CURRENCY"
        }

    try:
        # Try exact date first
        rate_key = f"master-data/exchange-rates/{from_currency}/{to_currency}/{rate_date}.json"
        rate_data = _get_json(rate_key)

        if not rate_data:
            # Fall back to latest rate if exact date not found
            latest_rate_key = f"master-data/exchange-rates/{from_currency}/{to_currency}/latest.json"
            rate_data = _get_json(latest_rate_key)

            if not rate_data:
                raise Exception(
                    f"No exchange rate found for {from_currency}/{to_currency} on {rate_date} or latest"
                )

        return {
            "exchange_rate": float(rate_data.get("exchange_rate", 0)),
            "inverse_rate": float(rate_data.get("inverse_rate", 1.0 / rate_data.get("exchange_rate", 1.0))),
            "rate_date": rate_data.get("rate_date", rate_date),
            "source": rate_data.get("rate_source", "S3_DIRECT")
        }

    except Exception as e:
        raise Exception(f"Failed to get exchange rate {from_currency}/{to_currency}: {str(e)}")

def get_customer(org_id, customer_code):
    """Get customer record"""
    customer_key = f"master-data/customers/{org_id}/{customer_code}.json"
    return _get_json(customer_key)

def validate_customer(customer):
    """Validate customer exists and is active"""
    if not customer:
        return False, "Customer not found"

    if customer.get("status") != "active":
        return False, f"Customer is not active (status: {customer.get('status')})"

    return True, None

def get_account(org_id, account_code):
    """Get account record"""
    account_key = f"master-data/accounts/{org_id}/{account_code}.json"
    return _get_json(account_key)

def validate_revenue_accounts(org_id, lines):
    """Validate all revenue accounts exist and are Revenue accounts"""
    for line in lines:
        account_code = line.get("revenue_account_code")
        if not account_code:
            return False, f"Line {line.get('line_number')}: revenue_account_code is required"

        account = get_account(org_id, account_code)
        if not account:
            return False, f"Revenue account {account_code} not found"

        if account.get("account_type") != "Revenue":
            return False, f"Account {account_code} must be a Revenue account"

        if not account.get("is_active", True):
            return False, f"Account {account_code} is not active"

        # Enrich line with account details
        line["revenue_account"] = {
            "account_code": account_code,
            "account_id": account["account_id"],
            "account_name": account["account_name"]
        }

    return True, None

def calculate_invoice_totals(lines, tax_rate=0.0):
    """Calculate invoice totals in transaction currency"""
    subtotal = 0.0

    for line in lines:
        quantity = float(line.get("quantity", 0))
        unit_price = float(line.get("unit_price", 0))
        line_total = quantity * unit_price
        line["line_total"] = round(line_total, 2)
        subtotal += line_total

    subtotal = round(subtotal, 2)
    tax_amount = round(subtotal * tax_rate, 2)
    total_amount = round(subtotal + tax_amount, 2)

    return {
        "subtotal": subtotal,
        "tax_amount": tax_amount,
        "discount_amount": 0.0,
        "total_amount": total_amount,
        "paid_amount": 0.0,
        "balance_due": total_amount
    }

def convert_to_base_currency(transaction_totals, exchange_rate):
    """Convert transaction currency amounts to base currency"""
    return {
        "subtotal": round(transaction_totals["subtotal"] * exchange_rate, 2),
        "tax_amount": round(transaction_totals["tax_amount"] * exchange_rate, 2),
        "discount_amount": round(transaction_totals["discount_amount"] * exchange_rate, 2),
        "total_amount": round(transaction_totals["total_amount"] * exchange_rate, 2),
        "paid_amount": 0.0,
        "balance_due": round(transaction_totals["balance_due"] * exchange_rate, 2)
    }

def get_next_invoice_number(org_id):
    """Get next invoice number"""
    year = datetime.datetime.now().year
    return f"INV-{year}-{str(uuid.uuid4())[:6].upper()}"

def calculate_due_date(invoice_date, payment_days):
    """Calculate due date based on payment terms"""
    invoice_dt = datetime.datetime.strptime(invoice_date, "%Y-%m-%d")
    due_dt = invoice_dt + datetime.timedelta(days=payment_days)
    return due_dt.strftime("%Y-%m-%d")

def create_invoice_record(org_id, customer, invoice_data, user_id, base_currency):
    """Create invoice record with multi-currency support"""
    invoice_id = f"inv-{str(uuid.uuid4())[:12]}"
    invoice_number = get_next_invoice_number(org_id)
    invoice_date = invoice_data.get("invoice_date", datetime.date.today().isoformat())
    payment_days = customer.get("payment_terms", {}).get("days", 30)
    due_date = calculate_due_date(invoice_date, payment_days)

    # Determine transaction currency (from invoice data, customer, or default to USD)
    transaction_currency = invoice_data.get("transaction_currency",
                                           customer.get("currency_code", "USD"))

    # Calculate totals in transaction currency
    tax_rate = invoice_data.get("tax_rate", 0.0)
    transaction_totals = calculate_invoice_totals(invoice_data["lines"], tax_rate)

    # Get exchange rate
    rate_info = get_exchange_rate(transaction_currency, base_currency, invoice_date)
    exchange_rate = rate_info["exchange_rate"]

    # Convert to base currency
    base_totals = convert_to_base_currency(transaction_totals, exchange_rate)

    invoice_record = {
        "invoice_id": invoice_id,
        "invoice_type": "sales",
        "organization_id": org_id,

        "invoice_number": invoice_number,
        "invoice_date": invoice_date,
        "due_date": due_date,
        "period": _period_from_date(invoice_date),

        "customer": {
            "customer_id": customer["customer_id"],
            "customer_code": customer["customer_code"],
            "customer_name": customer["customer_name"]
        },

        "billing_address": customer.get("addresses", {}).get("billing", {}),
        "shipping_address": invoice_data.get("shipping_address",
                                             customer.get("addresses", {}).get("shipping", {})),

        "lines": invoice_data["lines"],

        # Multi-currency totals
        "currency_info": {
            "transaction_currency": transaction_currency,
            "base_currency": base_currency,
            "exchange_rate": exchange_rate,
            "exchange_rate_date": rate_info["rate_date"],
            "exchange_rate_source": rate_info["source"],
            "inverse_rate": rate_info["inverse_rate"]
        },

        "totals": {
            "transaction_currency": {
                **transaction_totals,
                "currency": transaction_currency
            },
            "base_currency": {
                **base_totals,
                "currency": base_currency
            }
        },

        "payment_info": {
            "payment_terms": customer.get("payment_terms", {}).get("term_type", "Net30"),
            "due_days": payment_days
        },

        "status": invoice_data.get("status", STATUS_OPEN),

        "journal_entry": {
            "journal_entry_id": None,
            "posted": False,
            "posted_at": None
        },

        "payments": [],

        "fx_tracking": {
            "realized_gain_loss": 0.0,
            "realized_gain_loss_entries": []
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "attachments": invoice_data.get("attachments", []),
        "notes": invoice_data.get("notes", ""),
        "custom_fields": invoice_data.get("custom_fields", {})
    }

    return invoice_record

def create_journal_entry(org_id, invoice, customer):
    """
    Create journal entry for invoice using BASE CURRENCY amounts

    JE Pattern:
    DR Accounts Receivable (Base Currency)
       CR Revenue (Base Currency)
       CR Sales Tax (Base Currency)
    """

    # Use base currency totals for journal entry
    base_totals = invoice["totals"]["base_currency"]
    currency_info = invoice["currency_info"]

    # Build journal entry lines
    je_lines = []
    line_num = 1

    # Line 1: Debit Accounts Receivable (base currency)
    ar_account = customer.get("ar_account", {})
    je_lines.append({
        "line_number": line_num,
        "account_code": ar_account.get("account_code", "1200"),
        "debit": base_totals["total_amount"],
        "credit": 0.0,
        "description": f"Invoice {invoice['invoice_number']} - {customer['customer_name']} ({currency_info['transaction_currency']})"
    })
    line_num += 1

    # Lines 2+: Credit Revenue accounts (base currency)
    for inv_line in invoice["lines"]:
        revenue_account = inv_line.get("revenue_account", {})
        # Convert line total to base currency
        line_base_amount = round(inv_line["line_total"] * currency_info["exchange_rate"], 2)
        je_lines.append({
            "line_number": line_num,
            "account_code": revenue_account["account_code"],
            "debit": 0.0,
            "credit": line_base_amount,
            "description": f"{inv_line.get('description', 'Revenue')} ({currency_info['transaction_currency']})"
        })
        line_num += 1

    # Line N: Credit Sales Tax Payable (base currency)
    if base_totals["tax_amount"] > 0:
        je_lines.append({
            "line_number": line_num,
            "account_code": "2300",  # Sales Tax Payable
            "debit": 0.0,
            "credit": base_totals["tax_amount"],
            "description": f"Sales tax ({currency_info['transaction_currency']})"
        })

    # Start Step Functions workflow for journal entry creation
    je_payload = {
        "organization_id": org_id,
        "entry_date": invoice["invoice_date"],
        "description": f"Sales Invoice {invoice['invoice_number']} - {customer['customer_name']} ({currency_info['transaction_currency']})",
        "reference_number": invoice["invoice_number"],
        "source_type": "SALES_INVOICE_MC",  # Multi-currency indicator
        "source_id": invoice["invoice_id"],
        "lines": je_lines,
        "user_id": invoice["metadata"]["created_by"],
        "currency_info": currency_info  # Include currency info
    }

    try:
        import time as time_module
        import secrets

        execution = stepfunctions_client.start_execution(
            stateMachineArn=INVOICE_POSTING_WORKFLOW_ARN,
            name=f'sales-invoice-mc-je-{int(time_module.time())}-{secrets.token_hex(4)}',
            input=json.dumps(je_payload)
        )

        # Return execution ARN instead of journal_entry_id (async execution)
        return execution['executionArn']

    except Exception as e:
        raise Exception(f"Failed to start journal entry workflow: {str(e)}")

def update_customer_balance(org_id, customer_code, invoice_amount_base):
    """Update customer balance in base currency"""
    customer_key = f"master-data/customers/{org_id}/{customer_code}.json"
    customer_data, etag = _get_json_with_etag(customer_key)

    if not customer_data:
        raise ValueError(f"Customer {customer_code} not found")

    # Update balance (in base currency)
    customer_data["balance"]["total_outstanding"] += invoice_amount_base
    customer_data["balance"]["current"] += invoice_amount_base
    customer_data["balance"]["last_updated"] = _iso()

    # Update metadata
    customer_data["metadata"]["updated_at"] = _iso()
    customer_data["metadata"]["version"] += 1

    # Write back with optimistic locking
    if etag:
        try:
            _put_json_with_etag(customer_key, customer_data, etag)
        except ValueError:
            # Retry once
            return update_customer_balance(org_id, customer_code, invoice_amount_base)
    else:
        _put_json(customer_key, customer_data)

def create_indexes(org_id, invoice_id, invoice_number, customer_code, status, invoice_date):
    """Create index files"""
    yyyy, mm, dd = invoice_date.split("-")

    # Index by customer
    customer_index_key = f"indexes/invoices-by-customer/{org_id}/{customer_code}/{yyyy}/{mm}/{invoice_id}.json"
    _put_json(customer_index_key, {
        "invoice_id": invoice_id,
        "invoice_number": invoice_number,
        "invoice_date": invoice_date
    })

    # Index by status
    status_index_key = f"indexes/invoices-by-status/{org_id}/sales/{status}/{invoice_id}.json"
    _put_json(status_index_key, {
        "invoice_id": invoice_id,
        "invoice_number": invoice_number,
        "invoice_date": invoice_date
    })

@xray_recorder.capture("lambda_handler")
def handle_create_internal(event, context):
    """
    Create sales invoice with multi-currency support

    Expected input:
    {
        "organization_id": "org-123",
        "customer_code": "CUST-001",
        "invoice_date": "2025-10-30",
        "transaction_currency": "USD",  # Optional, defaults to customer currency
        "tax_rate": 0.10,
        "lines": [
            {
                "line_number": 1,
                "description": "Product A",
                "revenue_account_code": "4000",
                "quantity": 10,
                "unit_price": 100.00
            }
        ],
        "notes": "Payment due within 30 days",
        "user_id": "user-123"
    }
    """

    try:
        # Validate required fields
        required_fields = ["organization_id", "customer_code", "lines"]
        for field in required_fields:
            if field not in event:
                return {
                    "statusCode": 400,
                    "body": json.dumps({"error": f"Missing required field: {field}"})
                }

        org_id = event["organization_id"]
        customer_code = event["customer_code"]
        user_id = event.get("user_id", "system")
        base_currency = event.get("base_currency", BASE_CURRENCY)

        # Get and validate customer
        customer = get_customer(org_id, customer_code)
        is_valid, error_msg = validate_customer(customer)
        if not is_valid:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": error_msg})
            }

        # Validate revenue accounts
        is_valid, error_msg = validate_revenue_accounts(org_id, event["lines"])
        if not is_valid:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": error_msg})
            }

        # Create invoice record (with multi-currency support)
        invoice = create_invoice_record(org_id, customer, event, user_id, base_currency)

        # Create journal entry (uses base currency amounts)
        je_id = create_journal_entry(org_id, invoice, customer)

        # Update invoice with JE info
        invoice["journal_entry"]["journal_entry_id"] = je_id
        invoice["journal_entry"]["posted"] = True
        invoice["journal_entry"]["posted_at"] = _iso()

        # Save invoice to S3
        yyyy, mm = invoice["period"].split("-")
        invoice_key = f"transactions/invoices/sales/{org_id}/{yyyy}/{mm}/{invoice['invoice_id']}.json"
        _put_json(invoice_key, invoice)

        # Create indexes
        create_indexes(org_id, invoice["invoice_id"], invoice["invoice_number"],
                      customer_code, invoice["status"], invoice["invoice_date"])

        # Update customer balance (base currency amount)
        update_customer_balance(org_id, customer_code,
                               invoice["totals"]["base_currency"]["total_amount"])

        # Return success response
        return {
            "statusCode": 201,
            "body": json.dumps({
                "message": "Multi-currency sales invoice created successfully",
                "invoice_id": invoice["invoice_id"],
                "invoice_number": invoice["invoice_number"],
                "invoice_date": invoice["invoice_date"],
                "due_date": invoice["due_date"],
                "status": invoice["status"],
                "transaction_currency": invoice["currency_info"]["transaction_currency"],
                "transaction_amount": invoice["totals"]["transaction_currency"]["total_amount"],
                "base_currency": invoice["currency_info"]["base_currency"],
                "base_amount": invoice["totals"]["base_currency"]["total_amount"],
                "exchange_rate": invoice["currency_info"]["exchange_rate"],
                "journal_entry_id": je_id,
                "journal_entry_posted": True,
                "s3_key": invoice_key
            })
        }

    except Exception as e:
        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": "Internal server error",
                "message": str(e)
            })
        }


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
