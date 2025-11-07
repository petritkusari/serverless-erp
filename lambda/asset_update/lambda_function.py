"""
Asset Create Lambda - Refactored with Standard Structure
Handles asset creation with validation and indexing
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
handler_instance = StandardHandler("asset_update", "asset")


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
def validate_asset_code(asset_code):
    """Validate asset code format"""
    if not asset_code:
        return False, "Asset code is required"

    if len(asset_code) > 20:
        return False, "Asset code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in asset_code):
        return False, "Asset code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_asset_exists(org_id, asset_code):
    """Check if asset already exists"""
    asset_key = f"master-data/assets/{org_id}/{asset_code}.json"
    existing = _get_json(asset_key)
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
def create_asset_record(org_id, asset_data, user_id):
    """Create asset master record"""
    asset_id = f"cust-{str(uuid.uuid4())[:12]}"
    asset_code = asset_data["asset_code"]

    # Build asset record
    asset_record = {
        "asset_id": asset_id,
        "organization_id": org_id,
        "asset_code": asset_code,
        "asset_name": asset_data["asset_name"],
        "asset_type": asset_data.get("asset_type", "Business"),

        "contact_info": {
            "email": asset_data.get("email", ""),
            "phone": asset_data.get("phone", ""),
            "website": asset_data.get("website", "")
        },

        "addresses": {
            "billing": asset_data.get("billing_address", {}),
            "shipping": asset_data.get("shipping_address", asset_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": asset_data.get("payment_terms", "Net30"),
            "days": asset_data.get("payment_days", 30),
            "discount_percent": asset_data.get("discount_percent", 0.0),
            "discount_days": asset_data.get("discount_days", 0)
        },

        "credit_limit": asset_data.get("credit_limit", 0.0),
        "currency_code": asset_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": asset_data.get("ar_account_code", "1200"),
            "account_name": asset_data.get("ar_account_name", "Accounts Receivable")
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

        "status": asset_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": asset_data.get("tax_id", ""),
            "tax_exempt": asset_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": asset_data.get("custom_fields", {})
    }

    return asset_record

def create_indexes(org_id, asset_id, asset_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/assets-by-status/{org_id}/{status}/{asset_code}.json"
    _put_json(status_index_key, {
        "asset_id": asset_id,
        "asset_code": asset_code
    })

def create_audit_log(org_id, asset_id, asset_code, asset_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "AssetCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "asset_id": asset_id,
        "asset_code": asset_code,
        "asset_name": asset_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/AssetCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for asset"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["asset_code", "asset_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    asset_code = data["asset_code"]

    # Validate asset code format
    valid, error = validate_asset_code(asset_code)
    if not valid:
        raise ValueError(error)

    # Check if asset already exists
    if check_asset_exists(organization_id, asset_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"Asset {asset_code} already exists"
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

    # Create asset record
    asset_record = create_asset_record(organization_id, data, user_context["user_id"])

    # Write to S3
    asset_key = f"master-data/assets/{organization_id}/{asset_code}.json"
    _put_json(asset_key, asset_record)

    # Create indexes
    create_indexes(organization_id, asset_record["asset_id"], asset_code, asset_record["status"])

    # Create audit log
    create_audit_log(organization_id, asset_record["asset_id"], asset_code,
                    asset_record["asset_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "asset_id": asset_record["asset_id"],
                "asset_code": asset_code,
                "asset_name": asset_record["asset_name"],
                "asset_type": asset_record["asset_type"],
                "status": asset_record["status"],
                "created_at": asset_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": asset_key
            }
        })
    }




@xray_recorder.capture("handle_update")
def handle_update(event):
    """Handle UPDATE operation for asset"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required field
    if "asset_code" not in data:
        raise ValueError("Missing required field: asset_code")

    asset_code = data["asset_code"]

    # Load existing asset
    asset_key = f"master-data/assets/{organization_id}/{{entity}_code}.json"
    existing_asset = _get_json(asset_key)

    if not existing_asset:
        return {
            "statusCode": 404,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": "NOT_FOUND",
                    "message": f"Asset {{asset_code}} not found"
                },
                "metadata": {
                    "timestamp": _iso()
                }
            })
        }

    # Track changes
    changes = {}

    # Update all non-metadata fields
    for field, value in data.items():
        if field == "asset_code":
            continue  # Skip the identifier field

        # Get current value (handling nested structures)
        current_value = existing_asset.get(field)

        if current_value != value:
            changes[field] = {"old": current_value, "new": value}
            existing_asset[field] = value

    if not changes:
        return {
            "statusCode": 200,
            "body": json.dumps({
                "ok": True,
                "message": "No changes detected",
                "data": {
                    "asset_id": existing_asset["asset_id"],
                    "asset_code": asset_code
                },
                "metadata": {
                    "timestamp": _iso()
                }
            })
        }

    # Update metadata
    existing_asset["metadata"]["updated_at"] = _iso()
    existing_asset["metadata"]["updated_by"] = user_context["user_id"]
    existing_asset["metadata"]["version"] = existing_asset["metadata"].get("version", 1) + 1

    # Save updated asset
    _put_json(asset_key, existing_asset)

    # Create update audit log
    yyyy, mm, dd = _iso()[:10].split('-')
    audit_data = {
        "event_type": "AssetUpdated",
        "timestamp": _iso(),
        "organization_id": organization_id,
        "asset_id": existing_asset["asset_id"],
        "asset_code": asset_code,
        "user_id": user_context["user_id"],
        "changes": changes,
        "event_id": str(uuid.uuid4())[:8]
    }
    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/AssetUpdated/{organization_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)

    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": {
                "asset_id": existing_asset["asset_id"],
                "asset_code": asset_code,
                "updated_at": existing_asset["metadata"]["updated_at"],
                "changes_count": len(changes)
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": asset_key
            }
        })
    }


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler using standard structure

    Standard Request Format:
    {
        "operation": "CREATE" | "UPDATE",
        "organization_id": "org-c3ba6548",
        "data": {
            "asset_code": "CUST-001",
            "asset_name": "Acme Corporation",
            "asset_type": "Business",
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
        "CREATE": handle_create,
        "UPDATE": handle_update
    }

    # Use standard handler to process request
    return handler_instance.handle(event, handlers)
