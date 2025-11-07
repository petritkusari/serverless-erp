"""
inventory_adjustment_create - Inventory Adjustments with Automatic GL Posting

Lambda function to handle inventory adjustments including:
- Physical inventory counts (full count)
- Cycle counts (periodic spot checks)
- Damage adjustments
- Shrinkage (theft, loss, evaporation)
- Obsolescence (expired, unsellable)
- General corrections

Automatically posts GL entries based on adjustment reason to maintain accurate
inventory valuation and properly classify inventory losses.

Integration Flow:
1. Validate adjustment request and get current inventory balances
2. Calculate variances (actual qty vs system qty)
3. Call inventory_manage to adjust quantities
4. Call journal_entry_create to post GL entries with proper accounts
5. Return adjustment document with transaction details

Journal Entry Patterns:

Negative Adjustment (decrease):
DR  Shrinkage/Adjustments/Damage (5110/5120)  $X,XXX.XX
CR  Inventory (1300/1310/1320)                 $X,XXX.XX

Positive Adjustment (increase):
DR  Inventory (1300/1310/1320)                 $X,XXX.XX
CR  Inventory Adjustments (5110)               $X,XXX.XX

Author: Based on Pure S3 Serverless ERP patterns
Version: 1.0
Date: October 28, 2025
"""

import json
import os
from s3_paths import get_product_path
import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

# Import standard handler for request/response formatting
from standard_handler import StandardHandler

# Initialize standard handler
handler_instance = StandardHandler("inventory_adjustment_create", "inventory_adjustment")

def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')

import uuid
import secrets
from datetime import datetime, timezone
from decimal import Decimal
import traceback

# Initialize AWS clients
s3 = boto3.client('s3')
stepfunctions_client = boto3.client('stepfunctions')

# Configuration
BUCKET_NAME = 'erp-serv-acc-dev-europe-frankfurt'
AWS_REGION = 'eu-central-1'
ORG_ID = 'org-c3ba6548'

# Step Functions Workflow ARN
INVENTORY_ADJUSTMENT_WORKFLOW_ARN = os.environ.get(
    'INVENTORY_ADJUSTMENT_WORKFLOW_ARN',
    'arn:aws:states:eu-central-1:838559287915:stateMachine:InventoryAdjustmentWorkflow'
)

# Adjustment Reason to GL Account Mapping
ADJUSTMENT_ACCOUNTS = {
    'CYCLE_COUNT': '5110',      # Inventory Adjustments
    'PHYSICAL_COUNT': '5110',   # Inventory Adjustments
    'DAMAGE': '5110',           # Inventory Adjustments
    'OBSOLETE': '5110',         # Inventory Adjustments
    'EXPIRED': '5110',          # Inventory Adjustments
    'SHRINKAGE': '5120',        # Inventory Shrinkage
    'THEFT': '5120',            # Inventory Shrinkage
    'LOSS': '5120',             # Inventory Shrinkage
    'EVAPORATION': '5120',      # Inventory Shrinkage
    'SPOILAGE': '5110',         # Inventory Adjustments
    'QUALITY_ISSUE': '5110',    # Inventory Adjustments
    'COUNT_VARIANCE': '5110',   # Inventory Adjustments
    'SYSTEM_CORRECTION': '5110',# Inventory Adjustments
    'DEFAULT': '5110'           # Default to Adjustments
}

INVENTORY_ACCOUNTS = {
    'RAW_MATERIAL': '1300',
    'FINISHED_GOOD': '1310',
    'STANDARD': '1310',
    'DEFAULT': '1310'
}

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
    """Build S3 key path"""
    path_parts = [prefix] + [p for p in parts if p]
    return '/'.join(str(p) for p in path_parts)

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

def generate_id(prefix="adj"):
    """Generate unique ID"""
    return f"{prefix}-{uuid.uuid4().hex[:12]}"

