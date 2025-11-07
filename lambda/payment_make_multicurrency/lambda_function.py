import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

# Import standard handler for request/response formatting
from standard_handler import StandardHandler

# Initialize standard handler
handler_instance = StandardHandler("payment_make_multicurrency", "payment")

def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


import json, os, uuid, datetime, boto3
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
    "arn:aws:states:eu-central-1:838559287915:stateMachine:MultiCurrencyPaymentMakePostingWorkflow"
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
    """Get exchange rate from S3 (direct read, no Lambda call)"""
    if from_currency == to_currency:
        return 1.0, 1.0, rate_date, "SAME_CURRENCY"

    try:
        rate_key = f"master-data/exchange-rates/{from_currency}/{to_currency}/{rate_date}.json"
        rate_data = _get_json(rate_key)

        if rate_data:
            return (
                rate_data["exchange_rate"],
                rate_data.get("inverse_rate", 1.0 / rate_data["exchange_rate"]),
                rate_data["rate_date"],
                rate_data.get("rate_source", "SYSTEM")
            )

        # Try latest rate
        rate_prefix = f"master-data/exchange-rates/{from_currency}/{to_currency}/"
        paginator = s3.get_paginator('list_objects_v2')
        pages = paginator.paginate(Bucket=BUCKET, Prefix=rate_prefix)

        latest_key = None
        for page in pages:
            if 'Contents' in page:
                sorted_objects = sorted(page['Contents'], key=lambda x: x['Key'], reverse=True)
                if sorted_objects:
                    latest_key = sorted_objects[0]['Key']
                    break

        if latest_key:
            rate_data = _get_json(latest_key)
            if rate_data:
                return (
                    rate_data["exchange_rate"],
                    rate_data.get("inverse_rate", 1.0 / rate_data["exchange_rate"]),
                    rate_data["rate_date"],
                    "SYSTEM_LATEST"
                )

        raise Exception(f"No exchange rate found for {from_currency}/{to_currency}")

    except Exception as e:
        raise Exception(f"Failed to get exchange rate {from_currency}/{to_currency}: {str(e)}")

def get_vendor(org_id, vendor_code):
    """Get vendor record"""
    vendor_key = f"master-data/vendors/{org_id}/{vendor_code}.json"
    return _get_json(vendor_key)

def get_bill(org_id, bill_id, bill_date):
    """Get bill record"""
    yyyy, mm, dd = bill_date.split('-')
    bill_key = f"transactions/bills/purchase/{org_id}/{yyyy}/{mm}/{bill_id}.json"
    return _get_json_with_etag(bill_key), bill_key

def calculate_fx_gain_loss(bill, payment_amount_transaction, payment_rate, payment_date):
    """
    Calculate realized FX gain/loss on vendor payment

    Logic (opposite of AR):
    - Bill recorded AP at bill exchange rate in base currency
    - Payment made at payment exchange rate converts to different base currency amount
    - If we pay LESS base currency than recorded: GAIN
    - If we pay MORE base currency than recorded: LOSS
    """
    # Check if bill is multi-currency
    currency_info = bill.get("currency_info", {})
    transaction_currency = currency_info.get("transaction_currency")
    base_currency = currency_info.get("base_currency", BASE_CURRENCY)
    bill_rate = currency_info.get("exchange_rate")

    # If no currency info or same currency, no FX gain/loss
    if not transaction_currency or transaction_currency == base_currency:
        return 0.0, "NONE", {}

    # Calculate base currency amounts
    # Bill: AP recorded at bill rate
    ap_amount_base = round(payment_amount_transaction * bill_rate, 2)

    # Payment: Cash paid at payment rate
    cash_amount_base = round(payment_amount_transaction * payment_rate, 2)

    # FX Gain/Loss = AP amount - Cash amount (opposite of AR)
    # If AP > Cash: Gain (we pay less base currency than we recorded)
    # If AP < Cash: Loss (we pay more base currency than we recorded)
    fx_amount = ap_amount_base - cash_amount_base

    fx_type = "GAIN" if fx_amount > 0 else "LOSS" if fx_amount < 0 else "NONE"

    fx_details = {
        "transaction_currency": transaction_currency,
        "transaction_amount": payment_amount_transaction,
        "base_currency": base_currency,
        "bill_rate": bill_rate,
        "payment_rate": payment_rate,
        "ap_base_amount": ap_amount_base,
        "cash_base_amount": cash_amount_base,
        "fx_gain_loss": abs(fx_amount),
        "fx_type": fx_type,
        "calculation_date": payment_date
    }

    return abs(fx_amount), fx_type, fx_details

