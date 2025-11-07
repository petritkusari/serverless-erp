"""
Microservice: inventory-expiring
Purpose: Get products expiring within specified days

Version: 1.0
Author: Day 12 - Microservices Split
"""

import json
import boto3
from botocore.config import Config
from datetime import datetime, timezone, timedelta

from aws_xray_sdk.core import xray_recorder, patch_all
from erp_utils.s3_helpers import s3_path
from erp_utils.exceptions import ValidationError
from erp_utils.responses import success_response, error_response
from erp_utils.logging import StructuredLogger

patch_all()

boto_config = Config(max_pool_connections=10, retries={'max_attempts': 3, 'mode': 'adaptive'})
s3 = boto3.client('s3', config=boto_config)

BUCKET_NAME = 'erp-serv-acc-dev-europe-frankfurt'
ORG_ID = 'org-c3ba6548'
DAYS_BEFORE_EXPIRY_WARNING = 90

logger = None


def handle_get_expiring(event_data, user_context):
    """
    Get products expiring within specified days

    Note: This is a simplified implementation.
    In production, you would scan all balances and check expiry dates.
    """
    days = event_data.get('days', DAYS_BEFORE_EXPIRY_WARNING)

    logger.info('Getting expiring products', days=days)

    # Simplified implementation - returns structure
    # In production, this would scan inventory/balances prefix
    # and filter by expiry_date in batches

    cutoff_date = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()

    return {
        'expiring_products': [],
        'days': days,
        'cutoff_date': cutoff_date,
        'note': 'Full scan implementation pending - would scan all inventory balances'
    }


def parse_api_gateway_event(event):
    query_params = event.get('queryStringParameters') or {}
    body_str = event.get('body', '{}')

    try:
        body = json.loads(body_str) if body_str else {}
    except json.JSONDecodeError:
        body = {}

    data = body.copy()

    # Days can be in query params or body
    if 'days' in query_params:
        data['days'] = int(query_params['days'])

    return {'data': data, 'user_context': body.get('user_context', {})}


def lambda_handler(event, context):
    global logger
    logger = StructuredLogger('inventory-expiring', context)

    if 'httpMethod' in event:
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    start_time = datetime.now(timezone.utc)
    logger.operation_start('get_expiring', user_id=user_context.get('user_id'))

    try:
        result = handle_get_expiring(data, user_context)
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('get_expiring', duration_ms, success=True)
        return success_response(result)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('get_expiring', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('get_expiring', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
