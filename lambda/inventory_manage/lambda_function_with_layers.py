"""
inventory_manage - MIGRATED TO USE LAMBDA LAYERS

Complete Inventory Management Lambda using Lambda Layers
- Imports common code from erp-dependencies, erp-common-utils, erp-business-logic layers
- Reduced from 15.7 MB to ~5 KB
- Only contains inventory-specific operation handlers

Version: 3.0 (Layer-based)
Last Updated: November 2, 2025
"""

import json
import boto3
from botocore.config import Config
import uuid
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import traceback
from typing import Dict, List, Optional, Any

# AWS X-Ray SDK for distributed tracing (from erp-dependencies layer)
from aws_xray_sdk.core import xray_recorder, patch_all

# Import from Lambda Layers - Common Utilities
from erp_utils.s3_helpers import (
    get_entity, put_entity, list_entities, s3_path,
    get_current_timestamp, decimal_default
)
from erp_utils.validation import (
    validate_required, validate_type, validate_positive,
    validate_non_negative, validate_id_format,
    validate_date_format, validate_choice
)
from erp_utils.exceptions import (
    ValidationError, InventoryError, InsufficientStockError,
    ExpiredProductError, LocationNotFoundError, BatchNotFoundError,
    ConcurrentModificationError
)
from erp_utils.responses import success_response, error_response
from erp_utils.logging import StructuredLogger

# Import from Lambda Layers - Business Logic
from erp_business.inventory_helpers import (
    validate_location, validate_product, check_expiry,
    calculate_weighted_average_cost, sort_batches_by_strategy,
    check_sufficient_stock
)

# Patch all AWS SDK calls for automatic tracing
patch_all()

# Configure boto3 with connection pooling
boto_config = Config(
    max_pool_connections=50,
    retries={'max_attempts': 3, 'mode': 'adaptive'},
    connect_timeout=5,
    read_timeout=60
)

# Initialize AWS clients
s3 = boto3.client('s3', config=boto_config)
stepfunctions = boto3.client('stepfunctions', config=boto_config)

# Configuration
BUCKET_NAME = 'erp-serv-acc-dev-europe-frankfurt'
ORG_ID = 'org-c3ba6548'
DAYS_BEFORE_EXPIRY_WARNING = 90
NEGATIVE_STOCK_ALLOWED = False
ROUNDING_ADJUSTMENT_THRESHOLD = Decimal('0.01')
DEFAULT_PICKING_STRATEGY = 'FEFO'

# GL Account Mappings
INVENTORY_ADJUSTMENT_ACCOUNT = '5110'
INVENTORY_ACCOUNTS_BY_TYPE = {
    'RAW_MATERIAL': '1300',
    'FINISHED_GOOD': '1310',
    'STANDARD': '1310',
    'DEFAULT': '1310'
}

# Global logger (initialized in lambda_handler)
logger = None


# ==================== INVENTORY-SPECIFIC S3 HELPERS ====================

def get_inventory_balance(location_id, product_id, batch_number=None, include_etag=False):
    """
    Get current inventory balance for location+product (optionally batch-specific)

    Returns:
        (balance_dict, etag) if balance exists
        (None, None) if balance doesn't exist
    """
    try:
        if batch_number:
            # Batch-level balance
            key = s3_path(
                f'inventory/balances/{ORG_ID}',
                location_id,
                product_id,
                f"{batch_number}.json"
            )
        else:
            # Aggregate balance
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


