import json
from s3_paths import get_idempotency_path, get_product_path, get_sequence_path
import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()
import uuid
import time
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Any

# AWS clients
s3 = boto3.client('s3')

# Environment variables
import os
BUCKET = os.environ.get('ERP_BUCKET', 'erp-serv-acc-dev-europe-frankfurt')
REGION = os.environ.get('AWS_REGION', 'eu-central-1')

# ============= UTILITY FUNCTIONS =============

def generate_id(prefix='prd'):
    """Generate unique product ID"""
    return f"{prefix}-{uuid.uuid4().hex[:16]}"

def current_timestamp():
    """Get current ISO timestamp"""
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%S.%fZ')

def decimal_default(obj):
    """JSON encoder for Decimal"""
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError

def get_next_sequence(organization_id: str, sequence_name: str, prefix: str, max_retries=5) -> str:
    """
    Get next sequential number with optimistic locking
    Returns formatted string like "PROD-000123"
    """
    sequence_key = f"system/sequences/{organization_id}/{sequence_name}/current.json"
    
    for attempt in range(max_retries):
        try:
            # Read current sequence
            try:
                response = s3.get_object(Bucket=BUCKET, Key=sequence_key)
                etag = response['ETag'].strip('"')
                sequence_data = json.loads(response['Body'].read())
                current_value = sequence_data['current_value']
            except s3.exceptions.NoSuchKey:
                # Initialize sequence
                current_value = 0
                etag = None
            
            # Increment
            next_value = current_value + 1
            new_sequence_data = {
                'sequence_name': sequence_name,
                'prefix': prefix,
                'current_value': next_value,
                'last_updated': current_timestamp(),
                'version': (sequence_data.get('version', 0) + 1) if etag else 1
            }
            
            # Conditional write
            put_params = {
                'Bucket': BUCKET,
                'Key': sequence_key,
                'Body': json.dumps(new_sequence_data),
                'ContentType': 'application/json'
            }
            
            if etag:
                put_params['IfMatch'] = etag
            
            s3.put_object(**put_params)
            
            # Return formatted number
            return f"{prefix}-{next_value:06d}"
            
        except s3.exceptions.PreconditionFailed:
            # Collision - retry with exponential backoff
            if attempt == max_retries - 1:
                raise Exception(f"Failed to generate sequence number after {max_retries} retries")
            time.sleep(0.05 * (2 ** attempt))
            continue
    
    raise Exception("Failed to generate sequence number")

def write_audit_log(action: str, entity_type: str, entity_id: str, 
                   changes: Dict, user_context: Dict, 
                   before_version: Optional[int] = None,
                   after_version: Optional[int] = None):
    """Write immutable audit log entry"""
    log_id = str(uuid.uuid4())
    timestamp = datetime.utcnow()
    
    log_entry = {
        'log_id': f"audit-{log_id}",
        'timestamp': timestamp.strftime('%Y-%m-%dT%H:%M:%S.%fZ'),
        'user_id': user_context.get('user_id', 'system'),
        'user_email': user_context.get('principal', 'system'),
        'action': action,
        'entity_type': entity_type,
        'entity_id': entity_id,
        'changes': changes,
        'before_version': before_version,
        'after_version': after_version,
        'result': 'SUCCESS'
    }
    
    # Write to audit logs with date partitioning
    date_partition = timestamp.strftime('%Y/%m/%d')
    timestamp_str = timestamp.strftime('%Y%m%dT%H%M%S')
    audit_key = f"audit-logs/{date_partition}/{timestamp_str}-{log_id}.json"
    
    s3.put_object(
        Bucket=BUCKET,
        Key=audit_key,
        Body=json.dumps(log_entry),
        ContentType='application/json'
    )

def check_idempotency(idempotency_key: str) -> Optional[Dict]:
    """Check if request was already processed"""
    if not idempotency_key:
        return None
    
    idempotency_path = f"idempotency/{idempotency_key}.json"
    
    try:
        response = s3.get_object(Bucket=BUCKET, Key=idempotency_path)
        cached_result = json.loads(response['Body'].read())
        return cached_result['response']
    except s3.exceptions.NoSuchKey:
        return None

