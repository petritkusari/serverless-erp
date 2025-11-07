"""
Products Lambda Function - REFACTORED with Standard Structure
Handles all product-related operations: CREATE, GET, UPDATE, DELETE, LIST, SEARCH
"""

import boto3
import json
import os
import uuid
from datetime import datetime
from typing import Dict, Any
from aws_xray_sdk.core import xray_recorder, patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

# Import standard handler
from standard_handler import (
    StandardHandler,
    extract_entity_id,
    extract_data,
    extract_filters,
    extract_pagination,
    extract_user_context,
    build_pagination_response,
    ERROR_NOT_FOUND,
    ERROR_CONFLICT
)

# Environment
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")

# S3 Client
s3 = boto3.client("s3", region_name=REGION)

# Initialize standard handler
handler_instance = StandardHandler("products_get", "product")


# ==================== OPERATION HANDLERS ====================

@xray_recorder.capture("handle_create")
def handle_create(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create new product"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required fields
    required = ["product_code", "product_name", "product_type"]
    missing = [f for f in required if f not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    # Generate product ID
    product_id = f"prd-{uuid.uuid4().hex[:12]}"
    timestamp = datetime.utcnow().isoformat() + "Z"

    # Build product record
    product = {
        "product_id": product_id,
        "organization_id": organization_id,
        "product_code": data["product_code"],
        "product_name": data["product_name"],
        "product_type": data["product_type"],
        "description": data.get("description", ""),
        "category": data.get("category", ""),
        "unit_of_measure": data.get("unit_of_measure", "EA"),
        "cost": data.get("cost", 0.0),
        "price": data.get("price", 0.0),
        "active": data.get("active", True),
        "created_at": timestamp,
        "created_by": user_context["user_id"],
        "version": 1
    }

    # Save to S3
    product_key = f"master-data/products/{organization_id}/{product_id}.json"

    try:
        s3.put_object(
            Bucket=BUCKET,
            Key=product_key,
            Body=json.dumps(product),
            ContentType='application/json'
        )
    except Exception as e:
        raise Exception(f"Failed to save product: {str(e)}")

    # Create indexes
    _create_indexes(organization_id, product)

    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": product,
            "metadata": {
                "timestamp": timestamp,
                "s3_key": product_key
            }
        })
    }


@xray_recorder.capture("handle_get")
def handle_get(event: Dict[str, Any]) -> Dict[str, Any]:
    """Get product by ID"""

    organization_id = event["organization_id"]
    product_id = extract_entity_id(event, "product")

    # Read from S3
    product_key = f"master-data/products/{organization_id}/{product_id}.json"

    try:
        response = s3.get_object(Bucket=BUCKET, Key=product_key)
        product = json.loads(response['Body'].read().decode('utf-8'))

        return {
            "statusCode": 200,
            "body": json.dumps({
                "ok": True,
                "data": product,
                "metadata": {
                    "timestamp": datetime.utcnow().isoformat() + "Z"
                }
            })
        }

    except s3.exceptions.NoSuchKey:
        raise FileNotFoundError(f"Product {product_id} not found")


@xray_recorder.capture("handle_list")
def handle_list(event: Dict[str, Any]) -> Dict[str, Any]:
    """List products with optional filters"""

    organization_id = event["organization_id"]
    filters = extract_filters(event)
    pagination = extract_pagination(event)

    # List all products
    prefix = f"master-data/products/{organization_id}/"

    try:
        response = s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix)

        if 'Contents' not in response:
            return {
                "statusCode": 200,
                "body": json.dumps({
                    "ok": True,
                    "data": [],
                    "pagination": {
                        "page": 1,
                        "page_size": pagination["page_size"],
                        "total_count": 0,
                        "total_pages": 0,
                        "has_more": False
                    },
                    "metadata": {
                        "timestamp": datetime.utcnow().isoformat() + "Z"
                    }
                })
            }

        # Load all products
        products = []
        for obj in response['Contents']:
            try:
                obj_response = s3.get_object(Bucket=BUCKET, Key=obj['Key'])
                product = json.loads(obj_response['Body'].read().decode('utf-8'))
                products.append(product)
            except:
                continue

        # Apply filters
        filtered_products = _apply_filters(products, filters)

        # Sort by created_at descending
        filtered_products.sort(key=lambda x: x.get('created_at', ''), reverse=True)

        # Apply pagination
        page = pagination["page"]
        page_size = pagination["page_size"]
        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size

        paginated_products = filtered_products[start_idx:end_idx]

        # Build pagination metadata
        pagination_meta = {
            "page": page,
            "page_size": page_size,
            "total_count": len(filtered_products),
            "total_pages": (len(filtered_products) + page_size - 1) // page_size,
            "has_more": end_idx < len(filtered_products)
        }

        return {
            "statusCode": 200,
            "body": json.dumps({
                "ok": True,
                "data": paginated_products,
                "pagination": pagination_meta,
                "metadata": {
                    "timestamp": datetime.utcnow().isoformat() + "Z"
                }
            })
        }

    except Exception as e:
        raise Exception(f"Failed to list products: {str(e)}")