def update_inventory_balance(
    location_id, product_id, quantity_change,
    cost_per_unit=None, batch_info=None, serial_info=None,
    reservation_change=0, user_context=None, operation_type='receipt',
    expected_etag=None
):
    """
    Update inventory balance with optimistic locking
    Creates new balance if doesn't exist
    """
    batch_number = batch_info.get('batch_number') if batch_info else None

    # Get current balance
    balance, current_etag = get_inventory_balance(
        location_id, product_id, batch_number, include_etag=True
    )

    # Check optimistic lock
    if expected_etag and current_etag != expected_etag:
        raise ConcurrentModificationError(
            f"Balance was modified by another process. Please retry."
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
        current_etag = None

    # Update quantities
    balance['quantity_on_hand'] = balance.get('quantity_on_hand', Decimal('0')) + Decimal(str(quantity_change))
    balance['quantity_reserved'] = balance.get('quantity_reserved', Decimal('0')) + Decimal(str(reservation_change))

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

        if not batch_found and quantity_change != 0:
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
    balance['last_transaction_type'] = operation_type

    # Save with optimistic locking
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

    put_params = {
        'Bucket': BUCKET_NAME,
        'Key': key,
        'Body': json.dumps(balance, indent=2, default=decimal_default),
        'ContentType': 'application/json'
    }

    if current_etag:
        put_params['IfMatch'] = current_etag

    try:
        response = s3.put_object(**put_params)
        new_etag = response['ETag'].strip('"')
        return balance, new_etag
    except s3.exceptions.ClientError as e:
        if e.response['Error']['Code'] == 'PreconditionFailed':
            raise ConcurrentModificationError(
                "Balance was modified by another process. Please retry."
            )
        raise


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


def generate_batch_id():
    return f"batch-{uuid.uuid4().hex[:12]}"

def generate_transaction_id():
    return f"txn-{uuid.uuid4().hex[:12]}"


# ==================== OPERATION HANDLERS ====================

def handle_receipt(event_data, user_context):
    """Handle inventory receipt operation"""
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    quantity = event_data.get('quantity')
    cost_per_unit = event_data.get('cost_per_unit')
    batch_info = event_data.get('batch_info', {})

    # Validation
    validate_required(event_data, ['location_id', 'product_id', 'quantity'])
    validate_positive(quantity, 'quantity')

    # Validate location and product
    location = validate_location(location_id)
    product = validate_product(product_id)

    # Check expiry if provided
    expiry_status = None
    if batch_info.get('expiry_date'):
        expiry_status = check_expiry(batch_info['expiry_date'], 'receipt')

    # Generate IDs
    transaction_id = generate_transaction_id()
    if batch_info and not batch_info.get('batch_number'):
        batch_info['batch_number'] = generate_batch_id()

    # Update balance
    balance, _ = update_inventory_balance(
        location_id=location_id,
        product_id=product_id,
        quantity_change=quantity,
        cost_per_unit=cost_per_unit,
        batch_info=batch_info,
        user_context=user_context,
        operation_type='receipt'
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

    return {
        'transaction_id': transaction_id,
        'balance': {
            'quantity_on_hand': balance['quantity_on_hand'],
            'quantity_reserved': balance['quantity_reserved']
        },
        'expiry_status': expiry_status
    }


def handle_issue(event_data, user_context):
    """Handle inventory issue operation"""
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    quantity = event_data.get('quantity')
    picking_strategy = event_data.get('picking_strategy', DEFAULT_PICKING_STRATEGY)

    # Validation
    validate_required(event_data, ['location_id', 'product_id', 'quantity'])
    validate_positive(quantity, 'quantity')

    # Validate location and product
    validate_location(location_id)
    validate_product(product_id)

    # Get current balance
    balance, balance_etag = get_inventory_balance(location_id, product_id, include_etag=True)
    if not balance:
        raise InsufficientStockError(f"No inventory found for product {product_id} at location {location_id}")

    # Check stock availability
    check_sufficient_stock(balance, Decimal(str(quantity)))

    # Sort batches by strategy
    batches = balance.get('batches', [])
    sorted_batches = sort_batches_by_strategy(batches, picking_strategy)

    # Pick from batches
    remaining_qty = Decimal(str(quantity))
    picked_batches = []

    for batch in sorted_batches:
        if remaining_qty <= 0:
            break

        batch_qty = Decimal(str(batch.get('quantity', 0)))
        if batch_qty <= 0:
            continue

        # Check expiry
        if batch.get('expiry_date'):
            check_expiry(batch['expiry_date'], 'issue')

        # Pick quantity
        pick_qty = min(remaining_qty, batch_qty)
        picked_batches.append({
            'batch_number': batch['batch_number'],
            'quantity': pick_qty,
            'cost_per_unit': batch.get('cost_per_unit')
        })

        # Update batch quantity
        batch['quantity'] = batch_qty - pick_qty
        remaining_qty -= pick_qty

    if remaining_qty > 0:
        raise InsufficientStockError(f"Insufficient stock: short by {remaining_qty}")

    # Update balance
    balance['quantity_on_hand'] = balance['quantity_on_hand'] - Decimal(str(quantity))
    balance['updated_at'] = get_current_timestamp()
    balance['updated_by'] = user_context.get('user_id')
    balance['last_transaction_type'] = 'issue'

    # Save with optimistic locking
    key = s3_path(f'inventory/balances/{ORG_ID}', location_id, f"{product_id}.json")
    put_params = {
        'Bucket': BUCKET_NAME,
        'Key': key,
        'Body': json.dumps(balance, indent=2, default=decimal_default),
        'ContentType': 'application/json',
        'IfMatch': balance_etag
    }

    try:
        s3.put_object(**put_params)
    except s3.exceptions.ClientError as e:
        if e.response['Error']['Code'] == 'PreconditionFailed':
            raise ConcurrentModificationError("Balance was modified. Please retry.")
        raise

    # Record transaction
    transaction_id = generate_transaction_id()
    transaction = {
        'transaction_id': transaction_id,
        'transaction_type': 'ISSUE',
        'organization_id': ORG_ID,
        'location_id': location_id,
        'product_id': product_id,
        'quantity': quantity,
        'picked_batches': picked_batches,
        'picking_strategy': picking_strategy,
        'timestamp': get_current_timestamp(),
        'user_id': user_context.get('user_id')
    }
    put_transaction(transaction)

    return {
        'transaction_id': transaction_id,
        'picked_batches': picked_batches,
        'balance': {
            'quantity_on_hand': balance['quantity_on_hand'],
            'quantity_reserved': balance['quantity_reserved']
        }
    }


def handle_adjustment(event_data, user_context):
    """Handle inventory adjustment operation"""
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    adjustment_quantity = event_data.get('adjustment_quantity')
    reason = event_data.get('reason', 'Manual Adjustment')

    # Validation
    validate_required(event_data, ['location_id', 'product_id', 'adjustment_quantity'])

    # Validate location and product
    validate_location(location_id)
    validate_product(product_id)

    # Update balance
    balance, _ = update_inventory_balance(
        location_id=location_id,
        product_id=product_id,
        quantity_change=adjustment_quantity,
        user_context=user_context,
        operation_type='adjustment'
    )

    # Record transaction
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
            'quantity_reserved': balance['quantity_reserved']
        }
    }


