"""
Account List Lambda - Refactored with Standard Structure
Handles account listing with filtering and pagination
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
handler_instance = StandardHandler("account_list", "account")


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

def get_account_codes_from_index(index_prefix):
    """Get account codes from an index"""
    objects = list_s3_objects(index_prefix)
    account_codes = []

    for obj in objects:
        key = obj['Key']
        if key.endswith('.json'):
            account_code = key.split('/')[-1].replace('.json', '')
            account_codes.append(account_code)

    return set(account_codes)

def get_account(org_id, account_code):
    """Get full account details"""
    account_key = f"master-data/accounts/{org_id}/{account_code}.json"
    return _get_json(account_key)

def filter_by_search(accounts, search_term):
    """Filter accounts by search term (name, code, email)"""
    if not search_term:
        return accounts

    search_lower = search_term.lower()
    filtered = []

    for account in accounts:
        if (search_lower in account.get("account_name", "").lower() or
            search_lower in account.get("account_code", "").lower() or
            search_lower in account.get("contact_info", {}).get("email", "").lower()):
            filtered.append(account)

    return filtered

def format_account_summary(account):
    """Format account for list response (summary view)"""
    return {
        "account_id": account.get("account_id"),
        "account_code": account.get("account_code"),
        "account_name": account.get("account_name"),
        "account_type": account.get("account_type"),
        "email": account.get("contact_info", {}).get("email"),
        "phone": account.get("contact_info", {}).get("phone"),
        "status": account.get("status"),
        "total_outstanding": account.get("balance", {}).get("total_outstanding"),
        "credit_limit": account.get("credit_limit"),
        "currency_code": account.get("currency_code")
    }


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_list")
def handle_list(event):
    """Handle LIST operation for accounts"""

    organization_id = event["organization_id"]
    filters = extract_filters(event)
    pagination = extract_pagination(event)

    status = filters.get("status")
    search_term = filters.get("search")
    page = pagination["page"]
    page_size = pagination["page_size"]

    account_codes_set = None

    # Strategy 1: Filter by status (uses status index)
    if status:
        index_prefix = f"indexes/accounts-by-status/{organization_id}/{status}/"
        account_codes_set = get_account_codes_from_index(index_prefix)

    # Get account list
    if account_codes_set:
        # Use filtered account codes
        accounts_list = []
        for account_code in account_codes_set:
            account = get_account(organization_id, account_code)
            if account:
                accounts_list.append(account)
    else:
        # List all accounts for organization
        prefix = f"master-data/accounts/{organization_id}/"
        objects = list_s3_objects(prefix)

        accounts_list = []
        for obj in objects:
            if obj['Key'].endswith('.json'):
                account = _get_json(obj['Key'])
                if account:
                    accounts_list.append(account)

    # Apply search filter
    if search_term:
        accounts_list = filter_by_search(accounts_list, search_term)

    # Sort by account_name
    accounts_list.sort(key=lambda x: x.get("account_name", ""))

    # Format for response
    account_summaries = [format_account_summary(c) for c in accounts_list]

    # Apply pagination
    start = (page - 1) * page_size
    end = start + page_size
    paginated_accounts = account_summaries[start:end]

    # Build pagination metadata
    pagination_meta = {
        "page": page,
        "page_size": page_size,
        "total_count": len(account_summaries),
        "total_pages": (len(account_summaries) + page_size - 1) // page_size,
        "has_more": end < len(account_summaries)
    }

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": paginated_accounts,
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
