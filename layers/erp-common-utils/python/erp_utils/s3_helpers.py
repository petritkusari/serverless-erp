"""
S3 helper functions for ERP data storage
Generic functions for reading/writing entities to S3
"""

import json
import os
import boto3
from decimal import Decimal
from datetime import datetime, timezone

from .exceptions import ConcurrentModificationError


# Initialize S3 client
s3 = boto3.client('s3')

# Configuration
BUCKET_NAME = os.environ.get('BUCKET_NAME', 'erp-serv-acc-dev-europe-frankfurt')
ORG_ID = os.environ.get('ORGANIZATION_ID', 'org-c3ba6548')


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
    Build S3 key path with organization ID

    Args:
        prefix: Base prefix (e.g., 'master-data/products', 'inventory/balances')
        *parts: Additional path parts

    Examples:
        s3_path('master-data/products', 'prd-123.json')
        -> 'master-data/products/org-c3ba6548/prd-123.json'

        s3_path('inventory/balances', 'loc-456', 'prd-123.json')
        -> 'inventory/balances/org-c3ba6548/loc-456/prd-123.json'

    Returns:
        Full S3 key path as string
    """
    path_parts = [prefix, ORG_ID] + list(parts)
    return '/'.join(str(p) for p in path_parts if p)


def get_entity(entity_type, entity_id, include_version=False, bucket_name=None):
    """
    Generic function to read any entity from S3

    Args:
        entity_type: Entity type folder ('products', 'locations', 'parties', etc.)
        entity_id: UUID of the entity
        include_version: If True, return (entity, etag) tuple
        bucket_name: Optional bucket name override

    Returns:
        (entity_dict, etag) if include_version=True
        (entity_dict, None) if include_version=False
        (None, None) if not found
    """
    bucket = bucket_name or BUCKET_NAME

    try:
        key = s3_path(f'master-data/{entity_type}', f"{entity_id}.json")
        response = s3.get_object(Bucket=bucket, Key=key)
        entity = json.loads(response['Body'].read().decode('utf-8'))

        if include_version:
            return entity, response['ETag'].strip('"')
        return entity, None
    except s3.exceptions.NoSuchKey:
        return None, None
    except Exception as e:
        print(f"Error reading {entity_type} {entity_id}: {str(e)}")
        return None, None


def put_entity(entity_type, entity_id, data, expected_etag=None, bucket_name=None):
    """
    Generic function to write any entity to S3 with optimistic locking

    Args:
        entity_type: Entity type folder ('products', 'locations', 'parties', etc.)
        entity_id: UUID of the entity
        data: Entity data (dict)
        expected_etag: Expected ETag for optimistic locking (optional)
        bucket_name: Optional bucket name override

    Returns:
        New ETag string

    Raises:
        ConcurrentModificationError: If expected_etag doesn't match (optimistic locking failure)
    """
    bucket = bucket_name or BUCKET_NAME
    key = s3_path(f'master-data/{entity_type}', f"{entity_id}.json")

    put_params = {
        'Bucket': bucket,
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
            raise ConcurrentModificationError(
                "Entity was modified by another user. Please refresh and try again."
            )
        raise


def list_entities(entity_type, prefix='', max_keys=1000, bucket_name=None):
    """
    List entities in S3 with optional prefix filtering

    Args:
        entity_type: Entity type folder ('products', 'locations', etc.)
        prefix: Optional additional prefix within entity_type folder
        max_keys: Maximum number of keys to return
        bucket_name: Optional bucket name override

    Returns:
        List of S3 object summaries (dict with Key, Size, LastModified, etc.)
    """
    bucket = bucket_name or BUCKET_NAME
    base_prefix = s3_path(f'master-data/{entity_type}', prefix) if prefix else s3_path(f'master-data/{entity_type}')

    try:
        response = s3.list_objects_v2(
            Bucket=bucket,
            Prefix=base_prefix,
            MaxKeys=max_keys
        )
        return response.get('Contents', [])
    except Exception as e:
        print(f"Error listing {entity_type}: {str(e)}")
        return []


def get_inventory_balance(location_id, product_id, bucket_name=None):
    """
    Get inventory balance from S3

    Args:
        location_id: Location UUID
        product_id: Product UUID
        bucket_name: Optional bucket name override

    Returns:
        (balance_dict, etag) tuple or (None, None) if not found
    """
    bucket = bucket_name or BUCKET_NAME
    key = s3_path('inventory/balances', location_id, f"{product_id}.json")

    try:
        response = s3.get_object(Bucket=bucket, Key=key)
        balance = json.loads(response['Body'].read().decode('utf-8'))
        return balance, response['ETag'].strip('"')
    except s3.exceptions.NoSuchKey:
        return None, None
    except Exception as e:
        print(f"Error reading balance {location_id}/{product_id}: {str(e)}")
        return None, None


def put_inventory_balance(location_id, product_id, balance_data, expected_etag=None, bucket_name=None):
    """
    Write inventory balance to S3 with optimistic locking

    Args:
        location_id: Location UUID
        product_id: Product UUID
        balance_data: Balance data (dict)
        expected_etag: Expected ETag for optimistic locking
        bucket_name: Optional bucket name override

    Returns:
        New ETag string

    Raises:
        ConcurrentModificationError: If expected_etag doesn't match
    """
    bucket = bucket_name or BUCKET_NAME
    key = s3_path('inventory/balances', location_id, f"{product_id}.json")

    put_params = {
        'Bucket': bucket,
        'Key': key,
        'Body': json.dumps(balance_data, indent=2, default=decimal_default),
        'ContentType': 'application/json'
    }

    if expected_etag:
        put_params['IfMatch'] = expected_etag

    try:
        response = s3.put_object(**put_params)
        return response['ETag'].strip('"')
    except s3.exceptions.ClientError as e:
        if e.response['Error']['Code'] == 'PreconditionFailed':
            raise ConcurrentModificationError(
                "Balance was modified by another operation. Please retry."
            )
        raise


def put_transaction(transaction_type, transaction_id, transaction_data, bucket_name=None):
    """
    Write transaction record to S3

    Args:
        transaction_type: Transaction type ('receipts', 'issues', 'adjustments', 'transfers')
        transaction_id: Transaction UUID
        transaction_data: Transaction data (dict)
        bucket_name: Optional bucket name override

    Returns:
        S3 key path where transaction was written
    """
    bucket = bucket_name or BUCKET_NAME
    key = s3_path(f'inventory/transactions/{transaction_type}', f"{transaction_id}.json")

    s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(transaction_data, indent=2, default=decimal_default),
        ContentType='application/json'
    )

    return key
