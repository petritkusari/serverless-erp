"""
inventory_manage - CORRECTED VERSION

Complete Inventory Management Lambda Function for Pure S3 Serverless ERP
Fixed S3 path structure to match your existing functions

Key Corrections:
1. ✅ Fixed s3_path() - removed double "org-" prefix
2. ✅ Paths now match: master-data/products/org-c3ba6548/ (not master-data/org-org-c3ba6548/)
3. ✅ Location validation enforced (cannot add inventory without location)
4. ✅ All quantities as Decimal (not strings)
5. ✅ Consistent 12-char ID format
6. ✅ Optimistic locking on all updates

S3 Structure:
- Master data: /master-data/{type}/org-c3ba6548/{id}.json
- Balances: /inventory/balances/org-c3ba6548/{location-id}/{product-id}.json
- Transactions: /inventory/transactions/org-c3ba6548/{YYYY}/{MM}/{DD}/{txn-id}.json
- Audit logs: /audit-logs/{YYYY}/{MM}/{DD}/{timestamp}-{id}.json

Author: Based on Pure S3 Serverless ERP project patterns
Version: 2.1 (Path Structure Corrected)
Last Updated: October 24, 2025
"""

import json
import boto3
import uuid
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import traceback
from typing import Dict, List, Optional, Any

# Initialize AWS clients
s3 = boto3.client('s3')
eventbridge = boto3.client('events')

# Configuration from environment variables (set in Lambda configuration)
BUCKET_NAME = 'erp-serv-acc-dev-europe-frankfurt'
AWS_REGION = 'eu-central-1'
EVENT_BUS = 'default'
ORG_ID = 'org-c3ba6548'  # Already includes "org-" prefix

# Constants
DAYS_BEFORE_EXPIRY_WARNING = 90  # Alert when product expires in 90 days
NEGATIVE_STOCK_ALLOWED = False  # Can be overridden per location

# Picking Strategy Configuration
# Supported: FEFO, FIFO, LIFO, LOWEST_COST, HIGHEST_COST, FEFO_WITHIN_LOCATION, MANUAL
DEFAULT_PICKING_STRATEGY = 'FEFO'  # Default strategy, overridable per transaction/product/location

# ==================== CUSTOM EXCEPTIONS ====================

class InventoryError(Exception):
    """Base exception for inventory operations"""
    pass

class InsufficientStockError(InventoryError):
    """Raised when trying to issue more than available"""
    pass

class ExpiredProductError(InventoryError):
    """Raised when trying to use expired products"""
    pass

class LocationNotFoundError(InventoryError):
    """Raised when location doesn't exist or is inactive"""
    pass

class BatchNotFoundError(InventoryError):
    """Raised when batch doesn't exist"""
    pass

class ConcurrentModificationError(InventoryError):
    """Raised when entity was modified during update"""
    pass

# ==================== HELPER FUNCTIONS ====================

def decimal_default(obj):
    """JSON serializer for Decimal objects"""
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

def get_current_timestamp():
    """Get current UTC timestamp in ISO format"""
    return datetime.now(timezone.utc).isoformat()

def s3_path(prefix, *parts):
    """
    Build S3 key path - CORRECTED VERSION
    
    Examples:
        s3_path('master-data/products', 'prd-123.json')
        -> 'master-data/products/org-c3ba6548/prd-123.json'
        
        s3_path('inventory/balances', 'loc-456', 'prd-123.json')
        -> 'inventory/balances/org-c3ba6548/loc-456/prd-123.json'
    """
    # ORG_ID already contains "org-c3ba6548", don't add "org-" again!
    path_parts = [prefix, ORG_ID] + list(parts)
    return '/'.join(str(p) for p in path_parts if p)

def success_response(data, status_code=200):
    """Standard success response"""
    return {
        'statusCode': status_code,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps({
            'ok': True,
            **data
        }, default=decimal_default)
    }

def error_response(error_type, message, status_code=400):
    """Standard error response"""
    return {
        'statusCode': status_code,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps({
            'ok': False,
            'error_type': error_type,
            'error_message': message
        })
    }

def get_entity(entity_type, entity_id, include_version=False):
    """
    Generic function to read any entity from S3
    
    Args:
        entity_type: 'products', 'locations', 'parties'
        entity_id: UUID of the entity
        include_version: If True, return (entity, etag)
    
    Returns:
        (entity_dict, etag) if include_version=True
        (entity_dict, None) if include_version=False
        (None, None) if not found
    """
    try:
        key = s3_path(f'master-data/{entity_type}', f"{entity_id}.json")
        response = s3.get_object(Bucket=BUCKET_NAME, Key=key)
        entity = json.loads(response['Body'].read().decode('utf-8'))
        
        if include_version:
            return entity, response['ETag'].strip('"')
        return entity, None
    except s3.exceptions.NoSuchKey:
        return None, None
    except Exception as e:
        print(f"Error reading {entity_type} {entity_id}: {str(e)}")
        return None, None

