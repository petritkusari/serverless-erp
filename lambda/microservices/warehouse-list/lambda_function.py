"""
Microservice: warehouse-list
Purpose: List all warehouses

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

ORG_ID = 'org-c3ba6548'
logger = None


def handle_list(event_data, user_context):
    max_results = event_data.get('max_results', 100)
    is_active_only = event_data.get('is_active_only', True)

    logger.info('Listing warehouses', max_results=max_results, is_active_only=is_active_only)

    # List all location files
    objects = list_entities('locations', max_keys=max_results)

    locations = []
    for obj in objects:
        key = obj['Key']

        # Skip code lookup files
        if '/code-' in key:
            continue

        # Extract location_id from key
        location_id = key.split('/')[-1].replace('.json', '')

        # Get location
        location, _ = get_entity('locations', location_id)

        if location:
            # Filter by active status if requested
            if is_active_only and not location.get('is_active', True):
                continue

            locations.append(location)

    logger.info('Warehouses retrieved', count=len(locations))

    return {
        'locations': locations,
        'count': len(locations),
        'max_results': max_results
    }


def parse_api_gateway_event(event):
    query_params = event.get('queryStringParameters') or {}
    body_str = event.get('body', '{}')
    body = json.loads(body_str) if body_str else {}

    data = body.copy()

    # Query params override body
    if 'max_results' in query_params:
        data['max_results'] = int(query_params['max_results'])
    if 'is_active_only' in query_params:
        data['is_active_only'] = query_params['is_active_only'].lower() == 'true'

    return {'data': data, 'user_context': body.get('user_context', {})}


def lambda_handler(event, context):
    global logger
    logger = StructuredLogger('warehouse-list', context)

    if 'httpMethod' in event:
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    start_time = datetime.now(timezone.utc)
    logger.operation_start('list', user_id=user_context.get('user_id'))

    try:
        result = handle_list(data, user_context)
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('list', duration_ms, success=True, count=result['count'])
        return success_response(result)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('list', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('list', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
