"""
Party Get By Code Lambda - Get Party by Code
Microservice for retrieving a party by code (CUST-000001, VEND-000002, etc.)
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
    extract_data
)

# Import party utilities
from party_utils import get_json, list_objects, iso

# Initialize standard handler
handler_instance = StandardHandler("party_get_by_code", "party")


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_get_by_code")
def handle_get_by_code(event):
    """Handle GET_BY_CODE operation for party"""

    organization_id = event["organization_id"]
    data = extract_data(event)

    code = data.get("code")
    if not code:
        raise ValueError("Missing required field: code")

    # Direct lookup with organization_id
    index_key = f"indexes/parties-by-code/{organization_id}/{code}.json"
    pointer = get_json(index_key)

    if not pointer:
        # If not found, try scanning all organizations (slower)
        try:
            objects = list_objects(f"indexes/parties-by-code/")

            for obj in objects:
                if code in obj['Key']:
                    pointer = get_json(obj['Key'])
                    if pointer and pointer.get("key"):
                        party = get_json(pointer["key"])
                        if party:
                            return {
                                "statusCode": 200,
                                "body": json.dumps({
                                    "ok": True,
                                    "data": party,
                                    "metadata": {
                                        "timestamp": iso(),
                                        "lookup_method": "scan",
                                        "warning": "Scan without organization_id is slow. Provide organization_id for faster lookup."
                                    }
                                })
                            }

            raise FileNotFoundError(f"Code '{code}' not found")
        except Exception as e:
            raise Exception(f"Search failed: {e}")

    # Get party from pointer
    party_key = pointer.get("key")
    party = get_json(party_key)

    if not party:
        raise FileNotFoundError(f"Party data not found (index exists but record missing)")

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": party,
            "metadata": {
                "timestamp": iso(),
                "lookup_method": "direct",
                "s3_key": party_key
            }
        })
    }


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler using standard structure

    Standard Request Format:
    {
        "operation": "GET_BY_CODE",
        "organization_id": "org-c3ba6548",
        "data": {
            "code": "CUST-000001"
        },
        "user_context": {
            "user_id": "usr-123",
            "principal": "admin@example.com"
        }
    }
    """

    # Define operation handlers
    handlers = {
        "GET_BY_CODE": handle_get_by_code,
        "GET": handle_get_by_code  # Also support GET operation
    }

    # Use standard handler to process request
    return handler_instance.handle(event, handlers)
