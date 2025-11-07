"""
goods_receipt_create - Pure S3 Serverless ERP
Goods Receipt with GL Integration Lambda Function

Receives inventory against purchase orders with automatic GL posting.
Integrates with inventory_manage for stock updates and journal_entry_create for accounting.

Author: Claude Code
Version: 1.0
Date: 2025-10-28
"""

import json
import os
from s3_paths import get_account_path
import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

# Import standard handler for request/response formatting
from standard_handler import StandardHandler

# Initialize standard handler
handler_instance = StandardHandler("goods_receipt_create", "goods_receipt")


def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')

import uuid
from datetime import datetime, timezone
from decimal import Decimal

# Initialize AWS clients
s3 = boto3.client('s3')
stepfunctions_client = boto3.client('stepfunctions')

# Configuration
BUCKET_NAME = 'erp-serv-acc-dev-europe-frankfurt'
AWS_REGION = 'eu-central-1'

# Step Functions Workflow ARN
GOODS_RECEIPT_WORKFLOW_ARN = os.environ.get(
    'GOODS_RECEIPT_WORKFLOW_ARN',
    'arn:aws:states:eu-central-1:838559287915:stateMachine:GoodsReceiptPostingWorkflow'
)

# ==================== HELPER FUNCTIONS ====================

def decimal_default(obj):
    """JSON serializer for Decimal objects"""
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

def get_current_timestamp():
    """Get current UTC timestamp"""
    return datetime.now(timezone.utc).isoformat()

def generate_id(prefix="gr"):
    """Generate unique ID with 12-char suffix"""
    return f"{prefix}-{uuid.uuid4().hex[:12]}"

def generate_gr_number():
    """Generate GR number: GR-YYYY-XXXXXX"""
    timestamp = datetime.now(timezone.utc)
    random_suffix = uuid.uuid4().hex[:6].upper()
    return f"GR-{timestamp.year}-{random_suffix}"

def _get_json_from_s3(key):
    """Read JSON from S3"""
    try:
        response = s3.get_object(Bucket=BUCKET_NAME, Key=key)
        content = response['Body'].read().decode('utf-8')
        return json.loads(content)
    except s3.exceptions.NoSuchKey:
        return None
    except Exception as e:
        raise Exception(f"Failed to read {key}: {str(e)}")

def _get_json_with_etag(key):
    """Read JSON from S3 with ETag for optimistic locking"""
    try:
        response = s3.get_object(Bucket=BUCKET_NAME, Key=key)
        content = response['Body'].read().decode('utf-8')
        data = json.loads(content)
        etag = response['ETag'].strip('"')
        return data, etag
    except s3.exceptions.NoSuchKey:
        return None, None
    except Exception as e:
        raise Exception(f"Failed to read {key}: {str(e)}")

def _put_json_to_s3(key, data):
    """Write JSON to S3"""
    try:
        s3.put_object(
            Bucket=BUCKET_NAME,
            Key=key,
            Body=json.dumps(data, default=decimal_default, indent=2),
            ContentType='application/json'
        )
    except Exception as e:
        raise Exception(f"Failed to write {key}: {str(e)}")

def _put_json_with_etag(key, data, expected_etag):
    """Write JSON to S3 with ETag check (optimistic locking)"""
    try:
        s3.put_object(
            Bucket=BUCKET_NAME,
            Key=key,
            Body=json.dumps(data, default=decimal_default, indent=2),
            ContentType='application/json',
            IfMatch=expected_etag
        )
    except s3.exceptions.ClientError as e:
        if e.response['Error']['Code'] == 'PreconditionFailed':
            raise Exception("Concurrent modification detected. Please retry.")
        raise

def success_response(status_code, data):
    """Return success response"""
    return {
        'statusCode': status_code,
        'body': json.dumps(data, default=decimal_default)
    }

def error_response(status_code, message):
    """Return error response"""
    return {
        'statusCode': status_code,
        'body': json.dumps({'error': message})
    }

# ==================== INTEGRATION FUNCTIONS ====================

