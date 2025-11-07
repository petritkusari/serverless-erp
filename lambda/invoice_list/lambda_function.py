"""
Invoice List Lambda - Refactored with Standard Structure
Handles invoice listing with filtering and pagination
"""

import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json, os
from datetime import datetime
from botocore.exceptions import ClientError

# Import standard handler
from standard_handler import (
    StandardHandler,
    extract_filters,
    extract_pagination,
    build_pagination_response
)

# ---------- ENV ----------
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")

# ---------- S3 CLIENT ----------
s3 = boto3.client("s3", region_name=REGION)

# Initialize standard handler
handler_instance = StandardHandler("invoice_list", "invoice")


# ---------- UTILS ----------
def _get_json(key):
    """Read and parse JSON from S3"""
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
        return json.loads(obj["Body"].read().decode("utf-8"))
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise

def list_s3_objects(prefix):
    """List all objects with a given prefix"""
    objects = []
    paginator = s3.get_paginator('list_objects_v2')

    try:
        pages = paginator.paginate(Bucket=BUCKET, Prefix=prefix)
        for page in pages:
            if 'Contents' in page:
                objects.extend(page['Contents'])
    except ClientError:
        return []

    return objects

def get_invoice_codes_from_index(index_prefix):
    """Get invoice codes from an index"""
    objects = list_s3_objects(index_prefix)
    invoice_codes = []

    for obj in objects:
        key = obj['Key']
        if key.endswith('.json'):
            invoice_code = key.split('/')[-1].replace('.json', '')
            invoice_codes.append(invoice_code)

    return set(invoice_codes)

def get_invoice(org_id, invoice_code):
    """Get full invoice details"""
    invoice_key = f"master-data/invoices/{org_id}/{invoice_code}.json"
    return _get_json(invoice_key)

def filter_by_search(invoices, search_term):
    """Filter invoices by search term (name, code, email)"""
    if not search_term:
        return invoices

    search_lower = search_term.lower()
    filtered = []

    for invoice in invoices:
        if (search_lower in invoice.get("invoice_name", "").lower() or
            search_lower in invoice.get("invoice_code", "").lower() or
            search_lower in invoice.get("contact_info", {}).get("email", "").lower()):
            filtered.append(invoice)

    return filtered

def format_invoice_summary(invoice):
    """Format invoice for list response (summary view)"""
    return {
        "invoice_id": invoice.get("invoice_id"),
        "invoice_code": invoice.get("invoice_code"),
        "invoice_name": invoice.get("invoice_name"),
        "invoice_type": invoice.get("invoice_type"),
        "email": invoice.get("contact_info", {}).get("email"),
        "phone": invoice.get("contact_info", {}).get("phone"),
        "status": invoice.get("status"),
        "total_outstanding": invoice.get("balance", {}).get("total_outstanding"),
        "credit_limit": invoice.get("credit_limit"),
        "currency_code": invoice.get("currency_code")
    }


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_list")
def handle_list(event):
    """Handle LIST operation for invoices"""

    organization_id = event["organization_id"]
    filters = extract_filters(event)
    pagination = extract_pagination(event)

    status = filters.get("status")
    search_term = filters.get("search")
    page = pagination["page"]
    page_size = pagination["page_size"]

    invoice_codes_set = None

    # Strategy 1: Filter by status (uses status index)
    if status:
        index_prefix = f"indexes/invoices-by-status/{organization_id}/{status}/"
        invoice_codes_set = get_invoice_codes_from_index(index_prefix)

    # Get invoice list
    if invoice_codes_set:
        # Use filtered invoice codes
        invoices_list = []
        for invoice_code in invoice_codes_set:
            invoice = get_invoice(organization_id, invoice_code)
            if invoice:
                invoices_list.append(invoice)
    else:
        # List all invoices for organization
        prefix = f"master-data/invoices/{organization_id}/"
        objects = list_s3_objects(prefix)

        invoices_list = []
        for obj in objects:
            if obj['Key'].endswith('.json'):
                invoice = _get_json(obj['Key'])
                if invoice:
                    invoices_list.append(invoice)

    # Apply search filter
    if search_term:
        invoices_list = filter_by_search(invoices_list, search_term)

    # Sort by invoice_name
    invoices_list.sort(key=lambda x: x.get("invoice_name", ""))

    # Format for response
    invoice_summaries = [format_invoice_summary(c) for c in invoices_list]

    # Apply pagination
    start = (page - 1) * page_size
    end = start + page_size
    paginated_invoices = invoice_summaries[start:end]

    # Build pagination metadata
    pagination_meta = {
        "page": page,
        "page_size": page_size,
        "total_count": len(invoice_summaries),
        "total_pages": (len(invoice_summaries) + page_size - 1) // page_size,
        "has_more": end < len(invoice_summaries)
    }

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": paginated_invoices,
            "pagination": pagination_meta,
            "metadata": {
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "organization_id": organization_id,
                "filters_applied": {
                    "status": status,
                    "search": search_term
                }
            }
        })
    }


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler using standard structure

    Standard Request Format:
    {
        "operation": "LIST",
        "organization_id": "org-c3ba6548",
        "filters": {
            "status": "active",
            "search": "acme"
        },
        "pagination": {
            "page": 1,
            "page_size": 50
        }
    }
    """

    # Define operation handlers
    handlers = {
        "LIST": handle_list
    }

    # Use standard handler to process request
    return handler_instance.handle(event, handlers)
