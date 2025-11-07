"""
Microservice: warehouse-statistics
Purpose: Get warehouse statistics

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


def handle_statistics(event_data, user_context):
    logger.info('Calculating warehouse statistics')

    # List all locations
    objects = list_entities('locations', max_keys=1000)

    total_count = 0
    active_count = 0
    inactive_count = 0
    by_type = {}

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

        total_count += 1

        if location.get('is_active', True):
            active_count += 1
        else:
            inactive_count += 1

        # Count by type
        location_type = location.get('location_type', 'Unknown')
        by_type[location_type] = by_type.get(location_type, 0) + 1

    statistics = {
        'total_locations': total_count,
        'active_locations': active_count,
        'inactive_locations': inactive_count,
        'by_type': by_type,
        'generated_at': datetime.now(timezone.utc).isoformat()
    }

    logger.info('Statistics calculated',
               total=total_count, active=active_count,
               inactive=inactive_count)

    return statistics


def parse_api_gateway_event(event):
    body_str = event.get('body', '{}')
    body = json.loads(body_str) if body_str else {}
    return {'data': body, 'user_context': body.get('user_context', {})}


def lambda_handler(event, context):
    global logger
    logger = StructuredLogger('warehouse-statistics', context)

    if 'httpMethod' in event:
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    start_time = datetime.now(timezone.utc)
    logger.operation_start('statistics', user_id=user_context.get('user_id'))

    try:
        result = handle_statistics(data, user_context)
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('statistics', duration_ms, success=True)
        return success_response(result)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('statistics', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('statistics', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
