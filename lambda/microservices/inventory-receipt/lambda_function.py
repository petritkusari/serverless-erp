"""
Microservice: inventory-receipt
Purpose: Handle inventory receipt operations

This is a dedicated microservice Lambda function for receiving inventory.
It uses Lambda Layers for all common functionality.

Version: 1.0
Author: Day 11 - Microservices Split
"""

import json
import boto3
from botocore.config import Config
import uuid
from datetime import datetime, timezone
from decimal import Decimal

# AWS X-Ray SDK (from erp-dependencies layer)
from aws_xray_sdk.core import xray_recorder, patch_all

# Import from Lambda Layers - Common Utilities
from erp_utils.s3_helpers import (
    get_entity, s3_path, get_current_timestamp, decimal_default
)
from erp_utils.validation import validate_required, validate_positive
from erp_utils.exceptions import ValidationError, InventoryError
from erp_utils.responses import success_response, error_response
from erp_utils.logging import StructuredLogger

# Import from Lambda Layers - Business Logic
from erp_business.inventory_helpers import (
    validate_location, validate_product, check_expiry
)

# Patch AWS SDK for X-Ray tracing
patch_all()

# Configure boto3
boto_config = Config(
    max_pool_connections=10,
    retries={'max_attempts': 3, 'mode': 'adaptive'},
    connect_timeout=5,
    read_timeout=30
)

# AWS clients
s3 = boto3.client('s3', config=boto_config)
stepfunctions = boto3.client('stepfunctions', config=boto_config)

# Configuration
BUCKET_NAME = 'erp-serv-acc-dev-europe-frankfurt'
ORG_ID = 'org-c3ba6548'

# Global logger
logger = None


def generate_batch_id():
    """Generate unique batch ID"""
    return f"batch-{uuid.uuid4().hex[:12]}"


def generate_transaction_id():
    """Generate unique transaction ID"""
    return f"txn-{uuid.uuid4().hex[:12]}"


def get_inventory_balance(location_id, product_id, batch_number=None, include_etag=False):
    """Get current inventory balance from S3"""
    try:
        if batch_number:
            key = s3_path(
                f'inventory/balances/{ORG_ID}',
                location_id, product_id,
                f"{batch_number}.json"
            )
        else:
            key = s3_path(
                f'inventory/balances/{ORG_ID}',
                location_id,
                f"{product_id}.json"
            )

        response = s3.get_object(Bucket=BUCKET_NAME, Key=key)
        balance = json.loads(response['Body'].read().decode('utf-8'))

        if include_etag:
            return balance, response['ETag'].strip('"')
        return balance, None

    except s3.exceptions.NoSuchKey:
        return None, None


def update_inventory_balance(location_id, product_id, quantity_change,
                            cost_per_unit=None, batch_info=None,
                            user_context=None):
    """
    Update inventory balance for receipt operation
    Creates new balance if doesn't exist
    """
    batch_number = batch_info.get('batch_number') if batch_info else None

    # Get current balance
    balance, current_etag = get_inventory_balance(
        location_id, product_id, batch_number, include_etag=True
    )

    if balance is None:
        # Create new balance
        balance = {
            'organization_id': ORG_ID,
            'location_id': location_id,
            'product_id': product_id,
            'quantity_on_hand': Decimal('0'),
            'quantity_reserved': Decimal('0'),
            'batches': [],
            'created_at': get_current_timestamp(),
            'created_by': user_context.get('user_id') if user_context else 'system',
            'updated_at': get_current_timestamp(),
            'updated_by': user_context.get('user_id') if user_context else 'system'
        }

    # Update quantities
    balance['quantity_on_hand'] = balance.get('quantity_on_hand', Decimal('0')) + Decimal(str(quantity_change))

    # Update batch tracking
    if batch_number:
        batches = balance.get('batches', [])
        batch_found = False

        for batch in batches:
            if batch['batch_number'] == batch_number:
                batch['quantity'] = batch.get('quantity', Decimal('0')) + Decimal(str(quantity_change))
                batch['updated_at'] = get_current_timestamp()
                batch_found = True
                break

        if not batch_found:
            # Add new batch
            new_batch = {
                'batch_number': batch_number,
                'quantity': Decimal(str(quantity_change)),
                'cost_per_unit': Decimal(str(cost_per_unit)) if cost_per_unit else Decimal('0'),
                'received_date': batch_info.get('received_date', get_current_timestamp()),
                'expiry_date': batch_info.get('expiry_date'),
                'created_at': get_current_timestamp()
            }
            batches.append(new_batch)

        balance['batches'] = batches

    # Update metadata
    balance['updated_at'] = get_current_timestamp()
    balance['updated_by'] = user_context.get('user_id') if user_context else 'system'
    balance['last_transaction_type'] = 'receipt'

    # Save to S3
    if batch_number:
        key = s3_path(
            f'inventory/balances/{ORG_ID}',
            location_id, product_id,
            f"{batch_number}.json"
        )
    else:
        key = s3_path(
            f'inventory/balances/{ORG_ID}',
            location_id,
            f"{product_id}.json"
        )

    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=key,
        Body=json.dumps(balance, indent=2, default=decimal_default),
        ContentType='application/json'
    )

    return balance


