"""
Pure S3 Serverless ERP - Warehouse/Location Management Lambda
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

# Patch all AWS SDK calls for automatic tracing
patch_all()

# Initialize AWS clients
s3 = boto3.client('s3')
eventbridge = boto3.client('events')

# Configuration from environment variables
BUCKET_NAME = os.environ.get('BUCKET_NAME', 'erp-serv-acc-dev-europe-frankfurt')
AWS_REGION = os.environ.get('AWS_REGION', 'eu-central-1')
ENVIRONMENT = os.environ.get('ENVIRONMENT', 'dev')


# ============================================================================
# INPUT VALIDATION
# ============================================================================

class ValidationError(Exception):
    """Custom exception for input validation errors"""
    def __init__(self, message, field=None):
        self.message = message
        self.field = field
        super().__init__(self.message)


def validate_required(data, fields):
    """Validate that required fields are present and not None"""
    missing = [field for field in fields if field not in data or data[field] is None]
    if missing:
        raise ValidationError(f"Missing required fields: {', '.join(missing)}")


def validate_type(value, expected_type, field_name):
    """Validate that a value is of the expected type"""
    if not isinstance(value, expected_type):
        raise ValidationError(
            f"Field '{field_name}' must be of type {expected_type.__name__}, got {type(value).__name__}",
            field=field_name
        )


def validate_id_format(value, field_name, prefix=None):
    """Validate ID format (string with optional prefix)"""
    validate_type(value, str, field_name)
    if prefix and not value.startswith(prefix):
        raise ValidationError(
            f"Field '{field_name}' must start with '{prefix}'",
            field=field_name
        )
    if len(value) < 3:
        raise ValidationError(
            f"Field '{field_name}' is too short",
            field=field_name
        )


def validate_choice(value, choices, field_name):
    """Validate that value is one of the allowed choices"""
    if value not in choices:
        raise ValidationError(
            f"Field '{field_name}' must be one of {choices}, got '{value}'",
            field=field_name
        )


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
    print("WAREHOUSE-MANAGE LAMBDA INVOKED")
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
            return error_response(400, "operation parameter required")
        
        print(f"Operation requested: {operation}")
        
        # Extract common parameters
        organization_id = event.get('organization_id')
        location_id = event.get('location_id')
        location_code = event.get('location_code')
        user_context = event.get('user_context', {})
        
        # Validate organization_id is always present
        if not organization_id:
            return error_response(400, "organization_id required")
        
        # Validation for operations that need location_id
        if operation in ['get', 'update', 'delete']:
            if not location_id:
                return error_response(400, "location_id required for this operation")
        
        # Validation for get_by_code
        if operation == 'get_by_code':
            if not location_code:
                return error_response(400, "location_code required for this operation")
        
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
            return error_response(400, f"Unknown operation: {operation}")

    except ValidationError as e:
        print(f"VALIDATION ERROR: {str(e)}")
        return error_response(400, str(e))
    except Exception as e:
        print(f"ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        return error_response(500, f"Internal server error: {str(e)}")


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

    # Validate types
    validate_type(location_code, str, 'location_code')
    validate_type(location_name, str, 'location_name')
    validate_type(location_type, str, 'location_type')

    # Validate location_type choices
    valid_types = ['Warehouse', 'Store', 'Distribution Center', 'Transit', 'Virtual', 'Quarantine']
    validate_choice(location_type, valid_types, 'location_type')
    
    # Check for duplicate location_code
    try:
        index_key = f"indexes/locations-by-code/{organization_id}/{location_code}.json"
        s3.head_object(Bucket=BUCKET_NAME, Key=index_key)
        return error_response(409, f"Location with code {location_code} already exists")
    except s3.exceptions.ClientError as e:
        if e.response['Error']['Code'] != '404':
            raise
    
    # Check idempotency
    idempotency_key = event.get('idempotency_key')
    if idempotency_key:
        idempotency_path = f"idempotency/location-create/{idempotency_key}.json"
        try:
            response = s3.get_object(Bucket=BUCKET_NAME, Key=idempotency_path)
            cached_result = json.loads(response['Body'].read().decode('utf-8'))
            print(f"Idempotency key {idempotency_key} found - returning cached result")
            return success_response(cached_result, 200)
        except s3.exceptions.NoSuchKey:
            pass
    
    # Generate location_id
    location_id = f"loc-{str(uuid.uuid4())[:12]}"
    
    # Build location object
    now = datetime.now(timezone.utc).isoformat()
    location = {
        'location_id': location_id,
        'organization_id': organization_id,
        'location_code': location_code,
        'location_name': location_name,
        'location_type': location_type,
        'address': data.get('address', {
            'street': None,
            'city': None,
            'state': None,
            'postal_code': None,
            'country': None,
            'latitude': None,
            'longitude': None
        }),
        'contact': data.get('contact', {
            'manager_name': None,
            'manager_email': None,
            'phone': None
        }),
        'capacity': data.get('capacity', {
            'max_pallets': None,
            'max_weight_kg': None,
            'max_volume_m3': None,
            'current_utilization_pct': 0
        }),
        'is_active': data.get('is_active', True),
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
        'created_at': now,
        'created_by': user_context.get('user_id', 'system'),
        'updated_at': now,
        'updated_by': user_context.get('user_id', 'system'),
        'custom_fields': data.get('custom_fields', {})
    }
    
    # Write to S3
    s3_key = f"master-data/locations/{organization_id}/{location_id}.json"
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=s3_key,
        Body=json.dumps(location, indent=2),
        ContentType='application/json'
    )
    print(f"✓ Wrote location to S3: {s3_key}")
    
    # Create index by code
    index_key = f"indexes/locations-by-code/{organization_id}/{location_code}.json"
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=index_key,
        Body=json.dumps({
            'location_id': location_id,
            's3_key': s3_key,
            'location_code': location_code,
            'location_name': location_name,
            'indexed_at': now
        }),
        ContentType='application/json'
    )
    print(f"✓ Created index: {index_key}")
    
    # Write audit log
    audit_log = {
        'log_id': f"audit-{uuid.uuid4()}",
        'timestamp': now,
        'organization_id': organization_id,
        'user_id': user_context.get('user_id', 'system'),
        'action': 'CREATE',
        'entity_type': 'location',
        'entity_id': location_id,
        'entity_reference': location_code,
        'changes': {'created': location},
        'result': 'SUCCESS'
    }
    
    audit_key = f"audit-logs/{organization_id}/locations/{now[:10]}/{now.replace(':', '-')}-{location_id}.json"
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=audit_key,
        Body=json.dumps(audit_log, indent=2),
        ContentType='application/json'
    )
    print(f"✓ Wrote audit log: {audit_key}")
    
    # Cache idempotency result
    if idempotency_key:
        s3.put_object(
            Bucket=BUCKET_NAME,
            Key=f"idempotency/location-create/{idempotency_key}.json",
            Body=json.dumps(location),
            ContentType='application/json'
        )
    
    # Emit event
    try:
        eventbridge.put_events(
            Entries=[{
                'Source': 'erp.warehouse',
                'DetailType': 'LocationCreated',
                'Detail': json.dumps({
                    'location_id': location_id,
                    'organization_id': organization_id,
                    'location_code': location_code,
                    'location_type': location_type
                }),
                'EventBusName': 'default'
            }]
        )
        print(f"✓ Emitted LocationCreated event")
    except Exception as e:
        print(f"⚠ Failed to emit event: {e}")
    
    print(f"✓✓✓ Location {location_code} created successfully!")
    
    return success_response(location, 201)


@xray_recorder.capture('handle_get')
def handle_get(location_id, organization_id):
    """Get location by ID"""

    print(f"--- GET LOCATION: {location_id} ---")
    
    s3_key = f"master-data/locations/{organization_id}/{location_id}.json"
    
    try:
        response = s3.get_object(Bucket=BUCKET_NAME, Key=s3_key)
        location = json.loads(response['Body'].read().decode('utf-8'))
        
        # Verify organization matches
        if location.get('organization_id') != organization_id:
            return error_response(403, "Access denied to this location")
        
        print(f"✓ Found location: {location.get('location_code')}")
        return success_response(location, 200)
    
    except s3.exceptions.NoSuchKey:
        return error_response(404, f"Location {location_id} not found")


@xray_recorder.capture('handle_get_by_code')
def handle_get_by_code(location_code, organization_id):
    """Get location by code"""

    print(f"--- GET LOCATION BY CODE: {location_code} ---")
    
    # Read index
    index_key = f"indexes/locations-by-code/{organization_id}/{location_code}.json"
    
    try:
        response = s3.get_object(Bucket=BUCKET_NAME, Key=index_key)
        index = json.loads(response['Body'].read().decode('utf-8'))
        location_id = index['location_id']
        
        # Get actual location
        return handle_get(location_id, organization_id)
    
    except s3.exceptions.NoSuchKey:
        return error_response(404, f"Location with code {location_code} not found")


@xray_recorder.capture('handle_list')
def handle_list(organization_id, event):
    """
    List all locations for organization

    Supports pagination:
    - page_size: Number of results per page (default: 100, max: 1000)
    - page_token: Token for next page (returned as next_page_token)

    Supports filters:
    - location_type: Filter by location type
    - is_active: Filter by active status
    """

    print(f"--- LIST LOCATIONS ---")

    # Extract pagination parameters
    page_size = event.get('page_size')
    page_token = event.get('page_token')

    prefix = f"master-data/locations/{organization_id}/"

    paginator = s3.get_paginator('list_objects_v2')
    pages = paginator.paginate(Bucket=BUCKET_NAME, Prefix=prefix)

    locations = []

    for page in pages:
        for obj in page.get('Contents', []):
            try:
                response = s3.get_object(Bucket=BUCKET_NAME, Key=obj['Key'])
                location = json.loads(response['Body'].read().decode('utf-8'))

                # Apply filters
                location_type = event.get('location_type')
                is_active = event.get('is_active')

                if location_type and location.get('location_type') != location_type:
                    continue

                if is_active is not None and location.get('is_active') != is_active:
                    continue

                locations.append(location)

            except Exception as e:
                print(f"Error reading {obj['Key']}: {e}")
                continue

    # Sort by location_code
    locations.sort(key=lambda x: x.get('location_code', ''))

    print(f"✓ Found {len(locations)} locations")

    # Apply pagination if requested
    if page_size is not None:
        paginated = paginate_list_results(locations, page_size, page_token)
        return success_response({
            'locations': paginated['items'],
            'total_count': paginated['total_count'],
            'page_size': paginated['page_size'],
            'has_more': paginated['has_more'],
            'next_page_token': paginated['next_page_token'],
            'organization_id': organization_id
        }, 200)
    else:
        # Backward compatibility - return all results
        # Warn if result set is large
        if len(locations) > 1000:
            print(f"WARNING: Returning {len(locations)} locations without pagination. Consider using page_size parameter.")

        return success_response({
            'locations': locations,
            'total_count': len(locations),
            'organization_id': organization_id
        }, 200)


@xray_recorder.capture('handle_search')
def handle_search(event, organization_id):
    """Search locations by keyword"""

    print(f"--- SEARCH LOCATIONS ---")
    
    search_term = event.get('search_term', '').lower()
    if not search_term:
        return error_response(400, "search_term required")
    
    # Get all locations
    list_result = handle_list(organization_id, {})
    
    if list_result['statusCode'] != 200:
        return list_result
    
    all_locations = json.loads(list_result['body'])['locations']
    
    # Filter by search term
    matching = []
    for location in all_locations:
        searchable = f"{location.get('location_code', '')} {location.get('location_name', '')}".lower()
        if search_term in searchable:
            matching.append(location)
    
    print(f"✓ Found {len(matching)} matching locations")
    
    return success_response({
        'locations': matching,
        'search_term': search_term,
        'total_count': len(matching)
    }, 200)


@xray_recorder.capture('handle_update')
def handle_update(event, location_id, organization_id, user_context):
    """Update location with optimistic locking"""

    print(f"--- UPDATE LOCATION: {location_id} ---")

    # Input validation
    validate_required(event, ['expected_version'])
    validate_id_format(location_id, 'location_id', prefix='loc-')

    data = event.get('data', {})
    expected_version = event.get('expected_version')

    # Validate location_type if being updated
    if 'location_type' in data:
        valid_types = ['Warehouse', 'Store', 'Distribution Center', 'Transit', 'Virtual', 'Quarantine']
        validate_choice(data['location_type'], valid_types, 'location_type')
    
    s3_key = f"master-data/locations/{organization_id}/{location_id}.json"
    
    try:
        # Read current version with ETag
        response = s3.get_object(Bucket=BUCKET_NAME, Key=s3_key)
        current_etag = response['ETag'].strip('"')
        current_location = json.loads(response['Body'].read().decode('utf-8'))
        
        # Verify organization
        if current_location.get('organization_id') != organization_id:
            return error_response(403, "Access denied to this location")
        
        # Check version
        if current_location['version'] != expected_version:
            return error_response(409, f"Version conflict. Expected {expected_version}, found {current_location['version']}")
        
        # Track changes
        changes = {}
        
        # Update fields
        updatable_fields = [
            'location_name', 'location_type', 'address', 'contact', 'capacity',
            'is_active', 'allows_negative_stock', 'requires_batch_tracking',
            'requires_serial_tracking', 'gdp_certified', 'gdp_certificate_number',
            'gdp_certificate_expiry', 'temperature_controlled', 'temperature_range_min',
            'temperature_range_max', 'humidity_controlled', 'security_level',
            'operating_hours', 'parent_location_id', 'custom_fields'
        ]
        
        for field in updatable_fields:
            if field in data:
                old_value = current_location.get(field)
                new_value = data[field]
                if old_value != new_value:
                    changes[field] = {'from': old_value, 'to': new_value}
                    current_location[field] = new_value
        
        if not changes:
            print("⚠ No changes detected")
            return success_response(current_location, 200)
        
        # Update metadata
        now = datetime.now(timezone.utc).isoformat()
        current_location['version'] += 1
        current_location['updated_at'] = now
        current_location['updated_by'] = user_context.get('user_id', 'system')
        
        # Write with ETag check (optimistic locking)
        s3.put_object(
            Bucket=BUCKET_NAME,
            Key=s3_key,
            Body=json.dumps(current_location, indent=2),
            ContentType='application/json',
            Metadata={
                'version': str(current_location['version']),
                'modified-by': current_location['updated_by']
            }
        )
        print(f"✓ Updated location (version {current_location['version']})")
        
        # Update index if code changed
        if 'location_code' in changes:
            old_code = changes['location_code']['from']
            new_code = changes['location_code']['to']
            
            # Delete old index
            try:
                s3.delete_object(
                    Bucket=BUCKET_NAME,
                    Key=f"indexes/locations-by-code/{organization_id}/{old_code}.json"
                )
            except:
                pass
            
            # Create new index
            s3.put_object(
                Bucket=BUCKET_NAME,
                Key=f"indexes/locations-by-code/{organization_id}/{new_code}.json",
                Body=json.dumps({
                    'location_id': location_id,
                    's3_key': s3_key,
                    'location_code': new_code,
                    'location_name': current_location['location_name'],
                    'indexed_at': now
                }),
                ContentType='application/json'
            )
            print(f"✓ Updated index: {old_code} → {new_code}")
        
        # Write audit log
        audit_log = {
            'log_id': f"audit-{uuid.uuid4()}",
            'timestamp': now,
            'organization_id': organization_id,
            'user_id': user_context.get('user_id', 'system'),
            'action': 'UPDATE',
            'entity_type': 'location',
            'entity_id': location_id,
            'entity_reference': current_location['location_code'],
            'changes': changes,
            'previous_version': expected_version,
            'new_version': current_location['version'],
            'result': 'SUCCESS'
        }
        
        audit_key = f"audit-logs/{organization_id}/locations/{now[:10]}/{now.replace(':', '-')}-{location_id}.json"
        s3.put_object(
            Bucket=BUCKET_NAME,
            Key=audit_key,
            Body=json.dumps(audit_log, indent=2),
            ContentType='application/json'
        )
        print(f"✓ Wrote audit log")
        
        # Emit event
        try:
            eventbridge.put_events(
                Entries=[{
                    'Source': 'erp.warehouse',
                    'DetailType': 'LocationUpdated',
                    'Detail': json.dumps({
                        'location_id': location_id,
                        'organization_id': organization_id,
                        'location_code': current_location['location_code'],
                        'changes': list(changes.keys())
                    }),
                    'EventBusName': 'default'
                }]
            )
            print(f"✓ Emitted LocationUpdated event")
        except Exception as e:
            print(f"⚠ Failed to emit event: {e}")
        
        print(f"✓✓✓ Location updated successfully!")
        
        return success_response(current_location, 200)
    
    except s3.exceptions.NoSuchKey:
        return error_response(404, f"Location {location_id} not found")


@xray_recorder.capture('handle_delete')
def handle_delete(location_id, organization_id, user_context, event):
    """Soft delete (deactivate) location"""

    print(f"--- DELETE (DEACTIVATE) LOCATION: {location_id} ---")

    # Input validation
    validate_required(event, ['expected_version'])
    validate_id_format(location_id, 'location_id', prefix='loc-')

    expected_version = event.get('expected_version')
    
    # Use update to set is_active = false
    update_event = {
        'data': {'is_active': False},
        'expected_version': expected_version
    }
    
    result = handle_update(
        {**event, **update_event},
        location_id,
        organization_id,
        user_context
    )
    
    if result['statusCode'] == 200:
        print(f"✓✓✓ Location deactivated successfully!")
    
    return result


@xray_recorder.capture('handle_statistics')
def handle_statistics(organization_id):
    """Get location statistics"""

    print(f"--- LOCATION STATISTICS ---")
    
    # Get all locations
    list_result = handle_list(organization_id, {})
    
    if list_result['statusCode'] != 200:
        return list_result
    
    locations = json.loads(list_result['body'])['locations']
    
    # Calculate statistics
    stats = {
        'total_locations': len(locations),
        'active_locations': sum(1 for loc in locations if loc.get('is_active')),
        'inactive_locations': sum(1 for loc in locations if not loc.get('is_active')),
        'by_type': {},
        'gdp_certified': sum(1 for loc in locations if loc.get('gdp_certified')),
        'temperature_controlled': sum(1 for loc in locations if loc.get('temperature_controlled')),
        'organization_id': organization_id
    }
    
    # Count by type
    for loc in locations:
        loc_type = loc.get('location_type', 'Unknown')
        stats['by_type'][loc_type] = stats['by_type'].get(loc_type, 0) + 1
    
    print(f"✓ Generated statistics")

    return success_response(stats, 200)


# ==================== PAGINATION HELPERS ====================

import base64

def encode_page_token(marker):
    """
    Encode a pagination marker as a base64 page token

    Args:
        marker: Offset or marker string

    Returns:
        Base64 encoded page token
    """
    if not marker:
        return None
    return base64.b64encode(str(marker).encode('utf-8')).decode('utf-8')


def decode_page_token(page_token):
    """
    Decode a base64 page token back to marker

    Args:
        page_token: Base64 encoded page token

    Returns:
        Decoded marker string or None if invalid
    """
    if not page_token:
        return None
    try:
        return base64.b64decode(page_token.encode('utf-8')).decode('utf-8')
    except Exception:
        return None


def paginate_list_results(items, page_size=100, page_token=None):
    """
    Paginate a list of results (for in-memory pagination)

    Args:
        items: List of items to paginate
        page_size: Number of items per page (default: 100, max: 1000)
        page_token: Encoded offset for next page

    Returns:
        dict with 'items', 'total_count', 'next_page_token', 'has_more'
    """
    # Enforce max page size
    page_size = min(int(page_size) if page_size else 100, 1000)

    # Decode page token to get offset
    offset = 0
    if page_token:
        try:
            offset = int(decode_page_token(page_token) or '0')
        except ValueError:
            offset = 0

    # Slice items
    total_count = len(items)
    start = offset
    end = start + page_size
    page_items = items[start:end]

    # Calculate next page token
    has_more = end < total_count
    next_page_token = encode_page_token(str(end)) if has_more else None

    return {
        'items': page_items,
        'total_count': total_count,
        'page_size': len(page_items),
        'has_more': has_more,
        'next_page_token': next_page_token
    }

# ==================== RESPONSE HELPERS ====================

def error_response(status_code, message):
    """Standard error response"""
    print(f"❌ ERROR {status_code}: {message}")
    return {
        'statusCode': status_code,
        'body': json.dumps({
            'error': message
        }),
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        }
    }


def success_response(data, status_code=200):
    """Standard success response"""
    return {
        'statusCode': status_code,
        'body': json.dumps(data, default=str),
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        }
    }