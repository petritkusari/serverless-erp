"""
Microservice: warehouse-delete
Purpose: Soft delete warehouse (deactivate)

Version: 1.0
Author: Day 13 - Microservices Split
"""

import json
from datetime import datetime, timezone

from aws_xray_sdk.core import xray_recorder, patch_all
from erp_utils.s3_helpers import get_entity, put_entity, get_current_timestamp
from erp_utils.validation import validate_required
from erp_utils.exceptions import ValidationError
from erp_utils.responses import success_response, error_response
from erp_utils.logging import StructuredLogger

patch_all()

logger = None


def handle_delete(event_data, user_context):
    location_id = event_data.get('location_id')

    validate_required(event_data, ['location_id'])

    logger.info('Deactivating warehouse', location_id=location_id)

    # Get existing location
    location, etag = get_entity('locations', location_id, include_version=True)

    if not location:
        raise ValidationError(f"Location {location_id} not found", 'location_id')

    # Soft delete - set is_active to False
    location['is_active'] = False
    location['deactivated_at'] = get_current_timestamp()
    location['deactivated_by'] = user_context.get('user_id', 'system')
    location['updated_at'] = get_current_timestamp()
    location['updated_by'] = user_context.get('user_id', 'system')

    # Save with optimistic locking
    put_entity('locations', location_id, location, expected_etag=etag)

    logger.info('Warehouse deactivated successfully', location_id=location_id)

    return {
        'location_id': location_id,
        'message': 'Location deactivated successfully',
        'is_active': False
    }


def parse_api_gateway_event(event):
    path_params = event.get('pathParameters') or {}
    body_str = event.get('body', '{}')
    body = json.loads(body_str) if body_str else {}

    location_id = path_params.get('location_id')
    data = body.copy()
    if location_id:
        data['location_id'] = location_id

    return {'data': data, 'user_context': body.get('user_context', {})}


def lambda_handler(event, context):
    global logger
    logger = StructuredLogger('warehouse-delete', context)

    if 'httpMethod' in event:
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    start_time = datetime.now(timezone.utc)
    logger.operation_start('delete', user_id=user_context.get('user_id'),
                          location_id=data.get('location_id'))

    try:
        result = handle_delete(data, user_context)
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('delete', duration_ms, success=True)
        return success_response(result)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('delete', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('delete', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
