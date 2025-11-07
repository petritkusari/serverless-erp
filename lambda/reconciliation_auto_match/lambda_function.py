"""
Reconciliation Create Lambda - Refactored with Standard Structure
Handles reconciliation creation with validation and indexing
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
handler_instance = StandardHandler("reconciliation_create", "reconciliation")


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
def validate_reconciliation_code(reconciliation_code):
    """Validate reconciliation code format"""
    if not reconciliation_code:
        return False, "Reconciliation code is required"

    if len(reconciliation_code) > 20:
        return False, "Reconciliation code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in reconciliation_code):
        return False, "Reconciliation code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_reconciliation_exists(org_id, reconciliation_code):
    """Check if reconciliation already exists"""
    reconciliation_key = f"master-data/reconciliations/{org_id}/{reconciliation_code}.json"
    existing = _get_json(reconciliation_key)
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
def create_reconciliation_record(org_id, reconciliation_data, user_id):
    """Create reconciliation master record"""
    reconciliation_id = f"cust-{str(uuid.uuid4())[:12]}"
    reconciliation_code = reconciliation_data["reconciliation_code"]

    # Build reconciliation record
    reconciliation_record = {
        "reconciliation_id": reconciliation_id,
        "organization_id": org_id,
        "reconciliation_code": reconciliation_code,
        "reconciliation_name": reconciliation_data["reconciliation_name"],
        "reconciliation_type": reconciliation_data.get("reconciliation_type", "Business"),

        "contact_info": {
            "email": reconciliation_data.get("email", ""),
            "phone": reconciliation_data.get("phone", ""),
            "website": reconciliation_data.get("website", "")
        },

        "addresses": {
            "billing": reconciliation_data.get("billing_address", {}),
            "shipping": reconciliation_data.get("shipping_address", reconciliation_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": reconciliation_data.get("payment_terms", "Net30"),
            "days": reconciliation_data.get("payment_days", 30),
            "discount_percent": reconciliation_data.get("discount_percent", 0.0),
            "discount_days": reconciliation_data.get("discount_days", 0)
        },

        "credit_limit": reconciliation_data.get("credit_limit", 0.0),
        "currency_code": reconciliation_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": reconciliation_data.get("ar_account_code", "1200"),
            "account_name": reconciliation_data.get("ar_account_name", "Accounts Receivable")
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

        "status": reconciliation_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": reconciliation_data.get("tax_id", ""),
            "tax_exempt": reconciliation_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": reconciliation_data.get("custom_fields", {})
    }

    return reconciliation_record

def create_indexes(org_id, reconciliation_id, reconciliation_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/reconciliations-by-status/{org_id}/{status}/{reconciliation_code}.json"
    _put_json(status_index_key, {
        "reconciliation_id": reconciliation_id,
        "reconciliation_code": reconciliation_code
    })

def create_audit_log(org_id, reconciliation_id, reconciliation_code, reconciliation_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "ReconciliationCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "reconciliation_id": reconciliation_id,
        "reconciliation_code": reconciliation_code,
        "reconciliation_name": reconciliation_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/ReconciliationCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for reconciliation"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["reconciliation_code", "reconciliation_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    reconciliation_code = data["reconciliation_code"]

    # Validate reconciliation code format
    valid, error = validate_reconciliation_code(reconciliation_code)
    if not valid:
        raise ValueError(error)

    # Check if reconciliation already exists
    if check_reconciliation_exists(organization_id, reconciliation_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"Reconciliation {reconciliation_code} already exists"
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

    # Create reconciliation record
    reconciliation_record = create_reconciliation_record(organization_id, data, user_context["user_id"])

    # Write to S3
    reconciliation_key = f"master-data/reconciliations/{organization_id}/{reconciliation_code}.json"
    _put_json(reconciliation_key, reconciliation_record)

    # Create indexes
    create_indexes(organization_id, reconciliation_record["reconciliation_id"], reconciliation_code, reconciliation_record["status"])

    # Create audit log
    create_audit_log(organization_id, reconciliation_record["reconciliation_id"], reconciliation_code,
                    reconciliation_record["reconciliation_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "reconciliation_id": reconciliation_record["reconciliation_id"],
                "reconciliation_code": reconciliation_code,
                "reconciliation_name": reconciliation_record["reconciliation_name"],
                "reconciliation_type": reconciliation_record["reconciliation_type"],
                "status": reconciliation_record["status"],
                "created_at": reconciliation_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": reconciliation_key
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
            "reconciliation_code": "CUST-001",
            "reconciliation_name": "Acme Corporation",
            "reconciliation_type": "Business",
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
