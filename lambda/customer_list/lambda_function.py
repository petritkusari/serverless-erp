"""
Customer List Lambda - Refactored with Standard Structure
Handles customer listing with filtering and pagination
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
handler_instance = StandardHandler("customer_list", "customer")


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

def get_customer_codes_from_index(index_prefix):
    """Get customer codes from an index"""
    objects = list_s3_objects(index_prefix)
    customer_codes = []

    for obj in objects:
        key = obj['Key']
        if key.endswith('.json'):
            customer_code = key.split('/')[-1].replace('.json', '')
            customer_codes.append(customer_code)

    return set(customer_codes)

def get_customer(org_id, customer_code):
    """Get full customer details"""
    customer_key = f"master-data/customers/{org_id}/{customer_code}.json"
    return _get_json(customer_key)

def filter_by_search(customers, search_term):
    """Filter customers by search term (name, code, email)"""
    if not search_term:
        return customers

    search_lower = search_term.lower()
    filtered = []

    for customer in customers:
        if (search_lower in customer.get("customer_name", "").lower() or
            search_lower in customer.get("customer_code", "").lower() or
            search_lower in customer.get("contact_info", {}).get("email", "").lower()):
            filtered.append(customer)

    return filtered

def format_customer_summary(customer):
    """Format customer for list response (summary view)"""
    return {
        "customer_id": customer.get("customer_id"),
        "customer_code": customer.get("customer_code"),
        "customer_name": customer.get("customer_name"),
        "customer_type": customer.get("customer_type"),
        "email": customer.get("contact_info", {}).get("email"),
        "phone": customer.get("contact_info", {}).get("phone"),
        "status": customer.get("status"),
        "total_outstanding": customer.get("balance", {}).get("total_outstanding"),
        "credit_limit": customer.get("credit_limit"),
        "currency_code": customer.get("currency_code")
    }


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_list")
def handle_list(event):
    """Handle LIST operation for customers"""

    organization_id = event["organization_id"]
    filters = extract_filters(event)
    pagination = extract_pagination(event)

    status = filters.get("status")
    search_term = filters.get("search")
    page = pagination["page"]
    page_size = pagination["page_size"]

    customer_codes_set = None

    # Strategy 1: Filter by status (uses status index)
    if status:
        index_prefix = f"indexes/customers-by-status/{organization_id}/{status}/"
        customer_codes_set = get_customer_codes_from_index(index_prefix)

    # Get customer list
    if customer_codes_set:
        # Use filtered customer codes
        customers_list = []
        for customer_code in customer_codes_set:
            customer = get_customer(organization_id, customer_code)
            if customer:
                customers_list.append(customer)
    else:
        # List all customers for organization
        prefix = f"master-data/customers/{organization_id}/"
        objects = list_s3_objects(prefix)

        customers_list = []
        for obj in objects:
            if obj['Key'].endswith('.json'):
                customer = _get_json(obj['Key'])
                if customer:
                    customers_list.append(customer)

    # Apply search filter
    if search_term:
        customers_list = filter_by_search(customers_list, search_term)

    # Sort by customer_name
    customers_list.sort(key=lambda x: x.get("customer_name", ""))

    # Format for response
    customer_summaries = [format_customer_summary(c) for c in customers_list]

    # Apply pagination
    start = (page - 1) * page_size
    end = start + page_size
    paginated_customers = customer_summaries[start:end]

    # Build pagination metadata
    pagination_meta = {
        "page": page,
        "page_size": page_size,
        "total_count": len(customer_summaries),
        "total_pages": (len(customer_summaries) + page_size - 1) // page_size,
        "has_more": end < len(customer_summaries)
    }

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": paginated_customers,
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
