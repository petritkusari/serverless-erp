"""
Currency Create Lambda - Refactored with Standard Structure
Handles currency creation with validation and indexing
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
handler_instance = StandardHandler("currency_create", "currency")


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
def validate_currency_code(currency_code):
    """Validate currency code format"""
    if not currency_code:
        return False, "Currency code is required"

    if len(currency_code) > 20:
        return False, "Currency code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in currency_code):
        return False, "Currency code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_currency_exists(org_id, currency_code):
    """Check if currency already exists"""
    currency_key = f"master-data/currencys/{org_id}/{currency_code}.json"
    existing = _get_json(currency_key)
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
def create_currency_record(org_id, currency_data, user_id):
    """Create currency master record"""
    currency_id = f"cust-{str(uuid.uuid4())[:12]}"
    currency_code = currency_data["currency_code"]

    # Build currency record
    currency_record = {
        "currency_id": currency_id,
        "organization_id": org_id,
        "currency_code": currency_code,
        "currency_name": currency_data["currency_name"],
        "currency_type": currency_data.get("currency_type", "Business"),

        "contact_info": {
            "email": currency_data.get("email", ""),
            "phone": currency_data.get("phone", ""),
            "website": currency_data.get("website", "")
        },

        "addresses": {
            "billing": currency_data.get("billing_address", {}),
            "shipping": currency_data.get("shipping_address", currency_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": currency_data.get("payment_terms", "Net30"),
            "days": currency_data.get("payment_days", 30),
            "discount_percent": currency_data.get("discount_percent", 0.0),
            "discount_days": currency_data.get("discount_days", 0)
        },

        "credit_limit": currency_data.get("credit_limit", 0.0),
        "currency_code": currency_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": currency_data.get("ar_account_code", "1200"),
            "account_name": currency_data.get("ar_account_name", "Accounts Receivable")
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

        "status": currency_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": currency_data.get("tax_id", ""),
            "tax_exempt": currency_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": currency_data.get("custom_fields", {})
    }

    return currency_record

def create_indexes(org_id, currency_id, currency_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/currencys-by-status/{org_id}/{status}/{currency_code}.json"
    _put_json(status_index_key, {
        "currency_id": currency_id,
        "currency_code": currency_code
    })

def create_audit_log(org_id, currency_id, currency_code, currency_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "CurrencyCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "currency_id": currency_id,
        "currency_code": currency_code,
        "currency_name": currency_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/CurrencyCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for currency"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["currency_code", "currency_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    currency_code = data["currency_code"]

    # Validate currency code format
    valid, error = validate_currency_code(currency_code)
    if not valid:
        raise ValueError(error)

    # Check if currency already exists
    if check_currency_exists(organization_id, currency_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"Currency {currency_code} already exists"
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

    # Create currency record
    currency_record = create_currency_record(organization_id, data, user_context["user_id"])

    # Write to S3
    currency_key = f"master-data/currencys/{organization_id}/{currency_code}.json"
    _put_json(currency_key, currency_record)

    # Create indexes
    create_indexes(organization_id, currency_record["currency_id"], currency_code, currency_record["status"])

    # Create audit log
    create_audit_log(organization_id, currency_record["currency_id"], currency_code,
                    currency_record["currency_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "currency_id": currency_record["currency_id"],
                "currency_code": currency_code,
                "currency_name": currency_record["currency_name"],
                "currency_type": currency_record["currency_type"],
                "status": currency_record["status"],
                "created_at": currency_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": currency_key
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
            "currency_code": "CUST-001",
            "currency_name": "Acme Corporation",
            "currency_type": "Business",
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
