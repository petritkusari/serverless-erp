import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

# Import standard handler for request/response formatting
from standard_handler import StandardHandler

# Initialize standard handler
handler_instance = StandardHandler("payment_receive_multicurrency", "payment")

def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


import json, os, uuid, datetime, boto3
from s3_paths import get_account_path, get_invoice_path, get_payment_path
from decimal import Decimal
from botocore.exceptions import ClientError

# ---------- ENV ----------
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")
BASE_CURRENCY = os.environ.get("BASE_CURRENCY", "EUR")
EXCHANGE_RATE_LAMBDA = os.environ.get("EXCHANGE_RATE_LAMBDA", "exchange_rate_manage")
FX_GAIN_ACCOUNT = os.environ.get("FX_GAIN_ACCOUNT", "5300")  # Realized FX Gain
FX_LOSS_ACCOUNT = os.environ.get("FX_LOSS_ACCOUNT", "5310")  # Realized FX Loss

# ---------- S3 CLIENT ----------
s3 = boto3.client("s3", region_name=REGION)

# ---------- STEP FUNCTIONS CLIENT ----------
stepfunctions_client = boto3.client("stepfunctions", region_name=REGION)

# Step Functions Workflow ARN
PAYMENT_POSTING_WORKFLOW_ARN = os.environ.get(
    "PAYMENT_POSTING_WORKFLOW_ARN",
    "arn:aws:states:eu-central-1:838559287915:stateMachine:MultiCurrencyPaymentReceivePostingWorkflow"
)

# ---------- CONSTANTS ----------
STATUS_OPEN = "open"
STATUS_PARTIAL = "partial"
STATUS_PAID = "paid"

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
    """
    Get exchange rate by reading directly from S3 (NO Lambda-to-Lambda calls)
    Returns: (exchange_rate, inverse_rate, rate_date, source)
    """
    if from_currency == to_currency:
        return 1.0, 1.0, rate_date, "SAME_CURRENCY"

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

        exchange_rate = float(rate_data.get("exchange_rate", 0))
        inverse_rate = float(rate_data.get("inverse_rate", 1.0 / exchange_rate if exchange_rate else 0))
        actual_date = rate_data.get("rate_date", rate_date)
        rate_source = rate_data.get("rate_source", "S3_DIRECT")

        return exchange_rate, inverse_rate, actual_date, rate_source

    except Exception as e:
        raise Exception(f"Failed to get exchange rate {from_currency}/{to_currency}: {str(e)}")

def get_customer(org_id, customer_code):
    """Get customer record"""
    customer_key = f"master-data/customers/{org_id}/{customer_code}.json"
    return _get_json(customer_key)

def get_invoice(org_id, invoice_id, invoice_date):
    """Get invoice record"""
    yyyy, mm, dd = invoice_date.split('-')
    invoice_key = f"transactions/invoices/sales/{org_id}/{yyyy}/{mm}/{invoice_id}.json"
    return _get_json_with_etag(invoice_key), invoice_key

def validate_deposit_account(org_id, account_code):
    """Validate that deposit account exists and is an Asset account (Cash/Bank)"""
    account_key = f"master-data/accounts/{org_id}/{account_code}.json"
    account = _get_json(account_key)

    if not account:
        return False, f"Deposit account {account_code} not found"

    if account.get("account_type") != "Asset":
        return False, f"Deposit account {account_code} must be an Asset account"

    if not account.get("is_active", True):
        return False, f"Deposit account {account_code} is not active"

    return True, None

def validate_payment_application(applied_to_invoices):
    """Validate payment application to invoices"""
    if not applied_to_invoices or len(applied_to_invoices) == 0:
        return False, "At least one invoice must be specified for payment application"

    for application in applied_to_invoices:
        required = ["invoice_id", "invoice_date", "applied_amount"]
        missing = [f for f in required if f not in application]
        if missing:
            return False, f"Missing required fields in invoice application: {', '.join(missing)}"

        if application["applied_amount"] <= 0:
            return False, f"Applied amount must be greater than 0"

    return True, None

def get_next_payment_number(org_id):
    """Get next payment number"""
    year = datetime.datetime.now().year
    return f"PMT-{year}-{str(uuid.uuid4())[:6].upper()}"

