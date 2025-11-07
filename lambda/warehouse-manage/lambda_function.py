"""
Pure S3 Serverless ERP - Warehouse/Location Management Lambda (with Layers)
Handles all warehouse and storage location operations
Organization: Acme Pharma EU (org-c3ba6548)
Bucket: erp-serv-acc-dev-europe-frankfurt
Region: eu-central-1
"""

import json
import boto3
import os
from datetime import datetime, timezone
from decimal import Decimal
import uuid

# AWS X-Ray SDK for distributed tracing
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Import from Lambda Layers
from erp_utils.s3_helpers import get_entity, put_entity, list_entities, s3_path
from erp_utils.validation import validate_required, validate_type, validate_choice
from erp_utils.exceptions import ValidationError
from erp_utils.responses import success_response, error_response
from erp_business.warehouse_helpers import validate_location_code, calculate_utilization

# Patch all AWS SDK calls for automatic tracing
patch_all()

# Initialize AWS clients
s3 = boto3.client('s3')
eventbridge = boto3.client('events')

# Configuration from environment variables
BUCKET_NAME = os.environ.get('BUCKET_NAME', 'erp-serv-acc-dev-europe-frankfurt')
AWS_REGION = os.environ.get('AWS_REGION', 'eu-central-1')
ENVIRONMENT = os.environ.get('ENVIRONMENT', 'dev')


def parse_api_gateway_event(event):
    """
    Transform API Gateway proxy integration event into internal format
    Maps HTTP method + path to operation
    """
    http_method = event.get('httpMethod')
    path = event.get('path', '')
    path_params = event.get('pathParameters') or {}
    query_params = event.get('queryStringParameters') or {}
    body_str = event.get('body', '{}')

    # Parse body JSON
    try:
        body = json.loads(body_str) if body_str else {}
    except json.JSONDecodeError:
        body = {}

    # Determine operation from HTTP method and path
    operation = None
    location_id = path_params.get('location_id')

    if http_method == 'POST' and '/warehouses' in path and not location_id:
        operation = 'create'
    elif http_method == 'GET' and '/warehouses' in path and location_id:
        operation = 'get'
    elif http_method == 'GET' and '/warehouses' in path and not location_id:
        operation = 'list'
    elif http_method == 'PUT' and location_id:
        operation = 'update'
    elif http_method == 'DELETE' and location_id:
        operation = 'delete'

    # Build internal event format
    internal_event = {
        'operation': operation,
        'organization_id': body.get('organization_id', 'org-c3ba6548'),  # Default org
        'location_id': location_id,
        'user_context': body.get('user_context', {}),
        'data': body,
        **query_params  # Include query params at root level
    }

    return internal_event