def save_idempotency(idempotency_key: str, response: Dict):
    """Cache the response for idempotency"""
    if not idempotency_key:
        return
    
    idempotency_path = f"idempotency/{idempotency_key}.json"
    
    s3.put_object(
        Bucket=BUCKET,
        Key=idempotency_path,
        Body=json.dumps({
            'response': response,
            'processed_at': current_timestamp()
        }),
        ContentType='application/json'
    )

# ============= OPERATION HANDLERS =============

@xray_recorder.capture("handle_create")
def handle_create(event: Dict) -> Dict:
    """Create new product"""
    
    # Check idempotency first
    idempotency_key = event.get('idempotency_key')
    if idempotency_key:
        cached = check_idempotency(idempotency_key)
        if cached:
            cached['from_cache'] = True
            return cached
    
    # Extract data
    organization_id = event['organization_id']
    product_data = event.get('product_data', {})
    principal = event.get('principal', 'system')
    
    # Generate product ID
    product_id = generate_id('prd')
    
    # Generate product code if not provided
    if 'product_code' not in product_data:
        product_data['product_code'] = get_next_sequence(
            organization_id, 
            'product-numbers', 
            'PROD'
        )
    
    # Build complete product record
    product = {
        'product_id': product_id,
        'organization_id': organization_id,
        'product_code': product_data['product_code'],
        'product_name': product_data['product_name'],
        'product_type': product_data.get('product_type', 'STANDARD'),
        'category': product_data.get('category'),
        'description': product_data.get('description'),
        
        # Identification
        'sku': product_data.get('sku'),
        'gtin': product_data.get('gtin'),  # Global Trade Item Number (barcode)
        'upc': product_data.get('upc'),
        'ean': product_data.get('ean'),
        'manufacturer_code': product_data.get('manufacturer_code'),
        
        # Pricing
        'base_price': product_data.get('base_price', 0.0),
        'cost': product_data.get('cost', 0.0),
        'currency': product_data.get('currency', 'USD'),
        'tax_code_id': product_data.get('tax_code_id'),
        
        # Inventory
        'track_inventory': product_data.get('track_inventory', False),
        'reorder_point': product_data.get('reorder_point', 0),
        'reorder_quantity': product_data.get('reorder_quantity', 0),
        'unit_of_measure': product_data.get('unit_of_measure', 'EA'),
        
        # Variants (for products with variations)
        'has_variants': product_data.get('has_variants', False),
        'variant_attributes': product_data.get('variant_attributes', []),
        'variants': product_data.get('variants', []),
        
        # Pharmaceutical specific (GDP compliance)
        'requires_gdp': product_data.get('requires_gdp', False),
        'batch_tracking': product_data.get('batch_tracking', False),
        'requires_cold_chain': product_data.get('requires_cold_chain', False),
        'narcotic_classification': product_data.get('narcotic_classification'),
        
        # Metadata
        'is_active': product_data.get('is_active', True),
        'is_sellable': product_data.get('is_sellable', True),
        'is_purchasable': product_data.get('is_purchasable', True),
        
        # Additional fields
        'attributes': product_data.get('attributes', {}),
        'tags': product_data.get('tags', []),
        'images': product_data.get('images', []),
        
        # Audit fields
        'version': 1,
        'created_at': current_timestamp(),
        'created_by': principal,
        'updated_at': current_timestamp(),
        'updated_by': principal
    }
    
    # Write main product record
    product_key = f"master-data/products/{organization_id}/{product_id}.json"
    s3.put_object(
        Bucket=BUCKET,
        Key=product_key,
        Body=json.dumps(product, default=decimal_default),
        ContentType='application/json'
    )
    
    # Write indexes
    
    # 1. Product code index
    code_index_key = f"indexes/products-by-code/{organization_id}/{product_data['product_code']}.json"
    s3.put_object(
        Bucket=BUCKET,
        Key=code_index_key,
        Body=json.dumps({
            'product_id': product_id,
            's3_key': product_key,
            'product_code': product_data['product_code'],
            'indexed_at': current_timestamp()
        }),
        ContentType='application/json'
    )
    
    # 2. GTIN index (if provided)
    if product_data.get('gtin'):
        gtin_index_key = f"indexes/products-by-gtin/{organization_id}/{product_data['gtin']}.json"
        s3.put_object(
            Bucket=BUCKET,
            Key=gtin_index_key,
            Body=json.dumps({
                'product_id': product_id,
                's3_key': product_key,
                'gtin': product_data['gtin'],
                'indexed_at': current_timestamp()
            }),
            ContentType='application/json'
        )
    
    # Write audit log
    write_audit_log(
        action='CREATE',
        entity_type='product',
        entity_id=product_id,
        changes={'created': product},
        user_context={'principal': principal},
        after_version=1
    )
    
    response = {
        'ok': True,
        'product_id': product_id,
        'product_code': product_data['product_code'],
        's3_key': product_key
    }
    
    # Save idempotency
    if idempotency_key:
        save_idempotency(idempotency_key, response)
    
    return response

