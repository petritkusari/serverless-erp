"""
Payment Create Lambda - Refactored with Standard Structure
Handles payment creation with validation and indexing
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
handler_instance = StandardHandler("payment_create", "payment")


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
def validate_payment_code(payment_code):
    """Validate payment code format"""
    if not payment_code:
        return False, "Payment code is required"

    if len(payment_code) > 20:
        return False, "Payment code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in payment_code):
        return False, "Payment code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_payment_exists(org_id, payment_code):
    """Check if payment already exists"""
    payment_key = f"master-data/payments/{org_id}/{payment_code}.json"
    existing = _get_json(payment_key)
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
def create_payment_record(org_id, payment_data, user_id):
    """Create payment master record"""
    payment_id = f"cust-{str(uuid.uuid4())[:12]}"
    payment_code = payment_data["payment_code"]

    # Build payment record
    payment_record = {
        "payment_id": payment_id,
        "organization_id": org_id,
        "payment_code": payment_code,
        "payment_name": payment_data["payment_name"],
        "payment_type": payment_data.get("payment_type", "Business"),

        "contact_info": {
            "email": payment_data.get("email", ""),
            "phone": payment_data.get("phone", ""),
            "website": payment_data.get("website", "")
        },

        "addresses": {
            "billing": payment_data.get("billing_address", {}),
            "shipping": payment_data.get("shipping_address", payment_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": payment_data.get("payment_terms", "Net30"),
            "days": payment_data.get("payment_days", 30),
            "discount_percent": payment_data.get("discount_percent", 0.0),
            "discount_days": payment_data.get("discount_days", 0)
        },

        "credit_limit": payment_data.get("credit_limit", 0.0),
        "currency_code": payment_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": payment_data.get("ar_account_code", "1200"),
            "account_name": payment_data.get("ar_account_name", "Accounts Receivable")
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

        "status": payment_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": payment_data.get("tax_id", ""),
            "tax_exempt": payment_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": payment_data.get("custom_fields", {})
    }

    return payment_record

def create_indexes(org_id, payment_id, payment_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/payments-by-status/{org_id}/{status}/{payment_code}.json"
    _put_json(status_index_key, {
        "payment_id": payment_id,
        "payment_code": payment_code
    })

def create_audit_log(org_id, payment_id, payment_code, payment_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "PaymentCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "payment_id": payment_id,
        "payment_code": payment_code,
        "payment_name": payment_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/PaymentCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for payment"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["payment_code", "payment_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    payment_code = data["payment_code"]

    # Validate payment code format
    valid, error = validate_payment_code(payment_code)
    if not valid:
        raise ValueError(error)

    # Check if payment already exists
    if check_payment_exists(organization_id, payment_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"Payment {payment_code} already exists"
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

    # Create payment record
    payment_record = create_payment_record(organization_id, data, user_context["user_id"])

    # Write to S3
    payment_key = f"master-data/payments/{organization_id}/{payment_code}.json"
    _put_json(payment_key, payment_record)

    # Create indexes
    create_indexes(organization_id, payment_record["payment_id"], payment_code, payment_record["status"])

    # Create audit log
    create_audit_log(organization_id, payment_record["payment_id"], payment_code,
                    payment_record["payment_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "payment_id": payment_record["payment_id"],
                "payment_code": payment_code,
                "payment_name": payment_record["payment_name"],
                "payment_type": payment_record["payment_type"],
                "status": payment_record["status"],
                "created_at": payment_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": payment_key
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
            "payment_code": "CUST-001",
            "payment_name": "Acme Corporation",
            "payment_type": "Business",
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