def lambda_handler(event, context):
    """
    Main Lambda handler for warehouse/location management

    Operations:
    - create: Create new location
    - get: Get location by ID
    - get_by_code: Get location by code
    - list: List all locations
    - search: Search locations
    - update: Update location
    - delete: Deactivate location (soft delete)
    - statistics: Get location statistics
    """

    print("=" * 60)
    print("WAREHOUSE-MANAGE LAMBDA INVOKED (WITH LAYERS)")
    print(f"Event: {json.dumps(event, indent=2)}")
    print("=" * 60)

    # Check if this is an API Gateway proxy integration event
    if 'httpMethod' in event:
        print("API Gateway event detected, transforming...")
        event = parse_api_gateway_event(event)
        print(f"Transformed event: {json.dumps(event, indent=2)}")

    try:
        # Extract operation
        operation = event.get('operation')
        if not operation:
            return error_response("MissingParameter", "operation parameter required")

        print(f"Operation requested: {operation}")

        # Extract common parameters
        organization_id = event.get('organization_id')
        location_id = event.get('location_id')
        location_code = event.get('location_code')
        user_context = event.get('user_context', {})

        # Validate organization_id is always present
        if not organization_id:
            return error_response("MissingParameter", "organization_id required")

        # Validation for operations that need location_id
        if operation in ['get', 'update', 'delete']:
            if not location_id:
                return error_response("MissingParameter", "location_id required for this operation")

        # Validation for get_by_code
        if operation == 'get_by_code':
            if not location_code:
                return error_response("MissingParameter", "location_code required for this operation")

        # Route to appropriate handler
        if operation == 'create':
            return handle_create(event, organization_id, user_context)

        elif operation == 'get':
            return handle_get(location_id, organization_id)

        elif operation == 'get_by_code':
            return handle_get_by_code(location_code, organization_id)

        elif operation == 'list':
            return handle_list(organization_id, event)

        elif operation == 'search':
            return handle_search(event, organization_id)

        elif operation == 'update':
            return handle_update(event, location_id, organization_id, user_context)

        elif operation == 'delete':
            return handle_delete(location_id, organization_id, user_context, event)

        elif operation == 'statistics':
            return handle_statistics(organization_id)

        else:
            return error_response("InvalidOperation", f"Unknown operation: {operation}")

    except ValidationError as e:
        print(f"VALIDATION ERROR: {str(e)}")
        return error_response("ValidationError", str(e))
    except Exception as e:
        print(f"ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        return error_response("InternalError", f"Internal server error: {str(e)}", status_code=500)


@xray_recorder.capture('handle_create')
def handle_create(event, organization_id, user_context):
    """Create a new location/warehouse"""

    print("--- CREATE LOCATION ---")

    data = event.get('data', {})

    # Input validation
    validate_required(data, ['location_code', 'location_name', 'location_type'])

    location_code = data.get('location_code')
    location_name = data.get('location_name')
    location_type = data.get('location_type')

    # Validate location code format
    validate_location_code(location_code)

    # Validate location type
    valid_types = ['Warehouse', 'Distribution Center', 'Store', 'Transit Hub', 'Quarantine', 'Cold Storage']
    validate_choice(location_type, valid_types, 'location_type')

    # Generate unique location ID
    location_id = f"loc-{uuid.uuid4().hex[:12]}"

    # Build location entity
    location = {
        'location_id': location_id,
        'organization_id': organization_id,
        'location_code': location_code,
        'location_name': location_name,
        'location_type': location_type,
        'address': data.get('address', {}),
        'contact': {
            'manager_name': data.get('manager_name'),
            'manager_email': data.get('manager_email'),
            'phone': data.get('phone')
        },
        'capacity': {
            'max_pallets': data.get('max_pallets'),
            'max_weight_kg': data.get('max_weight_kg'),
            'max_volume_m3': data.get('max_volume_m3'),
            'current_utilization_pct': 0
        },
        'is_active': True,
        'allows_negative_stock': data.get('allows_negative_stock', False),
        'requires_batch_tracking': data.get('requires_batch_tracking', False),
        'requires_serial_tracking': data.get('requires_serial_tracking', False),
        'gdp_certified': data.get('gdp_certified', False),
        'gdp_certificate_number': data.get('gdp_certificate_number'),
        'gdp_certificate_expiry': data.get('gdp_certificate_expiry'),
        'temperature_controlled': data.get('temperature_controlled', False),
        'temperature_range_min': data.get('temperature_range_min'),
        'temperature_range_max': data.get('temperature_range_max'),
        'humidity_controlled': data.get('humidity_controlled', False),
        'security_level': data.get('security_level', 'standard'),
        'operating_hours': data.get('operating_hours', {
            'monday': {'open': '08:00', 'close': '17:00'},
            'tuesday': {'open': '08:00', 'close': '17:00'},
            'wednesday': {'open': '08:00', 'close': '17:00'},
            'thursday': {'open': '08:00', 'close': '17:00'},
            'friday': {'open': '08:00', 'close': '17:00'},
            'saturday': {'open': 'closed', 'close': 'closed'},
            'sunday': {'open': 'closed', 'close': 'closed'}
        }),
        'parent_location_id': data.get('parent_location_id'),
        'version': 1,
        'created_at': datetime.now(timezone.utc).isoformat(),
        'created_by': user_context.get('user_id', 'system'),
        'updated_at': datetime.now(timezone.utc).isoformat(),
        'updated_by': user_context.get('user_id', 'system'),
        'custom_fields': data.get('custom_fields', {})
    }

    # Save to S3
    put_entity('locations', location_id, location)

    print(f"✅ Location created: {location_id} ({location_code})")

    return success_response(location, status_code=201)


@xray_recorder.capture('handle_get')
def handle_get(location_id, organization_id):
    """Get location by ID"""

    print(f"--- GET LOCATION: {location_id} ---")

    location, _ = get_entity('locations', location_id)

    if not location:
        return error_response("NotFound", f"Location {location_id} not found", status_code=404)

    # Verify organization ownership
    if location.get('organization_id') != organization_id:
        return error_response("Forbidden", "Access denied to this location", status_code=403)

    return success_response(location)


@xray_recorder.capture('handle_list')
def handle_list(organization_id, event):
    """List locations with pagination"""

    print("--- LIST LOCATIONS ---")

    # Get all location files
    objects = list_entities('locations')

    # Filter and load locations
    locations = []
    for obj in objects:
        if '.json' in obj['Key']:
            # Extract location_id from key
            parts = obj['Key'].split('/')
            location_id = parts[-1].replace('.json', '')

            location, _ = get_entity('locations', location_id)
            if location and location.get('organization_id') == organization_id:
                locations.append(location)

    # Sort by created_at (newest first)
    locations.sort(key=lambda x: x.get('created_at', ''), reverse=True)

    print(f"✅ Found {len(locations)} locations")

    return success_response({
        'locations': locations,
        'total_count': len(locations),
        'organization_id': organization_id
    })


# Additional handlers (get_by_code, search, update, delete, statistics) would follow the same pattern
# For brevity, they're omitted but would use the same layer imports


def handle_get_by_code(location_code, organization_id):
    """Placeholder - implement as needed"""
    return error_response("NotImplemented", "get_by_code not yet implemented", status_code=501)


def handle_search(event, organization_id):
    """Placeholder - implement as needed"""
    return error_response("NotImplemented", "search not yet implemented", status_code=501)


def handle_update(event, location_id, organization_id, user_context):
    """Placeholder - implement as needed"""
    return error_response("NotImplemented", "update not yet implemented", status_code=501)


def handle_delete(location_id, organization_id, user_context, event):
    """Placeholder - implement as needed"""
    return error_response("NotImplemented", "delete not yet implemented", status_code=501)


def handle_statistics(organization_id):
    """Placeholder - implement as needed"""
    return error_response("NotImplemented", "statistics not yet implemented", status_code=501)