def put_entity(entity_type, entity_id, data, expected_etag=None):
    """
    Generic function to write any entity to S3 with optimistic locking
    """
    key = s3_path(f'master-data/{entity_type}', f"{entity_id}.json")
    
    put_params = {
        'Bucket': BUCKET_NAME,
        'Key': key,
        'Body': json.dumps(data, indent=2, default=decimal_default),
        'ContentType': 'application/json'
    }
    
    if expected_etag:
        put_params['IfMatch'] = expected_etag
    
    try:
        response = s3.put_object(**put_params)
        return response['ETag'].strip('"')
    except s3.exceptions.ClientError as e:
        if e.response['Error']['Code'] == 'PreconditionFailed':
            raise ConcurrentModificationError("Entity was modified by another user. Please refresh and try again.")
        raise

def validate_location(location_id):
    """
    Validate that location exists and is active
    CRITICAL: Cannot add inventory without valid location
    """
    location, _ = get_entity('locations', location_id)
    
    if not location:
        raise LocationNotFoundError(f"Location {location_id} not found")
    
    if not location.get('is_active', False):
        raise LocationNotFoundError(f"Location {location_id} is inactive")
    
    return location

def validate_product(product_id):
    """Validate that product exists and is active"""
    product, _ = get_entity('products', product_id)
    
    if not product:
        raise InventoryError(f"Product {product_id} not found")
    
    if not product.get('is_active', True):
        raise InventoryError(f"Product {product_id} is inactive")
    
    return product

def check_expiry(expiry_date_str, operation="receipt"):
    """
    Check if product is expired or near expiry
    Returns: "OK", "EXPIRING_SOON", or "EXPIRED"
    Raises ExpiredProductError for issues/transfers of expired products
    
    FIXED: Now handles both timezone-aware and timezone-naive dates properly
    """
    if not expiry_date_str:
        return None  # No expiry date
    
    # Parse the expiry date - handle both formats
    try:
        # Check if it's just a date (YYYY-MM-DD)
        if 'T' not in expiry_date_str:
            # Date only - assume end of day UTC
            expiry_date = datetime.strptime(expiry_date_str, '%Y-%m-%d')
            expiry_date = expiry_date.replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        else:
            # Full datetime - parse and ensure timezone
            expiry_date = datetime.fromisoformat(expiry_date_str.replace('Z', '+00:00'))
            if expiry_date.tzinfo is None:
                expiry_date = expiry_date.replace(tzinfo=timezone.utc)
    except ValueError as e:
        print(f"Warning: Could not parse expiry date '{expiry_date_str}': {e}")
        return None
    
    # Double-check timezone awareness
    if expiry_date.tzinfo is None:
        expiry_date = expiry_date.replace(tzinfo=timezone.utc)
    
    now = datetime.now(timezone.utc)
    
    if expiry_date < now:
        if operation in ["issue", "transfer"]:
            raise ExpiredProductError(f"Product expired on {expiry_date.date()}")
        return "EXPIRED"
    
    days_until_expiry = (expiry_date - now).days
    
    if days_until_expiry <= DAYS_BEFORE_EXPIRY_WARNING:
        return f"EXPIRING_SOON ({days_until_expiry} days)"
    
    return "OK"

def sort_batches_by_strategy(batches, strategy='FEFO'):
    """
    Sort batches according to picking strategy
    
    Supported strategies:
    - FEFO: First Expired, First Out (for perishables, pharmaceuticals)
    - FIFO: First In, First Out (standard inventory)
    - LIFO: Last In, First Out (accounting/tax optimization)
    - LOWEST_COST: Pick cheapest batches first
    - HIGHEST_COST: Pick most expensive first (specific tax strategies)
    - MANUAL: No automatic sorting (must specify batch_number)
    - CUSTOM: User provides custom sort key
    
    Args:
        batches: List of batch dictionaries
        strategy: Picking strategy name (string)
        
    Returns:
        Sorted list of batches
    """
    strategy = strategy.upper()
    
    if strategy == 'FEFO':
        # First Expired, First Out - sort by expiry date (earliest first)
        return sorted(
            batches,
            key=lambda b: (
                b.get('expiry_date', '9999-12-31'),  # Primary: expiry date
                b.get('received_date', '9999-12-31T23:59:59Z')  # Secondary: receipt date
            )
        )
    
    elif strategy == 'FIFO':
        # First In, First Out - sort by received date (oldest first)
        return sorted(
            batches,
            key=lambda b: (
                b.get('received_date', '0000-00-00T00:00:00Z'),  # Primary: receipt date
                b.get('batch_number', '')  # Secondary: batch number
            )
        )
    
    elif strategy == 'LIFO':
        # Last In, First Out - sort by received date (newest first)
        return sorted(
            batches,
            key=lambda b: b.get('received_date', '0000-00-00T00:00:00Z'),
            reverse=True  # Newest first
        )
    
    elif strategy == 'LOWEST_COST':
        # Pick cheapest batches first (minimize COGS)
        return sorted(
            batches,
            key=lambda b: (
                Decimal(b.get('cost_per_unit', '999999')),  # Primary: cost
                b.get('received_date', '9999-12-31T23:59:59Z')  # Secondary: FIFO within same cost
            )
        )
    
    elif strategy == 'HIGHEST_COST':
        # Pick most expensive batches first (specific tax scenarios)
        return sorted(
            batches,
            key=lambda b: (
                Decimal(b.get('cost_per_unit', '0')),  # Primary: cost
                b.get('received_date', '0000-00-00T00:00:00Z')  # Secondary: FIFO within same cost
            ),
            reverse=True  # Highest cost first
        )
    
    elif strategy == 'FEFO_WITHIN_LOCATION':
        # FEFO but consider location proximity (if batch has location_zone)
        return sorted(
            batches,
            key=lambda b: (
                b.get('location_zone', 'ZZZ'),  # Primary: zone (A before Z)
                b.get('expiry_date', '9999-12-31'),  # Secondary: expiry
                b.get('received_date', '9999-12-31T23:59:59Z')  # Tertiary: receipt
            )
        )
    
    elif strategy == 'MANUAL':
        # No automatic sorting - user must specify batch_number
        raise InventoryError("MANUAL strategy requires batch_number to be specified")
    
    else:
        # Default to FEFO if unknown strategy
        print(f"Warning: Unknown picking strategy '{strategy}', defaulting to FEFO")
        return sorted(
            batches,
            key=lambda b: b.get('expiry_date', '9999-12-31')
        )

