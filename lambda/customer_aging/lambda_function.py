"""
CustomerAging List Lambda - Refactored with Standard Structure
Handles customer_aging listing with filtering and pagination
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
handler_instance = StandardHandler("customer_aging_list", "customer_aging")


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

def get_customer_aging_codes_from_index(index_prefix):
    """Get customer_aging codes from an index"""
    objects = list_s3_objects(index_prefix)
    customer_aging_codes = []

    for obj in objects:
        key = obj['Key']
        if key.endswith('.json'):
            customer_aging_code = key.split('/')[-1].replace('.json', '')
            customer_aging_codes.append(customer_aging_code)

    return set(customer_aging_codes)

def get_customer_aging(org_id, customer_aging_code):
    """Get full customer_aging details"""
    customer_aging_key = f"master-data/customer_agings/{org_id}/{customer_aging_code}.json"
    return _get_json(customer_aging_key)

def filter_by_search(customer_agings, search_term):
    """Filter customer_agings by search term (name, code, email)"""
    if not search_term:
        return customer_agings

    search_lower = search_term.lower()
    filtered = []

    for customer_aging in customer_agings:
        if (search_lower in customer_aging.get("customer_aging_name", "").lower() or
            search_lower in customer_aging.get("customer_aging_code", "").lower() or
            search_lower in customer_aging.get("contact_info", {}).get("email", "").lower()):
            filtered.append(customer_aging)

    return filtered

def format_customer_aging_summary(customer_aging):
    """Format customer_aging for list response (summary view)"""
    return {
        "customer_aging_id": customer_aging.get("customer_aging_id"),
        "customer_aging_code": customer_aging.get("customer_aging_code"),
        "customer_aging_name": customer_aging.get("customer_aging_name"),
        "customer_aging_type": customer_aging.get("customer_aging_type"),
        "email": customer_aging.get("contact_info", {}).get("email"),
        "phone": customer_aging.get("contact_info", {}).get("phone"),
        "status": customer_aging.get("status"),
        "total_outstanding": customer_aging.get("balance", {}).get("total_outstanding"),
        "credit_limit": customer_aging.get("credit_limit"),
        "currency_code": customer_aging.get("currency_code")
    }


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_list")
def handle_list(event):
    """Handle LIST operation for customer_agings"""

    organization_id = event["organization_id"]
    filters = extract_filters(event)
    pagination = extract_pagination(event)

    status = filters.get("status")
    search_term = filters.get("search")
    page = pagination["page"]
    page_size = pagination["page_size"]

    customer_aging_codes_set = None

    # Strategy 1: Filter by status (uses status index)
    if status:
        index_prefix = f"indexes/customer_agings-by-status/{organization_id}/{status}/"
        customer_aging_codes_set = get_customer_aging_codes_from_index(index_prefix)

    # Get customer_aging list
    if customer_aging_codes_set:
        # Use filtered customer_aging codes
        customer_agings_list = []
        for customer_aging_code in customer_aging_codes_set:
            customer_aging = get_customer_aging(organization_id, customer_aging_code)
            if customer_aging:
                customer_agings_list.append(customer_aging)
    else:
        # List all customer_agings for organization
        prefix = f"master-data/customer_agings/{organization_id}/"
        objects = list_s3_objects(prefix)

        customer_agings_list = []
        for obj in objects:
            if obj['Key'].endswith('.json'):
                customer_aging = _get_json(obj['Key'])
                if customer_aging:
                    customer_agings_list.append(customer_aging)

    # Apply search filter
    if search_term:
        customer_agings_list = filter_by_search(customer_agings_list, search_term)

    # Sort by customer_aging_name
    customer_agings_list.sort(key=lambda x: x.get("customer_aging_name", ""))

    # Format for response
    customer_aging_summaries = [format_customer_aging_summary(c) for c in customer_agings_list]

    # Apply pagination
    start = (page - 1) * page_size
    end = start + page_size
    paginated_customer_agings = customer_aging_summaries[start:end]

    # Build pagination metadata
    pagination_meta = {
        "page": page,
        "page_size": page_size,
        "total_count": len(customer_aging_summaries),
        "total_pages": (len(customer_aging_summaries) + page_size - 1) // page_size,
        "has_more": end < len(customer_aging_summaries)
    }

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": paginated_customer_agings,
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
