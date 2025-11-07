"""
Inventory Create Lambda - Refactored with Standard Structure
Handles inventory creation with validation and indexing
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
handler_instance = StandardHandler("inventory_create", "inventory")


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
def validate_inventory_code(inventory_code):
    """Validate inventory code format"""
    if not inventory_code:
        return False, "Inventory code is required"

    if len(inventory_code) > 20:
        return False, "Inventory code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in inventory_code):
        return False, "Inventory code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_inventory_exists(org_id, inventory_code):
    """Check if inventory already exists"""
    inventory_key = f"master-data/inventorys/{org_id}/{inventory_code}.json"
    existing = _get_json(inventory_key)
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
def create_inventory_record(org_id, inventory_data, user_id):
    """Create inventory master record"""
    inventory_id = f"cust-{str(uuid.uuid4())[:12]}"
    inventory_code = inventory_data["inventory_code"]

    # Build inventory record
    inventory_record = {
        "inventory_id": inventory_id,
        "organization_id": org_id,
        "inventory_code": inventory_code,
        "inventory_name": inventory_data["inventory_name"],
        "inventory_type": inventory_data.get("inventory_type", "Business"),

        "contact_info": {
            "email": inventory_data.get("email", ""),
            "phone": inventory_data.get("phone", ""),
            "website": inventory_data.get("website", "")
        },

        "addresses": {
            "billing": inventory_data.get("billing_address", {}),
            "shipping": inventory_data.get("shipping_address", inventory_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": inventory_data.get("payment_terms", "Net30"),
            "days": inventory_data.get("payment_days", 30),
            "discount_percent": inventory_data.get("discount_percent", 0.0),
            "discount_days": inventory_data.get("discount_days", 0)
        },

        "credit_limit": inventory_data.get("credit_limit", 0.0),
        "currency_code": inventory_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": inventory_data.get("ar_account_code", "1200"),
            "account_name": inventory_data.get("ar_account_name", "Accounts Receivable")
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

        "status": inventory_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": inventory_data.get("tax_id", ""),
            "tax_exempt": inventory_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": inventory_data.get("custom_fields", {})
    }

    return inventory_record

def create_indexes(org_id, inventory_id, inventory_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/inventorys-by-status/{org_id}/{status}/{inventory_code}.json"
    _put_json(status_index_key, {
        "inventory_id": inventory_id,
        "inventory_code": inventory_code
    })

def create_audit_log(org_id, inventory_id, inventory_code, inventory_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "InventoryCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "inventory_id": inventory_id,
        "inventory_code": inventory_code,
        "inventory_name": inventory_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/InventoryCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for inventory"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["inventory_code", "inventory_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    inventory_code = data["inventory_code"]

    # Validate inventory code format
    valid, error = validate_inventory_code(inventory_code)
    if not valid:
        raise ValueError(error)

    # Check if inventory already exists
    if check_inventory_exists(organization_id, inventory_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"Inventory {inventory_code} already exists"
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

    # Create inventory record
    inventory_record = create_inventory_record(organization_id, data, user_context["user_id"])

    # Write to S3
    inventory_key = f"master-data/inventorys/{organization_id}/{inventory_code}.json"
    _put_json(inventory_key, inventory_record)

    # Create indexes
    create_indexes(organization_id, inventory_record["inventory_id"], inventory_code, inventory_record["status"])

    # Create audit log
    create_audit_log(organization_id, inventory_record["inventory_id"], inventory_code,
                    inventory_record["inventory_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "inventory_id": inventory_record["inventory_id"],
                "inventory_code": inventory_code,
                "inventory_name": inventory_record["inventory_name"],
                "inventory_type": inventory_record["inventory_type"],
                "status": inventory_record["status"],
                "created_at": inventory_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": inventory_key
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
            "inventory_code": "CUST-001",
            "inventory_name": "Acme Corporation",
            "inventory_type": "Business",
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
