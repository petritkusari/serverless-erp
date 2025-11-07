"""
Microservice: inventory-adjustment
Purpose: Handle manual inventory adjustments

Version: 1.0
Author: Day 12 - Microservices Split
"""

import json
import boto3
from botocore.config import Config
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from aws_xray_sdk.core import xray_recorder, patch_all
from erp_utils.s3_helpers import s3_path, get_current_timestamp, decimal_default
from erp_utils.validation import validate_required
from erp_utils.exceptions import ValidationError
from erp_utils.responses import success_response, error_response
from erp_utils.logging import StructuredLogger
from erp_business.inventory_helpers import validate_location, validate_product

patch_all()

boto_config = Config(max_pool_connections=10, retries={'max_attempts': 3, 'mode': 'adaptive'})
s3 = boto3.client('s3', config=boto_config)

BUCKET_NAME = 'erp-serv-acc-dev-europe-frankfurt'
ORG_ID = 'org-c3ba6548'
logger = None


def generate_transaction_id():
    return f"txn-{uuid.uuid4().hex[:12]}"


def get_inventory_balance(location_id, product_id):
    try:
        key = s3_path(f'inventory/balances/{ORG_ID}', location_id, f"{product_id}.json")
        response = s3.get_object(Bucket=BUCKET_NAME, Key=key)
        return json.loads(response['Body'].read().decode('utf-8')), None
    except s3.exceptions.NoSuchKey:
        return None, None


def update_inventory_balance(location_id, product_id, adjustment_qty, user_context):
    balance, _ = get_inventory_balance(location_id, product_id)

    if not balance:
        balance = {
            'organization_id': ORG_ID,
            'location_id': location_id,
            'product_id': product_id,
            'quantity_on_hand': Decimal('0'),
            'quantity_reserved': Decimal('0'),
            'batches': [],
            'created_at': get_current_timestamp(),
            'created_by': user_context.get('user_id', 'system')
        }

    balance['quantity_on_hand'] = balance.get('quantity_on_hand', Decimal('0')) + Decimal(str(adjustment_qty))
    balance['updated_at'] = get_current_timestamp()
    balance['updated_by'] = user_context.get('user_id', 'system')
    balance['last_transaction_type'] = 'adjustment'

    key = s3_path(f'inventory/balances/{ORG_ID}', location_id, f"{product_id}.json")
    s3.put_object(Bucket=BUCKET_NAME, Key=key,
                 Body=json.dumps(balance, indent=2, default=decimal_default),
                 ContentType='application/json')
    return balance


def put_transaction(transaction_data):
    transaction_id = transaction_data['transaction_id']
    timestamp = transaction_data.get('timestamp', get_current_timestamp())
    date_obj = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))

    key = s3_path(f'inventory/transactions/{ORG_ID}',
                 str(date_obj.year), f"{date_obj.month:02d}",
                 f"{date_obj.day:02d}", f"{transaction_id}.json")

    s3.put_object(Bucket=BUCKET_NAME, Key=key,
                 Body=json.dumps(transaction_data, indent=2, default=decimal_default),
                 ContentType='application/json')


def handle_adjustment(event_data, user_context):
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    adjustment_quantity = event_data.get('adjustment_quantity')
    reason = event_data.get('reason', 'Manual Adjustment')

    validate_required(event_data, ['location_id', 'product_id', 'adjustment_quantity'])

    validate_location(location_id)
    validate_product(product_id)

    logger.info('Processing adjustment',
               location_id=location_id, product_id=product_id,
               adjustment_quantity=adjustment_quantity, reason=reason)

    balance = update_inventory_balance(location_id, product_id, adjustment_quantity, user_context)

    transaction_id = generate_transaction_id()
    transaction = {
        'transaction_id': transaction_id,
        'transaction_type': 'ADJUSTMENT',
        'organization_id': ORG_ID,
        'location_id': location_id,
        'product_id': product_id,
        'adjustment_quantity': adjustment_quantity,
        'reason': reason,
        'timestamp': get_current_timestamp(),
        'user_id': user_context.get('user_id')
    }
    put_transaction(transaction)

    return {
        'transaction_id': transaction_id,
        'balance': {
            'quantity_on_hand': balance['quantity_on_hand'],
            'quantity_reserved': balance.get('quantity_reserved', 0)
        }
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
    logger = StructuredLogger('inventory-adjustment', context)

    if 'httpMethod' in event:
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    start_time = datetime.now(timezone.utc)
    logger.operation_start('adjustment', user_id=user_context.get('user_id'),
                          location_id=data.get('location_id'), product_id=data.get('product_id'))

    try:
        result = handle_adjustment(data, user_context)
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('adjustment', duration_ms, success=True,
                           transaction_id=result.get('transaction_id'))
        return success_response(result)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('adjustment', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('adjustment', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