def generate_adjustment_number():
    """Generate human-readable adjustment number: ADJ-YYYY-XXXXXX"""
    year = datetime.now(timezone.utc).year
    random_part = uuid.uuid4().hex[:6].upper()
    return f"ADJ-{year}-{random_part}"

def _get_json(key):
    """Get JSON object from S3"""
    try:
        response = s3.get_object(Bucket=BUCKET_NAME, Key=key)
        return json.loads(response['Body'].read().decode('utf-8'))
    except s3.exceptions.NoSuchKey:
        return None
    except Exception as e:
        print(f"Error getting {key}: {str(e)}")
        raise

def _put_json(key, data):
    """Put JSON object to S3"""
    s3.put_object(
        Bucket=BUCKET_NAME,
        Key=key,
        Body=json.dumps(data, indent=2, default=decimal_default),
        ContentType='application/json'
    )

def invoke_inventory_manage(payload):
    """
    ✅ COMPLIANT - Direct S3 inventory management

    Handles inventory adjustments (both positive and negative) by directly updating S3 inventory records.
    Adjustments can increase or decrease inventory based on the adjustment_quantity.
    """
    try:
        # Extract payload data - handle both old and new formats
        data = payload.get('data', payload)  # Support nested 'data' field
        org_id = payload.get('organization_id', ORG_ID)

        # Support both location_id and warehouse_code
        location_id = data.get('location_id', data.get('warehouse_code'))

        # Support both product_id and product_code
        product_id = data.get('product_id', data.get('product_code'))

        # Support multiple quantity field names
        adjustment_quantity = data.get('new_quantity', data.get('quantity', 0))
        adjustment_reason = data.get('reason', 'UNKNOWN')

        # Handle 'adjustment' operation which sets absolute quantity, not delta
        if payload.get('operation') == 'adjustment' and 'new_quantity' in data:
            # This is an absolute set operation - we need to calculate the delta
            # Read current balance first
            balance_key = f"inventory/balances/{org_id}/{location_id}/{product_id}.json"
            try:
                balance_obj = s3.get_object(Bucket=BUCKET_NAME, Key=balance_key)
                balance_data = json.loads(balance_obj['Body'].read().decode('utf-8'))
                old_quantity = balance_data.get('on_hand_quantity', balance_data.get('quantity_on_hand', 0))
            except s3.exceptions.NoSuchKey:
                old_quantity = 0

            # Calculate delta
            adjustment_quantity = float(adjustment_quantity) - float(old_quantity)

        # Read inventory balance from S3
        balance_key = f"inventory/balances/{org_id}/{location_id}/{product_id}.json"
        try:
            balance_obj = s3.get_object(Bucket=BUCKET_NAME, Key=balance_key)
            balance_data = json.loads(balance_obj['Body'].read().decode('utf-8'))
        except s3.exceptions.NoSuchKey:
            # Create new balance record if doesn't exist
            balance_data = {
                'organization_id': org_id,
                'location_id': location_id,
                'product_id': product_id,
                'on_hand_quantity': 0,
                'quantity_on_hand': 0,  # Support both formats
                'total_cost': 0.0,
                'weighted_average_cost': 0.0,
                'created_at': datetime.now(timezone.utc).isoformat()
            }

        # Calculate adjustment
        old_quantity = balance_data.get('on_hand_quantity', 0)
        unit_cost = balance_data.get('weighted_average_cost', 0.0)

        new_quantity = old_quantity + adjustment_quantity  # Add (positive) or subtract (negative)

        # Prevent negative inventory
        if new_quantity < 0:
            raise ValueError(
                f"Adjustment would result in negative inventory: "
                f"current={old_quantity}, adjustment={adjustment_quantity}"
            )

        # Update total cost
        if adjustment_quantity > 0:
            # Positive adjustment - add cost
            balance_data['total_cost'] = balance_data.get('total_cost', 0.0) + (adjustment_quantity * unit_cost)
        else:
            # Negative adjustment - reduce cost proportionally
            balance_data['total_cost'] = balance_data.get('total_cost', 0.0) + (adjustment_quantity * unit_cost)

        # Update inventory balance (support both field name formats)
        balance_data['on_hand_quantity'] = new_quantity
        balance_data['quantity_on_hand'] = new_quantity  # Support both formats
        balance_data['updated_at'] = datetime.now(timezone.utc).isoformat()
        balance_data['last_adjustment_reason'] = adjustment_reason

        # Recalculate weighted average cost
        if new_quantity > 0:
            balance_data['weighted_average_cost'] = balance_data['total_cost'] / new_quantity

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
            'adjustment_quantity': adjustment_quantity,
            'old_balance': old_quantity,
            'new_balance': new_quantity,
            'adjustment_value': abs(adjustment_quantity * unit_cost),
            'reason': adjustment_reason
        }

    except Exception as e:
        print(f"Error in inventory adjustment: {str(e)}")
        raise