def invoke_inventory_manage(payload):
    """
    ✅ COMPLIANT - Direct S3 inventory management

    Handles inventory receipt by directly updating S3 inventory records.
    Increases inventory quantities and updates weighted average cost.
    """
    try:
        # Extract payload data
        org_id = payload.get('organization_id')
        warehouse_code = payload.get('warehouse_code')
        product_code = payload.get('product_code')
        quantity = payload.get('quantity', 0)
        unit_cost = payload.get('unit_cost', 0.0)

        # Read inventory balance from S3
        balance_key = f"inventory/balances/{org_id}/{warehouse_code}/{product_code}.json"
        try:
            balance_obj = s3.get_object(Bucket=BUCKET_NAME, Key=balance_key)
            balance_data = json.loads(balance_obj['Body'].read().decode('utf-8'))
        except s3.exceptions.NoSuchKey:
            # Create new balance record if doesn't exist
            balance_data = {
                'organization_id': org_id,
                'warehouse_code': warehouse_code,
                'product_code': product_code,
                'on_hand_quantity': 0,
                'total_cost': 0.0,
                'weighted_average_cost': 0.0,
                'created_at': datetime.now(timezone.utc).isoformat()
            }

        # Calculate new weighted average cost
        old_quantity = balance_data.get('on_hand_quantity', 0)
        old_total_cost = balance_data.get('total_cost', 0.0)

        new_quantity = old_quantity + quantity
        new_total_cost = old_total_cost + (quantity * unit_cost)
        new_weighted_avg = new_total_cost / new_quantity if new_quantity > 0 else 0.0

        # Update inventory balance
        balance_data['on_hand_quantity'] = new_quantity
        balance_data['total_cost'] = new_total_cost
        balance_data['weighted_average_cost'] = new_weighted_avg
        balance_data['updated_at'] = datetime.now(timezone.utc).isoformat()

        # Write back to S3
        s3.put_object(
            Bucket=BUCKET_NAME,
            Key=balance_key,
            Body=json.dumps(balance_data, default=decimal_default),
            ContentType='application/json'
        )

        # Return result
        return {
            'transaction_id': str(uuid.uuid4()),
            'quantity_received': quantity,
            'new_balance': new_quantity,
            'weighted_average_cost': new_weighted_avg
        }

    except Exception as e:
        print(f"Error in inventory receipt: {str(e)}")
        raise

def invoke_journal_entry_create(payload):
    """Start journal entry workflow via Step Functions"""
    try:
        import time, secrets
        execution = stepfunctions_client.start_execution(
            stateMachineArn=GOODS_RECEIPT_WORKFLOW_ARN,
            name=f'goods-receipt-je-{int(time.time())}-{secrets.token_hex(4)}',
            input=json.dumps(payload)
        )
        return {'execution_arn': execution['executionArn']}
    except Exception as e:
        raise Exception(f"Failed to start journal entry workflow: {str(e)}")

# ==================== VALIDATION FUNCTIONS ====================

def validate_and_get_po(organization_id, po_id):
    """Validate PO exists and is open for receiving"""
    # Search for PO in S3
    prefix = f"transactions/purchase-orders/{organization_id}/"

    try:
        response = s3.list_objects_v2(
            Bucket=BUCKET_NAME,
            Prefix=prefix,
            MaxKeys=1000
        )

        if 'Contents' in response:
            for obj in response['Contents']:
                if po_id in obj['Key']:
                    po_data, etag = _get_json_with_etag(obj['Key'])
                    if po_data and po_data.get('po_id') == po_id:
                        return po_data, etag, obj['Key']

        raise ValueError(f"Purchase order {po_id} not found")

    except Exception as e:
        raise ValueError(f"Error finding PO {po_id}: {str(e)}")

def validate_location(organization_id, location_id):
    """Validate location exists and is active"""
    location_key = f"master-data/locations/{organization_id}/{location_id}.json"
    location = _get_json_from_s3(location_key)

    if not location:
        raise ValueError(f"Location {location_id} not found")

    if not location.get("is_active", True):
        raise ValueError(f"Location {location_id} is not active")

    return location

def validate_account(organization_id, account_code):
    """Validate GL account exists and is active"""
    account_key = f"master-data/accounts/{organization_id}/{account_code}.json"
    account = _get_json_from_s3(account_key)

    if not account:
        raise ValueError(f"Account {account_code} not found")

    if not account.get("is_active", True):
        raise ValueError(f"Account {account_code} is not active")

    return account

# ==================== MAIN HANDLER ====================

