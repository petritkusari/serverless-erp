"""
Product Create Lambda - Refactored with Standard Structure
Handles product creation with validation and indexing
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
handler_instance = StandardHandler("product_update", "product")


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
def validate_product_code(product_code):
    """Validate product code format"""
    if not product_code:
        return False, "Product code is required"

    if len(product_code) > 20:
        return False, "Product code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in product_code):
        return False, "Product code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_product_exists(org_id, product_code):
    """Check if product already exists"""
    product_key = f"master-data/products/{org_id}/{product_code}.json"
    existing = _get_json(product_key)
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
def create_product_record(org_id, product_data, user_id):
    """Create product master record"""
    product_id = f"cust-{str(uuid.uuid4())[:12]}"
    product_code = product_data["product_code"]

    # Build product record
    product_record = {
        "product_id": product_id,
        "organization_id": org_id,
        "product_code": product_code,
        "product_name": product_data["product_name"],
        "product_type": product_data.get("product_type", "Business"),

        "contact_info": {
            "email": product_data.get("email", ""),
            "phone": product_data.get("phone", ""),
            "website": product_data.get("website", "")
        },

        "addresses": {
            "billing": product_data.get("billing_address", {}),
            "shipping": product_data.get("shipping_address", product_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": product_data.get("payment_terms", "Net30"),
            "days": product_data.get("payment_days", 30),
            "discount_percent": product_data.get("discount_percent", 0.0),
            "discount_days": product_data.get("discount_days", 0)
        },

        "credit_limit": product_data.get("credit_limit", 0.0),
        "currency_code": product_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": product_data.get("ar_account_code", "1200"),
            "account_name": product_data.get("ar_account_name", "Accounts Receivable")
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

        "status": product_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": product_data.get("tax_id", ""),
            "tax_exempt": product_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": product_data.get("custom_fields", {})
    }

    return product_record

def create_indexes(org_id, product_id, product_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/products-by-status/{org_id}/{status}/{product_code}.json"
    _put_json(status_index_key, {
        "product_id": product_id,
        "product_code": product_code
    })

def create_audit_log(org_id, product_id, product_code, product_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "ProductCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "product_id": product_id,
        "product_code": product_code,
        "product_name": product_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/ProductCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for product"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["product_code", "product_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    product_code = data["product_code"]

    # Validate product code format
    valid, error = validate_product_code(product_code)
    if not valid:
        raise ValueError(error)

    # Check if product already exists
    if check_product_exists(organization_id, product_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"Product {product_code} already exists"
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

    # Create product record
    product_record = create_product_record(organization_id, data, user_context["user_id"])

    # Write to S3
    product_key = f"master-data/products/{organization_id}/{product_code}.json"
    _put_json(product_key, product_record)

    # Create indexes
    create_indexes(organization_id, product_record["product_id"], product_code, product_record["status"])

    # Create audit log
    create_audit_log(organization_id, product_record["product_id"], product_code,
                    product_record["product_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "product_id": product_record["product_id"],
                "product_code": product_code,
                "product_name": product_record["product_name"],
                "product_type": product_record["product_type"],
                "status": product_record["status"],
                "created_at": product_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": product_key
            }
        })
    }




@xray_recorder.capture("handle_update")
def handle_update(event):
    """Handle UPDATE operation for product"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required field
    if "product_code" not in data:
        raise ValueError("Missing required field: product_code")

    product_code = data["product_code"]

    # Load existing product
    product_key = f"master-data/products/{organization_id}/{{entity}_code}.json"
    existing_product = _get_json(product_key)

    if not existing_product:
        return {
            "statusCode": 404,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": "NOT_FOUND",
                    "message": f"Product {{product_code}} not found"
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
        if field == "product_code":
            continue  # Skip the identifier field

        # Get current value (handling nested structures)
        current_value = existing_product.get(field)

        if current_value != value:
            changes[field] = {"old": current_value, "new": value}
            existing_product[field] = value

    if not changes:
        return {
            "statusCode": 200,
            "body": json.dumps({
                "ok": True,
                "message": "No changes detected",
                "data": {
                    "product_id": existing_product["product_id"],
                    "product_code": product_code
                },
                "metadata": {
                    "timestamp": _iso()
                }
            })
        }

    # Update metadata
    existing_product["metadata"]["updated_at"] = _iso()
    existing_product["metadata"]["updated_by"] = user_context["user_id"]
    existing_product["metadata"]["version"] = existing_product["metadata"].get("version", 1) + 1

    # Save updated product
    _put_json(product_key, existing_product)

    # Create update audit log
    yyyy, mm, dd = _iso()[:10].split('-')
    audit_data = {
        "event_type": "ProductUpdated",
        "timestamp": _iso(),
        "organization_id": organization_id,
        "product_id": existing_product["product_id"],
        "product_code": product_code,
        "user_id": user_context["user_id"],
        "changes": changes,
        "event_id": str(uuid.uuid4())[:8]
    }
    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/ProductUpdated/{organization_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)

    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": {
                "product_id": existing_product["product_id"],
                "product_code": product_code,
                "updated_at": existing_product["metadata"]["updated_at"],
                "changes_count": len(changes)
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": product_key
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
            "product_code": "CUST-001",
            "product_name": "Acme Corporation",
            "product_type": "Business",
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
