"""
Microservice: warehouse-create
Purpose: Create new warehouses/locations

Version: 1.0
Author: Day 13 - Microservices Split
"""

import json
import boto3
from botocore.config import Config
import uuid
from datetime import datetime, timezone

from aws_xray_sdk.core import xray_recorder, patch_all
from erp_utils.s3_helpers import get_entity, put_entity, s3_path, get_current_timestamp, decimal_default
from erp_utils.validation import validate_required, validate_type, validate_choice
from erp_utils.exceptions import ValidationError
from erp_utils.responses import success_response, error_response
from erp_utils.logging import StructuredLogger
from erp_business.warehouse_helpers import validate_location_code

patch_all()

boto_config = Config(max_pool_connections=10, retries={'max_attempts': 3, 'mode': 'adaptive'})
s3 = boto3.client('s3', config=boto_config)

BUCKET_NAME = 'erp-serv-acc-dev-europe-frankfurt'
ORG_ID = 'org-c3ba6548'
logger = None


def generate_location_id():
    return f"loc-{uuid.uuid4().hex[:12]}"


def handle_create(event_data, user_context):
    location_code = event_data.get('location_code')
    location_name = event_data.get('location_name')
    location_type = event_data.get('location_type', 'Warehouse')
    address = event_data.get('address', {})

    # Validation
    validate_required(event_data, ['location_code', 'location_name'])
    validate_type(location_code, str, 'location_code')
    validate_type(location_name, str, 'location_name')
    validate_choice(location_type, ['Warehouse', 'Store', 'Distribution Center', 'Transit'], 'location_type')

    # Validate location code format
    validate_location_code(location_code)

    # Check if location code already exists
    existing, _ = get_entity('locations', f"code-{location_code}")
    if existing:
        raise ValidationError(f"Location code '{location_code}' already exists", 'location_code')

    logger.info('Creating warehouse',
               location_code=location_code, location_name=location_name,
               location_type=location_type)

    # Generate location ID
    location_id = generate_location_id()

    # Create location entity
    location = {
        'location_id': location_id,
        'location_code': location_code,
        'location_name': location_name,
        'location_type': location_type,
        'organization_id': ORG_ID,
        'address': address,
        'is_active': True,
        'capacity': event_data.get('capacity', {}),
        'operating_hours': event_data.get('operating_hours', {}),
        'contact_info': event_data.get('contact_info', {}),
        'created_at': get_current_timestamp(),
        'created_by': user_context.get('user_id', 'system'),
        'updated_at': get_current_timestamp(),
        'updated_by': user_context.get('user_id', 'system')
    }

    # Save location by ID
    put_entity('locations', location_id, location)

    # Save location by code (for lookup by code)
    put_entity('locations', f"code-{location_code}", {'location_id': location_id})

    logger.info('Warehouse created successfully', location_id=location_id)

    return location


def parse_api_gateway_event(event):
    body_str = event.get('body', '{}')
    body = json.loads(body_str) if body_str else {}
    return {'data': body, 'user_context': body.get('user_context', {})}


def lambda_handler(event, context):
    global logger
    logger = StructuredLogger('warehouse-create', context)

    if 'httpMethod' in event:
        event = parse_api_gateway_event(event)

    data = event.get('data', {})
    user_context = event.get('user_context', {})

    start_time = datetime.now(timezone.utc)
    logger.operation_start('create', user_id=user_context.get('user_id'))

    try:
        result = handle_create(data, user_context)
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('create', duration_ms, success=True,
                           location_id=result.get('location_id'))
        return success_response(result, 201)

    except ValidationError as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.operation_end('create', duration_ms, success=False,
                           error_type='ValidationError', error=str(e))
        return error_response('ValidationError', str(e), 400)
    except Exception as e:
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        logger.error('Unexpected error', error_type=type(e).__name__, error=str(e))
        logger.operation_end('create', duration_ms, success=False,
                           error_type='InternalError', error=str(e))
        return error_response('InternalError', 'An unexpected error occurred', 500)
