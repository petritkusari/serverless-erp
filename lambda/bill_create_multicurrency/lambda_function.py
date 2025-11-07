import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

# Import standard handler for request/response formatting
from standard_handler import StandardHandler

# Initialize standard handler
handler_instance = StandardHandler("bill_create_multicurrency", "bill")

def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


import json, os, uuid, datetime, boto3
from s3_paths import get_account_path, get_bill_path
from decimal import Decimal
from botocore.exceptions import ClientError

# ---------- ENV ----------
BUCKET = os.environ.get("BUCKET_NAME", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")
BASE_CURRENCY = os.environ.get("BASE_CURRENCY", "EUR")
EXCHANGE_RATE_LAMBDA = os.environ.get("EXCHANGE_RATE_LAMBDA", "exchange_rate_manage")

# ---------- S3 CLIENT ----------
s3 = boto3.client("s3", region_name=REGION)

# ---------- STEP FUNCTIONS CLIENT ----------
stepfunctions_client = boto3.client("stepfunctions", region_name=REGION)

# Step Functions Workflow ARN
BILL_POSTING_WORKFLOW_ARN = os.environ.get(
    "BILL_POSTING_WORKFLOW_ARN",
    "arn:aws:states:eu-central-1:838559287915:stateMachine:MultiCurrencyBillPostingWorkflow"
)

# ---------- CONSTANTS ----------
STATUS_DRAFT = "draft"
STATUS_OPEN = "open"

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

def _put_json(key, data):
    """Write JSON to S3"""
    resp = s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=json.dumps(data, ensure_ascii=False, indent=2, default=str).encode("utf-8"),
        ContentType="application/json"
    )
    return resp.get("ETag", "").strip('"')

def get_exchange_rate(from_currency, to_currency, rate_date):
    """
    Get exchange rate from S3 (direct read, no Lambda call)
    Returns: (exchange_rate, inverse_rate, rate_date, source)
    """
    if from_currency == to_currency:
        return 1.0, 1.0, rate_date, "SAME_CURRENCY"

    try:
        # Read exchange rate directly from S3
        rate_key = f"master-data/exchange-rates/{from_currency}/{to_currency}/{rate_date}.json"
        rate_data = _get_json(rate_key)

        if rate_data:
            return (
                rate_data["exchange_rate"],
                rate_data.get("inverse_rate", 1.0 / rate_data["exchange_rate"]),
                rate_data["rate_date"],
                rate_data.get("rate_source", "SYSTEM")
            )

        # If exact date not found, try latest rate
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

def validate_vendor(vendor):
    """Validate vendor exists and is active"""
    if not vendor:
        return False, "Vendor not found"

    if vendor.get("status") != "active":
        return False, f"Vendor is not active (status: {vendor.get('status')})"

    return True, None

def get_account(org_id, account_code):
    """Get account record"""
    account_key = f"master-data/accounts/{org_id}/{account_code}.json"
    return _get_json(account_key)

def validate_expense_accounts(org_id, lines):
    """Validate all expense accounts exist and are Expense or Asset accounts"""
    for line in lines:
        account_code = line.get("expense_account_code")
        if not account_code:
            return False, f"Line {line.get('line_number')}: expense_account_code is required"

        account = get_account(org_id, account_code)
        if not account:
            return False, f"Expense account {account_code} not found"

        # Allow both Expense and Asset accounts (for inventory purchases)
        if account.get("account_type") not in ("Expense", "Asset"):
            return False, f"Account {account_code} must be an Expense or Asset account"

        if not account.get("is_active", True):
            return False, f"Account {account_code} is not active"

        # Enrich line with account details
        line["expense_account"] = {
            "account_code": account_code,
            "account_id": account["account_id"],
            "account_name": account["account_name"]
        }

    return True, None

