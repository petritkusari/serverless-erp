"""
Account Create Lambda - Refactored with Standard Structure
Handles GL account creation with validation, hierarchy, and indexing
"""

import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json, os, uuid, datetime
from botocore.exceptions import ClientError
import re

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
ACCOUNT_TYPES = {"Asset", "Liability", "Equity", "Revenue", "Expense"}
NORMAL_BALANCE_MAP = {
    "Asset": "Debit",
    "Liability": "Credit",
    "Equity": "Credit",
    "Revenue": "Credit",
    "Expense": "Debit"
}
MAX_HIERARCHY_LEVEL = 5
STATUS_ACTIVE = "active"
STATUS_INACTIVE = "inactive"

# Initialize standard handler
handler_instance = StandardHandler("account_create", "account")


# ---------- UTILS ----------
def _now():
    return datetime.datetime.utcnow()

def _iso():
    return _now().isoformat() + "Z"

def _ymd():
    t = _now()
    return t.strftime("%Y"), t.strftime("%m"), t.strftime("%d")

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

def _safe_head(key):
    """Check if S3 object exists"""
    try:
        return s3.head_object(Bucket=BUCKET, Key=key)
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise


# ---------- VALIDATION ----------
def validate_account_code(account_code):
    """Validate account code format"""
    if not account_code or not isinstance(account_code, str):
        return False, "account_code must be a non-empty string"

    if len(account_code) > 20:
        return False, "account_code cannot exceed 20 characters"

    # Allow alphanumeric and hyphen only
    if not re.match(r'^[A-Za-z0-9\-]+$', account_code):
        return False, "account_code can only contain alphanumeric characters and hyphens"

    return True, None

def validate_account_type(account_type):
    """Validate account type is valid"""
    if account_type not in ACCOUNT_TYPES:
        return False, f"account_type must be one of: {', '.join(ACCOUNT_TYPES)}"
    return True, None

def check_account_exists(org_id, account_code):
    """Check if account already exists"""
    account_key = f"master-data/accounts/{org_id}/{account_code}.json"
    return _safe_head(account_key) is not None

def get_parent_account(org_id, parent_code):
    """Retrieve parent account if specified"""
    if not parent_code:
        return None

    parent_key = f"master-data/accounts/{org_id}/{parent_code}.json"
    parent_data = _get_json(parent_key)

    if not parent_data:
        raise ValueError(f"Parent account '{parent_code}' not found")

    if not parent_data.get("is_active", True):
        raise ValueError(f"Parent account '{parent_code}' is inactive")

    return parent_data

def determine_hierarchy_level(parent_account):
    """Calculate hierarchy level based on parent"""
    if not parent_account:
        return 1

    parent_level = parent_account.get("level", 1)
    child_level = parent_level + 1

    if child_level > MAX_HIERARCHY_LEVEL:
        raise ValueError(f"Maximum hierarchy depth of {MAX_HIERARCHY_LEVEL} exceeded")

    return child_level


# ---------- BUSINESS LOGIC ----------
def create_account_record(org_id, data, user_id, account_id, parent_account, level):
    """Build the account JSON record"""
    account_type = data["account_type"]

    # Determine normal balance based on account type
    normal_balance = NORMAL_BALANCE_MAP[account_type]

    record = {
        "account_id": account_id,
        "organization_id": org_id,
        "account_code": data["account_code"],
        "account_name": data["account_name"],
        "account_type": account_type,
        "account_subtype": data.get("account_subtype", ""),
        "normal_balance": normal_balance,
        "level": level,
        "parent_account_code": data.get("parent_account_code"),
        "parent_account_id": parent_account.get("account_id") if parent_account else None,
        "description": data.get("description", ""),
        "is_active": True,
        "is_system_account": False,
        "allow_manual_entries": data.get("allow_manual_entries", True),
        "currency_code": data.get("currency_code", "EUR"),
        "supports_multi_currency": data.get("supports_multi_currency", False),

        "balance": {
            "debit_balance": 0.00,
            "credit_balance": 0.00,
            "net_balance": 0.00,
            "last_updated": _iso()
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_by": user_id,
            "updated_at": _iso(),
            "version": 1
        },

        "tags": data.get("tags", []),
        "custom_fields": data.get("custom_fields", {})
    }

    return record

def create_indexes(org_id, account_code, account_id, account_type, parent_code):
    """Create index files for fast lookups"""
    index_data = {
        "account_id": account_id,
        "account_code": account_code
    }

    # Index by type
    type_index_key = f"indexes/accounts-by-type/{org_id}/{account_type}/{account_code}.json"
    _put_json(type_index_key, index_data)

    # Index by status (active)
    status_index_key = f"indexes/accounts-by-status/{org_id}/active/{account_code}.json"
    _put_json(status_index_key, index_data)

    # Index by parent (if has parent)
    if parent_code:
        parent_index_key = f"indexes/accounts-by-parent/{org_id}/{parent_code}/{account_code}.json"
        _put_json(parent_index_key, index_data)

def create_audit_log(org_id, account_code, account_id, user_id):
    """Create audit log entry for account creation"""
    yyyy, mm, dd = _ymd()

    audit_data = {
        "event_type": "AccountCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "account_id": account_id,
        "account_code": account_code,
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
    required = ["account_code", "account_name", "account_type"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    account_code = data["account_code"]
    account_type = data["account_type"]
    parent_code = data.get("parent_account_code")

    # Validate account code format
    valid, error = validate_account_code(account_code)
    if not valid:
        raise ValueError(error)

    # Validate account type
    valid, error = validate_account_type(account_type)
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
                    "message": f"Account code '{account_code}' already exists"
                },
                "metadata": {
                    "timestamp": _iso()
                }
            })
        }

    # Get parent account if specified
    parent_account = None
    if parent_code:
        parent_account = get_parent_account(organization_id, parent_code)

    # Determine hierarchy level
    level = determine_hierarchy_level(parent_account)

    # Generate account ID
    account_id = f"acc-{str(uuid.uuid4())[:12]}"

    # Create account record
    account_record = create_account_record(
        organization_id, data, user_context["user_id"],
        account_id, parent_account, level
    )

    # Write account to S3
    account_key = f"master-data/accounts/{organization_id}/{account_code}.json"
    _put_json(account_key, account_record)

    # Create indexes
    create_indexes(organization_id, account_code, account_id, account_type, parent_code)

    # Create audit log
    create_audit_log(organization_id, account_code, account_id, user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "account_id": account_id,
                "account_code": account_code,
                "account_name": account_record["account_name"],
                "account_type": account_type,
                "normal_balance": account_record["normal_balance"],
                "level": level,
                "status": "active",
                "created_at": account_record["metadata"]["created_at"]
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
        "operation": "CREATE",
        "organization_id": "org-c3ba6548",
        "data": {
            "account_code": "1110",
            "account_name": "Petty Cash",
            "account_type": "Asset",
            "account_subtype": "Current Asset",
            "parent_account_code": "1000",
            "description": "Small cash on hand for minor expenses",
            "currency_code": "EUR",
            "allow_manual_entries": true,
            "supports_multi_currency": false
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
