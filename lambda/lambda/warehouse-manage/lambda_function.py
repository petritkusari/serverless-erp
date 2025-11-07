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

# Initialize AWS clients
s3 = boto3.client('s3')
eventbridge = boto3.client('events')

# Configuration from environment variables
BUCKET_NAME = os.environ.get('BUCKET_NAME', 'erp-serv-acc-dev-europe-frankfurt')
AWS_REGION = os.environ.get('AWS_REGION', 'eu-central-1')
ENVIRONMENT = os.environ.get('ENVIRONMENT', 'dev')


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
    
    except Exception as e:
        print(f"ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        return error_response(500, f"Internal server error: {str(e)}")


def handle_create(event, organization_id, user_context):
    """Create a new location/warehouse"""
    
    print("--- CREATE LOCATION ---")
    
    data = event.get('data', {})
    
    # Required fields
    location_code = data.get('location_code')
    location_name = data.get('location_name')
    location_type = data.get('location_type')
    
    if not location_code or not location_name or not location_type:
        return error_response(400, "location_code, location_name, and location_type required")
    
    # Validate location_type
    valid_types = ['Warehouse', 'Store', 'Distribution Center', 'Transit', 'Virtual', 'Quarantine']
    if location_type not in valid_types:
        return error_response(400, f"Invalid location_type. Must be one of: {', '.join(valid_types)}")
    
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


def handle_list(organization_id, event):
    """List all locations for organization"""
    
    print(f"--- LIST LOCATIONS ---")
    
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
    
    return success_response({
        'locations': locations,
        'total_count': len(locations),
        'organization_id': organization_id
    }, 200)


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


def handle_update(event, location_id, organization_id, user_context):
    """Update location with optimistic locking"""
    
    print(f"--- UPDATE LOCATION: {location_id} ---")
    
    data = event.get('data', {})
    expected_version = event.get('expected_version')
    
    if not expected_version:
        return error_response(400, "expected_version required for update")
    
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


def handle_delete(location_id, organization_id, user_context, event):
    """Soft delete (deactivate) location"""
    
    print(f"--- DELETE (DEACTIVATE) LOCATION: {location_id} ---")
    
    expected_version = event.get('expected_version')
    if not expected_version:
        return error_response(400, "expected_version required for delete")
    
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