def calculate_bill_totals(lines, tax_rate=0.0):
    """Calculate bill totals in transaction currency"""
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
    """Convert transaction currency totals to base currency"""
    return {
        "subtotal": round(transaction_totals["subtotal"] * exchange_rate, 2),
        "tax_amount": round(transaction_totals["tax_amount"] * exchange_rate, 2),
        "discount_amount": round(transaction_totals["discount_amount"] * exchange_rate, 2),
        "total_amount": round(transaction_totals["total_amount"] * exchange_rate, 2),
        "paid_amount": 0.0,
        "balance_due": round(transaction_totals["balance_due"] * exchange_rate, 2)
    }

def get_next_bill_number(org_id):
    """Get next bill number"""
    year = datetime.datetime.now().year
    return f"BILL-{year}-{str(uuid.uuid4())[:6].upper()}"

def calculate_due_date(bill_date, payment_days):
    """Calculate due date based on payment terms"""
    bill_dt = datetime.datetime.strptime(bill_date, "%Y-%m-%d")
    due_dt = bill_dt + datetime.timedelta(days=payment_days)
    return due_dt.strftime("%Y-%m-%d")

def create_bill_record(org_id, vendor, bill_data, user_id, base_currency, exchange_rate, exchange_rate_date, exchange_rate_source):
    """Create multi-currency bill record"""
    bill_id = f"bill-{str(uuid.uuid4())[:12]}"
    bill_number = get_next_bill_number(org_id)
    bill_date = bill_data.get("bill_date", datetime.date.today().isoformat())
    payment_days = vendor.get("payment_terms", {}).get("days", 30)
    due_date = calculate_due_date(bill_date, payment_days)

    # Get transaction currency
    transaction_currency = bill_data.get("transaction_currency", vendor.get("currency_code", "USD"))

    # Calculate totals in transaction currency
    tax_rate = bill_data.get("tax_rate", 0.0)
    transaction_totals = calculate_bill_totals(bill_data["lines"], tax_rate)

    # Convert to base currency
    base_totals = convert_to_base_currency(transaction_totals, exchange_rate)

    bill_record = {
        "bill_id": bill_id,
        "invoice_type": "purchase",
        "organization_id": org_id,

        "bill_number": bill_number,
        "vendor_invoice_number": bill_data.get("vendor_invoice_number", ""),
        "bill_date": bill_date,
        "due_date": due_date,
        "period": _period_from_date(bill_date),

        "vendor": {
            "vendor_id": vendor["vendor_id"],
            "vendor_code": vendor["vendor_code"],
            "vendor_name": vendor["vendor_name"]
        },

        "lines": bill_data["lines"],

        # Multi-currency support
        "currency_info": {
            "transaction_currency": transaction_currency,
            "base_currency": base_currency,
            "exchange_rate": exchange_rate,
            "exchange_rate_date": exchange_rate_date,
            "exchange_rate_source": exchange_rate_source,
            "inverse_rate": round(1.0 / exchange_rate, 10) if exchange_rate != 0 else 0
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
            "payment_terms": vendor.get("payment_terms", {}).get("term_type", "Net30"),
            "due_days": payment_days
        },

        "status": bill_data.get("status", STATUS_OPEN),

        "journal_entry": {
            "journal_entry_id": None,
            "posted": False,
            "posted_at": None
        },

        "payments": [],

        # FX tracking for future payment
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

        "attachments": bill_data.get("attachments", []),
        "notes": bill_data.get("notes", ""),
        "custom_fields": bill_data.get("custom_fields", {})
    }

    return bill_record

