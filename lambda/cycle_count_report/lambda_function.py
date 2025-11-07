"""
CycleCountReport List Lambda - Refactored with Standard Structure
Handles cycle_count_report listing with filtering and pagination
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
handler_instance = StandardHandler("cycle_count_report_list", "cycle_count_report")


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

def get_cycle_count_report_codes_from_index(index_prefix):
    """Get cycle_count_report codes from an index"""
    objects = list_s3_objects(index_prefix)
    cycle_count_report_codes = []

    for obj in objects:
        key = obj['Key']
        if key.endswith('.json'):
            cycle_count_report_code = key.split('/')[-1].replace('.json', '')
            cycle_count_report_codes.append(cycle_count_report_code)

    return set(cycle_count_report_codes)

def get_cycle_count_report(org_id, cycle_count_report_code):
    """Get full cycle_count_report details"""
    cycle_count_report_key = f"master-data/cycle_count_reports/{org_id}/{cycle_count_report_code}.json"
    return _get_json(cycle_count_report_key)

def filter_by_search(cycle_count_reports, search_term):
    """Filter cycle_count_reports by search term (name, code, email)"""
    if not search_term:
        return cycle_count_reports

    search_lower = search_term.lower()
    filtered = []

    for cycle_count_report in cycle_count_reports:
        if (search_lower in cycle_count_report.get("cycle_count_report_name", "").lower() or
            search_lower in cycle_count_report.get("cycle_count_report_code", "").lower() or
            search_lower in cycle_count_report.get("contact_info", {}).get("email", "").lower()):
            filtered.append(cycle_count_report)

    return filtered

def format_cycle_count_report_summary(cycle_count_report):
    """Format cycle_count_report for list response (summary view)"""
    return {
        "cycle_count_report_id": cycle_count_report.get("cycle_count_report_id"),
        "cycle_count_report_code": cycle_count_report.get("cycle_count_report_code"),
        "cycle_count_report_name": cycle_count_report.get("cycle_count_report_name"),
        "cycle_count_report_type": cycle_count_report.get("cycle_count_report_type"),
        "email": cycle_count_report.get("contact_info", {}).get("email"),
        "phone": cycle_count_report.get("contact_info", {}).get("phone"),
        "status": cycle_count_report.get("status"),
        "total_outstanding": cycle_count_report.get("balance", {}).get("total_outstanding"),
        "credit_limit": cycle_count_report.get("credit_limit"),
        "currency_code": cycle_count_report.get("currency_code")
    }


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_list")
def handle_list(event):
    """Handle LIST operation for cycle_count_reports"""

    organization_id = event["organization_id"]
    filters = extract_filters(event)
    pagination = extract_pagination(event)

    status = filters.get("status")
    search_term = filters.get("search")
    page = pagination["page"]
    page_size = pagination["page_size"]

    cycle_count_report_codes_set = None

    # Strategy 1: Filter by status (uses status index)
    if status:
        index_prefix = f"indexes/cycle_count_reports-by-status/{organization_id}/{status}/"
        cycle_count_report_codes_set = get_cycle_count_report_codes_from_index(index_prefix)

    # Get cycle_count_report list
    if cycle_count_report_codes_set:
        # Use filtered cycle_count_report codes
        cycle_count_reports_list = []
        for cycle_count_report_code in cycle_count_report_codes_set:
            cycle_count_report = get_cycle_count_report(organization_id, cycle_count_report_code)
            if cycle_count_report:
                cycle_count_reports_list.append(cycle_count_report)
    else:
        # List all cycle_count_reports for organization
        prefix = f"master-data/cycle_count_reports/{organization_id}/"
        objects = list_s3_objects(prefix)

        cycle_count_reports_list = []
        for obj in objects:
            if obj['Key'].endswith('.json'):
                cycle_count_report = _get_json(obj['Key'])
                if cycle_count_report:
                    cycle_count_reports_list.append(cycle_count_report)

    # Apply search filter
    if search_term:
        cycle_count_reports_list = filter_by_search(cycle_count_reports_list, search_term)

    # Sort by cycle_count_report_name
    cycle_count_reports_list.sort(key=lambda x: x.get("cycle_count_report_name", ""))

    # Format for response
    cycle_count_report_summaries = [format_cycle_count_report_summary(c) for c in cycle_count_reports_list]

    # Apply pagination
    start = (page - 1) * page_size
    end = start + page_size
    paginated_cycle_count_reports = cycle_count_report_summaries[start:end]

    # Build pagination metadata
    pagination_meta = {
        "page": page,
        "page_size": page_size,
        "total_count": len(cycle_count_report_summaries),
        "total_pages": (len(cycle_count_report_summaries) + page_size - 1) // page_size,
        "has_more": end < len(cycle_count_report_summaries)
    }

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": paginated_cycle_count_reports,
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
