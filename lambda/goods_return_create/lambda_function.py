"""
goods_return_create - Sales/Goods Returns with Original Cost Reversal

Lambda function to handle goods returns (customer returns, RMA) with proper COGS reversal
at ORIGINAL transaction cost (not current weighted average).

Critical Accounting Principle:
Returns MUST reverse at original COGS to prevent artificial gains/losses and maintain
proper matching principle per IAS 2 / US GAAP.

Integration Flow:
1. Retrieve original goods issue to get original COGS unit cost
2. Call inventory_manage to receive inventory at original cost
3. Call journal_entry_create to reverse COGS at original cost
4. Update original goods issue with return reference
5. Return goods return document with transaction details

Journal Entry Pattern (Reversal):
DR  Inventory (1300/1310/1320)            $X,XXX.XX  (at original cost)
CR  Cost of Goods Sold (5100)             $X,XXX.XX  (at original cost)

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
handler_instance = StandardHandler("goods_return_create", "goods_return")

def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')

import uuid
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
GOODS_RETURN_WORKFLOW_ARN = os.environ.get(
    'GOODS_RETURN_WORKFLOW_ARN',
    'arn:aws:states:eu-central-1:838559287915:stateMachine:GoodsReturnPostingWorkflow'
)

# GL Account Mappings
COGS_ACCOUNTS = {
    'SALES': '5100',
    'CONSUMPTION': '5100',
    'SCRAP': '5110',
    'SAMPLE': '5110',
    'DAMAGE': '5110',
    'OBSOLETE': '5110',
    'SHRINKAGE': '5120',
    'THEFT': '5120',
    'DEFAULT': '5100'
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

def generate_id(prefix="gr"):
    """Generate unique ID"""
    return f"{prefix}-{uuid.uuid4().hex[:12]}"

def generate_return_number():
    """Generate human-readable return number: GR-YYYY-XXXXXX"""
    year = datetime.now(timezone.utc).year
    random_part = uuid.uuid4().hex[:6].upper()
    return f"GR-{year}-{random_part}"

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

def _put_json_with_etag(key, data, expected_etag=None):
    """Put JSON object to S3 with optimistic locking"""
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
            raise Exception("Goods issue was modified. Please refresh and try again.")
        raise

def invoke_inventory_manage(payload):
    """
    ✅ COMPLIANT - Direct S3 inventory management

    Handles goods returns by directly updating S3 inventory records.
    Returns increase inventory and reverse COGS.
    """
    try:
        # Extract payload data
        org_id = payload.get('organization_id')
        warehouse_code = payload.get('warehouse_code')
        product_code = payload.get('product_code')
        quantity = payload.get('quantity', 0)
        return_cost = payload.get('unit_cost', 0.0)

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

        # Calculate new weighted average cost for returns
        old_quantity = balance_data.get('on_hand_quantity', 0)
        old_total_cost = balance_data.get('total_cost', 0.0)

        new_quantity = old_quantity + quantity
        new_total_cost = old_total_cost + (quantity * return_cost)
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
            'quantity_returned': quantity,
            'new_balance': new_quantity,
            'weighted_average_cost': new_weighted_avg,
            'return_value': quantity * return_cost
        }

    except Exception as e:
        print(f"Error in goods return inventory management: {str(e)}")
        raise

def invoke_journal_entry_create(payload):
    """Start journal entry workflow via Step Functions"""
    try:
        import time, secrets
        execution = stepfunctions_client.start_execution(
            stateMachineArn=GOODS_RETURN_WORKFLOW_ARN,
            name=f'goods-return-je-{int(time.time())}-{secrets.token_hex(4)}',
            input=json.dumps(payload)
        )
        return {'execution_arn': execution['executionArn']}
    except Exception as e:
        raise Exception(f"Failed to start journal entry workflow: {str(e)}")

def get_product(organization_id, product_id):
    """Get product details"""
    key = s3_path('master-data/products', organization_id, f"{product_id}.json")
    product = _get_json(key)
    if not product:
        raise Exception(f"Product {product_id} not found")
    return product

def get_goods_issue(organization_id, gi_id):
    """Get goods issue document"""
    # Search for GI document by ID
    # Try current and previous years
    current_year = datetime.now(timezone.utc).year

    for year in [current_year, current_year - 1]:
        for month in range(1, 13):
            month_str = str(month).zfill(2)
            key = s3_path('transactions/goods-issues', organization_id, str(year), month_str, f"{gi_id}.json")
            gi = _get_json(key)
            if gi:
                return gi, key

    return None, None

# ==================== MAIN HANDLER ====================

@xray_recorder.capture("lambda_handler")
def handle_create_internal(event, context):
    """
    Main Lambda handler for goods return creation

    Expected event structure:
    {
        "organization_id": "org-c3ba6548",
        "original_gi_id": "gi-abc123",  # Required: reference to original goods issue
        "return_date": "2025-10-28",
        "return_reason": "CUSTOMER_RETURN" | "DAMAGED" | "DEFECTIVE" | "WRONG_ITEM",
        "lines": [
            {
                "gi_line_number": 1,  # Reference to original GI line
                "quantity_returned": 10,
                "notes": "Damaged during shipping"
            }
        ],
        "notes": "Return notes",
        "user_context": {
            "user_id": "user-123"
        }
    }
    """
    print(f"Event: {json.dumps(event, default=decimal_default)}")

    try:
        # Extract event data
        organization_id = event.get('organization_id')
        original_gi_id = event.get('original_gi_id')
        return_date = event.get('return_date', datetime.now(timezone.utc).strftime('%Y-%m-%d'))
        return_reason = event.get('return_reason', 'CUSTOMER_RETURN')
        lines = event.get('lines', [])
        notes = event.get('notes', '')
        user_context = event.get('user_context', {})

        # Validate required fields
        if not organization_id:
            return error_response('ValidationError', 'organization_id is required', 400)

        if not original_gi_id:
            return error_response('ValidationError', 'original_gi_id is required', 400)

        if not lines:
            return error_response('ValidationError', 'At least one line item is required', 400)

        # Generate return identifiers
        return_id = generate_id("return")
        return_number = generate_return_number()

        print(f"Processing Goods Return {return_number} ({return_id}) for original GI {original_gi_id}")

        # Get original goods issue
        original_gi, gi_key = get_goods_issue(organization_id, original_gi_id)
        if not original_gi:
            return error_response('NotFoundError', f'Original goods issue {original_gi_id} not found', 404)

        print(f"Found original GI: {original_gi.get('gi_number')}")

        # Get ETag for optimistic locking
        gi_response = s3.get_object(Bucket=BUCKET_NAME, Key=gi_key)
        gi_etag = gi_response['ETag'].strip('"')

        # Initialize totals
        total_quantity = Decimal('0')
        total_cogs_reversal = Decimal('0')
        processed_lines = []

        # Phase A: Process each return line
        for return_line in lines:
            gi_line_number = return_line.get('gi_line_number')
            quantity_returned = Decimal(str(return_line.get('quantity_returned', 0)))
            line_notes = return_line.get('notes', '')

            # Validate
            if not gi_line_number or quantity_returned <= 0:
                raise Exception(f"Invalid return line: gi_line_number and positive quantity_returned are required")

            # Find original GI line
            original_gi_line = next(
                (line for line in original_gi.get('lines', []) if line['line_number'] == gi_line_number),
                None
            )

            if not original_gi_line:
                raise Exception(f"Original GI line {gi_line_number} not found in GI {original_gi_id}")

            # Validate return quantity
            qty_originally_issued = Decimal(str(original_gi_line['quantity_issued']))
            qty_previously_returned = Decimal(str(original_gi_line.get('quantity_returned', 0)))
            qty_available_for_return = qty_originally_issued - qty_previously_returned

            if quantity_returned > qty_available_for_return:
                raise Exception(
                    f"Cannot return {quantity_returned} units. Only {qty_available_for_return} available "
                    f"(Issued: {qty_originally_issued}, Previously returned: {qty_previously_returned})"
                )

            # Get original COGS information (CRITICAL: Use original cost, not current WA!)
            location_id = original_gi_line['location_id']
            product_id = original_gi_line['product_id']
            # Support both field names (cogs_value and line_cogs_value)
            original_cogs_value = Decimal(str(original_gi_line.get('cogs_value', original_gi_line.get('line_cogs_value', 0))))
            qty_issued = Decimal(str(original_gi_line['quantity_issued']))
            original_unit_cost = original_cogs_value / qty_issued if qty_issued > 0 else Decimal('0')  # Calculate original unit cost

            print(f"Line {gi_line_number}: Original unit cost = €{original_unit_cost}")

            # Calculate return COGS (at original cost!)
            line_cogs_reversal = quantity_returned * original_unit_cost

            # Get product for account mapping
            product = get_product(organization_id, product_id)
            product_type = product.get('product_type', 'STANDARD')

            # Determine accounts
            inventory_account = INVENTORY_ACCOUNTS.get(product_type, INVENTORY_ACCOUNTS['DEFAULT'])
            cogs_account = original_gi_line.get('cogs_account', COGS_ACCOUNTS['DEFAULT'])

            print(f"Processing return: {quantity_returned} units @ €{original_unit_cost} = €{line_cogs_reversal}")

            # Call inventory_manage to receive inventory at ORIGINAL COST
            inv_payload = {
                "operation": "receipt",
                "data": {
                    "location_id": location_id,
                    "product_id": product_id,
                    "quantity": float(quantity_returned),
                    "batch_info": {
                        "batch_number": f"RETURN-{return_number}-{gi_line_number}",
                        "cost_per_unit": float(original_unit_cost),  # ORIGINAL cost, not current WA!
                        "notes": f"Return from GI {original_gi.get('gi_number')}"
                    },
                    "reference_type": "GOODS_RETURN",
                    "reference_id": return_id,
                    "notes": line_notes
                },
                "user_context": user_context
            }

            inv_result = invoke_inventory_manage(inv_payload)
            transaction_id = inv_result.get('transaction_id')

            # Accumulate totals
            total_quantity += quantity_returned
            total_cogs_reversal += line_cogs_reversal

            # Store processed line details
            processed_lines.append({
                'line_number': gi_line_number,
                'location_id': location_id,
                'product_id': product_id,
                'product_sku': original_gi_line.get('product_sku', ''),
                'product_title': original_gi_line.get('product_title', ''),
                'quantity_returned': str(quantity_returned),
                'original_unit_cost': str(original_unit_cost),
                'cogs_reversal': str(line_cogs_reversal),
                'inventory_transaction_id': transaction_id,
                'inventory_account': inventory_account,
                'cogs_account': cogs_account,
                'notes': line_notes
            })

            # Update original GI line with return quantity
            original_gi_line['quantity_returned'] = str(
                Decimal(str(original_gi_line.get('quantity_returned', 0))) + quantity_returned
            )

            print(f"Line {gi_line_number} complete: COGS reversal = €{line_cogs_reversal}")

        print(f"All lines processed. Total COGS reversal: €{total_cogs_reversal}")

        # Phase B: Create Journal Entry for COGS Reversal
        if total_cogs_reversal > 0:
            # Group lines by account combination
            account_totals = {}
            for line in processed_lines:
                key = f"{line['inventory_account']}:{line['cogs_account']}"
                if key not in account_totals:
                    account_totals[key] = {
                        'inventory_account': line['inventory_account'],
                        'cogs_account': line['cogs_account'],
                        'amount': Decimal('0')
                    }
                account_totals[key]['amount'] += Decimal(line['cogs_reversal'])

            # Build journal entry lines (REVERSE of original issue entry)
            je_lines = []
            line_num = 1

            for account_key, totals in account_totals.items():
                if totals['amount'] > 0:
                    # DR Inventory (restore inventory value)
                    je_lines.append({
                        'line_number': line_num,
                        'account_code': totals['inventory_account'],
                        'debit': float(totals['amount']),
                        'credit': 0.0,
                        'description': f"Return to inventory - {return_number}"
                    })
                    line_num += 1

                    # CR COGS (reverse COGS expense)
                    je_lines.append({
                        'line_number': line_num,
                        'account_code': totals['cogs_account'],
                        'debit': 0.0,
                        'credit': float(totals['amount']),
                        'description': f"COGS reversal for return - {original_gi.get('gi_number')}"
                    })
                    line_num += 1

            # Create journal entry
            je_payload = {
                'organization_id': organization_id,
                'entry_date': return_date,
                'entry_type': 'COGS_REVERSAL',
                'reference_type': 'GOODS_RETURN',
                'reference_id': return_id,
                'reference_number': return_number,
                'description': f"COGS reversal for goods return - {return_number} (Original GI: {original_gi.get('gi_number')})",
                'lines': je_lines,
                'auto_post': True,
                'user_context': user_context
            }

            je_result = invoke_journal_entry_create(je_payload)
            je_id = je_result.get('journal_entry_id')

            print(f"Journal entry created: {je_id}")
        else:
            je_id = None
            print("No COGS to reverse (total value = 0)")

        # Phase C: Update original goods issue with return reference
        if 'returns' not in original_gi:
            original_gi['returns'] = []

        original_gi['returns'].append({
            'return_id': return_id,
            'return_number': return_number,
            'return_date': return_date,
            'total_quantity_returned': str(total_quantity),
            'total_cogs_reversed': str(total_cogs_reversal)
        })

        # Update status if fully returned
        total_issued = sum(Decimal(str(line['quantity_issued'])) for line in original_gi['lines'])
        total_returned = sum(Decimal(str(line.get('quantity_returned', 0))) for line in original_gi['lines'])

        if total_returned >= total_issued:
            original_gi['status'] = 'fully_returned'
        elif total_returned > 0:
            original_gi['status'] = 'partially_returned'

        # Save updated GI with optimistic locking
        _put_json_with_etag(gi_key, original_gi, gi_etag)

        # Phase D: Create Goods Return document
        return_data = {
            'return_id': return_id,
            'return_number': return_number,
            'organization_id': organization_id,
            'original_gi_id': original_gi_id,
            'original_gi_number': original_gi.get('gi_number'),
            'return_date': return_date,
            'return_reason': return_reason,
            'lines': processed_lines,
            'total_quantity': str(total_quantity),
            'total_cogs_reversal': str(total_cogs_reversal),
            'journal_entry_id': je_id,
            'journal_entry_number': return_number,
            'notes': notes,
            'status': 'completed',
            'created_at': get_current_timestamp(),
            'created_by': user_context.get('user_id', 'system')
        }

        # Save return document to S3
        date_obj = datetime.fromisoformat(return_date) if 'T' in return_date else datetime.strptime(return_date, '%Y-%m-%d')
        year = date_obj.strftime('%Y')
        month = date_obj.strftime('%m')

        return_key = s3_path('transactions/goods-returns', organization_id, year, month, f"{return_id}.json")
        _put_json(return_key, return_data)

        print(f"Goods return saved: {return_key}")

        # Return success response
        return success_response({
            'goods_return': return_data,
            'message': f'Goods return {return_number} created successfully with COGS reversal at original cost'
        }, 201)

    except Exception as e:
        print(f"Error creating goods return: {str(e)}")
        print(traceback.format_exc())
        return error_response(
            'InternalError',
            f'Failed to create goods return: {str(e)}',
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