@xray_recorder.capture("handle_get")
def handle_get(event: Dict) -> Dict:
    """Get product by ID"""
    
    product_id = event['product_id']
    organization_id = event['organization_id']
    
    product_key = f"master-data/products/{organization_id}/{product_id}.json"
    
    try:
        response = s3.get_object(Bucket=BUCKET, Key=product_key)
        product = json.loads(response['Body'].read())
        
        return {
            'ok': True,
            'product': product,
            's3_key': product_key
        }
    except s3.exceptions.NoSuchKey:
        return {
            'ok': False,
            'error': 'ProductNotFound',
            'message': f'Product {product_id} not found'
        }

@xray_recorder.capture("handle_get")
def handle_get_by_code(event: Dict) -> Dict:
    """Get product by product code"""
    
    product_code = event['product_code']
    organization_id = event['organization_id']
    
    # Read index
    index_key = f"indexes/products-by-code/{organization_id}/{product_code}.json"
    
    try:
        response = s3.get_object(Bucket=BUCKET, Key=index_key)
        index = json.loads(response['Body'].read())
        
        # Read actual product
        product_response = s3.get_object(Bucket=BUCKET, Key=index['s3_key'])
        product = json.loads(product_response['Body'].read())
        
        return {
            'ok': True,
            'product': product,
            's3_key': index['s3_key']
        }
    except s3.exceptions.NoSuchKey:
        return {
            'ok': False,
            'error': 'ProductNotFound',
            'message': f'Product with code {product_code} not found'
        }

@xray_recorder.capture("handle_get")
def handle_get_by_gtin(event: Dict) -> Dict:
    """Get product by GTIN (barcode)"""
    
    gtin = event['gtin']
    organization_id = event['organization_id']
    
    # Read GTIN index
    index_key = f"indexes/products-by-gtin/{organization_id}/{gtin}.json"
    
    try:
        response = s3.get_object(Bucket=BUCKET, Key=index_key)
        index = json.loads(response['Body'].read())
        
        # Read actual product
        product_response = s3.get_object(Bucket=BUCKET, Key=index['s3_key'])
        product = json.loads(product_response['Body'].read())
        
        return {
            'ok': True,
            'product': product,
            's3_key': index['s3_key']
        }
    except s3.exceptions.NoSuchKey:
        return {
            'ok': False,
            'error': 'ProductNotFound',
            'message': f'Product with GTIN {gtin} not found'
        }