def put_transaction(transaction_data):
    """Write transaction log to S3"""
    transaction_id = transaction_data['transaction_id']
    timestamp = transaction_data.get('timestamp', get_current_timestamp())
    date_obj = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))

    key = s3_path(
        f'inventory/transactions/{ORG_ID}',
        str(date_obj.year),
        f"{date_obj.month:02d}",
        f"{date_obj.day:02d}",
        f"{transaction_id}.json"
    )

    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=key,
        Body=json.dumps(transaction_data, indent=2, default=decimal_default),
        ContentType='application/json'
    )


def start_gl_posting_workflow(payload, transaction_id):
    """Start Step Function workflow for GL posting"""
    try:
        state_machine_arn = 'arn:aws:states:eu-central-1:838559287915:stateMachine:GLPostingWorkflow'

        response = stepfunctions.start_execution(
            stateMachineArn=state_machine_arn,
            name=f"gl-{transaction_id}-{int(datetime.now(timezone.utc).timestamp())}",
            input=json.dumps(payload, default=decimal_default)
        )

        logger.info('GL posting workflow started',
                   execution_arn=response['executionArn'],
                   transaction_id=transaction_id)

        return response['executionArn']
    except Exception as e:
        logger.error('Failed to start GL workflow',
                    error=str(e),
                    transaction_id=transaction_id)
        return None


def handle_receipt(event_data, user_context):
    """
    Handle inventory receipt operation

    This is the core business logic for receiving inventory.
    """
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    quantity = event_data.get('quantity')
    cost_per_unit = event_data.get('cost_per_unit')
    batch_info = event_data.get('batch_info', {})

    # Validation
    validate_required(event_data, ['location_id', 'product_id', 'quantity'])
    validate_positive(quantity, 'quantity')

    # Validate location and product exist
    location = validate_location(location_id)
    product = validate_product(product_id)

    logger.info('Processing receipt',
               location_id=location_id,
               location_name=location.get('location_name'),
               product_id=product_id,
               product_name=product.get('product_name'),
               quantity=quantity)

    # Check expiry if provided
    expiry_status = None
    if batch_info.get('expiry_date'):
        expiry_status = check_expiry(batch_info['expiry_date'], 'receipt')
        if expiry_status:
            logger.warning('Expiry status', status=expiry_status)

    # Generate IDs
    transaction_id = generate_transaction_id()
    if batch_info and not batch_info.get('batch_number'):
        batch_info['batch_number'] = generate_batch_id()

    # Update balance
    balance = update_inventory_balance(
        location_id=location_id,
        product_id=product_id,
        quantity_change=quantity,
        cost_per_unit=cost_per_unit,
        batch_info=batch_info,
        user_context=user_context
    )

    # Record transaction
    transaction = {
        'transaction_id': transaction_id,
        'transaction_type': 'RECEIPT',
        'organization_id': ORG_ID,
        'location_id': location_id,
        'product_id': product_id,
        'quantity': quantity,
        'cost_per_unit': cost_per_unit,
        'batch_info': batch_info,
        'timestamp': get_current_timestamp(),
        'user_id': user_context.get('user_id'),
        'expiry_status': expiry_status
    }
    put_transaction(transaction)

    # Start GL posting workflow
    if cost_per_unit:
        gl_payload = {
            'transaction_id': transaction_id,
            'transaction_type': 'INVENTORY_RECEIPT',
            'amount': float(Decimal(str(quantity)) * Decimal(str(cost_per_unit))),
            'location_id': location_id,
            'product_id': product_id
        }
        start_gl_posting_workflow(gl_payload, transaction_id)

    logger.info('Receipt completed',
               transaction_id=transaction_id,
               new_balance=balance['quantity_on_hand'])

    return {
        'transaction_id': transaction_id,
        'balance': {
            'quantity_on_hand': balance['quantity_on_hand'],
            'quantity_reserved': balance['quantity_reserved']
        },
        'expiry_status': expiry_status
    }


def parse_api_gateway_event(event):
    """Transform API Gateway proxy integration event into internal format"""
    path_params = event.get('pathParameters') or {}
    body_str = event.get('body', '{}')

    try:
        body = json.loads(body_str) if body_str else {}
    except json.JSONDecodeError:
        body = {}

    location_id = path_params.get('location_id')

    # Build event data
    data = body.copy()
    if location_id:
        data['location_id'] = location_id

    return {
        'data': data,
        'user_context': body.get('user_context', {})
    }


def lambda_handler(event, context):
    """
    Main Lambda handler for inventory receipt operations

    Supports:
    - Direct invocation with {'data': {...}, 'user_context': {...}}
    - API Gateway proxy integration (auto-detects httpMethod)
    """
    # Initialize structured logger
    global logger
    logger = StructuredLogger('inventory-receipt', context)

    # Check if this is an API Gateway event
    if 'httpMethod' in event:
        logger.info('API Gateway event detected')
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    # Log operation start
    start_time = datetime.now(timezone.utc)
    logger.operation_start(
        'receipt',
        user_id=user_context.get('user_id'),
        location_id=data.get('location_id'),
        product_id=data.get('product_id')
    )

    try:
        result = handle_receipt(data, user_context)

        # Log success
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('receipt', duration_ms, success=True,
                           transaction_id=result.get('transaction_id'))

        return success_response(result, 201)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('receipt', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except InventoryError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('receipt', duration_ms, success=False,
                           error_type='InventoryError', error=str(e))
        return error_response('InventoryError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('receipt', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
