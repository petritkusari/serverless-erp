"""
Bill List Lambda - Refactored with Standard Structure
Handles bill listing with filtering and pagination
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
handler_instance = StandardHandler("bill_list", "bill")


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

def get_bill_codes_from_index(index_prefix):
    """Get bill codes from an index"""
    objects = list_s3_objects(index_prefix)
    bill_codes = []

    for obj in objects:
        key = obj['Key']
        if key.endswith('.json'):
            bill_code = key.split('/')[-1].replace('.json', '')
            bill_codes.append(bill_code)

    return set(bill_codes)

def get_bill(org_id, bill_code):
    """Get full bill details"""
    bill_key = f"master-data/bills/{org_id}/{bill_code}.json"
    return _get_json(bill_key)

def filter_by_search(bills, search_term):
    """Filter bills by search term (name, code, email)"""
    if not search_term:
        return bills

    search_lower = search_term.lower()
    filtered = []

    for bill in bills:
        if (search_lower in bill.get("bill_name", "").lower() or
            search_lower in bill.get("bill_code", "").lower() or
            search_lower in bill.get("contact_info", {}).get("email", "").lower()):
            filtered.append(bill)

    return filtered

def format_bill_summary(bill):
    """Format bill for list response (summary view)"""
    return {
        "bill_id": bill.get("bill_id"),
        "bill_code": bill.get("bill_code"),
        "bill_name": bill.get("bill_name"),
        "bill_type": bill.get("bill_type"),
        "email": bill.get("contact_info", {}).get("email"),
        "phone": bill.get("contact_info", {}).get("phone"),
        "status": bill.get("status"),
        "total_outstanding": bill.get("balance", {}).get("total_outstanding"),
        "credit_limit": bill.get("credit_limit"),
        "currency_code": bill.get("currency_code")
    }


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_list")
def handle_list(event):
    """Handle LIST operation for bills"""

    organization_id = event["organization_id"]
    filters = extract_filters(event)
    pagination = extract_pagination(event)

    status = filters.get("status")
    search_term = filters.get("search")
    page = pagination["page"]
    page_size = pagination["page_size"]

    bill_codes_set = None

    # Strategy 1: Filter by status (uses status index)
    if status:
        index_prefix = f"indexes/bills-by-status/{organization_id}/{status}/"
        bill_codes_set = get_bill_codes_from_index(index_prefix)

    # Get bill list
    if bill_codes_set:
        # Use filtered bill codes
        bills_list = []
        for bill_code in bill_codes_set:
            bill = get_bill(organization_id, bill_code)
            if bill:
                bills_list.append(bill)
    else:
        # List all bills for organization
        prefix = f"master-data/bills/{organization_id}/"
        objects = list_s3_objects(prefix)

        bills_list = []
        for obj in objects:
            if obj['Key'].endswith('.json'):
                bill = _get_json(obj['Key'])
                if bill:
                    bills_list.append(bill)

    # Apply search filter
    if search_term:
        bills_list = filter_by_search(bills_list, search_term)

    # Sort by bill_name
    bills_list.sort(key=lambda x: x.get("bill_name", ""))

    # Format for response
    bill_summaries = [format_bill_summary(c) for c in bills_list]

    # Apply pagination
    start = (page - 1) * page_size
    end = start + page_size
    paginated_bills = bill_summaries[start:end]

    # Build pagination metadata
    pagination_meta = {
        "page": page,
        "page_size": page_size,
        "total_count": len(bill_summaries),
        "total_pages": (len(bill_summaries) + page_size - 1) // page_size,
        "has_more": end < len(bill_summaries)
    }

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": paginated_bills,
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