def create_journal_entry(org_id, bill, vendor):
    """
    Create journal entry for multi-currency bill
    All amounts posted in BASE CURRENCY

    Dr Expense/Asset accounts (base currency)
    Dr Tax Receivable (if applicable)
        Cr AP (base currency)
    """

    # Build journal entry lines using BASE CURRENCY amounts
    je_lines = []
    line_num = 1

    # Get base currency totals
    base_totals = bill["totals"]["base_currency"]

    # Lines 1+: Debit Expense/Asset accounts
    for bill_line in bill["lines"]:
        expense_account = bill_line.get("expense_account", {})
        # Convert line total to base currency
        line_total_base = round(bill_line["line_total"] * bill["currency_info"]["exchange_rate"], 2)
        je_lines.append({
            "line_number": line_num,
            "account_code": expense_account["account_code"],
            "debit": line_total_base,
            "credit": 0.0,
            "description": f"{bill_line.get('description', 'Expense')} ({bill['currency_info']['transaction_currency']})"
        })
        line_num += 1

    # Line N: Debit Sales Tax Receivable (if tax amount > 0)
    if base_totals["tax_amount"] > 0:
        je_lines.append({
            "line_number": line_num,
            "account_code": "1400",  # Sales Tax Receivable
            "debit": base_totals["tax_amount"],
            "credit": 0.0,
            "description": "Sales tax receivable"
        })
        line_num += 1

    # Last Line: Credit Accounts Payable (base currency)
    ap_account = vendor.get("ap_account", {})
    je_lines.append({
        "line_number": line_num,
        "account_code": ap_account.get("account_code", "2100"),
        "debit": 0.0,
        "credit": base_totals["total_amount"],
        "description": f"Bill {bill['bill_number']} - {vendor['vendor_name']} ({bill['currency_info']['transaction_currency']})"
    })

    # Invoke journal_entry_create Lambda
    je_payload = {
        "organization_id": org_id,
        "entry_date": bill["bill_date"],
        "description": f"Purchase Bill {bill['bill_number']} - {vendor['vendor_name']} (Multi-Currency)",
        "reference_number": bill["bill_number"],
        "source_type": "PURCHASE_BILL",
        "source_id": bill["bill_id"],
        "lines": je_lines,
        "user_id": bill["metadata"]["created_by"]
    }

    try:
        import time
        execution = stepfunctions_client.start_execution(
            stateMachineArn=BILL_POSTING_WORKFLOW_ARN,
            name=f'bill-mc-{bill["bill_id"]}-{int(time.time())}',
            input=json.dumps(je_payload)
        )

        return execution['executionArn']  # Return execution ARN instead of journal_entry_id

    except Exception as e:
        raise Exception(f"Failed to start journal entry workflow: {str(e)}")

def update_vendor_balance(org_id, vendor_code, bill_amount_base):
    """Update vendor balance in base currency"""
    vendor_key = f"master-data/vendors/{org_id}/{vendor_code}.json"
    vendor_data = _get_json(vendor_key)

    if not vendor_data:
        raise ValueError(f"Vendor {vendor_code} not found")

    # Update balance
    if "balance" not in vendor_data:
        vendor_data["balance"] = {
            "total_outstanding": 0.0,
            "current": 0.0,
            "days_1_30": 0.0,
            "days_31_60": 0.0,
            "days_61_90": 0.0,
            "days_over_90": 0.0,
            "last_updated": _iso()
        }

    vendor_data["balance"]["total_outstanding"] += bill_amount_base
    vendor_data["balance"]["current"] += bill_amount_base
    vendor_data["balance"]["last_updated"] = _iso()

    # Update metadata
    vendor_data["metadata"]["updated_at"] = _iso()
    vendor_data["metadata"]["version"] += 1

    # Write back
    _put_json(vendor_key, vendor_data)

def create_indexes(org_id, bill_id, bill_number, vendor_code, bill_date):
    """Create index files"""
    yyyy, mm, dd = bill_date.split("-")

    # Index by vendor
    vendor_index_key = f"indexes/bills-by-vendor/{org_id}/{vendor_code}/{yyyy}/{mm}/{bill_id}.json"
    _put_json(vendor_index_key, {
        "bill_id": bill_id,
        "bill_number": bill_number,
        "bill_date": bill_date
    })