def handle_transfer(event_data, user_context):
    """Handle inventory transfer between locations"""
    from_location = event_data.get('from_location')
    to_location = event_data.get('to_location')
    product_id = event_data.get('product_id')
    quantity = event_data.get('quantity')

    # Validation
    validate_required(event_data, ['from_location', 'to_location', 'product_id', 'quantity'])
    validate_positive(quantity, 'quantity')

    if from_location == to_location:
        raise ValidationError("Cannot transfer to the same location", 'to_location')

    # Validate locations and product
    validate_location(from_location)
    validate_location(to_location)
    validate_product(product_id)

    # Get source balance
    source_balance, _ = get_inventory_balance(from_location, product_id, include_etag=True)
    if not source_balance:
        raise InsufficientStockError(f"No inventory at source location")

    check_sufficient_stock(source_balance, Decimal(str(quantity)))

    # Issue from source
    update_inventory_balance(
        location_id=from_location,
        product_id=product_id,
        quantity_change=-Decimal(str(quantity)),
        user_context=user_context,
        operation_type='transfer_out'
    )

    # Receipt to destination
    update_inventory_balance(
        location_id=to_location,
        product_id=product_id,
        quantity_change=Decimal(str(quantity)),
        user_context=user_context,
        operation_type='transfer_in'
    )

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


def handle_get_balance(event_data, user_context):
    """Get current inventory balance"""
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')

    validate_required(event_data, ['location_id', 'product_id'])

    balance, _ = get_inventory_balance(location_id, product_id)

    if not balance:
        return {
            'location_id': location_id,
            'product_id': product_id,
            'quantity_on_hand': 0,
            'quantity_reserved': 0,
            'batches': []
        }

    return balance


def handle_reserve(event_data, user_context):
    """Reserve inventory for orders"""
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    quantity = event_data.get('quantity')

    validate_required(event_data, ['location_id', 'product_id', 'quantity'])
    validate_positive(quantity, 'quantity')

    # Update balance with reservation
    balance, _ = update_inventory_balance(
        location_id=location_id,
        product_id=product_id,
        quantity_change=0,
        reservation_change=Decimal(str(quantity)),
        user_context=user_context,
        operation_type='reserve'
    )

    transaction_id = generate_transaction_id()

    return {
        'transaction_id': transaction_id,
        'reserved_quantity': quantity,
        'balance': {
            'quantity_on_hand': balance['quantity_on_hand'],
            'quantity_reserved': balance['quantity_reserved']
        }
    }


def handle_release_reservation(event_data, user_context):
    """Release reserved inventory"""
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    quantity = event_data.get('quantity')

    validate_required(event_data, ['location_id', 'product_id', 'quantity'])
    validate_positive(quantity, 'quantity')

    # Update balance - reduce reservation
    balance, _ = update_inventory_balance(
        location_id=location_id,
        product_id=product_id,
        quantity_change=0,
        reservation_change=-Decimal(str(quantity)),
        user_context=user_context,
        operation_type='release_reservation'
    )

    transaction_id = generate_transaction_id()

    return {
        'transaction_id': transaction_id,
        'released_quantity': quantity,
        'balance': {
            'quantity_on_hand': balance['quantity_on_hand'],
            'quantity_reserved': balance['quantity_reserved']
        }
    }


