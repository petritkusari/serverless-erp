"""
Party List Lambda - List Parties with Filters
Microservice for listing parties with pagination and filters
"""

import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json

# Import standard handler
from standard_handler import (
    StandardHandler,
    extract_filters,
    extract_pagination,
    build_pagination_response
)

# Import party utilities
from party_utils import get_json, list_objects, iso

# Initialize standard handler
handler_instance = StandardHandler("party_list", "party")


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_list")
def handle_list(event):
    """Handle LIST operation for parties"""

    organization_id = event["organization_id"]
    filters = extract_filters(event)
    pagination = extract_pagination(event)

    party_type_filter = filters.get("party_type")
    active_only = filters.get("active_only", True)

    page = pagination["page"]
    page_size = pagination["page_size"]

    # Determine prefix to scan
    if party_type_filter:
        prefix = f"indexes/parties-by-type/{organization_id}/{party_type_filter}/"
    else:
        prefix = f"master-data/parties/{organization_id}/"

    # List objects
    try:
        objects = list_objects(prefix, max_keys=1000)

        parties = []
        for obj in objects:
            if party_type_filter:
                # Index pointer
                pointer = get_json(obj['Key'])
                if pointer and pointer.get("key"):
                    party = get_json(pointer["key"])
                    if party:
                        parties.append(party)
            else:
                # Direct party file
                party = get_json(obj['Key'])
                if party:
                    parties.append(party)

        # Filter by active status
        if active_only:
            parties = [p for p in parties if p.get("active", True)]

        # Sort by created_at (newest first)
        parties.sort(key=lambda x: x.get("created_at", ""), reverse=True)

        # Pagination
        total = len(parties)
        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        page_parties = parties[start_idx:end_idx]

        # Build pagination metadata
        pagination_meta = build_pagination_response(page_parties, page, page_size, total)

        # Return standard success response
        return {
            "statusCode": 200,
            "body": json.dumps({
                "ok": True,
                "data": page_parties,
                "pagination": pagination_meta,
                "metadata": {
                    "timestamp": iso(),
                    "filters_applied": filters
                }
            })
        }

    except Exception as e:
        raise Exception(f"List failed: {e}")


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler using standard structure

    Standard Request Format:
    {
        "operation": "LIST",
        "organization_id": "org-c3ba6548",
        "filters": {
            "party_type": "customer",
            "active_only": true
        },
        "pagination": {
            "page": 1,
            "page_size": 50
        },
        "user_context": {
            "user_id": "usr-123",
            "principal": "admin@example.com"
        }
    }
    """

    # Define operation handlers
    handlers = {
        "LIST": handle_list
    }

    # Use standard handler to process request
    return handler_instance.handle(event, handlers)