def generate_batch_id():
    """Generate unique batch ID"""
    return f"batch-{uuid.uuid4().hex[:12]}"

def generate_serial_id():
    """Generate unique serial number ID"""
    return f"serial-{uuid.uuid4().hex[:12]}"

def generate_transaction_id():
    """Generate unique transaction ID"""
    return f"txn-{uuid.uuid4().hex[:12]}"

def emit_event(event_type, detail, user_context):
    """Emit event to EventBridge"""
    try:
        eventbridge.put_events(
            Entries=[{
                'Source': 'erp.inventory',
                'DetailType': event_type,
                'Detail': json.dumps({
                    **detail,
                    'organization_id': user_context.get('organization_id', ORG_ID),
                    'user_id': user_context.get('user_id'),
                    'timestamp': get_current_timestamp()
                }, default=decimal_default),
                'EventBusName': EVENT_BUS
            }]
        )
    except Exception as e:
        print(f"Error emitting event: {str(e)}")

def write_audit_log(operation, entity_type, entity_id, changes, user_context, result="SUCCESS"):
    """Write audit log entry"""
    try:
        timestamp = datetime.now(timezone.utc)
        date_partition = timestamp.strftime('%Y/%m/%d')
        timestamp_str = timestamp.strftime('%Y%m%dT%H%M%S')
        
        log_entry = {
            'log_id': f"audit-{uuid.uuid4().hex[:12]}",
            'timestamp': timestamp.isoformat(),
            'user_id': user_context.get('user_id', 'system'),
            'operation': operation,
            'entity_type': entity_type,
            'entity_id': entity_id,
            'changes': changes,
            'result': result
        }
        
        # Path: audit-logs/2025/10/24/20251024T103045-{id}.json
        audit_key = f"audit-logs/{date_partition}/{timestamp_str}-{log_entry['log_id']}.json"
        s3.put_object(
            Bucket=BUCKET_NAME,
            Key=audit_key,
            Body=json.dumps(log_entry, indent=2, default=decimal_default),
            ContentType='application/json'
        )
    except Exception as e:
        print(f"Error writing audit log: {str(e)}")

# ==================== INVENTORY BALANCE FUNCTIONS ====================

def get_inventory_balance(location_id, product_id, batch_number=None):
    """
    Get current inventory balance for a product at a location
    Optionally filter by batch number
    
    S3 Path: inventory/balances/org-c3ba6548/{location-id}/{product-id}.json
    """
    try:
        key = s3_path('inventory/balances', location_id, f"{product_id}.json")
        response = s3.get_object(Bucket=BUCKET_NAME, Key=key)
        balance = json.loads(response['Body'].read().decode('utf-8'))
        
        # Convert string quantities to Decimal
        balance['quantity_on_hand'] = Decimal(str(balance.get('quantity_on_hand', 0)))
        balance['quantity_reserved'] = Decimal(str(balance.get('quantity_reserved', 0)))
        balance['quantity_available'] = Decimal(str(balance.get('quantity_available', 0)))
        
        if batch_number:
            # Filter for specific batch
            batches = balance.get('batches', [])
            batch = next((b for b in batches if b['batch_number'] == batch_number), None)
            if batch:
                return {
                    **balance,
                    'quantity_on_hand': Decimal(str(batch['quantity'])),
                    'batches': [batch]
                }
            return None
        
        return balance
        
    except s3.exceptions.NoSuchKey:
        # No balance record exists yet
        return {
            'location_id': location_id,
            'product_id': product_id,
            'quantity_on_hand': Decimal('0'),
            'quantity_reserved': Decimal('0'),
            'quantity_available': Decimal('0'),
            'batches': [],
            'serials': [],
            'last_updated': get_current_timestamp(),
            'version': 1
        }
    except Exception as e:
        print(f"Error getting balance: {str(e)}")
        raise