def get_next_payment_number(org_id):
    """Get next payment number"""
    year = datetime.datetime.now().year
    return f"PMT-VEN-{year}-{str(uuid.uuid4())[:6].upper()}"

def create_payment_record(org_id, vendor, payment_data, user_id, base_currency):
    """Create vendor payment record with multi-currency support"""
    payment_id = f"pmt-ven-{str(uuid.uuid4())[:8]}"
    payment_number = get_next_payment_number(org_id)
    payment_date = payment_data.get("payment_date", datetime.date.today().isoformat())
    transaction_currency = payment_data.get("payment_currency", vendor.get("currency_code", "USD"))

    payment_record = {
        "payment_id": payment_id,
        "payment_type": "vendor",
        "organization_id": org_id,

        "payment_number": payment_number,
        "payment_date": payment_date,
        "period": _period_from_date(payment_date),

        "vendor": {
            "vendor_id": vendor["vendor_id"],
            "vendor_code": vendor["vendor_code"],
            "vendor_name": vendor["vendor_name"]
        },

        "payment_method": payment_data.get("payment_method", "check"),
        "reference_number": payment_data.get("reference_number", ""),

        "paid_from_account": {
            "account_code": payment_data["payment_account_code"],
            "account_name": payment_data.get("payment_account_name", "Cash")
        },

        # Multi-currency fields
        "currency_info": {
            "transaction_currency": transaction_currency,
            "base_currency": base_currency,
            "exchange_rate": None,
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
                "total_amount": 0.0,
                "applied_amount": 0.0,
                "unapplied_amount": 0.0,
                "currency": base_currency
            }
        },

        "applied_to_bills": [],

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

