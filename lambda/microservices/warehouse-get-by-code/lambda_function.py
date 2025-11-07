"""
Microservice: warehouse-get-by-code
Purpose: Get warehouse by location code

Version: 1.0
Author: Day 13 - Microservices Split
"""

import json
from datetime import datetime, timezone

from aws_xray_sdk.core import xray_recorder, patch_all
from erp_utils.s3_helpers import get_entity
from erp_utils.validation import validate_required
from erp_utils.exceptions import ValidationError
from erp_utils.responses import success_response, error_response
from erp_utils.logging import StructuredLogger

patch_all()

logger = None


def handle_get_by_code(event_data, user_context):
    location_code = event_data.get('location_code')

    validate_required(event_data, ['location_code'])

    logger.info('Getting warehouse by code', location_code=location_code)

    # First get the location ID from the code index
    code_lookup, _ = get_entity('locations', f"code-{location_code}")

    if not code_lookup:
        raise ValidationError(f"Location code '{location_code}' not found", 'location_code')

    location_id = code_lookup.get('location_id')

    # Now get the actual location
    location, _ = get_entity('locations', location_id)

    if not location:
        raise ValidationError(f"Location {location_id} not found", 'location_id')

    return location


def parse_api_gateway_event(event):
    path_params = event.get('pathParameters') or {}
    body_str = event.get('body', '{}')
    body = json.loads(body_str) if body_str else {}

    location_code = path_params.get('location_code')
    data = body.copy()
    if location_code:
        data['location_code'] = location_code

    return {'data': data, 'user_context': body.get('user_context', {})}


def lambda_handler(event, context):
    global logger
    logger = StructuredLogger('warehouse-get-by-code', context)

    if 'httpMethod' in event:
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    start_time = datetime.now(timezone.utc)
    logger.operation_start('get_by_code', user_id=user_context.get('user_id'),
                          location_code=data.get('location_code'))

    try:
        result = handle_get_by_code(data, user_context)
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('get_by_code', duration_ms, success=True)
        return success_response(result)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('get_by_code', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 404)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('get_by_code', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
