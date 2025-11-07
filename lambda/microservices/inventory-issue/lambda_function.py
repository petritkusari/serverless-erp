"""
Microservice: inventory-issue
Purpose: Handle inventory issue (consumption/sale) operations

Issues inventory from locations with batch picking support (FEFO/FIFO/LIFO).

Version: 1.0
Author: Day 12 - Microservices Split
"""

import json
import boto3
from botocore.config import Config
import uuid
from datetime import datetime, timezone
from decimal import Decimal

# AWS X-Ray SDK
from aws_xray_sdk.core import xray_recorder, patch_all

# Lambda Layers - Common Utilities
from erp_utils.s3_helpers import get_entity, s3_path, get_current_timestamp, decimal_default
from erp_utils.validation import validate_required, validate_positive
from erp_utils.exceptions import ValidationError, InsufficientStockError
from erp_utils.responses import success_response, error_response
from erp_utils.logging import StructuredLogger

# Lambda Layers - Business Logic
from erp_business.inventory_helpers import (
    validate_location, validate_product, check_expiry,
    sort_batches_by_strategy, check_sufficient_stock
)

patch_all()

# Configure boto3
boto_config = Config(
    max_pool_connections=10,
    retries={'max_attempts': 3, 'mode': 'adaptive'},
    connect_timeout=5,
    read_timeout=30
)

s3 = boto3.client('s3', config=boto_config)

# Configuration
BUCKET_NAME = 'erp-serv-acc-dev-europe-frankfurt'
ORG_ID = 'org-c3ba6548'
DEFAULT_PICKING_STRATEGY = 'FEFO'

logger = None


def generate_transaction_id():
    return f"txn-{uuid.uuid4().hex[:12]}"


def get_inventory_balance(location_id, product_id, include_etag=False):
    """Get inventory balance from S3"""
    try:
        # Use s3_path helper for consistent path construction (s3_path adds ORG_ID automatically)
        key = s3_path('inventory/balances', location_id, f"{product_id}.json")
        response = s3.get_object(Bucket=BUCKET_NAME, Key=key)
        balance = json.loads(response['Body'].read().decode('utf-8'))

        if include_etag:
            return balance, response['ETag'].strip('"')
        return balance, None
    except s3.exceptions.NoSuchKey:
        return None, None


def update_batch_quantity(location_id, product_id, batch_number, quantity_change, user_context):
    """Update a specific batch quantity"""
    balance, etag = get_inventory_balance(location_id, product_id, include_etag=True)

    if not balance:
        raise InsufficientStockError(f"No inventory found for product {product_id}")

    # Find and update the batch
    batches = balance.get('batches', [])
    batch_found = False

    for batch in batches:
        if batch['batch_number'] == batch_number:
            old_qty = Decimal(str(batch.get('quantity', 0)))
            new_qty = old_qty + Decimal(str(quantity_change))

            if new_qty < 0:
                raise InsufficientStockError(
                    f"Insufficient stock in batch {batch_number}: {old_qty} available, {abs(quantity_change)} requested"
                )

            batch['quantity'] = new_qty
            batch['updated_at'] = get_current_timestamp()
            batch_found = True
            break

    if not batch_found:
        raise InsufficientStockError(f"Batch {batch_number} not found")

    # Update total quantity
    balance['quantity_on_hand'] = balance.get('quantity_on_hand', Decimal('0')) + Decimal(str(quantity_change))
    balance['updated_at'] = get_current_timestamp()
    balance['updated_by'] = user_context.get('user_id') if user_context else 'system'
    balance['last_transaction_type'] = 'issue'

    # Save to S3
    key = s3_path(f'inventory/balances/{ORG_ID}', location_id, f"{product_id}.json")
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=key,
        Body=json.dumps(balance, indent=2, default=decimal_default),
        ContentType='application/json'
    )

    return balance


def put_transaction(transaction_data):
    """Write transaction to S3"""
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