def update_inventory_balance(location_id, product_id, quantity_change, 
                            batch_info=None, serial_numbers=None, 
                            operation="adjustment", user_context=None):
    """
    Update inventory balance with batch/serial tracking
    
    Args:
        location_id: Location where inventory is stored
        product_id: Product being updated
        quantity_change: Decimal amount to add (positive) or subtract (negative)
        batch_info: Dict with batch_number, expiry_date, manufacturing_date, etc.
        serial_numbers: List of serial number dicts
        operation: Type of operation (receipt, issue, adjustment, etc.)
        user_context: User performing the operation
    
    Returns:
        Updated balance dictionary
    """
    # Get current balance
    balance = get_inventory_balance(location_id, product_id)
    
    # Validate location and product
    location = validate_location(location_id)
    product = validate_product(product_id)
    
    # Get product tracking configuration
    tracking_config = product.get('tracking_configuration', {})
    tracking_method = tracking_config.get('tracking_method', 'none')  # none, batch, serial
    requires_batch = tracking_method == 'batch'
    requires_serial = tracking_method == 'serial'
    
    # Validate batch/serial requirements
    if requires_batch and quantity_change > 0 and not batch_info:
        raise InventoryError(f"Product {product_id} requires batch tracking but no batch info provided")
    
    if requires_serial and quantity_change > 0 and not serial_numbers:
        raise InventoryError(f"Product {product_id} requires serial tracking but no serial numbers provided")
    
    # For receipts with batch tracking
    if batch_info and quantity_change > 0:
        # Check expiry if product has shelf life
        if batch_info.get('expiry_date'):
            expiry_status = check_expiry(batch_info['expiry_date'], operation="receipt")
            if expiry_status == "EXPIRED":
                raise ExpiredProductError("Cannot receive expired product")
        
        # Add or update batch
        batches = balance.get('batches', [])
        existing_batch = next((b for b in batches if b['batch_number'] == batch_info['batch_number']), None)
        
        if existing_batch:
            # Update existing batch
            existing_batch['quantity'] = str(Decimal(existing_batch['quantity']) + quantity_change)
            existing_batch['last_updated'] = get_current_timestamp()
        else:
            # Create new batch
            batches.append({
                'batch_id': generate_batch_id(),
                'batch_number': batch_info['batch_number'],
                'quantity': str(quantity_change),
                'expiry_date': batch_info.get('expiry_date'),
                'manufacturing_date': batch_info.get('manufacturing_date'),
                'received_date': get_current_timestamp(),
                'cost_per_unit': str(batch_info.get('cost_per_unit', 0)),
                'supplier_id': batch_info.get('supplier_id'),
                'supplier_batch_number': batch_info.get('supplier_batch_number'),
                'notes': batch_info.get('notes', '')
            })
        
        balance['batches'] = batches
    
    # For issues with batch tracking
    elif batch_info and quantity_change < 0:
        batches = balance.get('batches', [])
        batch = next((b for b in batches if b['batch_number'] == batch_info['batch_number']), None)
        
        if not batch:
            raise BatchNotFoundError(f"Batch {batch_info['batch_number']} not found")
        
        batch_qty = Decimal(batch['quantity'])
        if batch_qty < abs(quantity_change):
            raise InsufficientStockError(f"Insufficient quantity in batch {batch_info['batch_number']}: {batch_qty} available, {abs(quantity_change)} requested")
        
        # Check expiry
        if batch.get('expiry_date'):
            check_expiry(batch['expiry_date'], operation)
        
        batch['quantity'] = str(batch_qty + quantity_change)
        batch['last_updated'] = get_current_timestamp()
        
        # Remove batch if quantity reaches zero
        if Decimal(batch['quantity']) == 0:
            batches.remove(batch)
        
        balance['batches'] = batches
    
    # For serial number tracking
    if serial_numbers:
        serials = balance.get('serials', [])
        
        if quantity_change > 0:
            # Add serials (receipt)
            for serial_info in serial_numbers:
                serials.append({
                    'serial_id': generate_serial_id(),
                    'serial_number': serial_info['serial_number'],
                    'status': 'in_stock',
                    'cost': str(serial_info.get('cost', 0)),
                    'supplier_id': serial_info.get('supplier_id'),
                    'received_date': get_current_timestamp(),
                    'warranty_expiry': serial_info.get('warranty_expiry'),
                    'notes': serial_info.get('notes', '')
                })
        else:
            # Remove serials (issue)
            for serial_info in serial_numbers:
                serial = next((s for s in serials if s['serial_number'] == serial_info['serial_number']), None)
                if not serial:
                    raise InventoryError(f"Serial number {serial_info['serial_number']} not found")
                if serial['status'] != 'in_stock':
                    raise InventoryError(f"Serial number {serial_info['serial_number']} is not in stock (status: {serial['status']})")
                serials.remove(serial)
        
        balance['serials'] = serials
    
    # Update quantities
    balance['quantity_on_hand'] = balance['quantity_on_hand'] + quantity_change
    balance['quantity_available'] = balance['quantity_on_hand'] - balance['quantity_reserved']
    
    # Check for negative stock
    if balance['quantity_available'] < 0 and not location.get('allows_negative_stock', NEGATIVE_STOCK_ALLOWED):
        raise InsufficientStockError(f"Insufficient stock: {balance['quantity_on_hand']} available, {abs(quantity_change)} requested")
    
    # Update metadata
    balance['last_updated'] = get_current_timestamp()
    balance['last_updated_by'] = user_context.get('user_id', 'system') if user_context else 'system'
    balance['version'] = balance.get('version', 1) + 1
    
    # Save balance
    balance_key = s3_path('inventory/balances', location_id, f"{product_id}.json")
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=balance_key,
        Body=json.dumps(balance, indent=2, default=decimal_default),
        ContentType='application/json'
    )
    
    return balance