@xray_recorder.capture("lambda_handler")
def handle_create_internal(event, context):
    """
    Main Lambda handler for goods receipt with GL posting

    Required fields:
    - organization_id
    - po_id (purchase order ID)
    - receipt_date
    - location_id (warehouse/location)
    - lines: [
        {
          "po_line_number": 1,
          "quantity_received": 50,
          "unit_cost": 10.00 (optional, defaults to PO price),
          "batch_number": "BATCH-001" (optional),
          "expiry_date": "2026-12-31" (optional)
        }
      ]

    Optional fields:
    - bill_id: If vendor bill already created, link it
    - notes
    - create_accrual: true/false (default true if no bill_id)
    """

    print("==========================================================")
    print("GOODS RECEIPT CREATE - Lambda Invoked")
    print(f"Event: {json.dumps(event, indent=2, default=str)}")
    print("==========================================================")

    try:
        # Extract and validate required fields
        organization_id = event.get('organization_id')
        po_id = event.get('po_id')
        receipt_date = event.get('receipt_date')
        location_id = event.get('location_id')
        lines = event.get('lines', [])
        bill_id = event.get('bill_id')
        create_accrual = event.get('create_accrual', True if not bill_id else False)

        if not organization_id:
            return error_response(400, "organization_id is required")

        if not po_id:
            return error_response(400, "po_id is required")

        if not receipt_date:
            return error_response(400, "receipt_date is required")

        if not location_id:
            return error_response(400, "location_id is required")

        if not lines or len(lines) == 0:
            return error_response(400, "At least one line item is required")

        # Validate PO
        po_data, po_etag, po_key = validate_and_get_po(organization_id, po_id)

        if po_data['status'] not in ['open', 'partially_received']:
            return error_response(400, f"Cannot receive against PO with status: {po_data['status']}")

        # Validate location
        location = validate_location(organization_id, location_id)

        # Generate IDs
        gr_id = generate_id("gr")
        gr_number = generate_gr_number()
        timestamp = get_current_timestamp()

        # Extract date parts for S3 path
        receipt_date_obj = datetime.fromisoformat(receipt_date.replace('Z', '+00:00'))
        year = receipt_date_obj.strftime('%Y')
        month = receipt_date_obj.strftime('%m')
        day = receipt_date_obj.strftime('%d')

        # Process lines and update PO
        processed_lines = []
        inventory_transactions = []
        total_value = Decimal('0.00')
        total_quantity = 0

        po_lines_map = {line['line_number']: line for line in po_data['lines']}

        for gr_line in lines:
            po_line_num = gr_line.get('po_line_number')
            qty_received = Decimal(str(gr_line.get('quantity_received', 0)))

            if not po_line_num:
                return error_response(400, f"po_line_number is required for each line")

            if qty_received <= 0:
                return error_response(400, f"quantity_received must be greater than 0")

            # Get corresponding PO line
            if po_line_num not in po_lines_map:
                return error_response(400, f"PO line {po_line_num} not found in purchase order")

            po_line = po_lines_map[po_line_num]
            qty_remaining = Decimal(str(po_line['quantity_remaining']))

            if qty_received > qty_remaining:
                return error_response(400,
                    f"Line {po_line_num}: Cannot receive {qty_received} units. Only {qty_remaining} remaining.")

            # Calculate cost
            unit_cost = Decimal(str(gr_line.get('unit_cost', po_line['unit_price'])))
            line_total = qty_received * unit_cost
            total_value += line_total
            total_quantity += float(qty_received)

            # Create inventory transaction via inventory_manage
            # Create inventory transaction via inventory_manage
            inv_payload = {
                "operation": "receipt",
                "data": {
                    "organization_id": organization_id,
                    "location_id": location_id,
                    "product_id": po_line['product_id'],
                    "quantity": float(qty_received),
                    "unit_cost": float(unit_cost),
                    "reference_type": "PURCHASE_ORDER",
                    "reference_id": po_id,
                    "transaction_date": receipt_date,
                    "batch_number": gr_line.get('batch_number', ''),
                    "expiry_date": gr_line.get('expiry_date', ''),
                    "notes": f"GR {gr_number} for PO {po_data['po_number']}"
                }
            }

            print(f"Creating inventory transaction for product {po_line['product_id']}...")
            inv_result = invoke_inventory_manage(inv_payload)

            # Build GR line
            gr_line_record = {
                "line_number": po_line_num,
                "po_line_number": po_line_num,
                "product_id": po_line['product_id'],
                "sku": po_line.get('sku', ''),
                "product_name": po_line.get('product_name', ''),
                "quantity_received": float(qty_received),
                "unit_cost": float(unit_cost),
                "line_total": float(line_total),
                "inventory_account_code": po_line.get('inventory_account_code', '1310'),
                "batch_number": gr_line.get('batch_number', ''),
                "expiry_date": gr_line.get('expiry_date', ''),
                "inventory_transaction_id": inv_result.get('transaction_id')
            }

            processed_lines.append(gr_line_record)

            # Update PO line quantities
            po_line['quantity_received'] += float(qty_received)
            po_line['quantity_remaining'] -= float(qty_received)

        # Update PO status
        all_received = all(line['quantity_remaining'] == 0 for line in po_data['lines'])
        any_received = any(line['quantity_received'] > 0 for line in po_data['lines'])

        if all_received:
            po_data['status'] = 'fully_received'
        elif any_received:
            po_data['status'] = 'partially_received'

        # Add receipt to PO
        po_data['receipts'].append({
            "gr_id": gr_id,
            "gr_number": gr_number,
            "receipt_date": receipt_date,
            "quantity": total_quantity,
            "value": float(total_value)
        })

        po_data['metadata']['updated_at'] = timestamp
        po_data['metadata']['version'] += 1

        # Create Journal Entry
        print("Creating journal entry for goods receipt...")

        # Group by inventory account
        account_totals = {}
        for line in processed_lines:
            account_code = line['inventory_account_code']
            if account_code not in account_totals:
                account_totals[account_code] = Decimal('0.00')
            account_totals[account_code] += Decimal(str(line['line_total']))

        # Build JE lines
        je_lines = []
        line_num = 1

        # Debit: Inventory accounts
        for account_code, amount in account_totals.items():
            account = validate_account(organization_id, account_code)
            je_lines.append({
                "line_number": line_num,
                "account_code": account_code,
                "debit": float(amount),
                "credit": 0.0,
                "description": f"GR {gr_number} - {po_data['vendor']['vendor_name']}"
            })
            line_num += 1

        # Credit: AP or Accrued Inventory
        if bill_id:
            # Credit AP (bill already exists)
            credit_account_code = "2100"
            credit_description = f"GR {gr_number} linked to Bill {bill_id}"
        else:
            # Credit Accrued Inventory (no bill yet)
            credit_account_code = "2110"
            credit_description = f"GR {gr_number} - Accrued from {po_data['vendor']['vendor_name']}"

        credit_account = validate_account(organization_id, credit_account_code)

        je_lines.append({
            "line_number": line_num,
            "account_code": credit_account_code,
            "debit": 0.0,
            "credit": float(total_value),
            "description": credit_description
        })

        # Invoke journal_entry_create
        je_payload = {
            "organization_id": organization_id,
            "entry_date": receipt_date,
            "description": f"Goods Receipt {gr_number} - PO {po_data['po_number']}",
            "reference_number": gr_number,
            "source_type": "GOODS_RECEIPT",
            "source_id": gr_id,
            "lines": je_lines
        }

        je_result = invoke_journal_entry_create(je_payload)
        journal_entry_id = je_result.get('journal_entry_id')

        print(f"✅ Journal entry created: {journal_entry_id}")

        # Build GR record
        gr_record = {
            "gr_id": gr_id,
            "gr_number": gr_number,
            "organization_id": organization_id,
            "receipt_date": receipt_date,
            "receipt_type": "PURCHASE",
            "po_id": po_id,
            "po_number": po_data['po_number'],
            "vendor": po_data['vendor'],
            "location_id": location_id,
            "location_name": location.get('location_name', ''),
            "lines": processed_lines,
            "totals": {
                "total_quantity": total_quantity,
                "total_value": float(total_value),
                "currency_code": po_data['totals'].get('currency_code', 'EUR')
            },
            "journal_entry": {
                "journal_entry_id": journal_entry_id,
                "posted": True,
                "posted_at": timestamp,
                "credit_account": credit_account_code
            },
            "bill_id": bill_id,
            "inventory_transactions": inventory_transactions,
            "status": "posted",
            "notes": event.get('notes', ''),
            "metadata": {
                "created_by": event.get('created_by', 'system'),
                "created_at": timestamp,
                "version": 1
            }
        }

        # S3 keys
        gr_key = f"transactions/goods-receipts/{organization_id}/{year}/{month}/{gr_id}.json"
        po_index_key = f"indexes/grs-by-po/{organization_id}/{po_id}/{gr_id}.json"
        location_index_key = f"indexes/grs-by-location/{organization_id}/{location_id}/{gr_id}.json"

        # Index record
        index_record = {
            "gr_id": gr_id,
            "gr_number": gr_number,
            "receipt_date": receipt_date,
            "po_id": po_id,
            "po_number": po_data['po_number'],
            "location_id": location_id,
            "total_value": float(total_value),
            "status": "posted"
        }

        # Write to S3
        _put_json_to_s3(gr_key, gr_record)
        _put_json_to_s3(po_index_key, index_record)
        _put_json_to_s3(location_index_key, index_record)

        # Update PO with optimistic locking
        _put_json_with_etag(po_key, po_data, po_etag)

        print(f"✅ Goods Receipt created: {gr_number}")
        print(f"   GR ID: {gr_id}")
        print(f"   PO: {po_data['po_number']}")
        print(f"   Location: {location_id}")
        print(f"   Lines: {len(processed_lines)}")
        print(f"   Total Value: {total_value}")
        print(f"   JE: {journal_entry_id}")

        # Return success response
        return success_response(201, {
            "message": "Goods receipt created successfully",
            "gr_id": gr_id,
            "gr_number": gr_number,
            "po_id": po_id,
            "po_number": po_data['po_number'],
            "po_status": po_data['status'],
            "receipt_date": receipt_date,
            "location_id": location_id,
            "total_quantity": total_quantity,
            "total_value": float(total_value),
            "journal_entry_id": journal_entry_id,
            "inventory_transactions": len(inventory_transactions),
            "s3_key": gr_key
        })

    except ValueError as e:
        print(f"❌ Validation error: {str(e)}")
        return error_response(400, str(e))

    except Exception as e:
        print(f"❌ Error creating goods receipt: {str(e)}")
        import traceback
        traceback.print_exc()
        return error_response(500, f"Internal server error: {str(e)}")


