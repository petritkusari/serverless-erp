"""
CycleCountVariance Create Lambda - Refactored with Standard Structure
Handles cycle_count_variance creation with validation and indexing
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
handler_instance = StandardHandler("cycle_count_variance_create", "cycle_count_variance")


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
def validate_cycle_count_variance_code(cycle_count_variance_code):
    """Validate cycle_count_variance code format"""
    if not cycle_count_variance_code:
        return False, "CycleCountVariance code is required"

    if len(cycle_count_variance_code) > 20:
        return False, "CycleCountVariance code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in cycle_count_variance_code):
        return False, "CycleCountVariance code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_cycle_count_variance_exists(org_id, cycle_count_variance_code):
    """Check if cycle_count_variance already exists"""
    cycle_count_variance_key = f"master-data/cycle_count_variances/{org_id}/{cycle_count_variance_code}.json"
    existing = _get_json(cycle_count_variance_key)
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
def create_cycle_count_variance_record(org_id, cycle_count_variance_data, user_id):
    """Create cycle_count_variance master record"""
    cycle_count_variance_id = f"cust-{str(uuid.uuid4())[:12]}"
    cycle_count_variance_code = cycle_count_variance_data["cycle_count_variance_code"]

    # Build cycle_count_variance record
    cycle_count_variance_record = {
        "cycle_count_variance_id": cycle_count_variance_id,
        "organization_id": org_id,
        "cycle_count_variance_code": cycle_count_variance_code,
        "cycle_count_variance_name": cycle_count_variance_data["cycle_count_variance_name"],
        "cycle_count_variance_type": cycle_count_variance_data.get("cycle_count_variance_type", "Business"),

        "contact_info": {
            "email": cycle_count_variance_data.get("email", ""),
            "phone": cycle_count_variance_data.get("phone", ""),
            "website": cycle_count_variance_data.get("website", "")
        },

        "addresses": {
            "billing": cycle_count_variance_data.get("billing_address", {}),
            "shipping": cycle_count_variance_data.get("shipping_address", cycle_count_variance_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": cycle_count_variance_data.get("payment_terms", "Net30"),
            "days": cycle_count_variance_data.get("payment_days", 30),
            "discount_percent": cycle_count_variance_data.get("discount_percent", 0.0),
            "discount_days": cycle_count_variance_data.get("discount_days", 0)
        },

        "credit_limit": cycle_count_variance_data.get("credit_limit", 0.0),
        "currency_code": cycle_count_variance_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": cycle_count_variance_data.get("ar_account_code", "1200"),
            "account_name": cycle_count_variance_data.get("ar_account_name", "Accounts Receivable")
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

        "status": cycle_count_variance_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": cycle_count_variance_data.get("tax_id", ""),
            "tax_exempt": cycle_count_variance_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": cycle_count_variance_data.get("custom_fields", {})
    }

    return cycle_count_variance_record

def create_indexes(org_id, cycle_count_variance_id, cycle_count_variance_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/cycle_count_variances-by-status/{org_id}/{status}/{cycle_count_variance_code}.json"
    _put_json(status_index_key, {
        "cycle_count_variance_id": cycle_count_variance_id,
        "cycle_count_variance_code": cycle_count_variance_code
    })

def create_audit_log(org_id, cycle_count_variance_id, cycle_count_variance_code, cycle_count_variance_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "CycleCountVarianceCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "cycle_count_variance_id": cycle_count_variance_id,
        "cycle_count_variance_code": cycle_count_variance_code,
        "cycle_count_variance_name": cycle_count_variance_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/CycleCountVarianceCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for cycle_count_variance"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["cycle_count_variance_code", "cycle_count_variance_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    cycle_count_variance_code = data["cycle_count_variance_code"]

    # Validate cycle_count_variance code format
    valid, error = validate_cycle_count_variance_code(cycle_count_variance_code)
    if not valid:
        raise ValueError(error)

    # Check if cycle_count_variance already exists
    if check_cycle_count_variance_exists(organization_id, cycle_count_variance_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"CycleCountVariance {cycle_count_variance_code} already exists"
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

    # Create cycle_count_variance record
    cycle_count_variance_record = create_cycle_count_variance_record(organization_id, data, user_context["user_id"])

    # Write to S3
    cycle_count_variance_key = f"master-data/cycle_count_variances/{organization_id}/{cycle_count_variance_code}.json"
    _put_json(cycle_count_variance_key, cycle_count_variance_record)

    # Create indexes
    create_indexes(organization_id, cycle_count_variance_record["cycle_count_variance_id"], cycle_count_variance_code, cycle_count_variance_record["status"])

    # Create audit log
    create_audit_log(organization_id, cycle_count_variance_record["cycle_count_variance_id"], cycle_count_variance_code,
                    cycle_count_variance_record["cycle_count_variance_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "cycle_count_variance_id": cycle_count_variance_record["cycle_count_variance_id"],
                "cycle_count_variance_code": cycle_count_variance_code,
                "cycle_count_variance_name": cycle_count_variance_record["cycle_count_variance_name"],
                "cycle_count_variance_type": cycle_count_variance_record["cycle_count_variance_type"],
                "status": cycle_count_variance_record["status"],
                "created_at": cycle_count_variance_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": cycle_count_variance_key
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
            "cycle_count_variance_code": "CUST-001",
            "cycle_count_variance_name": "Acme Corporation",
            "cycle_count_variance_type": "Business",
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