def apply_payment_to_bills(org_id, payment, applied_to_bills, payment_rate):
    """Apply payment to bills with FX gain/loss calculation"""
    total_applied_transaction = 0.0
    total_applied_base = 0.0
    total_fx_gain = 0.0
    total_fx_loss = 0.0
    updated_bills = []
    fx_entries = []

    for application in applied_to_bills:
        bill_id = application["bill_id"]
        bill_date = application["bill_date"]
        applied_amount_transaction = float(application["applied_amount"])

        # Get bill with ETag for optimistic locking
        bill_result, bill_key = get_bill(org_id, bill_id, bill_date)
        if not bill_result:
            raise ValueError(f"Bill {bill_id} not found")

        bill_data, etag = bill_result

        # Check bill status
        if bill_data.get("status") == STATUS_PAID:
            raise ValueError(f"Bill {bill_data.get('bill_number')} is already fully paid")

        # Get balance due
        currency_info = bill_data.get("currency_info", {})
        if currency_info:
            balance_due = bill_data["totals"]["transaction_currency"]["balance_due"]
        else:
            balance_due = bill_data["totals"]["balance_due"]

        # Validate applied amount
        if applied_amount_transaction > balance_due:
            raise ValueError(
                f"Applied amount {applied_amount_transaction} exceeds bill balance due {balance_due} "
                f"for bill {bill_data.get('bill_number')}"
            )

        # Calculate FX gain/loss
        fx_amount, fx_type, fx_details = calculate_fx_gain_loss(
            bill_data, applied_amount_transaction, payment_rate, payment["payment_date"]
        )

        # Track FX
        if fx_type == "GAIN":
            total_fx_gain += fx_amount
        elif fx_type == "LOSS":
            total_fx_loss += fx_amount

        if fx_amount > 0:
            fx_entry = {
                "bill_id": bill_id,
                "bill_number": bill_data.get("bill_number"),
                "fx_type": fx_type,
                "fx_amount": fx_amount,
                "fx_details": fx_details
            }
            fx_entries.append(fx_entry)

            # Update bill FX tracking
            if "fx_tracking" not in bill_data:
                bill_data["fx_tracking"] = {
                    "realized_gain_loss": 0.0,
                    "realized_gain_loss_entries": []
                }

            if fx_type == "GAIN":
                bill_data["fx_tracking"]["realized_gain_loss"] += fx_amount
            else:
                bill_data["fx_tracking"]["realized_gain_loss"] -= fx_amount

            bill_data["fx_tracking"]["realized_gain_loss_entries"].append({
                "payment_id": payment["payment_id"],
                "payment_number": payment["payment_number"],
                "payment_date": payment["payment_date"],
                "fx_type": fx_type,
                "fx_amount": fx_amount,
                "recorded_at": _iso()
            })

        # Update bill amounts
        if currency_info:
            applied_base = round(applied_amount_transaction * payment_rate, 2)

            bill_data["totals"]["transaction_currency"]["paid_amount"] += applied_amount_transaction
            bill_data["totals"]["transaction_currency"]["balance_due"] -= applied_amount_transaction

            bill_data["totals"]["base_currency"]["paid_amount"] += applied_base
            bill_data["totals"]["base_currency"]["balance_due"] -= applied_base

            total_applied_base += applied_base
        else:
            bill_data["totals"]["paid_amount"] += applied_amount_transaction
            bill_data["totals"]["balance_due"] -= applied_amount_transaction
            total_applied_base += applied_amount_transaction

        # Update status
        transaction_balance = bill_data["totals"]["transaction_currency"]["balance_due"] if currency_info else bill_data["totals"]["balance_due"]
        if transaction_balance == 0:
            bill_data["status"] = STATUS_PAID
        elif (bill_data["totals"]["transaction_currency"]["paid_amount"] if currency_info else bill_data["totals"]["paid_amount"]) > 0:
            bill_data["status"] = STATUS_PARTIAL

        # Add payment reference
        if "payments" not in bill_data:
            bill_data["payments"] = []
        bill_data["payments"].append({
            "payment_id": payment["payment_id"],
            "payment_number": payment["payment_number"],
            "payment_date": payment["payment_date"],
            "applied_amount": applied_amount_transaction,
            "applied_at": _iso()
        })

        # Update metadata
        bill_data["metadata"]["updated_at"] = _iso()
        bill_data["metadata"]["version"] += 1

        # Write back with optimistic locking
        try:
            _put_json_with_etag(bill_key, bill_data, etag)
        except ValueError:
            raise ValueError(f"Concurrent modification detected for bill {bill_id}. Please retry.")

        # Track for payment record
        payment["applied_to_bills"].append({
            "bill_id": bill_id,
            "bill_number": bill_data.get("bill_number"),
            "applied_amount": applied_amount_transaction,
            "bill_total": bill_data["totals"]["transaction_currency"]["total_amount"] if currency_info else bill_data["totals"]["total_amount"],
            "remaining_balance": bill_data["totals"]["transaction_currency"]["balance_due"] if currency_info else bill_data["totals"]["balance_due"],
            "fx_gain_loss": fx_amount if fx_amount > 0 else 0.0,
            "fx_type": fx_type
        })

        total_applied_transaction += applied_amount_transaction
        updated_bills.append(bill_data)

    # Update payment totals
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

    return updated_bills, total_applied_transaction, total_applied_base, fx_summary

