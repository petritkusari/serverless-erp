"""
MulticurrencyReporting Create Lambda - Refactored with Standard Structure
Handles multicurrency_reporting creation with validation and indexing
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
handler_instance = StandardHandler("multicurrency_reporting_create", "multicurrency_reporting")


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
def validate_multicurrency_reporting_code(multicurrency_reporting_code):
    """Validate multicurrency_reporting code format"""
    if not multicurrency_reporting_code:
        return False, "MulticurrencyReporting code is required"

    if len(multicurrency_reporting_code) > 20:
        return False, "MulticurrencyReporting code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in multicurrency_reporting_code):
        return False, "MulticurrencyReporting code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_multicurrency_reporting_exists(org_id, multicurrency_reporting_code):
    """Check if multicurrency_reporting already exists"""
    multicurrency_reporting_key = f"master-data/multicurrency_reportings/{org_id}/{multicurrency_reporting_code}.json"
    existing = _get_json(multicurrency_reporting_key)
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
def create_multicurrency_reporting_record(org_id, multicurrency_reporting_data, user_id):
    """Create multicurrency_reporting master record"""
    multicurrency_reporting_id = f"cust-{str(uuid.uuid4())[:12]}"
    multicurrency_reporting_code = multicurrency_reporting_data["multicurrency_reporting_code"]

    # Build multicurrency_reporting record
    multicurrency_reporting_record = {
        "multicurrency_reporting_id": multicurrency_reporting_id,
        "organization_id": org_id,
        "multicurrency_reporting_code": multicurrency_reporting_code,
        "multicurrency_reporting_name": multicurrency_reporting_data["multicurrency_reporting_name"],
        "multicurrency_reporting_type": multicurrency_reporting_data.get("multicurrency_reporting_type", "Business"),

        "contact_info": {
            "email": multicurrency_reporting_data.get("email", ""),
            "phone": multicurrency_reporting_data.get("phone", ""),
            "website": multicurrency_reporting_data.get("website", "")
        },

        "addresses": {
            "billing": multicurrency_reporting_data.get("billing_address", {}),
            "shipping": multicurrency_reporting_data.get("shipping_address", multicurrency_reporting_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": multicurrency_reporting_data.get("payment_terms", "Net30"),
            "days": multicurrency_reporting_data.get("payment_days", 30),
            "discount_percent": multicurrency_reporting_data.get("discount_percent", 0.0),
            "discount_days": multicurrency_reporting_data.get("discount_days", 0)
        },

        "credit_limit": multicurrency_reporting_data.get("credit_limit", 0.0),
        "currency_code": multicurrency_reporting_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": multicurrency_reporting_data.get("ar_account_code", "1200"),
            "account_name": multicurrency_reporting_data.get("ar_account_name", "Accounts Receivable")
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

        "status": multicurrency_reporting_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": multicurrency_reporting_data.get("tax_id", ""),
            "tax_exempt": multicurrency_reporting_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": multicurrency_reporting_data.get("custom_fields", {})
    }

    return multicurrency_reporting_record

def create_indexes(org_id, multicurrency_reporting_id, multicurrency_reporting_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/multicurrency_reportings-by-status/{org_id}/{status}/{multicurrency_reporting_code}.json"
    _put_json(status_index_key, {
        "multicurrency_reporting_id": multicurrency_reporting_id,
        "multicurrency_reporting_code": multicurrency_reporting_code
    })

def create_audit_log(org_id, multicurrency_reporting_id, multicurrency_reporting_code, multicurrency_reporting_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "MulticurrencyReportingCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "multicurrency_reporting_id": multicurrency_reporting_id,
        "multicurrency_reporting_code": multicurrency_reporting_code,
        "multicurrency_reporting_name": multicurrency_reporting_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/MulticurrencyReportingCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for multicurrency_reporting"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["multicurrency_reporting_code", "multicurrency_reporting_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    multicurrency_reporting_code = data["multicurrency_reporting_code"]

    # Validate multicurrency_reporting code format
    valid, error = validate_multicurrency_reporting_code(multicurrency_reporting_code)
    if not valid:
        raise ValueError(error)

    # Check if multicurrency_reporting already exists
    if check_multicurrency_reporting_exists(organization_id, multicurrency_reporting_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"MulticurrencyReporting {multicurrency_reporting_code} already exists"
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

    # Create multicurrency_reporting record
    multicurrency_reporting_record = create_multicurrency_reporting_record(organization_id, data, user_context["user_id"])

    # Write to S3
    multicurrency_reporting_key = f"master-data/multicurrency_reportings/{organization_id}/{multicurrency_reporting_code}.json"
    _put_json(multicurrency_reporting_key, multicurrency_reporting_record)

    # Create indexes
    create_indexes(organization_id, multicurrency_reporting_record["multicurrency_reporting_id"], multicurrency_reporting_code, multicurrency_reporting_record["status"])

    # Create audit log
    create_audit_log(organization_id, multicurrency_reporting_record["multicurrency_reporting_id"], multicurrency_reporting_code,
                    multicurrency_reporting_record["multicurrency_reporting_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "multicurrency_reporting_id": multicurrency_reporting_record["multicurrency_reporting_id"],
                "multicurrency_reporting_code": multicurrency_reporting_code,
                "multicurrency_reporting_name": multicurrency_reporting_record["multicurrency_reporting_name"],
                "multicurrency_reporting_type": multicurrency_reporting_record["multicurrency_reporting_type"],
                "status": multicurrency_reporting_record["status"],
                "created_at": multicurrency_reporting_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": multicurrency_reporting_key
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
            "multicurrency_reporting_code": "CUST-001",
            "multicurrency_reporting_name": "Acme Corporation",
            "multicurrency_reporting_type": "Business",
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