def calculate_fx_gain_loss(invoice, payment_amount_transaction, payment_rate, payment_date):
    """
    Calculate realized FX gain/loss on payment

    Logic:
    - Invoice recorded AR at invoice exchange rate in base currency
    - Payment received at payment exchange rate converts to different base currency amount
    - Difference is realized FX gain or loss

    Returns: (fx_gain_loss_amount, fx_type, fx_details)
    """
    # Check if invoice is multi-currency
    currency_info = invoice.get("currency_info", {})
    transaction_currency = currency_info.get("transaction_currency")
    base_currency = currency_info.get("base_currency", BASE_CURRENCY)
    invoice_rate = currency_info.get("exchange_rate")

    # If no currency info or same currency, no FX gain/loss
    if not transaction_currency or transaction_currency == base_currency:
        return 0.0, "NONE", {}

    # Calculate base currency amounts
    # Invoice: AR recorded at invoice rate
    ar_amount_base = round(payment_amount_transaction * invoice_rate, 2)

    # Payment: Cash received at payment rate
    cash_amount_base = round(payment_amount_transaction * payment_rate, 2)

    # FX Gain/Loss = AR amount - Cash amount
    # If AR > Cash: Loss (we receive less base currency than we recorded)
    # If AR < Cash: Gain (we receive more base currency than we recorded)
    fx_amount = cash_amount_base - ar_amount_base

    fx_type = "GAIN" if fx_amount > 0 else "LOSS" if fx_amount < 0 else "NONE"

    fx_details = {
        "transaction_currency": transaction_currency,
        "transaction_amount": payment_amount_transaction,
        "base_currency": base_currency,
        "invoice_rate": invoice_rate,
        "payment_rate": payment_rate,
        "ar_base_amount": ar_amount_base,
        "cash_base_amount": cash_amount_base,
        "fx_gain_loss": abs(fx_amount),
        "fx_type": fx_type,
        "calculation_date": payment_date
    }

    return abs(fx_amount), fx_type, fx_details

