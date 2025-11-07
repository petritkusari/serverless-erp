"""
Vendor Create Lambda - Refactored with Standard Structure
Handles vendor creation with validation and indexing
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
handler_instance = StandardHandler("vendor_create", "vendor")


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
def validate_vendor_code(vendor_code):
    """Validate vendor code format"""
    if not vendor_code:
        return False, "Vendor code is required"

    if len(vendor_code) > 20:
        return False, "Vendor code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in vendor_code):
        return False, "Vendor code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_vendor_exists(org_id, vendor_code):
    """Check if vendor already exists"""
    vendor_key = f"master-data/vendors/{org_id}/{vendor_code}.json"
    existing = _get_json(vendor_key)
    return existing is not None

def validate_ar_account(org_id, account_code):
    """Validate that AP account exists and is an Liability account"""
    if not account_code:
        return True, None  # AP account is optional, can use default

    account_key = f"master-data/accounts/{org_id}/{account_code}.json"
    account = _get_json(account_key)

    if not account:
        return False, f"AP account {account_code} not found"

    if account.get("account_type") != "Liability":
        return False, f"AP account {account_code} must be an Liability account"

    if account.get("status") != "active":
        return False, f"AP account {account_code} is not active"

    return True, None


# ---------- BUSINESS LOGIC ----------
def create_vendor_record(org_id, vendor_data, user_id):
    """Create vendor master record"""
    vendor_id = f"vend-{str(uuid.uuid4())[:12]}"
    vendor_code = vendor_data["vendor_code"]

    # Build vendor record
    vendor_record = {
        "vendor_id": vendor_id,
        "organization_id": org_id,
        "vendor_code": vendor_code,
        "vendor_name": vendor_data["vendor_name"],
        "vendor_type": vendor_data.get("vendor_type", "Business"),

        "contact_info": {
            "email": vendor_data.get("email", ""),
            "phone": vendor_data.get("phone", ""),
            "website": vendor_data.get("website", "")
        },

        "addresses": {
            "billing": vendor_data.get("billing_address", {}),
            "shipping": vendor_data.get("shipping_address", vendor_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": vendor_data.get("payment_terms", "Net30"),
            "days": vendor_data.get("payment_days", 30),
            "discount_percent": vendor_data.get("discount_percent", 0.0),
            "discount_days": vendor_data.get("discount_days", 0)
        },

        "credit_limit": vendor_data.get("credit_limit", 0.0),
        "currency_code": vendor_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": vendor_data.get("ar_account_code", "1200"),
            "account_name": vendor_data.get("ar_account_name", "Accounts Payable")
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

        "status": vendor_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": vendor_data.get("tax_id", ""),
            "tax_exempt": vendor_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": vendor_data.get("custom_fields", {})
    }

    return vendor_record

def create_indexes(org_id, vendor_id, vendor_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/vendors-by-status/{org_id}/{status}/{vendor_code}.json"
    _put_json(status_index_key, {
        "vendor_id": vendor_id,
        "vendor_code": vendor_code
    })

def create_audit_log(org_id, vendor_id, vendor_code, vendor_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "VendorCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "vendor_id": vendor_id,
        "vendor_code": vendor_code,
        "vendor_name": vendor_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/VendorCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for vendor"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["vendor_code", "vendor_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    vendor_code = data["vendor_code"]

    # Validate vendor code format
    valid, error = validate_vendor_code(vendor_code)
    if not valid:
        raise ValueError(error)

    # Check if vendor already exists
    if check_vendor_exists(organization_id, vendor_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"Vendor {vendor_code} already exists"
                },
                "metadata": {
                    "timestamp": _iso()
                }
            })
        }

    # Validate AP account if provided
    ar_account_code = data.get("ar_account_code")
    if ar_account_code:
        valid, error = validate_ar_account(organization_id, ar_account_code)
        if not valid:
            raise ValueError(error)

    # Create vendor record
    vendor_record = create_vendor_record(organization_id, data, user_context["user_id"])

    # Write to S3
    vendor_key = f"master-data/vendors/{organization_id}/{vendor_code}.json"
    _put_json(vendor_key, vendor_record)

    # Create indexes
    create_indexes(organization_id, vendor_record["vendor_id"], vendor_code, vendor_record["status"])

    # Create audit log
    create_audit_log(organization_id, vendor_record["vendor_id"], vendor_code,
                    vendor_record["vendor_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "vendor_id": vendor_record["vendor_id"],
                "vendor_code": vendor_code,
                "vendor_name": vendor_record["vendor_name"],
                "vendor_type": vendor_record["vendor_type"],
                "status": vendor_record["status"],
                "created_at": vendor_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": vendor_key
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
            "vendor_code": "CUST-001",
            "vendor_name": "Acme Corporation",
            "vendor_type": "Business",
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
