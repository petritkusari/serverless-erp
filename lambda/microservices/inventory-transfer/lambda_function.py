"""
Microservice: inventory-transfer
Purpose: Handle inventory transfers between locations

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
from erp_utils.validation import validate_required, validate_positive
from erp_utils.exceptions import ValidationError, InsufficientStockError
from erp_utils.responses import success_response, error_response
from erp_utils.logging import StructuredLogger
from erp_business.inventory_helpers import validate_location, validate_product, check_sufficient_stock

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


def update_inventory_balance(location_id, product_id, quantity_change, operation_type, user_context):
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

    balance['quantity_on_hand'] = balance.get('quantity_on_hand', Decimal('0')) + Decimal(str(quantity_change))
    balance['updated_at'] = get_current_timestamp()
    balance['updated_by'] = user_context.get('user_id', 'system')
    balance['last_transaction_type'] = operation_type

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


def handle_transfer(event_data, user_context):
    from_location = event_data.get('from_location')
    to_location = event_data.get('to_location')
    product_id = event_data.get('product_id')
    quantity = event_data.get('quantity')

    validate_required(event_data, ['from_location', 'to_location', 'product_id', 'quantity'])
    validate_positive(quantity, 'quantity')

    if from_location == to_location:
        raise ValidationError("Cannot transfer to the same location", 'to_location')

    validate_location(from_location)
    validate_location(to_location)
    validate_product(product_id)

    logger.info('Processing transfer',
               from_location=from_location, to_location=to_location,
               product_id=product_id, quantity=quantity)

    # Check source balance
    source_balance, _ = get_inventory_balance(from_location, product_id)
    if not source_balance:
        raise InsufficientStockError(f"No inventory at source location")

    check_sufficient_stock(source_balance, Decimal(str(quantity)))

    # Issue from source
    update_inventory_balance(from_location, product_id, -Decimal(str(quantity)), 'transfer_out', user_context)

    # Receipt to destination
    update_inventory_balance(to_location, product_id, Decimal(str(quantity)), 'transfer_in', user_context)

    # Record transaction
    transaction_id = generate_transaction_id()
    transaction = {
        'transaction_id': transaction_id,
        'transaction_type': 'TRANSFER',
        'organization_id': ORG_ID,
        'from_location': from_location,
        'to_location': to_location,
        'product_id': product_id,
        'quantity': quantity,
        'timestamp': get_current_timestamp(),
        'user_id': user_context.get('user_id')
    }
    put_transaction(transaction)

    return {
        'transaction_id': transaction_id,
        'from_location': from_location,
        'to_location': to_location,
        'quantity': quantity
    }


def parse_api_gateway_event(event):
    body_str = event.get('body', '{}')
    body = json.loads(body_str) if body_str else {}
    return {'data': body, 'user_context': body.get('user_context', {})}


def lambda_handler(event, context):
    global logger
    logger = StructuredLogger('inventory-transfer', context)

    if 'httpMethod' in event:
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    start_time = datetime.now(timezone.utc)
    logger.operation_start('transfer', user_id=user_context.get('user_id'))

    try:
        result = handle_transfer(data, user_context)
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('transfer', duration_ms, success=True,
                           transaction_id=result.get('transaction_id'))
        return success_response(result)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('transfer', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except InsufficientStockError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('transfer', duration_ms, success=False,
                           error_type='InsufficientStockError', error=str(e))
        return error_response('InsufficientStockError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('transfer', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