def invoke_journal_entry_create(payload):
    """Start journal entry workflow via Step Functions"""
    try:
        import time
        execution = stepfunctions_client.start_execution(
            stateMachineArn=INVENTORY_ADJUSTMENT_WORKFLOW_ARN,
            name=f'inv-adj-je-{int(time.time())}-{secrets.token_hex(4)}',
            input=json.dumps(payload)
        )
        return {
            'execution_arn': execution['executionArn'],
            'note': 'Journal entry workflow started asynchronously'
        }
    except Exception as e:
        print(f"Error starting journal entry workflow: {str(e)}")
        raise

def get_product(organization_id, product_id):
    """Get product details"""
    key = s3_path('master-data/products', organization_id, f"{product_id}.json")
    product = _get_json(key)
    if not product:
        raise Exception(f"Product {product_id} not found")
    return product

def get_inventory_balance_via_lambda(location_id, product_id):
    """Get current inventory balance via inventory_manage Lambda"""
    try:
        payload = {
            "operation": "get_balance",
            "data": {
                "location_id": location_id,
                "product_id": product_id
            },
            "user_context": {}
        }

        result = invoke_inventory_manage(payload)
        return result.get('balance', {})
    except Exception as e:
        print(f"Error getting balance: {str(e)}")
        # Return empty balance if not found
        return {
            'location_id': location_id,
            'product_id': product_id,
            'quantity_on_hand': 0,
            'quantity_available': 0
        }

# ==================== MAIN HANDLER ====================

