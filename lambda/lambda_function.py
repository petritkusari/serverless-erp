"""
 List Lambda - Refactored with Standard Structure
Handles  listing with filtering and pagination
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
handler_instance = StandardHandler("_list", "")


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

def get__codes_from_index(index_prefix):
    """Get  codes from an index"""
    objects = list_s3_objects(index_prefix)
    _codes = []

    for obj in objects:
        key = obj['Key']
        if key.endswith('.json'):
            _code = key.split('/')[-1].replace('.json', '')
            _codes.append(_code)

    return set(_codes)

def get_(org_id, _code):
    """Get full  details"""
    _key = f"master-data/s/{org_id}/{_code}.json"
    return _get_json(_key)

def filter_by_search(s, search_term):
    """Filter s by search term (name, code, email)"""
    if not search_term:
        return s

    search_lower = search_term.lower()
    filtered = []

    for  in s:
        if (search_lower in .get("_name", "").lower() or
            search_lower in .get("_code", "").lower() or
            search_lower in .get("contact_info", {}).get("email", "").lower()):
            filtered.append()

    return filtered

def format__summary():
    """Format  for list response (summary view)"""
    return {
        "_id": .get("_id"),
        "_code": .get("_code"),
        "_name": .get("_name"),
        "_type": .get("_type"),
        "email": .get("contact_info", {}).get("email"),
        "phone": .get("contact_info", {}).get("phone"),
        "status": .get("status"),
        "total_outstanding": .get("balance", {}).get("total_outstanding"),
        "credit_limit": .get("credit_limit"),
        "currency_code": .get("currency_code")
    }


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_list")
def handle_list(event):
    """Handle LIST operation for s"""

    organization_id = event["organization_id"]
    filters = extract_filters(event)
    pagination = extract_pagination(event)

    status = filters.get("status")
    search_term = filters.get("search")
    page = pagination["page"]
    page_size = pagination["page_size"]

    _codes_set = None

    # Strategy 1: Filter by status (uses status index)
    if status:
        index_prefix = f"indexes/s-by-status/{organization_id}/{status}/"
        _codes_set = get__codes_from_index(index_prefix)

    # Get  list
    if _codes_set:
        # Use filtered  codes
        s_list = []
        for _code in _codes_set:
             = get_(organization_id, _code)
            if :
                s_list.append()
    else:
        # List all s for organization
        prefix = f"master-data/s/{organization_id}/"
        objects = list_s3_objects(prefix)

        s_list = []
        for obj in objects:
            if obj['Key'].endswith('.json'):
                 = _get_json(obj['Key'])
                if :
                    s_list.append()

    # Apply search filter
    if search_term:
        s_list = filter_by_search(s_list, search_term)

    # Sort by _name
    s_list.sort(key=lambda x: x.get("_name", ""))

    # Format for response
    _summaries = [format__summary(c) for c in s_list]

    # Apply pagination
    start = (page - 1) * page_size
    end = start + page_size
    paginated_s = _summaries[start:end]

    # Build pagination metadata
    pagination_meta = {
        "page": page,
        "page_size": page_size,
        "total_count": len(_summaries),
        "total_pages": (len(_summaries) + page_size - 1) // page_size,
        "has_more": end < len(_summaries)
    }

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": paginated_s,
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
