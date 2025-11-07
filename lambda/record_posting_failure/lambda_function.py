"""
Posting Create Lambda - Refactored with Standard Structure
Handles posting creation with validation and indexing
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
handler_instance = StandardHandler("posting_create", "posting")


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
def validate_posting_code(posting_code):
    """Validate posting code format"""
    if not posting_code:
        return False, "Posting code is required"

    if len(posting_code) > 20:
        return False, "Posting code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in posting_code):
        return False, "Posting code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_posting_exists(org_id, posting_code):
    """Check if posting already exists"""
    posting_key = f"master-data/postings/{org_id}/{posting_code}.json"
    existing = _get_json(posting_key)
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
def create_posting_record(org_id, posting_data, user_id):
    """Create posting master record"""
    posting_id = f"cust-{str(uuid.uuid4())[:12]}"
    posting_code = posting_data["posting_code"]

    # Build posting record
    posting_record = {
        "posting_id": posting_id,
        "organization_id": org_id,
        "posting_code": posting_code,
        "posting_name": posting_data["posting_name"],
        "posting_type": posting_data.get("posting_type", "Business"),

        "contact_info": {
            "email": posting_data.get("email", ""),
            "phone": posting_data.get("phone", ""),
            "website": posting_data.get("website", "")
        },

        "addresses": {
            "billing": posting_data.get("billing_address", {}),
            "shipping": posting_data.get("shipping_address", posting_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": posting_data.get("payment_terms", "Net30"),
            "days": posting_data.get("payment_days", 30),
            "discount_percent": posting_data.get("discount_percent", 0.0),
            "discount_days": posting_data.get("discount_days", 0)
        },

        "credit_limit": posting_data.get("credit_limit", 0.0),
        "currency_code": posting_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": posting_data.get("ar_account_code", "1200"),
            "account_name": posting_data.get("ar_account_name", "Accounts Receivable")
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

        "status": posting_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": posting_data.get("tax_id", ""),
            "tax_exempt": posting_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": posting_data.get("custom_fields", {})
    }

    return posting_record

def create_indexes(org_id, posting_id, posting_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/postings-by-status/{org_id}/{status}/{posting_code}.json"
    _put_json(status_index_key, {
        "posting_id": posting_id,
        "posting_code": posting_code
    })

def create_audit_log(org_id, posting_id, posting_code, posting_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "PostingCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "posting_id": posting_id,
        "posting_code": posting_code,
        "posting_name": posting_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/PostingCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for posting"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["posting_code", "posting_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    posting_code = data["posting_code"]

    # Validate posting code format
    valid, error = validate_posting_code(posting_code)
    if not valid:
        raise ValueError(error)

    # Check if posting already exists
    if check_posting_exists(organization_id, posting_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"Posting {posting_code} already exists"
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

    # Create posting record
    posting_record = create_posting_record(organization_id, data, user_context["user_id"])

    # Write to S3
    posting_key = f"master-data/postings/{organization_id}/{posting_code}.json"
    _put_json(posting_key, posting_record)

    # Create indexes
    create_indexes(organization_id, posting_record["posting_id"], posting_code, posting_record["status"])

    # Create audit log
    create_audit_log(organization_id, posting_record["posting_id"], posting_code,
                    posting_record["posting_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "posting_id": posting_record["posting_id"],
                "posting_code": posting_code,
                "posting_name": posting_record["posting_name"],
                "posting_type": posting_record["posting_type"],
                "status": posting_record["status"],
                "created_at": posting_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": posting_key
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
            "posting_code": "CUST-001",
            "posting_name": "Acme Corporation",
            "posting_type": "Business",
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