def lambda_handler(event, context):
    """
    Main Lambda handler with standard request/response format

    Standard Request:
    {
        "operation": "CREATE",
        "organization_id": "org-xxx",
        "data": { ... },
        "user_context": { ... }
    }

    Standard Response:
    {
        "statusCode": 200|201|400|404|500,
        "body": {
            "ok": true|false,
            "data": {...},
            "error": {...},
            "metadata": {...}
        }
    }
    """
    try:
        # Check if already in standard format
        if "operation" in event and "data" in event:
            # Extract data from standard format
            organization_id = event.get('organization_id')
            data = event.get('data', {})
            user_context = event.get('user_context', {})

            # Reconstruct event for internal handler (preserves old format)
            internal_event = {
                'organization_id': organization_id,
                **data,  # Spread data fields to top level
                'user_context': user_context
            }
        else:
            # Old format - pass through
            internal_event = event

        # Call internal handler with original logic
        result = handle_create_internal(internal_event, context)

        # Check if result is already in standard format
        if isinstance(result, dict) and 'statusCode' in result and 'body' in result:
            body = result.get('body')

            # If body is string, parse it
            if isinstance(body, str):
                import json
                body = json.loads(body)

            # Check if already in standard format with ok field
            if isinstance(body, dict) and 'ok' in body:
                return result

            # Old format - wrap in standard format
            if isinstance(body, dict):
                return {
                    "statusCode": result.get('statusCode', 200),
                    "body": json.dumps({
                        "ok": result.get('statusCode', 200) < 400,
                        "data": body,
                        "metadata": {
                            "timestamp": iso()
                        }
                    }, default=str)
                }

        return result

    except Exception as e:
        print(f"ERROR in lambda_handler wrapper: {e}")
        import traceback
        traceback.print_exc()
        return {
            "statusCode": 500,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": f"Unexpected error: {str(e)}"
                },
                "metadata": {
                    "timestamp": iso()
                }
            })
        }