@xray_recorder.capture("lambda_handler")
def handle_create_internal(event, context):
    """
    Create multi-currency vendor bill

    Expected input:
    {
        "operation": "CREATE_BILL",
        "organization_id": "org-c3ba6548",
        "vendor_code": "VEN-001",
        "vendor_name": "Global Supplier Co",
        "bill_date": "2025-10-30",
        "vendor_invoice_number": "INV-VENDOR-123",
        "transaction_currency": "GBP",
        "lines": [
            {
                "description": "Office Supplies",
                "quantity": 10,
                "unit_price": 50.00,
                "expense_account_code": "6200"
            }
        ],
        "tax_rate": 0.0,
        "notes": "Multi-currency vendor bill",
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
        required = ["organization_id", "vendor_code", "lines"]
        missing = [f for f in required if f not in payload]
        if missing:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Missing required fields: {', '.join(missing)}"})
            }

        org_id = payload["organization_id"]
        vendor_code = payload["vendor_code"]
        user_id = payload.get("user_id", "system")
        bill_date = payload.get("bill_date", datetime.date.today().isoformat())

        # Validate lines
        if not payload["lines"] or len(payload["lines"]) == 0:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": "At least one line item is required"})
            }

        # Get and validate vendor
        vendor = get_vendor(org_id, vendor_code)
        if not vendor:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Vendor {vendor_code} not found"})
            }

        valid, error = validate_vendor(vendor)
        if not valid:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": error})
            }

        # Validate expense accounts
        valid, error = validate_expense_accounts(org_id, payload["lines"])
        if not valid:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": error})
            }

        # Get transaction currency
        transaction_currency = payload.get("transaction_currency", vendor.get("currency_code", "USD"))

        # Get exchange rate
        try:
            exchange_rate, inverse_rate, rate_date, rate_source = get_exchange_rate(
                transaction_currency, BASE_CURRENCY, bill_date
            )
        except Exception as e:
            return {
                "statusCode": 500,
                "body": json.dumps({
                    "error": "Failed to get exchange rate",
                    "message": str(e)
                })
            }

        # Create bill record
        bill = create_bill_record(
            org_id, vendor, payload, user_id,
            BASE_CURRENCY, exchange_rate, rate_date, rate_source
        )

        # Create journal entry (in base currency)
        try:
            je_id = create_journal_entry(org_id, bill, vendor)
            bill["journal_entry"]["journal_entry_id"] = je_id
            bill["journal_entry"]["posted"] = True
            bill["journal_entry"]["posted_at"] = _iso()
        except Exception as e:
            return {
                "statusCode": 500,
                "body": json.dumps({
                    "error": "Failed to create journal entry",
                    "message": str(e)
                })
            }

        # Update vendor balance (in base currency)
        update_vendor_balance(org_id, vendor_code, bill["totals"]["base_currency"]["total_amount"])

        # Write bill to S3
        yyyy, mm, dd = bill["bill_date"].split("-")
        bill_key = f"transactions/bills/purchase/{org_id}/{yyyy}/{mm}/{bill['bill_id']}.json"
        _put_json(bill_key, bill)

        # Create indexes
        create_indexes(org_id, bill["bill_id"], bill["bill_number"], vendor_code, bill["bill_date"])

        # Success response
        return {
            "statusCode": 201,
            "body": json.dumps({
                "message": "Multi-currency vendor bill created successfully",
                "bill_id": bill["bill_id"],
                "bill_number": bill["bill_number"],
                "bill_date": bill["bill_date"],
                "due_date": bill["due_date"],
                "status": bill["status"],
                "transaction_currency": transaction_currency,
                "transaction_amount": bill["totals"]["transaction_currency"]["total_amount"],
                "base_currency": BASE_CURRENCY,
                "base_amount": bill["totals"]["base_currency"]["total_amount"],
                "exchange_rate": exchange_rate,
                "journal_entry_id": bill["journal_entry"]["journal_entry_id"],
                "journal_entry_posted": True,
                "s3_key": bill_key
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