@xray_recorder.capture("handle_list")
def handle_list(event: Dict) -> Dict:
    """List products with optional filters"""
    
    organization_id = event['organization_id']
    filters = event.get('filters', {})
    page = event.get('page', 1)
    page_size = event.get('page_size', 50)
    
    # List all products for organization
    prefix = f"master-data/products/{organization_id}/"
    
    paginator = s3.get_paginator('list_objects_v2')
    pages = paginator.paginate(Bucket=BUCKET, Prefix=prefix)
    
    all_products = []
    
    for page_obj in pages:
        for obj in page_obj.get('Contents', []):
            try:
                response = s3.get_object(Bucket=BUCKET, Key=obj['Key'])
                product = json.loads(response['Body'].read())
                
                # Apply filters
                if filters.get('product_type') and product.get('product_type') != filters['product_type']:
                    continue
                if filters.get('category') and product.get('category') != filters['category']:
                    continue
                if filters.get('active_only') and not product.get('is_active'):
                    continue
                if filters.get('sellable_only') and not product.get('is_sellable'):
                    continue
                
                all_products.append(product)
            except:
                continue
    
    # Sort by product code
    all_products.sort(key=lambda x: x.get('product_code', ''))
    
    # Paginate
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    page_products = all_products[start_idx:end_idx]
    
    return {
        'ok': True,
        'products': page_products,
        'pagination': {
            'page': page,
            'page_size': page_size,
            'total_count': len(all_products),
            'total_pages': (len(all_products) + page_size - 1) // page_size
        }
    }

def handle_search(event: Dict) -> Dict:
    """Search products by term"""
    
    organization_id = event['organization_id']
    search_term = event['search_term'].lower()
    search_fields = event.get('search_fields', ['product_name', 'product_code', 'description', 'sku', 'gtin'])
    
    # List all products
    prefix = f"master-data/products/{organization_id}/"
    
    paginator = s3.get_paginator('list_objects_v2')
    pages = paginator.paginate(Bucket=BUCKET, Prefix=prefix)
    
    matching_products = []
    
    for page_obj in pages:
        for obj in page_obj.get('Contents', []):
            try:
                response = s3.get_object(Bucket=BUCKET, Key=obj['Key'])
                product = json.loads(response['Body'].read())
                
                # Check if search term matches any field
                for field in search_fields:
                    value = str(product.get(field, '')).lower()
                    if search_term in value:
                        matching_products.append(product)
                        break
            except:
                continue
    
    return {
        'ok': True,
        'products': matching_products,
        'count': len(matching_products)
    }

@xray_recorder.capture("handle_update")
def handle_update(event: Dict) -> Dict:
    """Update product with optimistic locking"""
    
    product_id = event['product_id']
    organization_id = event['organization_id']
    expected_version = event['expected_version']
    changes = event['changes']
    principal = event.get('principal', 'system')
    
    product_key = f"master-data/products/{organization_id}/{product_id}.json"
    
    try:
        # Read current product
        response = s3.get_object(Bucket=BUCKET, Key=product_key)
        current_etag = response['ETag'].strip('"')
        current_product = json.loads(response['Body'].read())
        
        # Verify version
        if current_product['version'] != expected_version:
            return {
                'ok': False,
                'error': 'ConcurrentModificationError',
                'message': f"Product modified by another user. Expected version {expected_version}, found {current_product['version']}"
            }
        
        # Apply changes (deep merge)
        before_snapshot = current_product.copy()
        
        for key, value in changes.items():
            if isinstance(value, dict) and key in current_product and isinstance(current_product[key], dict):
                # Merge dictionaries
                current_product[key].update(value)
            else:
                # Replace value
                current_product[key] = value
        
        # Update metadata
        current_product['version'] += 1
        current_product['updated_at'] = current_timestamp()
        current_product['updated_by'] = principal
        
        # Conditional write with ETag
        try:
            s3.put_object(
                Bucket=BUCKET,
                Key=product_key,
                Body=json.dumps(current_product, default=decimal_default),
                ContentType='application/json',
                IfMatch=current_etag
            )
        except s3.exceptions.PreconditionFailed:
            return {
                'ok': False,
                'error': 'ConcurrentModificationError',
                'message': 'Product modified during update. Please retry.'
            }
        
        # Write audit log
        write_audit_log(
            action='UPDATE',
            entity_type='product',
            entity_id=product_id,
            changes=changes,
            user_context={'principal': principal},
            before_version=expected_version,
            after_version=current_product['version']
        )
        
        return {
            'ok': True,
            'product_id': product_id,
            'version': current_product['version'],
            'updated_fields': list(changes.keys())
        }
        
    except s3.exceptions.NoSuchKey:
        return {
            'ok': False,
            'error': 'ProductNotFound',
            'message': f'Product {product_id} not found'
        }