def handle_issue(event_data, user_context):
    """
    Handle inventory issue operation

    Issues inventory from location with batch picking support.
    """
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    quantity = event_data.get('quantity')
    picking_strategy = event_data.get('picking_strategy', DEFAULT_PICKING_STRATEGY)
    reference_type = event_data.get('reference_type', 'MANUAL')
    reference_id = event_data.get('reference_id')

    # Validation
    validate_required(event_data, ['location_id', 'product_id', 'quantity'])
    validate_positive(quantity, 'quantity')
    quantity = Decimal(str(quantity))

    # Validate location and product
    location = validate_location(location_id)
    product = validate_product(product_id)

    logger.info('Processing issue',
               location_id=location_id,
               location_name=location.get('location_name'),
               product_id=product_id,
               product_name=product.get('product_name'),
               quantity=float(quantity),
               picking_strategy=picking_strategy)

    # Get current balance
    balance, _ = get_inventory_balance(location_id, product_id)
    if not balance:
        raise InsufficientStockError(f"No inventory found for product {product_id} at location {location_id}")

    # Check sufficient stock using layer helper (now handles type conversions)
    check_sufficient_stock(balance, quantity)

    # Sort batches by picking strategy
    batches = balance.get('batches', [])

    # If no batches exist, create a virtual batch from balance data
    if not batches:
        qty_on_hand = balance.get('quantity_on_hand', balance.get('on_hand_quantity', 0))
        avg_cost = balance.get('weighted_avg_cost', balance.get('weighted_average_cost', 0))

        # Ensure values are numeric
        qty_on_hand = float(qty_on_hand) if qty_on_hand else 0
        avg_cost = float(avg_cost) if avg_cost else 0

        if qty_on_hand <= 0:
            raise InsufficientStockError(f"No inventory available for product {product_id} at location {location_id}")

        # Create a virtual batch from balance totals
        batches = [{
            'batch_number': 'VIRTUAL-BATCH',
            'quantity': qty_on_hand,
            'cost_per_unit': avg_cost,
            'received_date': balance.get('last_receipt_date', balance.get('last_movement_date', get_current_timestamp()))
        }]

    sorted_batches = sort_batches_by_strategy(batches, picking_strategy)

    # Pick from batches
    remaining_qty = quantity
    picked_batches = []
    total_cogs = Decimal('0')

    for batch in sorted_batches:
        if remaining_qty <= 0:
            break

        batch_qty = Decimal(str(batch.get('quantity', 0)))
        if batch_qty <= 0:
            continue

        # Check expiry
        if batch.get('expiry_date'):
            expiry_status = check_expiry(batch['expiry_date'], 'issue')
            if expiry_status == "EXPIRED":
                logger.warning('Skipping expired batch',
                             batch_number=batch['batch_number'],
                             expiry_date=batch['expiry_date'])
                continue

        # Determine how much to pick from this batch
        pick_qty = min(remaining_qty, batch_qty)
        unit_cost = Decimal(str(batch.get('cost_per_unit', 0)))
        batch_cogs = pick_qty * unit_cost

        picked_batches.append({
            'batch_number': batch['batch_number'],
            'quantity': pick_qty,
            'unit_cost': unit_cost,
            'batch_cogs': batch_cogs
        })

        # Update the batch (skip for virtual batches - they'll be updated in the total)
        if batch['batch_number'] != 'VIRTUAL-BATCH':
            update_batch_quantity(location_id, product_id, batch['batch_number'], -pick_qty, user_context)

        total_cogs += batch_cogs
        remaining_qty -= pick_qty

        logger.info('Picked from batch',
                   batch_number=batch['batch_number'],
                   quantity=float(pick_qty),
                   remaining=float(remaining_qty))

    if remaining_qty > 0:
        raise InsufficientStockError(
            f"Insufficient stock: {float(quantity - remaining_qty)} available, {float(quantity)} requested"
        )

    # If we used a virtual batch, update the total balance quantity directly
    if picked_batches and picked_batches[0].get('batch_number') == 'VIRTUAL-BATCH':
        balance, etag = get_inventory_balance(location_id, product_id, include_etag=True)
        qty_field = 'quantity_on_hand' if 'quantity_on_hand' in balance else 'on_hand_quantity'
        current = Decimal(str(balance.get(qty_field, 0)))
        balance[qty_field] = str(current - quantity)
        balance['updated_at'] = get_current_timestamp()
        balance['updated_by'] = user_context.get('user_id') if user_context else 'system'
        balance['last_transaction_type'] = 'issue'

        # Save to S3 (s3_path adds ORG_ID automatically)
        key = s3_path('inventory/balances', location_id, f"{product_id}.json")
        s3.put_object(
            Bucket=BUCKET_NAME,
            Key=key,
            Body=json.dumps(balance, indent=2, default=decimal_default),
            ContentType='application/json'
        )

    # Get updated balance
    final_balance, _ = get_inventory_balance(location_id, product_id)

    # Record transaction
    transaction_id = generate_transaction_id()
    transaction = {
        'transaction_id': transaction_id,
        'transaction_type': 'ISSUE',
        'organization_id': ORG_ID,
        'location_id': location_id,
        'product_id': product_id,
        'quantity': quantity,
        'picking_strategy': picking_strategy,
        'picked_batches': [
            {
                'batch_number': b['batch_number'],
                'quantity': b['quantity'],
                'unit_cost': b['unit_cost'],
                'batch_cogs': b['batch_cogs']
            } for b in picked_batches
        ],
        'total_cogs': total_cogs,
        'reference_type': reference_type,
        'reference_id': reference_id,
        'timestamp': get_current_timestamp(),
        'user_id': user_context.get('user_id')
    }
    put_transaction(transaction)

    logger.info('Issue completed',
               transaction_id=transaction_id,
               quantity_issued=float(quantity),
               batches_used=len(picked_batches),
               new_balance=float(final_balance['quantity_on_hand']))

    return {
        'transaction_id': transaction_id,
        'picked_batches': [
            {
                'batch_number': b['batch_number'],
                'quantity': float(b['quantity'])
            } for b in picked_batches
        ],
        'balance': {
            'quantity_on_hand': final_balance['quantity_on_hand'],
            'quantity_reserved': final_balance.get('quantity_reserved', 0)
        },
        'total_cogs': float(total_cogs)
    }


def parse_api_gateway_event(event):
    """Transform API Gateway event"""
    path_params = event.get('pathParameters') or {}
    body_str = event.get('body', '{}')

    try:
        body = json.loads(body_str) if body_str else {}
    except json.JSONDecodeError:
        body = {}

    location_id = path_params.get('location_id')
    data = body.copy()
    if location_id:
        data['location_id'] = location_id

    return {
        'data': data,
        'user_context': body.get('user_context', {})
    }


def lambda_handler(event, context):
    """Main Lambda handler for inventory issue operations"""
    global logger
    logger = StructuredLogger('inventory-issue', context)

    # Check if this is an API Gateway event
    if 'httpMethod' in event:
        logger.info('API Gateway event detected')
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    # Log operation start
    start_time = datetime.now(timezone.utc)
    logger.operation_start(
        'issue',
        user_id=user_context.get('user_id'),
        location_id=data.get('location_id'),
        product_id=data.get('product_id')
    )

    try:
        result = handle_issue(data, user_context)

        # Log success
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('issue', duration_ms, success=True,
                           transaction_id=result.get('transaction_id'))

        return success_response(result)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('issue', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except InsufficientStockError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('issue', duration_ms, success=False,
                           error_type='InsufficientStockError', error=str(e))
        return error_response('InsufficientStockError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('issue', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