def create_journal_entry(org_id, payment, vendor):
    """
    Create journal entry for vendor payment with FX gain/loss

    JE Structure (opposite of AR):
    Dr AP (base currency amount from bill)
    Dr/Cr FX Loss/Gain (if applicable)
        Cr Cash (base currency amount paid)
    """

    # Get amounts (ensure proper rounding)
    cash_amount_base = round(payment["totals"]["base_currency"]["total_amount"], 2)
    fx_summary = payment["fx_summary"]

    # Round FX amounts
    total_fx_gain = round(fx_summary["total_fx_gain"], 2)
    total_fx_loss = round(fx_summary["total_fx_loss"], 2)

    # Calculate AP amount from bills (at bill rate, not payment rate)
    # This comes from summing all bill amounts at their original exchange rates
    ap_amount_from_bills = 0.0
    for bill_app in payment["applied_to_bills"]:
        # Get the bill to find its exchange rate
        bill_info = bill_app
        # We need the amount at the BILL rate, which is already tracked
        # The FX details tell us the AP amount
        for fx_entry in fx_summary["fx_entries"]:
            if fx_entry["bill_id"] == bill_app["bill_id"]:
                ap_amount_from_bills += fx_entry["fx_details"]["ap_base_amount"]
                break
        else:
            # No FX entry means same currency, use cash amount
            ap_amount_from_bills += round(bill_app["applied_amount"] * payment["currency_info"]["exchange_rate"], 2)

    ap_amount = round(ap_amount_from_bills, 2)

    # Build journal entry lines
    je_lines = []
    line_num = 1

    # Line 1: Debit AP (amount from bills at bill rate)

    ap_account = vendor.get("ap_account", {})
    je_lines.append({
        "line_number": line_num,
        "account_code": ap_account.get("account_code", "2100"),
        "debit": round(ap_amount, 2),
        "credit": 0.0,
        "description": f"Payment to {vendor['vendor_name']}"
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

    # Last Line: Credit Cash (actual cash paid)
    je_lines.append({
        "line_number": line_num,
        "account_code": payment["paid_from_account"]["account_code"],
        "debit": 0.0,
        "credit": round(cash_amount_base, 2),
        "description": f"Payment {payment['payment_number']} - {vendor['vendor_name']} ({payment['currency_info']['transaction_currency']})"
    })

    # Invoke journal_entry_create Lambda
    je_payload = {
        "organization_id": org_id,
        "entry_date": payment["payment_date"],
        "description": f"Vendor Payment {payment['payment_number']} - {vendor['vendor_name']} (Multi-Currency)",
        "reference_number": payment["payment_number"],
        "source_type": "VENDOR_PAYMENT",
        "source_id": payment["payment_id"],
        "lines": je_lines,
        "user_id": payment["metadata"]["created_by"]
    }

    try:
        import time
        execution = stepfunctions_client.start_execution(
            stateMachineArn=PAYMENT_POSTING_WORKFLOW_ARN,
            name=f'payment-mc-{payment["payment_id"]}-{int(time.time())}',
            input=json.dumps(je_payload)
        )

        return execution['executionArn']  # Return execution ARN instead of journal_entry_id

    except Exception as e:
        raise Exception(f"Failed to start journal entry workflow: {str(e)}")

def update_vendor_balance(org_id, vendor_code, payment_amount):
    """Decrease vendor balance (in base currency)"""
    vendor_key = f"master-data/vendors/{org_id}/{vendor_code}.json"
    vendor_data, etag = _get_json_with_etag(vendor_key)

    if not vendor_data:
        raise ValueError(f"Vendor {vendor_code} not found")

    # Update balance
    vendor_data["balance"]["total_outstanding"] -= payment_amount

    # Decrease from current bucket
    if vendor_data["balance"]["current"] >= payment_amount:
        vendor_data["balance"]["current"] -= payment_amount
    else:
        remaining = payment_amount
        for bucket in ["current", "days_1_30", "days_31_60", "days_61_90", "days_over_90"]:
            if remaining <= 0:
                break
            if vendor_data["balance"][bucket] >= remaining:
                vendor_data["balance"][bucket] -= remaining
                remaining = 0
            else:
                remaining -= vendor_data["balance"][bucket]
                vendor_data["balance"][bucket] = 0

    vendor_data["balance"]["last_updated"] = _iso()
    vendor_data["metadata"]["updated_at"] = _iso()
    vendor_data["metadata"]["version"] += 1

    # Write back
    if etag:
        try:
            _put_json_with_etag(vendor_key, vendor_data, etag)
        except ValueError:
            return update_vendor_balance(org_id, vendor_code, payment_amount)
    else:
        _put_json(vendor_key, vendor_data)

def create_indexes(org_id, payment_id, payment_number, vendor_code, payment_date):
    """Create index files"""
    yyyy, mm, dd = payment_date.split("-")

    vendor_index_key = f"indexes/payments-by-vendor/{org_id}/{vendor_code}/{yyyy}/{mm}/{payment_id}.json"
    _put_json(vendor_index_key, {
        "payment_id": payment_id,
        "payment_number": payment_number,
        "payment_date": payment_date
    })

@xray_recorder.capture("lambda_handler")
def handle_create_internal(event, context):
    """
    Make vendor payment with multi-currency support

    Expected input:
    {
        "organization_id": "org-c3ba6548",
        "vendor_code": "VEN-001",
        "payment_date": "2025-10-30",
        "payment_currency": "GBP",
        "total_amount": 1000.00,
        "payment_method": "check",
        "reference_number": "CHK-001",
        "payment_account_code": "1000",
        "applied_to_bills": [
            {
                "bill_id": "bill-xxx",
                "bill_date": "2025-10-01",
                "applied_amount": 1000.00
            }
        ],
        "user_id": "admin"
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
        required = ["organization_id", "vendor_code", "total_amount", "payment_account_code", "applied_to_bills"]
        missing = [f for f in required if f not in payload]
        if missing:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Missing required fields: {', '.join(missing)}"})
            }

        org_id = payload["organization_id"]
        vendor_code = payload["vendor_code"]
        user_id = payload.get("user_id", "system")
        payment_date = payload.get("payment_date", datetime.date.today().isoformat())

        # Validate total amount
        if payload["total_amount"] <= 0:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": "Payment amount must be greater than 0"})
            }

        # Get vendor
        vendor = get_vendor(org_id, vendor_code)
        if not vendor:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Vendor {vendor_code} not found"})
            }

        # Get exchange rate
        payment_currency = payload.get("payment_currency", vendor.get("currency_code", "USD"))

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
        payment = create_payment_record(org_id, vendor, payload, user_id, BASE_CURRENCY)

        # Set exchange rate info
        payment["currency_info"]["exchange_rate"] = exchange_rate
        payment["currency_info"]["exchange_rate_source"] = rate_source

        # Calculate base currency total
        payment_amount_base = round(payload["total_amount"] * exchange_rate, 2)
        payment["totals"]["base_currency"]["total_amount"] = payment_amount_base
        payment["totals"]["base_currency"]["unapplied_amount"] = payment_amount_base

        # Apply payment to bills with FX calculation
        try:
            updated_bills, total_applied_transaction, total_applied_base, fx_summary = apply_payment_to_bills(
                org_id, payment, payload["applied_to_bills"], exchange_rate
            )
        except ValueError as e:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": str(e)})
            }

        # Create journal entry (with FX gain/loss)
        try:
            je_id = create_journal_entry(org_id, payment, vendor)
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

        # Update vendor balance
        update_vendor_balance(org_id, vendor_code, total_applied_base)

        # Write payment to S3
        yyyy, mm, dd = payment["payment_date"].split("-")
        payment_key = f"transactions/payments/vendor/{org_id}/{yyyy}/{mm}/{payment['payment_id']}.json"
        _put_json(payment_key, payment)

        # Create indexes
        create_indexes(org_id, payment["payment_id"], payment["payment_number"],
                      vendor_code, payment["payment_date"])

        # Success response
        return {
            "statusCode": 201,
            "body": json.dumps({
                "message": "Multi-currency vendor payment made successfully",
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
                "bills_updated": len(updated_bills),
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
