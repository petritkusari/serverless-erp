"""
Invoice Create Lambda - Refactored with Standard Structure
Handles invoice creation with validation and indexing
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
handler_instance = StandardHandler("invoice_create", "invoice")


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
def validate_invoice_code(invoice_code):
    """Validate invoice code format"""
    if not invoice_code:
        return False, "Invoice code is required"

    if len(invoice_code) > 20:
        return False, "Invoice code must be 20 characters or less"

    # Allow alphanumeric, hyphens, underscores
    if not all(c.isalnum() or c in ('-', '_') for c in invoice_code):
        return False, "Invoice code must contain only letters, numbers, hyphens, and underscores"

    return True, None

def check_invoice_exists(org_id, invoice_code):
    """Check if invoice already exists"""
    invoice_key = f"master-data/invoices/{org_id}/{invoice_code}.json"
    existing = _get_json(invoice_key)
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
def create_invoice_record(org_id, invoice_data, user_id):
    """Create invoice master record"""
    invoice_id = f"cust-{str(uuid.uuid4())[:12]}"
    invoice_code = invoice_data["invoice_code"]

    # Build invoice record
    invoice_record = {
        "invoice_id": invoice_id,
        "organization_id": org_id,
        "invoice_code": invoice_code,
        "invoice_name": invoice_data["invoice_name"],
        "invoice_type": invoice_data.get("invoice_type", "Business"),

        "contact_info": {
            "email": invoice_data.get("email", ""),
            "phone": invoice_data.get("phone", ""),
            "website": invoice_data.get("website", "")
        },

        "addresses": {
            "billing": invoice_data.get("billing_address", {}),
            "shipping": invoice_data.get("shipping_address", invoice_data.get("billing_address", {}))
        },

        "payment_terms": {
            "term_type": invoice_data.get("payment_terms", "Net30"),
            "days": invoice_data.get("payment_days", 30),
            "discount_percent": invoice_data.get("discount_percent", 0.0),
            "discount_days": invoice_data.get("discount_days", 0)
        },

        "credit_limit": invoice_data.get("credit_limit", 0.0),
        "currency_code": invoice_data.get("currency_code", "USD"),

        "ar_account": {
            "account_code": invoice_data.get("ar_account_code", "1200"),
            "account_name": invoice_data.get("ar_account_name", "Accounts Receivable")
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

        "status": invoice_data.get("status", STATUS_ACTIVE),

        "tax_info": {
            "tax_id": invoice_data.get("tax_id", ""),
            "tax_exempt": invoice_data.get("tax_exempt", False)
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "updated_at": _iso(),
            "version": 1
        },

        "custom_fields": invoice_data.get("custom_fields", {})
    }

    return invoice_record

def create_indexes(org_id, invoice_id, invoice_code, status):
    """Create index files for fast lookups"""

    # Index by status (active/inactive)
    status_index_key = f"indexes/invoices-by-status/{org_id}/{status}/{invoice_code}.json"
    _put_json(status_index_key, {
        "invoice_id": invoice_id,
        "invoice_code": invoice_code
    })

def create_audit_log(org_id, invoice_id, invoice_code, invoice_name, user_id):
    """Create audit log entry"""
    yyyy, mm, dd = _iso()[:10].split('-')

    audit_data = {
        "event_type": "InvoiceCreated",
        "timestamp": _iso(),
        "organization_id": org_id,
        "invoice_id": invoice_id,
        "invoice_code": invoice_code,
        "invoice_name": invoice_name,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/InvoiceCreated/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for invoice"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["invoice_code", "invoice_name"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    invoice_code = data["invoice_code"]

    # Validate invoice code format
    valid, error = validate_invoice_code(invoice_code)
    if not valid:
        raise ValueError(error)

    # Check if invoice already exists
    if check_invoice_exists(organization_id, invoice_code):
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_ALREADY_EXISTS,
                    "message": f"Invoice {invoice_code} already exists"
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

    # Create invoice record
    invoice_record = create_invoice_record(organization_id, data, user_context["user_id"])

    # Write to S3
    invoice_key = f"master-data/invoices/{organization_id}/{invoice_code}.json"
    _put_json(invoice_key, invoice_record)

    # Create indexes
    create_indexes(organization_id, invoice_record["invoice_id"], invoice_code, invoice_record["status"])

    # Create audit log
    create_audit_log(organization_id, invoice_record["invoice_id"], invoice_code,
                    invoice_record["invoice_name"], user_context["user_id"])

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "invoice_id": invoice_record["invoice_id"],
                "invoice_code": invoice_code,
                "invoice_name": invoice_record["invoice_name"],
                "invoice_type": invoice_record["invoice_type"],
                "status": invoice_record["status"],
                "created_at": invoice_record["metadata"]["created_at"]
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": invoice_key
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
            "invoice_code": "CUST-001",
            "invoice_name": "Acme Corporation",
            "invoice_type": "Business",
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