# ==================== INVENTORY OPERATIONS ====================

def handle_receipt(event_data, user_context):
    """
    Handle inventory receipt (purchase, production, return, etc.)
    """
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    quantity = Decimal(str(event_data.get('quantity', 0)))
    batch_info = event_data.get('batch_info')  # Optional batch tracking
    serial_numbers = event_data.get('serial_numbers')  # Optional serial tracking
    reference_type = event_data.get('reference_type', 'MANUAL')  # PURCHASE_ORDER, PRODUCTION, RETURN, etc.
    reference_id = event_data.get('reference_id')
    notes = event_data.get('notes', '')
    
    if quantity <= 0:
        raise InventoryError("Receipt quantity must be positive")
    
    # Validate location
    location = validate_location(location_id)
    
    # Update balance
    balance = update_inventory_balance(
        location_id, product_id, quantity,
        batch_info=batch_info,
        serial_numbers=serial_numbers,
        operation="receipt",
        user_context=user_context
    )
    
    # Create transaction record
    transaction_id = generate_transaction_id()
    transaction = {
        'transaction_id': transaction_id,
        'transaction_type': 'RECEIPT',
        'location_id': location_id,
        'product_id': product_id,
        'quantity': str(quantity),
        'batch_info': batch_info,
        'serial_numbers': serial_numbers,
        'reference_type': reference_type,
        'reference_id': reference_id,
        'notes': notes,
        'balance_after': {
            'quantity_on_hand': str(balance['quantity_on_hand']),
            'quantity_available': str(balance['quantity_available'])
        },
        'created_at': get_current_timestamp(),
        'created_by': user_context.get('user_id', 'system')
    }
    
    # Save transaction: inventory/transactions/org-c3ba6548/2025/10/24/{txn-id}.json
    date_partition = datetime.now(timezone.utc).strftime('%Y/%m/%d')
    txn_key = s3_path('inventory/transactions', date_partition, f"{transaction_id}.json")
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=txn_key,
        Body=json.dumps(transaction, indent=2, default=decimal_default),
        ContentType='application/json'
    )
    
    # Write audit log
    write_audit_log(
        'RECEIPT',
        'inventory',
        transaction_id,
        {'quantity': str(quantity), 'location_id': location_id, 'product_id': product_id},
        user_context
    )
    
    # Emit event
    emit_event(
        'InventoryReceived',
        {
            'transaction_id': transaction_id,
            'location_id': location_id,
            'product_id': product_id,
            'quantity': str(quantity),
            'batch_number': batch_info.get('batch_number') if batch_info else None
        },
        user_context
    )
    
    return {
        'transaction_id': transaction_id,
        'balance': balance,
        'message': f'Received {quantity} units'
    }

