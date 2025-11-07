"""
JournalEntry List Lambda - Refactored with Standard Structure
Handles journal_entry listing with filtering and pagination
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
handler_instance = StandardHandler("journal_entry_list", "journal_entry")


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

def get_journal_entry_codes_from_index(index_prefix):
    """Get journal_entry codes from an index"""
    objects = list_s3_objects(index_prefix)
    journal_entry_codes = []

    for obj in objects:
        key = obj['Key']
        if key.endswith('.json'):
            journal_entry_code = key.split('/')[-1].replace('.json', '')
            journal_entry_codes.append(journal_entry_code)

    return set(journal_entry_codes)

def get_journal_entry(org_id, journal_entry_code):
    """Get full journal_entry details"""
    journal_entry_key = f"master-data/journal_entrys/{org_id}/{journal_entry_code}.json"
    return _get_json(journal_entry_key)

def filter_by_search(journal_entrys, search_term):
    """Filter journal_entrys by search term (name, code, email)"""
    if not search_term:
        return journal_entrys

    search_lower = search_term.lower()
    filtered = []

    for journal_entry in journal_entrys:
        if (search_lower in journal_entry.get("journal_entry_name", "").lower() or
            search_lower in journal_entry.get("journal_entry_code", "").lower() or
            search_lower in journal_entry.get("contact_info", {}).get("email", "").lower()):
            filtered.append(journal_entry)

    return filtered

def format_journal_entry_summary(journal_entry):
    """Format journal_entry for list response (summary view)"""
    return {
        "journal_entry_id": journal_entry.get("journal_entry_id"),
        "journal_entry_code": journal_entry.get("journal_entry_code"),
        "journal_entry_name": journal_entry.get("journal_entry_name"),
        "journal_entry_type": journal_entry.get("journal_entry_type"),
        "email": journal_entry.get("contact_info", {}).get("email"),
        "phone": journal_entry.get("contact_info", {}).get("phone"),
        "status": journal_entry.get("status"),
        "total_outstanding": journal_entry.get("balance", {}).get("total_outstanding"),
        "credit_limit": journal_entry.get("credit_limit"),
        "currency_code": journal_entry.get("currency_code")
    }


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_list")
def handle_list(event):
    """Handle LIST operation for journal_entrys"""

    organization_id = event["organization_id"]
    filters = extract_filters(event)
    pagination = extract_pagination(event)

    status = filters.get("status")
    search_term = filters.get("search")
    page = pagination["page"]
    page_size = pagination["page_size"]

    journal_entry_codes_set = None

    # Strategy 1: Filter by status (uses status index)
    if status:
        index_prefix = f"indexes/journal_entrys-by-status/{organization_id}/{status}/"
        journal_entry_codes_set = get_journal_entry_codes_from_index(index_prefix)

    # Get journal_entry list
    if journal_entry_codes_set:
        # Use filtered journal_entry codes
        journal_entrys_list = []
        for journal_entry_code in journal_entry_codes_set:
            journal_entry = get_journal_entry(organization_id, journal_entry_code)
            if journal_entry:
                journal_entrys_list.append(journal_entry)
    else:
        # List all journal_entrys for organization
        prefix = f"master-data/journal_entrys/{organization_id}/"
        objects = list_s3_objects(prefix)

        journal_entrys_list = []
        for obj in objects:
            if obj['Key'].endswith('.json'):
                journal_entry = _get_json(obj['Key'])
                if journal_entry:
                    journal_entrys_list.append(journal_entry)

    # Apply search filter
    if search_term:
        journal_entrys_list = filter_by_search(journal_entrys_list, search_term)

    # Sort by journal_entry_name
    journal_entrys_list.sort(key=lambda x: x.get("journal_entry_name", ""))

    # Format for response
    journal_entry_summaries = [format_journal_entry_summary(c) for c in journal_entrys_list]

    # Apply pagination
    start = (page - 1) * page_size
    end = start + page_size
    paginated_journal_entrys = journal_entry_summaries[start:end]

    # Build pagination metadata
    pagination_meta = {
        "page": page,
        "page_size": page_size,
        "total_count": len(journal_entry_summaries),
        "total_pages": (len(journal_entry_summaries) + page_size - 1) // page_size,
        "has_more": end < len(journal_entry_summaries)
    }

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": paginated_journal_entrys,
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