@xray_recorder.capture("handle_update")
def handle_update(event: Dict[str, Any]) -> Dict[str, Any]:
    """Update product with optimistic locking"""

    organization_id = event["organization_id"]
    product_id = extract_entity_id(event, "product")
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Check for expected version (optimistic locking)
    expected_version = event.get("options", {}).get("expected_version")

    # Read existing product
    product_key = f"master-data/products/{organization_id}/{product_id}.json"

    try:
        response = s3.get_object(Bucket=BUCKET, Key=product_key)
        product = json.loads(response['Body'].read().decode('utf-8'))
    except s3.exceptions.NoSuchKey:
        raise FileNotFoundError(f"Product {product_id} not found")

    # Check version if provided
    if expected_version is not None and product.get("version") != expected_version:
        from standard_handler import ERROR_CONFLICT
        return {
            "statusCode": 409,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": ERROR_CONFLICT,
                    "message": "Version conflict - product was modified by another user",
                    "details": {
                        "expected_version": expected_version,
                        "current_version": product.get("version")
                    }
                },
                "metadata": {
                    "timestamp": datetime.utcnow().isoformat() + "Z"
                }
            })
        }

    # Apply updates
    updatable_fields = [
        "product_name", "description", "category", "unit_of_measure",
        "cost", "price", "active"
    ]

    for field in updatable_fields:
        if field in data:
            product[field] = data[field]

    # Update metadata
    timestamp = datetime.utcnow().isoformat() + "Z"
    product["updated_at"] = timestamp
    product["updated_by"] = user_context["user_id"]
    product["version"] = product.get("version", 1) + 1

    # Save updated product
    try:
        s3.put_object(
            Bucket=BUCKET,
            Key=product_key,
            Body=json.dumps(product),
            ContentType='application/json'
        )
    except Exception as e:
        raise Exception(f"Failed to update product: {str(e)}")

    # Update indexes if needed
    _create_indexes(organization_id, product)

    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": product,
            "metadata": {
                "timestamp": timestamp
            }
        })
    }


@xray_recorder.capture("handle_delete")
def handle_delete(event: Dict[str, Any]) -> Dict[str, Any]:
    """Soft delete product (set active = false)"""

    organization_id = event["organization_id"]
    product_id = extract_entity_id(event, "product")
    user_context = extract_user_context(event)

    # Read existing product
    product_key = f"master-data/products/{organization_id}/{product_id}.json"

    try:
        response = s3.get_object(Bucket=BUCKET, Key=product_key)
        product = json.loads(response['Body'].read().decode('utf-8'))
    except s3.exceptions.NoSuchKey:
        raise FileNotFoundError(f"Product {product_id} not found")

    # Soft delete
    timestamp = datetime.utcnow().isoformat() + "Z"
    product["active"] = False
    product["deleted_at"] = timestamp
    product["deleted_by"] = user_context["user_id"]
    product["version"] = product.get("version", 1) + 1

    # Save
    try:
        s3.put_object(
            Bucket=BUCKET,
            Key=product_key,
            Body=json.dumps(product),
            ContentType='application/json'
        )
    except Exception as e:
        raise Exception(f"Failed to delete product: {str(e)}")

    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": {
                "product_id": product_id,
                "active": False,
                "deleted_at": timestamp
            },
            "metadata": {
                "timestamp": timestamp
            }
        })
    }


@xray_recorder.capture("handle_search")
def handle_search(event: Dict[str, Any]) -> Dict[str, Any]:
    """Search products by various criteria"""

    # For now, use same logic as LIST
    return handle_list(event)


# ==================== HELPER FUNCTIONS ====================

def _apply_filters(products: list, filters: Dict[str, Any]) -> list:
    """Apply filters to product list"""

    if not filters:
        return products

    filtered = products

    # Filter by active status
    if "active" in filters:
        active = filters["active"]
        filtered = [p for p in filtered if p.get("active") == active]

    # Filter by product type
    if "product_type" in filters:
        product_type = filters["product_type"]
        filtered = [p for p in filtered if p.get("product_type") == product_type]

    # Filter by category
    if "category" in filters:
        category = filters["category"]
        filtered = [p for p in filtered if p.get("category") == category]

    # Search by name (case-insensitive partial match)
    if "search" in filters:
        search_term = filters["search"].lower()
        filtered = [
            p for p in filtered
            if search_term in p.get("product_name", "").lower()
            or search_term in p.get("product_code", "").lower()
        ]

    return filtered


def _create_indexes(organization_id: str, product: Dict[str, Any]):
    """Create indexes for product (code, GTIN, etc)"""

    product_id = product["product_id"]
    product_code = product["product_code"]

    # Index by product code
    index_data = {
        "product_id": product_id,
        "product_code": product_code,
        "product_name": product.get("product_name"),
        "s3_key": f"master-data/products/{organization_id}/{product_id}.json"
    }

    try:
        s3.put_object(
            Bucket=BUCKET,
            Key=f"indexes/products-by-code/{organization_id}/{product_code}.json",
            Body=json.dumps(index_data),
            ContentType='application/json'
        )
    except:
        pass  # Index creation is best-effort


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler using standard structure

    Standard Request Format:
    {
        "operation": "CREATE|GET|UPDATE|DELETE|LIST|SEARCH",
        "organization_id": "org-xxx",
        "entity_id": "prd-xxx",  // for GET, UPDATE, DELETE
        "data": {...},  // for CREATE, UPDATE
        "filters": {...},  // for LIST, SEARCH
        "pagination": {"page": 1, "page_size": 50}
    }
    """

    # Define operation handlers
    handlers = {
        "CREATE": handle_create,
        "GET": handle_get,
        "LIST": handle_list,
        "UPDATE": handle_update,
        "DELETE": handle_delete,
        "SEARCH": handle_search
    }

    # Use standard handler to process request
    return handler_instance.handle(event, handlers)