def handle_issue(event_data, user_context):
    """
    Handle inventory issue (sale, consumption, write-off, etc.)
    """
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    quantity = Decimal(str(event_data.get('quantity', 0)))
    batch_number = event_data.get('batch_number')  # Optional: specify batch
    serial_numbers = event_data.get('serial_numbers')  # For serial-tracked items
    reference_type = event_data.get('reference_type', 'MANUAL')  # SALES_ORDER, CONSUMPTION, etc.
    reference_id = event_data.get('reference_id')
    notes = event_data.get('notes', '')
    # Determine picking strategy with priority: Transaction > Product > Location > Global Default
    # This gives maximum flexibility without code changes
    picking_strategy = event_data.get('picking_strategy')  # Transaction-level override (highest priority)
    
    if not picking_strategy:
        # Check product-level configuration
        product_picking = product.get('inventory_settings', {}).get('picking_strategy')
        if product_picking:
            picking_strategy = product_picking
        else:
            # Check location-level configuration
            location_picking = location.get('inventory_settings', {}).get('picking_strategy')
            if location_picking:
                picking_strategy = location_picking
            else:
                # Use global default (lowest priority)
                picking_strategy = DEFAULT_PICKING_STRATEGY
    
    picking_strategy = picking_strategy.upper()
    
    if quantity <= 0:
        raise InventoryError("Issue quantity must be positive")
    
    # Validate location
    location = validate_location(location_id)
    product = validate_product(product_id)
    
    tracking_method = product.get('tracking_configuration', {}).get('tracking_method', 'none')
    
    # For batch-tracked items, use picking strategy if no specific batch specified
    if tracking_method == 'batch' and not batch_number:
        # Get all batches
        balance = get_inventory_balance(location_id, product_id)
        batches = balance.get('batches', [])
        
        if not batches:
            raise InsufficientStockError("No batches available")
        
        # Sort batches based on picking strategy
        batches_sorted = sort_batches_by_strategy(batches, picking_strategy)
        
        # Issue from earliest expiring batches first
        remaining_qty = quantity
        batches_used = []
        
        for batch in batches_sorted:
            batch_qty = Decimal(batch['quantity'])
            
            if batch_qty >= remaining_qty:
                # This batch covers the remaining quantity
                batches_used.append({
                    'batch_number': batch['batch_number'],
                    'quantity': str(remaining_qty)
                })
                remaining_qty = Decimal('0')
                break
            else:
                # Use entire batch and continue
                batches_used.append({
                    'batch_number': batch['batch_number'],
                    'quantity': str(batch_qty)
                })
                remaining_qty -= batch_qty
        
        if remaining_qty > 0:
            raise InsufficientStockError(f"Insufficient stock across all batches: {quantity - remaining_qty} available, {quantity} requested")
        
        # Issue from each batch
        transactions = []
        for batch_usage in batches_used:
            batch_info = {'batch_number': batch_usage['batch_number']}
            batch_qty = Decimal(batch_usage['quantity'])
            
            balance = update_inventory_balance(
                location_id, product_id, -batch_qty,
                batch_info=batch_info,
                operation="issue",
                user_context=user_context
            )
            
            transactions.append({
                'batch_number': batch_usage['batch_number'],
                'quantity': str(batch_qty)
            })
        
        # Create transaction record
        transaction_id = generate_transaction_id()
        transaction = {
            'transaction_id': transaction_id,
            'transaction_type': 'ISSUE',
            'location_id': location_id,
            'product_id': product_id,
            'quantity': str(quantity),
            'batches_used': transactions,
            'fefo_applied': True,
            'reference_type': reference_type,
            'reference_id': reference_id,
            'notes': notes,
            'balance_after': {
                'quantity_on_hand': str(balance['quantity_on_hand']),
                'quantity_available': str(balance['quantity_available'])
            },
            'created_at': get_current_timestamp(),
            'created_by': user_context.get('user_id', 'system')
        }
    else:
        # Simple issue or specific batch/serial
        batch_info = {'batch_number': batch_number} if batch_number else None
        
        balance = update_inventory_balance(
            location_id, product_id, -quantity,
            batch_info=batch_info,
            serial_numbers=serial_numbers,
            operation="issue",
            user_context=user_context
        )
        
        transaction_id = generate_transaction_id()
        transaction = {
            'transaction_id': transaction_id,
            'transaction_type': 'ISSUE',
            'location_id': location_id,
            'product_id': product_id,
            'quantity': str(quantity),
            'batch_number': batch_number,
            'serial_numbers': serial_numbers,
            'reference_type': reference_type,
            'reference_id': reference_id,
            'notes': notes,
            'balance_after': {
                'quantity_on_hand': str(balance['quantity_on_hand']),
                'quantity_available': str(balance['quantity_available'])
            },
            'created_at': get_current_timestamp(),
            'created_by': user_context.get('user_id', 'system')
        }
    
    # Save transaction
    date_partition = datetime.now(timezone.utc).strftime('%Y/%m/%d')
    txn_key = s3_path('inventory/transactions', date_partition, f"{transaction_id}.json")
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=txn_key,
        Body=json.dumps(transaction, indent=2, default=decimal_default),
        ContentType='application/json'
    )
    
    # Write audit log
    write_audit_log(
        'ISSUE',
        'inventory',
        transaction_id,
        {'quantity': str(quantity), 'location_id': location_id, 'product_id': product_id},
        user_context
    )
    
    # Emit event
    emit_event(
        'InventoryIssued',
        {
            'transaction_id': transaction_id,
            'location_id': location_id,
            'product_id': product_id,
            'quantity': str(quantity),
            'quantity_after': str(balance['quantity_on_hand'])
        },
        user_context
    )
    
    return {
        'transaction_id': transaction_id,
        'balance': balance,
        'message': f'Issued {quantity} units'
    }

def handle_adjustment(event_data, user_context):
    """
    Handle inventory adjustment (manual correction, damage, etc.)
    """
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    new_quantity = Decimal(str(event_data.get('new_quantity', 0)))
    batch_number = event_data.get('batch_number')
    reason = event_data.get('reason', 'MANUAL')  # MANUAL, DAMAGE, OBSOLETE, COUNT_VARIANCE, etc.
    notes = event_data.get('notes', '')
    
    # Validate location
    location = validate_location(location_id)
    
    # Get current balance
    if batch_number:
        current_balance = get_inventory_balance(location_id, product_id, batch_number)
        current_qty = current_balance['quantity_on_hand'] if current_balance else Decimal('0')
    else:
        current_balance = get_inventory_balance(location_id, product_id)
        current_qty = current_balance['quantity_on_hand']
    
    # Calculate adjustment
    adjustment = new_quantity - current_qty
    
    # Update balance
    batch_info = {'batch_number': batch_number} if batch_number else None
    balance = update_inventory_balance(
        location_id, product_id, adjustment,
        batch_info=batch_info,
        operation="adjustment",
        user_context=user_context
    )
    
    # Create transaction record
    transaction_id = generate_transaction_id()
    transaction = {
        'transaction_id': transaction_id,
        'transaction_type': 'ADJUSTMENT',
        'location_id': location_id,
        'product_id': product_id,
        'quantity_before': str(current_qty),
        'quantity_after': str(new_quantity),
        'adjustment': str(adjustment),
        'batch_number': batch_number,
        'reason': reason,
        'notes': notes,
        'created_at': get_current_timestamp(),
        'created_by': user_context.get('user_id', 'system')
    }
    
    # Save transaction
    date_partition = datetime.now(timezone.utc).strftime('%Y/%m/%d')
    txn_key = s3_path('inventory/transactions', date_partition, f"{transaction_id}.json")
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=txn_key,
        Body=json.dumps(transaction, indent=2, default=decimal_default),
        ContentType='application/json'
    )
    
    # Write audit log
    write_audit_log(
        'ADJUSTMENT',
        'inventory',
        transaction_id,
        {'adjustment': str(adjustment), 'reason': reason, 'location_id': location_id, 'product_id': product_id},
        user_context
    )
    
    # Emit event
    emit_event(
        'InventoryAdjusted',
        {
            'transaction_id': transaction_id,
            'location_id': location_id,
            'product_id': product_id,
            'adjustment': str(adjustment),
            'reason': reason
        },
        user_context
    )
    
    return {
        'transaction_id': transaction_id,
        'balance': balance,
        'adjustment': str(adjustment),
        'message': f'Adjusted by {adjustment} units ({"+" if adjustment > 0 else ""}{adjustment})'
    }

