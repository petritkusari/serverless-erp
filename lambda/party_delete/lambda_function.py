"""
Party Delete Lambda - Soft Delete Party
Microservice for soft deleting a party (setting active=false)
"""

import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json
import os
from botocore.exceptions import ClientError

# Import standard handler
from standard_handler import (
    StandardHandler,
    extract_data,
    extract_user_context
)

# Import party utilities
from party_utils import put_json, iso, audit_party_event, update_party_indexes

# ---------- ENV ----------
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")

# ---------- S3 CLIENT ----------
s3 = boto3.client("s3", region_name=REGION)

# Initialize standard handler
handler_instance = StandardHandler("party_delete", "party")


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_delete")
def handle_delete(event):
    """Handle DELETE operation for party (soft delete)"""

    organization_id = event["organization_id"]
    party_id = event.get("entity_id") or event.get("party_id")
    data = extract_data(event)
    user_context = extract_user_context(event)

    if not party_id:
        raise ValueError("Missing required field: entity_id or party_id")

    expected_version = data.get("expected_version")
    if expected_version is None:
        raise ValueError("Required: expected_version (for optimistic locking)")

    party_key = f"master-data/parties/{organization_id}/{party_id}.json"

    # Read current party
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=party_key)
        current_etag = obj['ETag'].strip('"')
        party = json.loads(obj['Body'].read().decode('utf-8'))
    except ClientError as e:
        if e.response['Error']['Code'] in ('404', 'NoSuchKey'):
            raise FileNotFoundError(f"Party '{party_id}' not found")
        raise Exception(f"Failed to read party: {e}")

    # Version check (optimistic locking)
    current_version = party.get("version", 1)
    if current_version != expected_version:
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": "CONFLICT",
                    "message": f"Version mismatch. Expected {expected_version}, found {current_version}",
                    "current_version": current_version,
                    "expected_version": expected_version
                },
                "metadata": {
                    "timestamp": iso()
                }
            })
        }

    # Apply soft delete
    party["active"] = False
    if "attributes" not in party:
        party["attributes"] = {}
    party["attributes"]["deactivated_at"] = iso()
    party["attributes"]["deactivated_by"] = user_context["user_id"]

    # Update metadata
    party["version"] = current_version + 1
    party["updated_at"] = iso()
    party["updated_by"] = user_context["user_id"]

    # Write with conditional If-Match
    try:
        new_etag = put_json(party_key, party, if_match_etag=current_etag)
    except ClientError as e:
        if e.response['Error']['Code'] == 'PreconditionFailed':
            return {
                "statusCode": 409,
                "body": json.dumps({
                    "ok": False,
                    "error": {
                        "code": "CONFLICT",
                        "message": "Party was modified by another process. Please retry."
                    },
                    "metadata": {
                        "timestamp": iso()
                    }
                })
            }
        raise Exception(f"Failed to write party: {e}")

    # Update indexes
    update_party_indexes(
        organization_id,
        party_id,
        party.get("party_name"),
        party.get("party_types"),
        party_key,
        party.get("created_at"),
        False  # active=False
    )

    # Audit
    audit_party_event("PartyDeleted", organization_id, party_id, {
        "previous_version": current_version,
        "new_version": party["version"],
        "principal": user_context["user_id"]
    })

    # Return standard success response
    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": {
                "party_id": party_id,
                "version": party["version"],
                "deactivated_at": party["attributes"]["deactivated_at"]
            },
            "metadata": {
                "timestamp": iso(),
                "message": "Party deleted successfully (soft delete)"
            }
        })
    }


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler using standard structure

    Standard Request Format:
    {
        "operation": "DELETE",
        "organization_id": "org-c3ba6548",
        "entity_id": "pty-abc123",
        "data": {
            "expected_version": 1
        },
        "user_context": {
            "user_id": "usr-123",
            "principal": "admin@example.com"
        }
    }
    """

    # Define operation handlers
    handlers = {
        "DELETE": handle_delete
    }

    # Use standard handler to process request
    return handler_instance.handle(event, handlers)
