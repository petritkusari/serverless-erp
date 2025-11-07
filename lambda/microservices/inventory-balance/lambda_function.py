"""
Microservice: inventory-balance
Purpose: Get current inventory balance

Version: 1.0
Author: Day 12 - Microservices Split
"""

import json
import boto3
from botocore.config import Config
from datetime import datetime, timezone

from aws_xray_sdk.core import xray_recorder, patch_all
from erp_utils.s3_helpers import s3_path
from erp_utils.validation import validate_required
from erp_utils.exceptions import ValidationError
from erp_utils.responses import success_response, error_response
from erp_utils.logging import StructuredLogger

patch_all()

boto_config = Config(max_pool_connections=10, retries={'max_attempts': 3, 'mode': 'adaptive'})
s3 = boto3.client('s3', config=boto_config)

BUCKET_NAME = 'erp-serv-acc-dev-europe-frankfurt'
ORG_ID = 'org-c3ba6548'
logger = None


def get_inventory_balance(location_id, product_id):
    try:
        key = s3_path(f'inventory/balances/{ORG_ID}', location_id, f"{product_id}.json")
        response = s3.get_object(Bucket=BUCKET_NAME, Key=key)
        return json.loads(response['Body'].read().decode('utf-8'))
    except s3.exceptions.NoSuchKey:
        return None


def handle_get_balance(event_data, user_context):
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')

    validate_required(event_data, ['location_id', 'product_id'])

    logger.info('Getting balance', location_id=location_id, product_id=product_id)

    balance = get_inventory_balance(location_id, product_id)

    if not balance:
        return {
            'location_id': location_id,
            'product_id': product_id,
            'quantity_on_hand': 0,
            'quantity_reserved': 0,
            'quantity_available': 0,
            'batches': []
        }

    quantity_on_hand = balance.get('quantity_on_hand', 0)
    quantity_reserved = balance.get('quantity_reserved', 0)

    return {
        'location_id': location_id,
        'product_id': product_id,
        'quantity_on_hand': quantity_on_hand,
        'quantity_reserved': quantity_reserved,
        'quantity_available': quantity_on_hand - quantity_reserved,
        'batches': balance.get('batches', []),
        'last_updated': balance.get('updated_at')
    }


def parse_api_gateway_event(event):
    path_params = event.get('pathParameters') or {}
    body_str = event.get('body', '{}')
    body = json.loads(body_str) if body_str else {}

    location_id = path_params.get('location_id')
    product_id = path_params.get('product_id')

    data = body.copy()
    if location_id:
        data['location_id'] = location_id
    if product_id:
        data['product_id'] = product_id

    return {'data': data, 'user_context': body.get('user_context', {})}


def lambda_handler(event, context):
    global logger
    logger = StructuredLogger('inventory-balance', context)

    if 'httpMethod' in event:
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    start_time = datetime.now(timezone.utc)
    logger.operation_start('get_balance', user_id=user_context.get('user_id'),
                          location_id=data.get('location_id'), product_id=data.get('product_id'))

    try:
        result = handle_get_balance(data, user_context)
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('get_balance', duration_ms, success=True)
        return success_response(result)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('get_balance', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('get_balance', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