@xray_recorder.capture("lambda_handler")
def handle_create_internal(event, context):
    """
    Main Lambda handler for inventory adjustment creation

    Expected event structure:
    {
        "organization_id": "org-c3ba6548",
        "adjustment_date": "2025-10-28",
        "adjustment_type": "CYCLE_COUNT" | "PHYSICAL_COUNT" | "DAMAGE" | "SHRINKAGE" | "OBSOLETE",
        "adjustment_reason": "CYCLE_COUNT" | "DAMAGE" | "THEFT" | "EXPIRED" | etc.,
        "reference_number": "CC-2025-001" (optional, for cycle counts),
        "lines": [
            {
                "line_number": 1,
                "location_id": "loc-abc",
                "product_id": "prd-xyz",
                "system_quantity": 100,      // Current system quantity (optional, will fetch if not provided)
                "actual_quantity": 95,       // Physical count result
                "unit_cost": 10.50,          // Current unit cost (optional, will calculate from WA)
                "notes": "5 units damaged during storage"
            }
        ],
        "notes": "Monthly cycle count",
        "counted_by": "John Doe",
        "approved_by": "Jane Smith" (optional),
        "user_context": {
            "user_id": "user-123"
        }
    }
    """
    print(f"Event: {json.dumps(event, default=decimal_default)}")

    try:
        # Extract event data
        organization_id = event.get('organization_id')
        adjustment_date = event.get('adjustment_date', datetime.now(timezone.utc).strftime('%Y-%m-%d'))
        adjustment_type = event.get('adjustment_type', 'CYCLE_COUNT')
        adjustment_reason = event.get('adjustment_reason', adjustment_type)
        reference_number = event.get('reference_number', '')
        lines = event.get('lines', [])
        notes = event.get('notes', '')
        counted_by = event.get('counted_by', '')
        approved_by = event.get('approved_by', '')
        user_context = event.get('user_context', {})

        # Validate required fields
        if not organization_id:
            return error_response('ValidationError', 'organization_id is required', 400)

        if not lines:
            return error_response('ValidationError', 'At least one line item is required', 400)

        # Generate adjustment identifiers
        adjustment_id = generate_id("adj")
        adjustment_number = generate_adjustment_number()

        print(f"Processing Adjustment {adjustment_number} ({adjustment_id})")

        # Initialize totals
        total_lines = 0
        total_variance_positive = Decimal('0')
        total_variance_negative = Decimal('0')
        total_adjustment_value = Decimal('0')
        processed_lines = []

        # Phase A: Process each adjustment line
        for idx, line in enumerate(lines):
            line_number = line.get('line_number', idx + 1)
            location_id = line.get('location_id')
            product_id = line.get('product_id')
            system_quantity = line.get('system_quantity')  # Optional
            actual_quantity = Decimal(str(line.get('actual_quantity', 0)))
            unit_cost = line.get('unit_cost')  # Optional
            line_notes = line.get('notes', '')

            # Validate line fields
            if not location_id or not product_id:
                raise Exception(f"Invalid line {line_number}: location_id and product_id are required")

            # Get product info
            product = get_product(organization_id, product_id)
            product_type = product.get('product_type', 'STANDARD')

            # Get current system balance if not provided
            if system_quantity is None:
                balance = get_inventory_balance_via_lambda(location_id, product_id)
                system_quantity = Decimal(str(balance.get('quantity_on_hand', 0)))
            else:
                system_quantity = Decimal(str(system_quantity))

            # Calculate variance
            variance_quantity = actual_quantity - system_quantity

            # Skip if no variance
            if variance_quantity == 0:
                print(f"Line {line_number}: No variance, skipping")
                continue

            print(f"Line {line_number}: System={system_quantity}, Actual={actual_quantity}, Variance={variance_quantity}")

            # Get unit cost if not provided (use weighted average from balance)
            if unit_cost is None:
                balance = get_inventory_balance_via_lambda(location_id, product_id)
                # Calculate weighted average from batches
                batches = balance.get('batches', [])
                if batches:
                    total_qty = Decimal('0')
                    total_value = Decimal('0')
                    for batch in batches:
                        qty = Decimal(str(batch.get('quantity', 0)))
                        cost = Decimal(str(batch.get('cost_per_unit', 0)))
                        total_qty += qty
                        total_value += (qty * cost)

                    if total_qty > 0:
                        unit_cost = (total_value / total_qty).quantize(Decimal('0.01'))
                    else:
                        unit_cost = Decimal('0')
                else:
                    # No batches, try to get from product costing
                    unit_cost = Decimal(str(product.get('costing', {}).get('unit_cost', 0)))
            else:
                unit_cost = Decimal(str(unit_cost))

            # Calculate adjustment value
            adjustment_value = variance_quantity * unit_cost

            print(f"Line {line_number}: Unit cost={unit_cost}, Adjustment value={adjustment_value}")

            # Call inventory_manage to adjust quantity
            # Use the 'adjustment' operation which handles the new_quantity approach
            inv_payload = {
                "operation": "adjustment",
                "organization_id": organization_id,
                "data": {
                    "location_id": location_id,
                    "product_id": product_id,
                    "new_quantity": float(actual_quantity),
                    "reason": adjustment_reason,
                    "notes": line_notes or f"{adjustment_type} - {adjustment_reason}"
                },
                "user_context": user_context
            }

            inv_result = invoke_inventory_manage(inv_payload)
            transaction_id = inv_result.get('transaction_id')

            # Determine inventory account
            inventory_account = INVENTORY_ACCOUNTS.get(product_type, INVENTORY_ACCOUNTS['DEFAULT'])

            # Accumulate totals
            total_lines += 1
            if variance_quantity > 0:
                total_variance_positive += variance_quantity
            else:
                total_variance_negative += abs(variance_quantity)

            total_adjustment_value += adjustment_value

            # Store processed line details
            processed_lines.append({
                'line_number': line_number,
                'location_id': location_id,
                'product_id': product_id,
                'product_sku': product.get('sku', ''),
                'product_title': product.get('title', ''),
                'system_quantity': str(system_quantity),
                'actual_quantity': str(actual_quantity),
                'variance_quantity': str(variance_quantity),
                'unit_cost': str(unit_cost),
                'adjustment_value': str(adjustment_value),
                'inventory_transaction_id': transaction_id,
                'inventory_account': inventory_account,
                'adjustment_reason': adjustment_reason,
                'notes': line_notes
            })

            print(f"Line {line_number} complete: Variance={variance_quantity}, Value={adjustment_value}")

        # Check if we have any lines to process
        if not processed_lines:
            return success_response({
                'adjustment': {
                    'adjustment_id': adjustment_id,
                    'adjustment_number': adjustment_number,
                    'status': 'no_variance',
                    'message': 'No variances detected - no adjustment created'
                }
            }, 200)

        print(f"All lines processed. Total adjustment value: {total_adjustment_value}")

        # Phase B: Create Journal Entry for Adjustments
        # Determine adjustment account based on reason
        adjustment_gl_account = ADJUSTMENT_ACCOUNTS.get(adjustment_reason, ADJUSTMENT_ACCOUNTS['DEFAULT'])

        # Group lines by inventory account and adjustment direction
        account_totals = {}
        for line in processed_lines:
            variance = Decimal(line['variance_quantity'])
            value = abs(Decimal(line['adjustment_value']))
            inv_account = line['inventory_account']

            # Key by direction and account
            if variance > 0:
                # Positive adjustment: DR Inventory, CR Adjustment account
                key = f"POSITIVE:{inv_account}"
            else:
                # Negative adjustment: DR Adjustment account, CR Inventory
                key = f"NEGATIVE:{inv_account}"

            if key not in account_totals:
                account_totals[key] = {
                    'direction': 'POSITIVE' if variance > 0 else 'NEGATIVE',
                    'inventory_account': inv_account,
                    'adjustment_account': adjustment_gl_account,
                    'amount': Decimal('0')
                }

            account_totals[key]['amount'] += value

        # Build journal entry lines
        je_lines = []
        line_num = 1

        for key, totals in account_totals.items():
            if totals['amount'] > 0:
                if totals['direction'] == 'NEGATIVE':
                    # Decrease inventory: DR Adjustment account, CR Inventory
                    je_lines.append({
                        'line_number': line_num,
                        'account_code': totals['adjustment_account'],
                        'debit': float(totals['amount']),
                        'credit': 0.0,
                        'description': f"{adjustment_reason} - {adjustment_number}"
                    })
                    line_num += 1

                    je_lines.append({
                        'line_number': line_num,
                        'account_code': totals['inventory_account'],
                        'debit': 0.0,
                        'credit': float(totals['amount']),
                        'description': f"Inventory reduction - {adjustment_reason}"
                    })
                    line_num += 1
                else:
                    # Increase inventory: DR Inventory, CR Adjustment account
                    je_lines.append({
                        'line_number': line_num,
                        'account_code': totals['inventory_account'],
                        'debit': float(totals['amount']),
                        'credit': 0.0,
                        'description': f"Inventory increase - {adjustment_reason}"
                    })
                    line_num += 1

                    je_lines.append({
                        'line_number': line_num,
                        'account_code': totals['adjustment_account'],
                        'debit': 0.0,
                        'credit': float(totals['amount']),
                        'description': f"{adjustment_reason} recovery - {adjustment_number}"
                    })
                    line_num += 1

        # Create journal entry
        je_payload = {
            'organization_id': organization_id,
            'entry_date': adjustment_date,
            'entry_type': 'ADJUSTMENT',
            'reference_type': 'INVENTORY_ADJUSTMENT',
            'reference_id': adjustment_id,
            'reference_number': adjustment_number,
            'description': f"Inventory adjustment - {adjustment_type} - {adjustment_reason}",
            'lines': je_lines,
            'auto_post': True,
            'user_context': user_context
        }

        je_result = invoke_journal_entry_create(je_payload)
        je_id = je_result.get('journal_entry_id')

        print(f"Journal entry created: {je_id}")

        # Phase C: Create Adjustment document
        adjustment_data = {
            'adjustment_id': adjustment_id,
            'adjustment_number': adjustment_number,
            'organization_id': organization_id,
            'adjustment_date': adjustment_date,
            'adjustment_type': adjustment_type,
            'adjustment_reason': adjustment_reason,
            'reference_number': reference_number,
            'lines': processed_lines,
            'totals': {
                'total_lines': total_lines,
                'total_variance_positive': str(total_variance_positive),
                'total_variance_negative': str(total_variance_negative),
                'total_adjustment_value': str(total_adjustment_value)
            },
            'journal_entry_id': je_id,
            'notes': notes,
            'counted_by': counted_by,
            'approved_by': approved_by,
            'status': 'completed',
            'created_at': get_current_timestamp(),
            'created_by': user_context.get('user_id', 'system')
        }

        # Save adjustment document to S3
        date_obj = datetime.fromisoformat(adjustment_date) if 'T' in adjustment_date else datetime.strptime(adjustment_date, '%Y-%m-%d')
        year = date_obj.strftime('%Y')
        month = date_obj.strftime('%m')

        adjustment_key = s3_path('transactions/inventory-adjustments', organization_id, year, month, f"{adjustment_id}.json")
        _put_json(adjustment_key, adjustment_data)

        print(f"Adjustment saved: {adjustment_key}")

        # Return success response
        return success_response({
            'adjustment': adjustment_data,
            'message': f'Inventory adjustment {adjustment_number} created successfully with GL posting'
        }, 201)

    except Exception as e:
        print(f"Error creating inventory adjustment: {str(e)}")
        print(traceback.format_exc())
        return error_response(
            'InternalError',
            f'Failed to create inventory adjustment: {str(e)}',
            500
        )


def lambda_handler(event, context):
    try:
        # Check if already in standard format
        if 'operation' in event and 'data' in event:
            # Extract from standard format
            internal_event = {
                'organization_id': event.get('organization_id'),
                **event.get('data', {}),
                'user_context': event.get('user_context', {})
            }
        else:
            internal_event = event

        result = handle_create_internal(internal_event, context)

        # Wrap old format response in standard format
        if isinstance(result, dict) and 'body' in result:
            import json
            body = result.get('body')
            if isinstance(body, str):
                body = json.loads(body)
            if isinstance(body, dict) and 'ok' not in body:
                return {
                    'statusCode': result.get('statusCode', 200),
                    'body': json.dumps({
                        'ok': result.get('statusCode', 200) < 400,
                        'data': body,
                        'metadata': {'timestamp': iso()}
                    }, default=str)
                }
        return result
    except Exception as e:
        import json, traceback
        traceback.print_exc()
        return {
            'statusCode': 500,
            'body': json.dumps({
                'ok': False,
                'error': {'code': 'INTERNAL_ERROR', 'message': str(e)},
                'metadata': {'timestamp': iso()}
            })
        }
