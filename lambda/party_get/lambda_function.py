"""
Party Get Lambda - Get Party by ID
Microservice for retrieving a single party by party_id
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
    extract_user_context
)

# Import party utilities
from party_utils import get_json, iso

# Initialize standard handler
handler_instance = StandardHandler("party_get", "party")


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_get")
def handle_get(event):
    """Handle GET operation for party"""

    organization_id = event["organization_id"]
    party_id = event.get("entity_id") or event.get("party_id")

    if not party_id:
        raise ValueError("Missing required field: entity_id or party_id")

    # Build party key
    party_key = f"master-data/parties/{organization_id}/{party_id}.json"

    # Read party from S3
    party = get_json(party_key)

    if not party:
        raise FileNotFoundError(f"Party '{party_id}' not found")

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": party,
            "metadata": {
                "timestamp": iso(),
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
        "operation": "GET",
        "organization_id": "org-c3ba6548",
        "entity_id": "pty-abc123",
        "user_context": {
            "user_id": "usr-123",
            "principal": "admin@example.com"
        }
    }

    Response Format:
    {
        "statusCode": 200,
        "body": {
            "ok": true,
            "data": {
                "party_id": "pty-abc123",
                "party_name": "Acme Corporation",
                "party_types": ["customer", "vendor"],
                ...
            },
            "metadata": {
                "timestamp": "2025-11-04T10:00:00Z",
                "s3_key": "master-data/parties/org-c3ba6548/pty-abc123.json"
            }
        }
    }
    """

    # Define operation handlers
    handlers = {
        "GET": handle_get
    }

    # Use standard handler to process request
    return handler_instance.handle(event, handlers)