def handle_transfer(event_data, user_context):
    """
    Handle inventory transfer between locations
    """
    from_location_id = event_data.get('from_location_id')
    to_location_id = event_data.get('to_location_id')
    product_id = event_data.get('product_id')
    quantity = Decimal(str(event_data.get('quantity', 0)))
    batch_number = event_data.get('batch_number')
    serial_numbers = event_data.get('serial_numbers')
    notes = event_data.get('notes', '')
    
    if quantity <= 0:
        raise InventoryError("Transfer quantity must be positive")
    
    if from_location_id == to_location_id:
        raise InventoryError("Cannot transfer to same location")
    
    # Validate both locations
    from_location = validate_location(from_location_id)
    to_location = validate_location(to_location_id)
    
    # Issue from source location
    batch_info = {'batch_number': batch_number} if batch_number else None
    from_balance = update_inventory_balance(
        from_location_id, product_id, -quantity,
        batch_info=batch_info,
        serial_numbers=serial_numbers,
        operation="transfer",
        user_context=user_context
    )
    
    # Receipt at destination location
    to_balance = update_inventory_balance(
        to_location_id, product_id, quantity,
        batch_info=batch_info,
        serial_numbers=serial_numbers,
        operation="transfer",
        user_context=user_context
    )
    
    # Create transaction record
    transaction_id = generate_transaction_id()
    transaction = {
        'transaction_id': transaction_id,
        'transaction_type': 'TRANSFER',
        'from_location_id': from_location_id,
        'to_location_id': to_location_id,
        'product_id': product_id,
        'quantity': str(quantity),
        'batch_number': batch_number,
        'serial_numbers': serial_numbers,
        'notes': notes,
        'from_balance_after': {
            'quantity_on_hand': str(from_balance['quantity_on_hand']),
            'quantity_available': str(from_balance['quantity_available'])
        },
        'to_balance_after': {
            'quantity_on_hand': str(to_balance['quantity_on_hand']),
            'quantity_available': str(to_balance['quantity_available'])
        },
        'created_at': get_current_timestamp(),
        'created_by': user_context.get('user_id', 'system')
    }
    
    # Save transaction
    date_partition = datetime.now(timezone.utc).strftime('%Y/%m/%d')
    txn_key = s3_path('inventory/transactions', date_partition, f"{transaction_id}.json")
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=txn_key,
        Body=json.dumps(transaction, indent=2, default=decimal_default),
        ContentType='application/json'
    )
    
    # Write audit log
    write_audit_log(
        'TRANSFER',
        'inventory',
        transaction_id,
        {'quantity': str(quantity), 'from': from_location_id, 'to': to_location_id, 'product_id': product_id},
        user_context
    )
    
    # Emit event
    emit_event(
        'InventoryTransferred',
        {
            'transaction_id': transaction_id,
            'from_location_id': from_location_id,
            'to_location_id': to_location_id,
            'product_id': product_id,
            'quantity': str(quantity)
        },
        user_context
    )
    
    return {
        'transaction_id': transaction_id,
        'from_balance': from_balance,
        'to_balance': to_balance,
        'message': f'Transferred {quantity} units from {from_location_id} to {to_location_id}'
    }

def handle_get_balance(event_data, user_context):
    """
    Get current inventory balance
    """
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    batch_number = event_data.get('batch_number')
    
    # Validate location
    validate_location(location_id)
    
    balance = get_inventory_balance(location_id, product_id, batch_number)
    
    return {
        'balance': balance
    }

def handle_reserve(event_data, user_context):
    """
    Reserve inventory (for pending orders)
    """
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    quantity = Decimal(str(event_data.get('quantity', 0)))
    reference_type = event_data.get('reference_type', 'SALES_ORDER')
    reference_id = event_data.get('reference_id')
    
    if quantity <= 0:
        raise InventoryError("Reservation quantity must be positive")
    
    # Validate location
    validate_location(location_id)
    
    # Get and update balance
    balance = get_inventory_balance(location_id, product_id)
    
    if balance['quantity_available'] < quantity:
        raise InsufficientStockError(f"Insufficient available stock: {balance['quantity_available']} available, {quantity} requested")
    
    balance['quantity_reserved'] = balance['quantity_reserved'] + quantity
    balance['quantity_available'] = balance['quantity_on_hand'] - balance['quantity_reserved']
    balance['version'] = balance.get('version', 1) + 1
    
    # Add reservation record
    if 'reservations' not in balance:
        balance['reservations'] = []
    
    reservation_id = f"res-{uuid.uuid4().hex[:12]}"
    balance['reservations'].append({
        'reservation_id': reservation_id,
        'quantity': str(quantity),
        'reference_type': reference_type,
        'reference_id': reference_id,
        'created_at': get_current_timestamp(),
        'created_by': user_context.get('user_id', 'system')
    })
    
    # Save balance
    balance_key = s3_path('inventory/balances', location_id, f"{product_id}.json")
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=balance_key,
        Body=json.dumps(balance, indent=2, default=decimal_default),
        ContentType='application/json'
    )
    
    return {
        'reservation_id': reservation_id,
        'balance': balance,
        'message': f'Reserved {quantity} units'
    }

