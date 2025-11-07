"""
Party Statistics Lambda - Get Party Statistics
Microservice for retrieving statistics about parties in an organization
"""

import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json

# Import standard handler
from standard_handler import (
    StandardHandler
)

# Import party utilities
from party_utils import get_json, list_objects, iso

# Initialize standard handler
handler_instance = StandardHandler("party_statistics", "party")


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_statistics")
def handle_statistics(event):
    """Handle STATISTICS operation for parties"""

    organization_id = event["organization_id"]
    prefix = f"master-data/parties/{organization_id}/"

    try:
        objects = list_objects(prefix, max_keys=1000)

        total = 0
        active = 0
        inactive = 0
        by_type = {}

        for obj in objects:
            party = get_json(obj['Key'])
            if not party:
                continue

            total += 1

            if party.get("active", True):
                active += 1
            else:
                inactive += 1

            for pt in party.get("party_types", []):
                by_type[pt] = by_type.get(pt, 0) + 1

        # Return standard success response
        return {
            "statusCode": 200,
            "body": json.dumps({
                "ok": True,
                "data": {
                    "organization_id": organization_id,
                    "total_parties": total,
                    "active_parties": active,
                    "inactive_parties": inactive,
                    "by_type": by_type
                },
                "metadata": {
                    "timestamp": iso()
                }
            })
        }

    except Exception as e:
        raise Exception(f"Statistics failed: {e}")


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler - bypass standard handler validation for statistics

    Standard Request Format:
    {
        "operation": "GET",
        "organization_id": "org-c3ba6548",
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
                "organization_id": "org-c3ba6548",
                "total_parties": 150,
                "active_parties": 145,
                "inactive_parties": 5,
                "by_type": {
                    "customer": 100,
                    "vendor": 45,
                    "employee": 5
                }
            },
            "metadata": {
                "timestamp": "2025-11-04T10:00:00Z"
            }
        }
    }
    """

    # Statistics doesn't need entity_id, so call handler directly
    try:
        if not event.get("organization_id"):
            return {
                "statusCode": 400,
                "body": json.dumps({
                    "ok": False,
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Missing required field: organization_id"
                    },
                    "metadata": {
                        "timestamp": iso()
                    }
                })
            }

        return handle_statistics(event)
    except Exception as e:
        print(f"ERROR in party_statistics: {e}")
        import traceback
        traceback.print_exc()
        return {
            "statusCode": 500,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": f"Unexpected error: {str(e)}"
                },
                "metadata": {
                    "timestamp": iso()
                }
            })
        }
