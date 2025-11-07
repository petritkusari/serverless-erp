"""
Party Search Lambda - Search Parties by Term
Microservice for searching parties by name, email, or other fields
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
handler_instance = StandardHandler("party_search", "party")


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_search")
def handle_search(event):
    """Handle SEARCH operation for parties"""

    organization_id = event["organization_id"]
    data = extract_data(event)

    search_term = data.get("search_term", "").lower()
    search_fields = data.get("search_fields", ["party_name", "attributes.primary_email"])

    if not search_term or len(search_term) < 2:
        raise ValueError("search_term must be at least 2 characters")

    # Load all parties
    prefix = f"master-data/parties/{organization_id}/"

    try:
        objects = list_objects(prefix, max_keys=1000)
        matches = []

        for obj in objects:
            party = get_json(obj['Key'])
            if not party:
                continue

            # Search in specified fields
            found = False

            for field in search_fields:
                if "." in field:
                    # Nested field like "attributes.primary_email"
                    parts = field.split(".")
                    value = party
                    for part in parts:
                        if isinstance(value, dict):
                            value = value.get(part, "")
                        else:
                            value = ""
                            break
                else:
                    value = party.get(field, "")

                if isinstance(value, str) and search_term in value.lower():
                    found = True
                    break

            if found:
                matches.append(party)

        # Sort by relevance (name matches first)
        def relevance_score(p):
            score = 0
            if search_term in p.get("party_name", "").lower():
                score += 10
            return score

        matches.sort(key=relevance_score, reverse=True)

        # Return standard success response
        return {
            "statusCode": 200,
            "body": json.dumps({
                "ok": True,
                "data": matches,
                "metadata": {
                    "timestamp": iso(),
                    "match_count": len(matches),
                    "search_term": search_term,
                    "fields_searched": search_fields
                }
            })
        }

    except Exception as e:
        raise Exception(f"Search failed: {e}")


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler using standard structure

    Standard Request Format:
    {
        "operation": "SEARCH",
        "organization_id": "org-c3ba6548",
        "data": {
            "search_term": "acme",
            "search_fields": ["party_name", "attributes.primary_email"]
        },
        "user_context": {
            "user_id": "usr-123",
            "principal": "admin@example.com"
        }
    }
    """

    # Define operation handlers
    handlers = {
        "SEARCH": handle_search
    }

    # Use standard handler to process request
    return handler_instance.handle(event, handlers)
