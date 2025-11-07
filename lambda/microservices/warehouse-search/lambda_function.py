"""
Microservice: warehouse-search
Purpose: Search warehouses with filters

Version: 1.0
Author: Day 13 - Microservices Split
"""

import json
from datetime import datetime, timezone

from aws_xray_sdk.core import xray_recorder, patch_all
from erp_utils.s3_helpers import list_entities, get_entity
from erp_utils.exceptions import ValidationError
from erp_utils.responses import success_response, error_response
from erp_utils.logging import StructuredLogger

patch_all()

logger = None


def handle_search(event_data, user_context):
    search_text = event_data.get('search_text', '').lower()
    location_type = event_data.get('location_type')
    city = event_data.get('city')
    is_active = event_data.get('is_active', True)

    logger.info('Searching warehouses',
               search_text=search_text, location_type=location_type,
               city=city, is_active=is_active)

    # List all locations
    objects = list_entities('locations', max_keys=1000)

    matching_locations = []

    for obj in objects:
        key = obj['Key']

        # Skip code lookup files
        if '/code-' in key:
            continue

        # Extract location_id
        location_id = key.split('/')[-1].replace('.json', '')

        # Get location
        location, _ = get_entity('locations', location_id)

        if not location:
            continue

        # Apply filters
        if is_active is not None and location.get('is_active') != is_active:
            continue

        if location_type and location.get('location_type') != location_type:
            continue

        if city:
            location_city = location.get('address', {}).get('city', '').lower()
            if city.lower() not in location_city:
                continue

        if search_text:
            # Search in location_name and location_code
            name = location.get('location_name', '').lower()
            code = location.get('location_code', '').lower()
            if search_text not in name and search_text not in code:
                continue

        matching_locations.append(location)

    logger.info('Search completed', matches=len(matching_locations))

    return {
        'locations': matching_locations,
        'count': len(matching_locations),
        'filters': {
            'search_text': search_text,
            'location_type': location_type,
            'city': city,
            'is_active': is_active
        }
    }


def parse_api_gateway_event(event):
    query_params = event.get('queryStringParameters') or {}
    body_str = event.get('body', '{}')
    body = json.loads(body_str) if body_str else {}

    data = {**body, **query_params}  # Query params override body

    return {'data': data, 'user_context': body.get('user_context', {})}


def lambda_handler(event, context):
    global logger
    logger = StructuredLogger('warehouse-search', context)

    if 'httpMethod' in event:
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    start_time = datetime.now(timezone.utc)
    logger.operation_start('search', user_id=user_context.get('user_id'))

    try:
        result = handle_search(data, user_context)
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('search', duration_ms, success=True, count=result['count'])
        return success_response(result)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('search', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('search', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