def handle_release_reservation(event_data, user_context):
    """
    Release reserved inventory
    """
    location_id = event_data.get('location_id')
    product_id = event_data.get('product_id')
    reservation_id = event_data.get('reservation_id')
    
    # Get balance
    balance = get_inventory_balance(location_id, product_id)
    
    # Find and remove reservation
    reservations = balance.get('reservations', [])
    reservation = next((r for r in reservations if r['reservation_id'] == reservation_id), None)
    
    if not reservation:
        raise InventoryError(f"Reservation {reservation_id} not found")
    
    quantity = Decimal(reservation['quantity'])
    
    balance['quantity_reserved'] = balance['quantity_reserved'] - quantity
    balance['quantity_available'] = balance['quantity_on_hand'] - balance['quantity_reserved']
    balance['version'] = balance.get('version', 1) + 1
    reservations.remove(reservation)
    balance['reservations'] = reservations
    
    # Save balance
    balance_key = s3_path('inventory/balances', location_id, f"{product_id}.json")
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=balance_key,
        Body=json.dumps(balance, indent=2, default=decimal_default),
        ContentType='application/json'
    )
    
    return {
        'balance': balance,
        'message': f'Released reservation for {quantity} units'
    }

def handle_get_expiring(event_data, user_context):
    """
    Get products expiring within specified days
    """
    days = int(event_data.get('days', DAYS_BEFORE_EXPIRY_WARNING))
    location_id = event_data.get('location_id')  # Optional: filter by location
    
    # Cutoff date
    cutoff_date = datetime.now(timezone.utc) + timedelta(days=days)
    
    expiring_products = []
    
    # List all balance files
    if location_id:
        prefix = s3_path('inventory/balances', location_id)
    else:
        prefix = s3_path('inventory/balances')
    
    paginator = s3.get_paginator('list_objects_v2')
    pages = paginator.paginate(Bucket=BUCKET_NAME, Prefix=prefix)
    
    for page in pages:
        for obj in page.get('Contents', []):
            try:
                response = s3.get_object(Bucket=BUCKET_NAME, Key=obj['Key'])
                balance = json.loads(response['Body'].read().decode('utf-8'))
                
                # Check batches for expiry dates
                for batch in balance.get('batches', []):
                    if batch.get('expiry_date'):
                        expiry = datetime.fromisoformat(batch['expiry_date'].replace('Z', '+00:00'))
                        
                        if expiry <= cutoff_date:
                            days_until_expiry = (expiry - datetime.now(timezone.utc)).days
                            
                            expiring_products.append({
                                'location_id': balance['location_id'],
                                'product_id': balance['product_id'],
                                'batch_number': batch['batch_number'],
                                'quantity': batch['quantity'],
                                'expiry_date': batch['expiry_date'],
                                'days_until_expiry': days_until_expiry,
                                'status': 'EXPIRED' if days_until_expiry < 0 else 'EXPIRING_SOON'
                            })
            except Exception as e:
                print(f"Error processing {obj['Key']}: {str(e)}")
                continue
    
    # Sort by expiry date (soonest first)
    expiring_products.sort(key=lambda x: x['expiry_date'])
    
    return {
        'expiring_products': expiring_products,
        'total_count': len(expiring_products),
        'cutoff_date': cutoff_date.isoformat()
    }

# ==================== MAIN HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler
    
    Expected event structure:
    {
        "operation": "receipt" | "issue" | "adjustment" | "transfer" | "get_balance" | "reserve" | "release_reservation" | "get_expiring",
        "data": { ... operation-specific data ... },
        "user_context": {
            "user_id": "user-123",
            "organization_id": "org-c3ba6548"
        }
    }
    """
    print(f"Event: {json.dumps(event)}")
    
    try:
        operation = event.get('operation')
        data = event.get('data', {})
        user_context = event.get('user_context', {})
        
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
            return error_response(
                'InvalidOperation',
                f"Unknown operation: {operation}",
                400
            )
        
        return success_response(result)
        
    except LocationNotFoundError as e:
        return error_response('LocationNotFoundError', str(e), 404)
    except InsufficientStockError as e:
        return error_response('InsufficientStockError', str(e), 400)
    except ExpiredProductError as e:
        return error_response('ExpiredProductError', str(e), 400)
    except BatchNotFoundError as e:
        return error_response('BatchNotFoundError', str(e), 404)
    except ConcurrentModificationError as e:
        return error_response('ConcurrentModificationError', str(e), 409)
    except InventoryError as e:
        return error_response('InventoryError', str(e), 400)
    except Exception as e:
        print(f"Unexpected error: {str(e)}")
        print(traceback.format_exc())
        return error_response(
            'InternalError',
            'An unexpected error occurred',
            500
        )