def create_payment_record(org_id, customer, payment_data, user_id, base_currency):
    """Create payment record with multi-currency support"""
    payment_id = f"pmt-cust-{str(uuid.uuid4())[:8]}"
    payment_number = get_next_payment_number(org_id)
    payment_date = payment_data.get("payment_date", datetime.date.today().isoformat())
    transaction_currency = payment_data.get("payment_currency", customer.get("currency_code", "USD"))

    payment_record = {
        "payment_id": payment_id,
        "payment_type": "customer",
        "organization_id": org_id,

        "payment_number": payment_number,
        "payment_date": payment_date,
        "period": _period_from_date(payment_date),

        "customer": {
            "customer_id": customer["customer_id"],
            "customer_code": customer["customer_code"],
            "customer_name": customer["customer_name"]
        },

        "payment_method": payment_data.get("payment_method", "check"),
        "reference_number": payment_data.get("reference_number", ""),

        "deposit_to_account": {
            "account_code": payment_data["deposit_account_code"],
            "account_name": payment_data.get("deposit_account_name", "Cash")
        },

        # Multi-currency fields
        "currency_info": {
            "transaction_currency": transaction_currency,
            "base_currency": base_currency,
            "exchange_rate": None,  # Will be set when processing
            "exchange_rate_date": payment_date,
            "exchange_rate_source": None
        },

        "totals": {
            "transaction_currency": {
                "total_amount": payment_data["total_amount"],
                "applied_amount": 0.0,
                "unapplied_amount": payment_data["total_amount"],
                "currency": transaction_currency
            },
            "base_currency": {
                "total_amount": 0.0,  # Will be calculated
                "applied_amount": 0.0,
                "unapplied_amount": 0.0,
                "currency": base_currency
            }
        },

        "applied_to_invoices": [],

        # FX tracking
        "fx_summary": {
            "total_fx_gain": 0.0,
            "total_fx_loss": 0.0,
            "net_fx_impact": 0.0,
            "fx_entries": []
        },

        "status": payment_data.get("status", "cleared"),

        "journal_entry": {
            "journal_entry_id": None,
            "posted": False,
            "posted_at": None
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "notes": payment_data.get("notes", ""),
        "attachments": payment_data.get("attachments", [])
    }

    return payment_record

def apply_payment_to_invoices(org_id, payment, applied_to_invoices, payment_rate):
    """
    Apply payment to invoices with FX gain/loss calculation
    Returns: (updated_invoices, total_applied_transaction, total_applied_base, fx_summary)
    """
    total_applied_transaction = 0.0
    total_applied_base = 0.0
    total_fx_gain = 0.0
    total_fx_loss = 0.0
    updated_invoices = []
    fx_entries = []

    for application in applied_to_invoices:
        invoice_id = application["invoice_id"]
        invoice_date = application["invoice_date"]
        applied_amount_transaction = float(application["applied_amount"])

        # Get invoice with ETag for optimistic locking
        invoice_result, invoice_key = get_invoice(org_id, invoice_id, invoice_date)
        if not invoice_result:
            raise ValueError(f"Invoice {invoice_id} not found")

        invoice_data, etag = invoice_result

        # Check invoice status
        if invoice_data.get("status") == STATUS_PAID:
            raise ValueError(f"Invoice {invoice_data.get('invoice_number')} is already fully paid")

        # Get balance due - check if multi-currency invoice
        currency_info = invoice_data.get("currency_info", {})
        if currency_info:
            # Multi-currency invoice - use transaction currency balance
            balance_due = invoice_data["totals"]["transaction_currency"]["balance_due"]
        else:
            # Legacy single-currency invoice
            balance_due = invoice_data["totals"]["balance_due"]

        # Validate applied amount
        if applied_amount_transaction > balance_due:
            raise ValueError(
                f"Applied amount {applied_amount_transaction} exceeds invoice balance due {balance_due} "
                f"for invoice {invoice_data.get('invoice_number')}"
            )

        # Calculate FX gain/loss for this payment
        fx_amount, fx_type, fx_details = calculate_fx_gain_loss(
            invoice_data, applied_amount_transaction, payment_rate, payment["payment_date"]
        )

        # Track FX
        if fx_type == "GAIN":
            total_fx_gain += fx_amount
        elif fx_type == "LOSS":
            total_fx_loss += fx_amount

        if fx_amount > 0:
            fx_entry = {
                "invoice_id": invoice_id,
                "invoice_number": invoice_data.get("invoice_number"),
                "fx_type": fx_type,
                "fx_amount": fx_amount,
                "fx_details": fx_details
            }
            fx_entries.append(fx_entry)

            # Update invoice FX tracking
            if "fx_tracking" not in invoice_data:
                invoice_data["fx_tracking"] = {
                    "realized_gain_loss": 0.0,
                    "realized_gain_loss_entries": []
                }

            if fx_type == "GAIN":
                invoice_data["fx_tracking"]["realized_gain_loss"] += fx_amount
            else:
                invoice_data["fx_tracking"]["realized_gain_loss"] -= fx_amount

            invoice_data["fx_tracking"]["realized_gain_loss_entries"].append({
                "payment_id": payment["payment_id"],
                "payment_number": payment["payment_number"],
                "payment_date": payment["payment_date"],
                "fx_type": fx_type,
                "fx_amount": fx_amount,
                "recorded_at": _iso()
            })

        # Update invoice amounts
        if currency_info:
            # Multi-currency invoice - update both currencies
            applied_base = round(applied_amount_transaction * payment_rate, 2)

            # Update transaction currency
            invoice_data["totals"]["transaction_currency"]["paid_amount"] += applied_amount_transaction
            invoice_data["totals"]["transaction_currency"]["balance_due"] -= applied_amount_transaction

            # Update base currency
            invoice_data["totals"]["base_currency"]["paid_amount"] += applied_base
            invoice_data["totals"]["base_currency"]["balance_due"] -= applied_base

            total_applied_base += applied_base
        else:
            # Legacy single-currency invoice
            invoice_data["totals"]["paid_amount"] += applied_amount_transaction
            invoice_data["totals"]["balance_due"] -= applied_amount_transaction
            total_applied_base += applied_amount_transaction

        # Update status
        transaction_balance = invoice_data["totals"]["transaction_currency"]["balance_due"] if currency_info else invoice_data["totals"]["balance_due"]
        if transaction_balance == 0:
            invoice_data["status"] = STATUS_PAID
        elif (invoice_data["totals"]["transaction_currency"]["paid_amount"] if currency_info else invoice_data["totals"]["paid_amount"]) > 0:
            invoice_data["status"] = STATUS_PARTIAL

        # Add payment reference to invoice
        if "payments" not in invoice_data:
            invoice_data["payments"] = []
        invoice_data["payments"].append({
            "payment_id": payment["payment_id"],
            "payment_number": payment["payment_number"],
            "payment_date": payment["payment_date"],
            "applied_amount": applied_amount_transaction,
            "applied_at": _iso()
        })

        # Update metadata
        invoice_data["metadata"]["updated_at"] = _iso()
        invoice_data["metadata"]["version"] += 1

        # Write back to S3 with optimistic locking
        try:
            _put_json_with_etag(invoice_key, invoice_data, etag)
        except ValueError:
            raise ValueError(f"Concurrent modification detected for invoice {invoice_id}. Please retry.")

        # Track for payment record
        payment["applied_to_invoices"].append({
            "invoice_id": invoice_id,
            "invoice_number": invoice_data.get("invoice_number"),
            "applied_amount": applied_amount_transaction,
            "invoice_total": invoice_data["totals"]["transaction_currency"]["total_amount"] if currency_info else invoice_data["totals"]["total_amount"],
            "remaining_balance": invoice_data["totals"]["transaction_currency"]["balance_due"] if currency_info else invoice_data["totals"]["balance_due"],
            "fx_gain_loss": fx_amount if fx_amount > 0 else 0.0,
            "fx_type": fx_type
        })

        total_applied_transaction += applied_amount_transaction
        updated_invoices.append(invoice_data)

    # Calculate unapplied amounts
    payment["totals"]["transaction_currency"]["applied_amount"] = total_applied_transaction
    payment["totals"]["transaction_currency"]["unapplied_amount"] = payment["totals"]["transaction_currency"]["total_amount"] - total_applied_transaction

    payment["totals"]["base_currency"]["applied_amount"] = total_applied_base

    # Update FX summary
    net_fx_impact = total_fx_gain - total_fx_loss
    fx_summary = {
        "total_fx_gain": total_fx_gain,
        "total_fx_loss": total_fx_loss,
        "net_fx_impact": net_fx_impact,
        "fx_entries": fx_entries
    }

    payment["fx_summary"] = fx_summary

    return updated_invoices, total_applied_transaction, total_applied_base, fx_summary

def create_journal_entry(org_id, payment, customer):
    """
    Create journal entry for payment with FX gain/loss

    JE Structure:
    Dr Cash (base currency amount)
    Dr/Cr FX Gain/Loss (if applicable)
    Cr AR (base currency amount from invoice)
    """

    # Get amounts (ensure proper rounding)
    cash_amount_base = round(payment["totals"]["base_currency"]["total_amount"], 2)
    applied_amount_base = round(payment["totals"]["base_currency"]["applied_amount"], 2)
    fx_summary = payment["fx_summary"]

    # Round FX amounts to ensure precision
    total_fx_gain = round(fx_summary["total_fx_gain"], 2)
    total_fx_loss = round(fx_summary["total_fx_loss"], 2)

    # Build journal entry lines
    je_lines = []
    line_num = 1

    # Line 1: Debit Cash/Bank (actual cash received in base currency)
    je_lines.append({
        "line_number": line_num,
        "account_code": payment["deposit_to_account"]["account_code"],
        "debit": round(cash_amount_base, 2),
        "credit": 0.0,
        "description": f"Payment {payment['payment_number']} - {customer['customer_name']} ({payment['currency_info']['transaction_currency']})"
    })
    line_num += 1

    # FX Gain/Loss lines
    if total_fx_loss > 0:
        # Debit FX Loss
        je_lines.append({
            "line_number": line_num,
            "account_code": FX_LOSS_ACCOUNT,
            "debit": round(total_fx_loss, 2),
            "credit": 0.0,
            "description": f"Realized FX loss on payment {payment['payment_number']}"
        })
        line_num += 1

    if total_fx_gain > 0:
        # Credit FX Gain
        je_lines.append({
            "line_number": line_num,
            "account_code": FX_GAIN_ACCOUNT,
            "debit": 0.0,
            "credit": round(total_fx_gain, 2),
            "description": f"Realized FX gain on payment {payment['payment_number']}"
        })
        line_num += 1

    # Last Line: Credit Accounts Receivable (AR amount from invoices in base currency)
    # This should equal: cash_amount + fx_loss - fx_gain
    ar_amount = round(cash_amount_base + total_fx_loss - total_fx_gain, 2)

    ar_account = customer.get("ar_account", {})
    je_lines.append({
        "line_number": line_num,
        "account_code": ar_account.get("account_code", "1200"),
        "debit": 0.0,
        "credit": round(ar_amount, 2),
        "description": f"Payment received from {customer['customer_name']}"
    })

    # Start Step Functions workflow for journal entry creation
    je_payload = {
        "organization_id": org_id,
        "entry_date": payment["payment_date"],
        "description": f"Customer Payment {payment['payment_number']} - {customer['customer_name']} (Multi-Currency)",
        "reference_number": payment["payment_number"],
        "source_type": "CUSTOMER_PAYMENT",
        "source_id": payment["payment_id"],
        "lines": je_lines,
        "user_id": payment["metadata"]["created_by"]
    }

    try:
        import time as time_module
        import secrets

        execution = stepfunctions_client.start_execution(
            stateMachineArn=PAYMENT_POSTING_WORKFLOW_ARN,
            name=f'payment-receive-je-{int(time_module.time())}-{secrets.token_hex(4)}',
            input=json.dumps(je_payload)
        )

        # Return execution ARN instead of journal_entry_id (async execution)
        return execution['executionArn']

    except Exception as e:
        raise Exception(f"Failed to start journal entry workflow: {str(e)}")

def update_customer_balance(org_id, customer_code, payment_amount):
    """Decrease customer balance (in base currency)"""
    customer_key = f"master-data/customers/{org_id}/{customer_code}.json"
    customer_data, etag = _get_json_with_etag(customer_key)

    if not customer_data:
        raise ValueError(f"Customer {customer_code} not found")

    # Update balance - decrease total outstanding
    customer_data["balance"]["total_outstanding"] -= payment_amount

    # Decrease from current bucket (simplified - should use aging logic)
    if customer_data["balance"]["current"] >= payment_amount:
        customer_data["balance"]["current"] -= payment_amount
    else:
        # Apply to oldest buckets first
        remaining = payment_amount
        for bucket in ["current", "days_1_30", "days_31_60", "days_61_90", "days_over_90"]:
            if remaining <= 0:
                break
            if customer_data["balance"][bucket] >= remaining:
                customer_data["balance"][bucket] -= remaining
                remaining = 0
            else:
                remaining -= customer_data["balance"][bucket]
                customer_data["balance"][bucket] = 0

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
            return update_customer_balance(org_id, customer_code, payment_amount)
    else:
        _put_json(customer_key, customer_data)

def create_indexes(org_id, payment_id, payment_number, customer_code, payment_date):
    """Create index files"""
    yyyy, mm, dd = payment_date.split("-")

    # Index by customer
    customer_index_key = f"indexes/payments-by-customer/{org_id}/{customer_code}/{yyyy}/{mm}/{payment_id}.json"
    _put_json(customer_index_key, {
        "payment_id": payment_id,
        "payment_number": payment_number,
        "payment_date": payment_date
    })

@xray_recorder.capture("lambda_handler")
def handle_create_internal(event, context):
    """
    Receive customer payment and apply to invoices with multi-currency support

    Expected input:
    {
        "organization_id": "org-c3ba6548",
        "customer_code": "CUST-001",
        "payment_date": "2025-10-30",
        "payment_currency": "USD",
        "total_amount": 11000.00,
        "payment_method": "check",
        "reference_number": "CHK-5678",
        "deposit_account_code": "1100",
        "applied_to_invoices": [
            {
                "invoice_id": "inv-abc123",
                "invoice_date": "2025-10-27",
                "applied_amount": 11000.00
            }
        ],
        "user_id": "user-123"
    }
    """

    try:
        # Parse input
        if isinstance(event, str):
            payload = json.loads(event)
        elif isinstance(event, dict):
            if "body" in event:
                payload = json.loads(event["body"])
            else:
                payload = event
        else:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": "Invalid input format"})
            }

        # Validate required fields
        required = ["organization_id", "customer_code", "total_amount", "deposit_account_code", "applied_to_invoices"]
        missing = [f for f in required if f not in payload]
        if missing:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Missing required fields: {', '.join(missing)}"})
            }

        org_id = payload["organization_id"]
        customer_code = payload["customer_code"]
        user_id = payload.get("user_id", "system")
        payment_date = payload.get("payment_date", datetime.date.today().isoformat())

        # Validate total amount
        if payload["total_amount"] <= 0:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": "Payment amount must be greater than 0"})
            }

        # Get and validate customer
        customer = get_customer(org_id, customer_code)
        if not customer:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Customer {customer_code} not found"})
            }

        # Validate deposit account
        valid, error = validate_deposit_account(org_id, payload["deposit_account_code"])
        if not valid:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": error})
            }

        # Validate payment application
        valid, error = validate_payment_application(payload["applied_to_invoices"])
        if not valid:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": error})
            }

        # Get exchange rate for payment
        payment_currency = payload.get("payment_currency", customer.get("currency_code", "USD"))

        try:
            exchange_rate, inverse_rate, rate_date, rate_source = get_exchange_rate(
                payment_currency, BASE_CURRENCY, payment_date
            )
        except Exception as e:
            return {
                "statusCode": 500,
                "body": json.dumps({
                    "error": "Failed to get exchange rate",
                    "message": str(e)
                })
            }

        # Create payment record
        payment = create_payment_record(org_id, customer, payload, user_id, BASE_CURRENCY)

        # Set exchange rate info
        payment["currency_info"]["exchange_rate"] = exchange_rate
        payment["currency_info"]["exchange_rate_source"] = rate_source

        # Calculate base currency total
        payment_amount_base = round(payload["total_amount"] * exchange_rate, 2)
        payment["totals"]["base_currency"]["total_amount"] = payment_amount_base
        payment["totals"]["base_currency"]["unapplied_amount"] = payment_amount_base

        # Apply payment to invoices with FX calculation
        try:
            updated_invoices, total_applied_transaction, total_applied_base, fx_summary = apply_payment_to_invoices(
                org_id, payment, payload["applied_to_invoices"], exchange_rate
            )
        except ValueError as e:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": str(e)})
            }

        # Verify total applied matches payment amount (or less if unapplied)
        if total_applied_transaction > payment["totals"]["transaction_currency"]["total_amount"]:
            return {
                "statusCode": 400,
                "body": json.dumps({
                    "error": f"Total applied amount {total_applied_transaction} exceeds payment amount {payment['totals']['transaction_currency']['total_amount']}"
                })
            }

        # Create journal entry (with FX gain/loss)
        try:
            je_id = create_journal_entry(org_id, payment, customer)
            payment["journal_entry"]["journal_entry_id"] = je_id
            payment["journal_entry"]["posted"] = True
            payment["journal_entry"]["posted_at"] = _iso()
        except Exception as e:
            return {
                "statusCode": 500,
                "body": json.dumps({
                    "error": "Failed to create journal entry",
                    "message": str(e)
                })
            }

        # Update customer balance (in base currency)
        update_customer_balance(org_id, customer_code, total_applied_base)

        # Write payment to S3
        yyyy, mm, dd = payment["payment_date"].split("-")
        payment_key = f"transactions/payments/customer/{org_id}/{yyyy}/{mm}/{payment['payment_id']}.json"
        _put_json(payment_key, payment)

        # Create indexes
        create_indexes(org_id, payment["payment_id"], payment["payment_number"],
                      customer_code, payment["payment_date"])

        # Success response
        return {
            "statusCode": 201,
            "body": json.dumps({
                "message": "Multi-currency customer payment received successfully",
                "payment_id": payment["payment_id"],
                "payment_number": payment["payment_number"],
                "payment_date": payment["payment_date"],
                "payment_currency": payment_currency,
                "transaction_amount": payment["totals"]["transaction_currency"]["total_amount"],
                "base_currency": BASE_CURRENCY,
                "base_amount": payment["totals"]["base_currency"]["total_amount"],
                "exchange_rate": exchange_rate,
                "applied_amount": total_applied_transaction,
                "unapplied_amount": payment["totals"]["transaction_currency"]["unapplied_amount"],
                "invoices_updated": len(updated_invoices),
                "fx_gain": fx_summary["total_fx_gain"],
                "fx_loss": fx_summary["total_fx_loss"],
                "net_fx_impact": fx_summary["net_fx_impact"],
                "journal_entry_id": payment["journal_entry"]["journal_entry_id"],
                "s3_key": payment_key
            })
        }

    except ClientError as e:
        error_code = e.response["Error"]["Code"]
        error_msg = e.response["Error"]["Message"]
        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": f"AWS Error: {error_code}",
                "message": error_msg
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