def handle_get_expiring(event_data, user_context):
    """Get products expiring within specified days"""
    days = event_data.get('days', DAYS_BEFORE_EXPIRY_WARNING)

    # This is a simplified version - in production, you'd scan the balances
    return {
        'expiring_products': [],
        'days': days,
        'note': 'Scan implementation pending'
    }


# ==================== API GATEWAY EVENT PARSER ====================

def parse_api_gateway_event(event):
    """Transform API Gateway proxy integration event into internal format"""
    http_method = event.get('httpMethod')
    path = event.get('path', '')
    path_params = event.get('pathParameters') or {}
    body_str = event.get('body', '{}')

    try:
        body = json.loads(body_str) if body_str else {}
    except json.JSONDecodeError:
        body = {}

    # Determine operation from HTTP method and path
    operation = None
    location_id = path_params.get('location_id')
    product_id = path_params.get('product_id')

    if http_method == 'POST' and '/receipt' in path:
        operation = 'receipt'
    elif http_method == 'POST' and '/issue' in path:
        operation = 'issue'
    elif http_method == 'POST' and '/adjustment' in path:
        operation = 'adjustment'
    elif http_method == 'POST' and '/transfer' in path:
        operation = 'transfer'
    elif http_method == 'GET' and '/balance' in path:
        operation = 'get_balance'
    elif http_method == 'POST' and '/reserve' in path:
        operation = 'reserve'
    elif http_method == 'POST' and '/release-reservation' in path:
        operation = 'release_reservation'
    elif http_method == 'GET' and '/expiring' in path:
        operation = 'get_expiring'

    # Build event data
    data = body.copy()
    if location_id:
        data['location_id'] = location_id
    if product_id:
        data['product_id'] = product_id

    return {
        'operation': operation,
        'data': data,
        'user_context': body.get('user_context', {})
    }


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler for inventory operations

    Supports:
    - Direct invocation with {'operation': '...', 'data': {...}}
    - API Gateway proxy integration (auto-detects httpMethod)
    """
    # Initialize structured logger
    global logger
    logger = StructuredLogger('inventory_manage', context)

    # Check if this is an API Gateway proxy integration event
    if 'httpMethod' in event:
        logger.info('API Gateway event detected, transforming...')
        event = parse_api_gateway_event(event)

    operation = event.get('operation')
    data = event.get('data', {})
    user_context = event.get('user_context', {})

    # Log operation start
    start_time = datetime.now(timezone.utc)
    logger.operation_start(
        operation,
        user_id=user_context.get('user_id'),
        organization_id=user_context.get('organization_id'),
        location_id=data.get('location_id'),
        product_id=data.get('product_id')
    )

    try:
        # Operation routing
        if operation == 'receipt':
            result = handle_receipt(data, user_context)
        elif operation == 'issue':
            result = handle_issue(data, user_context)
        elif operation == 'adjustment':
            result = handle_adjustment(data, user_context)
        elif operation == 'transfer':
            result = handle_transfer(data, user_context)
        elif operation == 'get_balance':
            result = handle_get_balance(data, user_context)
        elif operation == 'reserve':
            result = handle_reserve(data, user_context)
        elif operation == 'release_reservation':
            result = handle_release_reservation(data, user_context)
        elif operation == 'get_expiring':
            result = handle_get_expiring(data, user_context)
        else:
            logger.error('Invalid operation requested', operation=operation)
            return error_response(
                'InvalidOperation',
                f"Unknown operation: {operation}",
                400
            )

        # Log operation success
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end(
            operation,
            duration_ms,
            success=True,
            transaction_id=result.get('transaction_id')
        )

        return success_response(result)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end(operation, duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except LocationNotFoundError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end(operation, duration_ms, success=False,
                           error_type='LocationNotFoundError', error=str(e))
        return error_response('LocationNotFoundError', str(e), 404)
    except InsufficientStockError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end(operation, duration_ms, success=False,
                           error_type='InsufficientStockError', error=str(e))
        return error_response('InsufficientStockError', str(e), 400)
    except ExpiredProductError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end(operation, duration_ms, success=False,
                           error_type='ExpiredProductError', error=str(e))
        return error_response('ExpiredProductError', str(e), 400)
    except BatchNotFoundError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end(operation, duration_ms, success=False,
                           error_type='BatchNotFoundError', error=str(e))
        return error_response('BatchNotFoundError', str(e), 404)
    except ConcurrentModificationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end(operation, duration_ms, success=False,
                           error_type='ConcurrentModificationError', error=str(e))
        return error_response('ConcurrentModificationError', str(e), 409)
    except InventoryError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end(operation, duration_ms, success=False,
                           error_type='InventoryError', error=str(e))
        return error_response('InventoryError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error occurred',
                    operation=operation,
                    error_type=type(e).__name__,
                    error=str(e),
                    traceback=traceback.format_exc())
        logger.operation_end(operation, duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