@xray_recorder.capture("handle_delete")
def handle_delete(event: Dict) -> Dict:
    """Soft delete product (set is_active = false)"""
    
    product_id = event['product_id']
    organization_id = event['organization_id']
    expected_version = event['expected_version']
    principal = event.get('principal', 'system')
    
    # Use update operation to set is_active = false
    return handle_update({
        'product_id': product_id,
        'organization_id': organization_id,
        'expected_version': expected_version,
        'changes': {
            'is_active': False,
            'deleted_at': current_timestamp(),
            'deleted_by': principal
        },
        'principal': principal
    })

def handle_statistics(event: Dict) -> Dict:
    """Get product statistics for organization"""
    
    organization_id = event['organization_id']
    
    prefix = f"master-data/products/{organization_id}/"
    
    paginator = s3.get_paginator('list_objects_v2')
    pages = paginator.paginate(Bucket=BUCKET, Prefix=prefix)
    
    stats = {
        'total_products': 0,
        'active_products': 0,
        'inactive_products': 0,
        'by_type': {},
        'by_category': {},
        'sellable': 0,
        'purchasable': 0,
        'with_variants': 0,
        'tracked_inventory': 0,
        'requires_gdp': 0
    }
    
    for page_obj in pages:
        for obj in page_obj.get('Contents', []):
            try:
                response = s3.get_object(Bucket=BUCKET, Key=obj['Key'])
                product = json.loads(response['Body'].read())
                
                stats['total_products'] += 1
                
                if product.get('is_active'):
                    stats['active_products'] += 1
                else:
                    stats['inactive_products'] += 1
                
                # Count by type
                product_type = product.get('product_type', 'STANDARD')
                stats['by_type'][product_type] = stats['by_type'].get(product_type, 0) + 1
                
                # Count by category
                category = product.get('category', 'Uncategorized')
                stats['by_category'][category] = stats['by_category'].get(category, 0) + 1
                
                if product.get('is_sellable'):
                    stats['sellable'] += 1
                if product.get('is_purchasable'):
                    stats['purchasable'] += 1
                if product.get('has_variants'):
                    stats['with_variants'] += 1
                if product.get('track_inventory'):
                    stats['tracked_inventory'] += 1
                if product.get('requires_gdp'):
                    stats['requires_gdp'] += 1
                    
            except:
                continue
    
    return {
        'ok': True,
        'statistics': stats
    }

# ============= MAIN HANDLER =============

@xray_recorder.capture("lambda_handler")
def lambda_handler(event, context):
    """
    Main Lambda handler - routes to appropriate operation
    
    Event structure:
    {
        "operation": "create|get|get_by_code|get_by_gtin|list|search|update|delete|statistics",
        ... operation-specific parameters ...
    }
    """
    
    try:
        operation = event.get('operation')
        
        if not operation:
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'ok': False,
                    'error': 'MissingOperation',
                    'message': 'operation field is required'
                })
            }
        
        # Route to appropriate handler
        handlers = {
            'create': handle_create,
            'get': handle_get,
            'get_by_code': handle_get_by_code,
            'get_by_gtin': handle_get_by_gtin,
            'list': handle_list,
            'search': handle_search,
            'update': handle_update,
            'delete': handle_delete,
            'statistics': handle_statistics
        }
        
        handler = handlers.get(operation)
        
        if not handler:
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'ok': False,
                    'error': 'InvalidOperation',
                    'message': f'Unknown operation: {operation}',
                    'valid_operations': list(handlers.keys())
                })
            }
        
        # Execute handler
        result = handler(event)
        
        return {
            'statusCode': 200 if result.get('ok') else 400,
            'body': json.dumps(result, default=decimal_default)
        }
        
    except Exception as e:
        import traceback
        return {
            'statusCode': 500,
            'body': json.dumps({
                'ok': False,
                'error': 'InternalError',
                'message': str(e),
                'traceback': traceback.format_exc()
            })
        }


