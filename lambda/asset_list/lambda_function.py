"""
Asset List Lambda - Refactored with Standard Structure
Handles asset listing with filtering and pagination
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
handler_instance = StandardHandler("asset_list", "asset")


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

def get_asset_codes_from_index(index_prefix):
    """Get asset codes from an index"""
    objects = list_s3_objects(index_prefix)
    asset_codes = []

    for obj in objects:
        key = obj['Key']
        if key.endswith('.json'):
            asset_code = key.split('/')[-1].replace('.json', '')
            asset_codes.append(asset_code)

    return set(asset_codes)

def get_asset(org_id, asset_code):
    """Get full asset details"""
    asset_key = f"master-data/assets/{org_id}/{asset_code}.json"
    return _get_json(asset_key)

def filter_by_search(assets, search_term):
    """Filter assets by search term (name, code, email)"""
    if not search_term:
        return assets

    search_lower = search_term.lower()
    filtered = []

    for asset in assets:
        if (search_lower in asset.get("asset_name", "").lower() or
            search_lower in asset.get("asset_code", "").lower() or
            search_lower in asset.get("contact_info", {}).get("email", "").lower()):
            filtered.append(asset)

    return filtered

def format_asset_summary(asset):
    """Format asset for list response (summary view)"""
    return {
        "asset_id": asset.get("asset_id"),
        "asset_code": asset.get("asset_code"),
        "asset_name": asset.get("asset_name"),
        "asset_type": asset.get("asset_type"),
        "email": asset.get("contact_info", {}).get("email"),
        "phone": asset.get("contact_info", {}).get("phone"),
        "status": asset.get("status"),
        "total_outstanding": asset.get("balance", {}).get("total_outstanding"),
        "credit_limit": asset.get("credit_limit"),
        "currency_code": asset.get("currency_code")
    }


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_list")
def handle_list(event):
    """Handle LIST operation for assets"""

    organization_id = event["organization_id"]
    filters = extract_filters(event)
    pagination = extract_pagination(event)

    status = filters.get("status")
    search_term = filters.get("search")
    page = pagination["page"]
    page_size = pagination["page_size"]

    asset_codes_set = None

    # Strategy 1: Filter by status (uses status index)
    if status:
        index_prefix = f"indexes/assets-by-status/{organization_id}/{status}/"
        asset_codes_set = get_asset_codes_from_index(index_prefix)

    # Get asset list
    if asset_codes_set:
        # Use filtered asset codes
        assets_list = []
        for asset_code in asset_codes_set:
            asset = get_asset(organization_id, asset_code)
            if asset:
                assets_list.append(asset)
    else:
        # List all assets for organization
        prefix = f"master-data/assets/{organization_id}/"
        objects = list_s3_objects(prefix)

        assets_list = []
        for obj in objects:
            if obj['Key'].endswith('.json'):
                asset = _get_json(obj['Key'])
                if asset:
                    assets_list.append(asset)

    # Apply search filter
    if search_term:
        assets_list = filter_by_search(assets_list, search_term)

    # Sort by asset_name
    assets_list.sort(key=lambda x: x.get("asset_name", ""))

    # Format for response
    asset_summaries = [format_asset_summary(c) for c in assets_list]

    # Apply pagination
    start = (page - 1) * page_size
    end = start + page_size
    paginated_assets = asset_summaries[start:end]

    # Build pagination metadata
    pagination_meta = {
        "page": page,
        "page_size": page_size,
        "total_count": len(asset_summaries),
        "total_pages": (len(asset_summaries) + page_size - 1) // page_size,
        "has_more": end < len(asset_summaries)
    }

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": paginated_assets,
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
