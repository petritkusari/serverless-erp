"""
Account Create Lambda - Refactored with Standard Structure
Handles account creation with validation and indexing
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
handler_instance = StandardHandler("account_update", "account")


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
def validate_account_code(account_code):
    """Validate account code format"""
    if not account_code:
        return False, "Account code is required"

    if len(account_code) > 20:
        return False, "Account code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in account_code):
        return False, "Account code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_account_exists(org_id, account_code):
    """Check if account already exists"""
    account_key = f"master-data/accounts/{org_id}/{account_code}.json"
    existing = _get_json(account_key)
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
def create_account_record(org_id, account_data, user_id):
    """Create account master record"""
    account_id = f"cust-{str(uuid.uuid4())[:12]}"
    account_code = account_data["account_code"]

    # Build account record
    account_record = {
        "account_id": account_id,
        "organization_id": org_id,
        "account_code": account_code,
        "account_name": account_data["account_name"],
        "account_type": account_data.get("account_type", "Business"),

        "contact_info": {
            "email": account_data.get("email", ""),
            "phone": account_data.get("phone", ""),
            "website": account_data.get("website", "")
        },

        "addresses": {
            "billing": account_data.get("billing_address", {}),
            "shipping": account_data.get("shipping_address", account_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": account_data.get("payment_terms", "Net30"),
            "days": account_data.get("payment_days", 30),
            "discount_percent": account_data.get("discount_percent", 0.0),
            "discount_days": account_data.get("discount_days", 0)
        },

        "credit_limit": account_data.get("credit_limit", 0.0),
        "currency_code": account_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": account_data.get("ar_account_code", "1200"),
            "account_name": account_data.get("ar_account_name", "Accounts Receivable")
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

        "status": account_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": account_data.get("tax_id", ""),
            "tax_exempt": account_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": account_data.get("custom_fields", {})
    }

    return account_record

def create_indexes(org_id, account_id, account_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/accounts-by-status/{org_id}/{status}/{account_code}.json"
    _put_json(status_index_key, {
        "account_id": account_id,
        "account_code": account_code
    })

def create_audit_log(org_id, account_id, account_code, account_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "AccountCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "account_id": account_id,
        "account_code": account_code,
        "account_name": account_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/AccountCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for account"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["account_code", "account_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    account_code = data["account_code"]

    # Validate account code format
    valid, error = validate_account_code(account_code)
    if not valid:
        raise ValueError(error)

    # Check if account already exists
    if check_account_exists(organization_id, account_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"Account {account_code} already exists"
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

    # Create account record
    account_record = create_account_record(organization_id, data, user_context["user_id"])

    # Write to S3
    account_key = f"master-data/accounts/{organization_id}/{account_code}.json"
    _put_json(account_key, account_record)

    # Create indexes
    create_indexes(organization_id, account_record["account_id"], account_code, account_record["status"])

    # Create audit log
    create_audit_log(organization_id, account_record["account_id"], account_code,
                    account_record["account_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "account_id": account_record["account_id"],
                "account_code": account_code,
                "account_name": account_record["account_name"],
                "account_type": account_record["account_type"],
                "status": account_record["status"],
                "created_at": account_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": account_key
            }
        })
    }




@xray_recorder.capture("handle_update")
def handle_update(event):
    """Handle UPDATE operation for account"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required field
    if "account_code" not in data:
        raise ValueError("Missing required field: account_code")

    account_code = data["account_code"]

    # Load existing account
    account_key = f"master-data/accounts/{organization_id}/{{entity}_code}.json"
    existing_account = _get_json(account_key)

    if not existing_account:
        return {
            "statusCode": 404,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": "NOT_FOUND",
                    "message": f"Account {{account_code}} not found"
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
        if field == "account_code":
            continue  # Skip the identifier field

        # Get current value (handling nested structures)
        current_value = existing_account.get(field)

        if current_value != value:
            changes[field] = {"old": current_value, "new": value}
            existing_account[field] = value

    if not changes:
        return {
            "statusCode": 200,
            "body": json.dumps({
                "ok": True,
                "message": "No changes detected",
                "data": {
                    "account_id": existing_account["account_id"],
                    "account_code": account_code
                },
                "metadata": {
                    "timestamp": _iso()
                }
            })
        }

    # Update metadata
    existing_account["metadata"]["updated_at"] = _iso()
    existing_account["metadata"]["updated_by"] = user_context["user_id"]
    existing_account["metadata"]["version"] = existing_account["metadata"].get("version", 1) + 1

    # Save updated account
    _put_json(account_key, existing_account)

    # Create update audit log
    yyyy, mm, dd = _iso()[:10].split('-')
    audit_data = {
        "event_type": "AccountUpdated",
        "timestamp": _iso(),
        "organization_id": organization_id,
        "account_id": existing_account["account_id"],
        "account_code": account_code,
        "user_id": user_context["user_id"],
        "changes": changes,
        "event_id": str(uuid.uuid4())[:8]
    }
    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/AccountUpdated/{organization_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)

    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": {
                "account_id": existing_account["account_id"],
                "account_code": account_code,
                "updated_at": existing_account["metadata"]["updated_at"],
                "changes_count": len(changes)
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": account_key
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
            "account_code": "CUST-001",
            "account_name": "Acme Corporation",
            "account_type": "Business",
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
