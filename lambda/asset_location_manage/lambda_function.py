"""
AssetLocation Create Lambda - Refactored with Standard Structure
Handles asset_location creation with validation and indexing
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
handler_instance = StandardHandler("asset_location_create", "asset_location")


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
def validate_asset_location_code(asset_location_code):
    """Validate asset_location code format"""
    if not asset_location_code:
        return False, "AssetLocation code is required"

    if len(asset_location_code) > 20:
        return False, "AssetLocation code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in asset_location_code):
        return False, "AssetLocation code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_asset_location_exists(org_id, asset_location_code):
    """Check if asset_location already exists"""
    asset_location_key = f"master-data/asset_locations/{org_id}/{asset_location_code}.json"
    existing = _get_json(asset_location_key)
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
def create_asset_location_record(org_id, asset_location_data, user_id):
    """Create asset_location master record"""
    asset_location_id = f"cust-{str(uuid.uuid4())[:12]}"
    asset_location_code = asset_location_data["asset_location_code"]

    # Build asset_location record
    asset_location_record = {
        "asset_location_id": asset_location_id,
        "organization_id": org_id,
        "asset_location_code": asset_location_code,
        "asset_location_name": asset_location_data["asset_location_name"],
        "asset_location_type": asset_location_data.get("asset_location_type", "Business"),

        "contact_info": {
            "email": asset_location_data.get("email", ""),
            "phone": asset_location_data.get("phone", ""),
            "website": asset_location_data.get("website", "")
        },

        "addresses": {
            "billing": asset_location_data.get("billing_address", {}),
            "shipping": asset_location_data.get("shipping_address", asset_location_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": asset_location_data.get("payment_terms", "Net30"),
            "days": asset_location_data.get("payment_days", 30),
            "discount_percent": asset_location_data.get("discount_percent", 0.0),
            "discount_days": asset_location_data.get("discount_days", 0)
        },

        "credit_limit": asset_location_data.get("credit_limit", 0.0),
        "currency_code": asset_location_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": asset_location_data.get("ar_account_code", "1200"),
            "account_name": asset_location_data.get("ar_account_name", "Accounts Receivable")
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

        "status": asset_location_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": asset_location_data.get("tax_id", ""),
            "tax_exempt": asset_location_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": asset_location_data.get("custom_fields", {})
    }

    return asset_location_record

def create_indexes(org_id, asset_location_id, asset_location_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/asset_locations-by-status/{org_id}/{status}/{asset_location_code}.json"
    _put_json(status_index_key, {
        "asset_location_id": asset_location_id,
        "asset_location_code": asset_location_code
    })

def create_audit_log(org_id, asset_location_id, asset_location_code, asset_location_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "AssetLocationCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "asset_location_id": asset_location_id,
        "asset_location_code": asset_location_code,
        "asset_location_name": asset_location_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/AssetLocationCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for asset_location"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["asset_location_code", "asset_location_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    asset_location_code = data["asset_location_code"]

    # Validate asset_location code format
    valid, error = validate_asset_location_code(asset_location_code)
    if not valid:
        raise ValueError(error)

    # Check if asset_location already exists
    if check_asset_location_exists(organization_id, asset_location_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"AssetLocation {asset_location_code} already exists"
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

    # Create asset_location record
    asset_location_record = create_asset_location_record(organization_id, data, user_context["user_id"])

    # Write to S3
    asset_location_key = f"master-data/asset_locations/{organization_id}/{asset_location_code}.json"
    _put_json(asset_location_key, asset_location_record)

    # Create indexes
    create_indexes(organization_id, asset_location_record["asset_location_id"], asset_location_code, asset_location_record["status"])

    # Create audit log
    create_audit_log(organization_id, asset_location_record["asset_location_id"], asset_location_code,
                    asset_location_record["asset_location_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "asset_location_id": asset_location_record["asset_location_id"],
                "asset_location_code": asset_location_code,
                "asset_location_name": asset_location_record["asset_location_name"],
                "asset_location_type": asset_location_record["asset_location_type"],
                "status": asset_location_record["status"],
                "created_at": asset_location_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": asset_location_key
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
            "asset_location_code": "CUST-001",
            "asset_location_name": "Acme Corporation",
            "asset_location_type": "Business",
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
