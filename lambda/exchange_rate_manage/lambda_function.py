"""
ExchangeRate Create Lambda - Refactored with Standard Structure
Handles exchange_rate creation with validation and indexing
"""

import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json, os, uuid, datetime
from botocore.exceptions import ClientError

# Import standard handler
from standard_handler import (
    StandardHandler,
    extract_data,
    extract_user_context,
    ERROR_ALREADY_EXISTS
)

# ---------- ENV ----------
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")

# ---------- S3 CLIENT ----------
s3 = boto3.client("s3", region_name=REGION)

# ---------- CONSTANTS ----------
STATUS_ACTIVE = "active"
STATUS_INACTIVE = "inactive"

# Initialize standard handler
handler_instance = StandardHandler("exchange_rate_create", "exchange_rate")


# ---------- UTILS ----------
def _now():
    return datetime.datetime.utcnow()

def _iso():
    return _now().isoformat() + "Z"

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


# ---------- VALIDATION ----------
def validate_exchange_rate_code(exchange_rate_code):
    """Validate exchange_rate code format"""
    if not exchange_rate_code:
        return False, "ExchangeRate code is required"

    if len(exchange_rate_code) > 20:
        return False, "ExchangeRate code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in exchange_rate_code):
        return False, "ExchangeRate code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_exchange_rate_exists(org_id, exchange_rate_code):
    """Check if exchange_rate already exists"""
    exchange_rate_key = f"master-data/exchange_rates/{org_id}/{exchange_rate_code}.json"
    existing = _get_json(exchange_rate_key)
    return existing is not None

def validate_ar_account(org_id, account_code):
    """Validate that AR account exists and is an Asset account"""
    if not account_code:
        return True, None  # AR account is optional, can use default

    account_key = f"master-data/accounts/{org_id}/{account_code}.json"
    account = _get_json(account_key)

    if not account:
        return False, f"AR account {account_code} not found"

    if account.get("account_type") != "Asset":
        return False, f"AR account {account_code} must be an Asset account"

    if account.get("status") != "active":
        return False, f"AR account {account_code} is not active"

    return True, None


# ---------- BUSINESS LOGIC ----------
def create_exchange_rate_record(org_id, exchange_rate_data, user_id):
    """Create exchange_rate master record"""
    exchange_rate_id = f"cust-{str(uuid.uuid4())[:12]}"
    exchange_rate_code = exchange_rate_data["exchange_rate_code"]

    # Build exchange_rate record
    exchange_rate_record = {
        "exchange_rate_id": exchange_rate_id,
        "organization_id": org_id,
        "exchange_rate_code": exchange_rate_code,
        "exchange_rate_name": exchange_rate_data["exchange_rate_name"],
        "exchange_rate_type": exchange_rate_data.get("exchange_rate_type", "Business"),

        "contact_info": {
            "email": exchange_rate_data.get("email", ""),
            "phone": exchange_rate_data.get("phone", ""),
            "website": exchange_rate_data.get("website", "")
        },

        "addresses": {
            "billing": exchange_rate_data.get("billing_address", {}),
            "shipping": exchange_rate_data.get("shipping_address", exchange_rate_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": exchange_rate_data.get("payment_terms", "Net30"),
            "days": exchange_rate_data.get("payment_days", 30),
            "discount_percent": exchange_rate_data.get("discount_percent", 0.0),
            "discount_days": exchange_rate_data.get("discount_days", 0)
        },

        "credit_limit": exchange_rate_data.get("credit_limit", 0.0),
        "currency_code": exchange_rate_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": exchange_rate_data.get("ar_account_code", "1200"),
            "account_name": exchange_rate_data.get("ar_account_name", "Accounts Receivable")
        },

        "balance": {
            "total_outstanding": 0.0,
            "current": 0.0,
            "days_1_30": 0.0,
            "days_31_60": 0.0,
            "days_61_90": 0.0,
            "days_over_90": 0.0,
            "last_updated": _iso()
        },

        "status": exchange_rate_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": exchange_rate_data.get("tax_id", ""),
            "tax_exempt": exchange_rate_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": exchange_rate_data.get("custom_fields", {})
    }

    return exchange_rate_record

def create_indexes(org_id, exchange_rate_id, exchange_rate_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/exchange_rates-by-status/{org_id}/{status}/{exchange_rate_code}.json"
    _put_json(status_index_key, {
        "exchange_rate_id": exchange_rate_id,
        "exchange_rate_code": exchange_rate_code
    })

def create_audit_log(org_id, exchange_rate_id, exchange_rate_code, exchange_rate_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "ExchangeRateCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "exchange_rate_id": exchange_rate_id,
        "exchange_rate_code": exchange_rate_code,
        "exchange_rate_name": exchange_rate_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/ExchangeRateCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for exchange_rate"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["exchange_rate_code", "exchange_rate_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    exchange_rate_code = data["exchange_rate_code"]

    # Validate exchange_rate code format
    valid, error = validate_exchange_rate_code(exchange_rate_code)
    if not valid:
        raise ValueError(error)

    # Check if exchange_rate already exists
    if check_exchange_rate_exists(organization_id, exchange_rate_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"ExchangeRate {exchange_rate_code} already exists"
                },
                "metadata": {
                    "timestamp": _iso()
                }
            })
        }

    # Validate AR account if provided
    ar_account_code = data.get("ar_account_code")
    if ar_account_code:
        valid, error = validate_ar_account(organization_id, ar_account_code)
        if not valid:
            raise ValueError(error)

    # Create exchange_rate record
    exchange_rate_record = create_exchange_rate_record(organization_id, data, user_context["user_id"])

    # Write to S3
    exchange_rate_key = f"master-data/exchange_rates/{organization_id}/{exchange_rate_code}.json"
    _put_json(exchange_rate_key, exchange_rate_record)

    # Create indexes
    create_indexes(organization_id, exchange_rate_record["exchange_rate_id"], exchange_rate_code, exchange_rate_record["status"])

    # Create audit log
    create_audit_log(organization_id, exchange_rate_record["exchange_rate_id"], exchange_rate_code,
                    exchange_rate_record["exchange_rate_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "exchange_rate_id": exchange_rate_record["exchange_rate_id"],
                "exchange_rate_code": exchange_rate_code,
                "exchange_rate_name": exchange_rate_record["exchange_rate_name"],
                "exchange_rate_type": exchange_rate_record["exchange_rate_type"],
                "status": exchange_rate_record["status"],
                "created_at": exchange_rate_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": exchange_rate_key
            }
        })
    }


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler using standard structure

    Standard Request Format:
    {
        "operation": "CREATE",
        "organization_id": "org-c3ba6548",
        "data": {
            "exchange_rate_code": "CUST-001",
            "exchange_rate_name": "Acme Corporation",
            "exchange_rate_type": "Business",
            "email": "billing@acme.com",
            "phone": "+1-555-0100",
            "billing_address": {...},
            "payment_terms": "Net30",
            "credit_limit": 50000.00,
            "currency_code": "USD",
            "ar_account_code": "1200"
        },
        "user_context": {
            "user_id": "usr-123",
            "principal": "admin@example.com"
        }
    }
    """

    # Define operation handlers
    handlers = {
        "CREATE": handle_create
    }

    # Use standard handler to process request
    return handler_instance.handle(event, handlers)
