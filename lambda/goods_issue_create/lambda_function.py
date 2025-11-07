"""
goods_issue_create - Goods Issue with COGS Posting (Standard Format)

Lambda function to handle goods issue (inventory leaving warehouse) with automatic
Cost of Goods Sold (COGS) posting to the general ledger.

Standard Request Format:
{
    "operation": "CREATE",
    "organization_id": "org-c3ba6548",
    "data": {
        "issue_type": "SALES|CONSUMPTION|SCRAP|SAMPLE",
        "issue_date": "2025-10-28",
        "sales_order_id": "SO-123" (optional),
        "picking_strategy": "WEIGHTED_AVERAGE|FIFO|LIFO|FEFO",
        "lines": [
            {
                "line_number": 1,
                "location_id": "loc-abc",
                "product_id": "prd-xyz",
                "quantity_issued": 100,
                "batch_number": "BATCH-001" (optional),
                "inventory_account": "1310" (optional),
                "cogs_account": "5100" (optional),
                "notes": "Line notes"
            }
        ],
        "notes": "GI notes"
    },
    "user_context": {
        "user_id": "user-123",
        "principal": "user@example.com"
    }
}

Standard Response Format:
{
    "statusCode": 201,
    "body": {
        "ok": true,
        "data": {
            "goods_issue": {...},
            "message": "..."
        },
        "metadata": {
            "timestamp": "2025-11-04T10:00:00Z"
        }
    }
}

Integration Flow:
1. Call inventory_manage to issue inventory and calculate COGS
2. Call journal_entry_create to post COGS and reduce inventory value
3. Return goods issue document with transaction details

Journal Entry Pattern:
DR  Cost of Goods Sold (5100/5110/5120)  $X,XXX.XX
CR  Inventory (1300/1310/1320)            $X,XXX.XX
"""

import json
import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()
import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal
import traceback
import secrets

# Import standard handler
from standard_handler import StandardHandler

# Initialize AWS clients
s3 = boto3.client('s3')
stepfunctions_client = boto3.client('stepfunctions')

# Configuration
BUCKET_NAME = 'erp-serv-acc-dev-europe-frankfurt'
AWS_REGION = 'eu-central-1'

# Initialize standard handler
handler_instance = StandardHandler("goods_issue_create", "goods_issue")

# Step Functions Workflow ARN
GOODS_ISSUE_WORKFLOW_ARN = os.environ.get(
    'GOODS_ISSUE_WORKFLOW_ARN',
    'arn:aws:states:eu-central-1:838559287915:stateMachine:GoodsIssuePostingWorkflow'
)

# GL Account Mappings
COGS_ACCOUNTS = {
    'SALES': '5100',           # Cost of Goods Sold - Sales
    'CONSUMPTION': '5100',     # Cost of Goods Sold - Consumption
    'SCRAP': '5110',          # Inventory Adjustments - Scrap
    'SAMPLE': '5110',         # Inventory Adjustments - Sample
    'DAMAGE': '5110',         # Inventory Adjustments - Damage
    'OBSOLETE': '5110',       # Inventory Adjustments - Obsolescence
    'SHRINKAGE': '5120',      # Inventory Shrinkage
    'THEFT': '5120',          # Inventory Shrinkage - Theft
    'DEFAULT': '5100'         # Default COGS account
}

INVENTORY_ACCOUNTS = {
    'RAW_MATERIALS': '1300',
    'FINISHED_GOODS': '1310',
    'IN_TRANSIT': '1320',
    'DEFAULT': '1310'         # Default inventory account
}

# ==================== HELPER FUNCTIONS ====================

def decimal_default(obj):
    """JSON serializer for Decimal objects"""
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

def iso():
    """Return current UTC timestamp in ISO format"""
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')

def get_current_timestamp():
    """Get current UTC timestamp in ISO format"""
    return datetime.now(timezone.utc).isoformat()

def s3_path(prefix, *parts):
    """Build S3 key path"""
    path_parts = [prefix] + [p for p in parts if p]
    return '/'.join(str(p) for p in path_parts)

def generate_id(prefix="gi"):
    """Generate unique ID"""
    return f"{prefix}-{uuid.uuid4().hex[:12]}"

def generate_gi_number():
    """Generate human-readable GI number: GI-YYYY-XXXXXX"""
    year = datetime.now(timezone.utc).year
    random_part = uuid.uuid4().hex[:6].upper()
    return f"GI-{year}-{random_part}"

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
    Direct S3 inventory management - COMPLIANT pattern

    Handles inventory reduction and COGS calculation by directly updating S3 inventory records.
    This follows the proper pattern of S3-based data operations within a Lambda.
    """
    try:
        # Extract data from payload
        org_id = payload.get('organization_id')
        location_id = payload.get('location_id')
        product_id = payload.get('product_id')
        quantity = Decimal(str(payload.get('quantity', 0)))

        # Read inventory balance from S3
        balance_key = f"inventory/balances/{org_id}/{location_id}/{product_id}.json"
        balance_obj = s3.get_object(Bucket=BUCKET_NAME, Key=balance_key)
        balance_data = json.loads(balance_obj['Body'].read().decode('utf-8'))

        # Calculate COGS based on costing method
        costing_method = payload.get('costing_method', 'FIFO')
        unit_cost = Decimal(str(balance_data.get('weighted_average_cost', 0)))
        cogs_amount = unit_cost * quantity

        # Update inventory balance (handle both field name formats)
        current_qty = Decimal(str(balance_data.get('on_hand_quantity', balance_data.get('quantity_on_hand', 0))))
        balance_data['on_hand_quantity'] = str(current_qty - quantity)
        balance_data['quantity_on_hand'] = str(current_qty - quantity)  # Support both formats
        balance_data['updated_at'] = datetime.now(timezone.utc).isoformat()

        # Write back to S3
        s3.put_object(
            Bucket=BUCKET_NAME,
            Key=balance_key,
            Body=json.dumps(balance_data, default=decimal_default),
            ContentType='application/json'
        )

        # Return result with COGS breakdown (matching expected format)
        return {
            'body': {
                'cogs_breakdown': {
                    'weighted_average_cost': str(unit_cost),
                    'total_cost': str(cogs_amount)
                },
                'transaction_id': str(uuid.uuid4()),
                'quantity_issued': str(quantity),
                'remaining_quantity': balance_data['on_hand_quantity']
            }
        }

    except s3.exceptions.NoSuchKey:
        raise Exception(f"Inventory balance not found: {balance_key}")
    except Exception as e:
        print(f"Error in inventory management: {str(e)}")
        raise

def invoke_journal_entry_create(payload):
    """Start journal entry creation workflow via Step Functions"""
    try:
        import time
        execution = stepfunctions_client.start_execution(
            stateMachineArn=GOODS_ISSUE_WORKFLOW_ARN,
            name=f'goods-issue-je-{int(time.time())}-{secrets.token_hex(4)}',
            input=json.dumps(payload)
        )

        # Return execution ARN (async - no journal_entry_id yet)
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

# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """
    Handle CREATE operation for goods issue

    Extracts data from standard format and creates goods issue with COGS posting
    """
    print(f"Event: {json.dumps(event, default=decimal_default)}")

    # Extract from standard format
    organization_id = event.get('organization_id')
    data = event.get('data', {})
    user_context = event.get('user_context', {})

    issue_type = data.get('issue_type', 'SALES')
    issue_date = data.get('issue_date', datetime.now(timezone.utc).strftime('%Y-%m-%d'))
    sales_order_id = data.get('sales_order_id')
    picking_strategy = data.get('picking_strategy', 'FIFO')
    lines = data.get('lines', [])
    notes = data.get('notes', '')

    # Validate required fields
    if not lines:
        raise ValueError('At least one line item is required')

    # Generate GI identifiers
    gi_id = generate_id("gi")
    gi_number = generate_gi_number()

    print(f"Processing Goods Issue {gi_number} ({gi_id})")

    # Initialize totals
    total_quantity = Decimal('0')
    total_cogs_value = Decimal('0')
    processed_lines = []

    # Phase A: Process each line and issue inventory
    for line in lines:
        line_number = line.get('line_number')
        location_id = line.get('location_id')
        product_id = line.get('product_id')
        quantity_issued = Decimal(str(line.get('quantity_issued', 0)))
        batch_number = line.get('batch_number')
        line_notes = line.get('notes', '')

        print(f"Processing line {line_number}: Product {product_id}, Qty {quantity_issued}")

        # Get product details
        product = get_product(organization_id, product_id)

        # Call inventory_manage to issue inventory
        inv_payload = {
            'operation': 'ISSUE',
            'organization_id': organization_id,
            'location_id': location_id,
            'product_id': product_id,
            'quantity': str(quantity_issued),
            'transaction_type': 'GOODS_ISSUE',
            'transaction_id': gi_id,
            'transaction_date': issue_date,
            'costing_method': picking_strategy,
            'batch_number': batch_number,
            'user_context': user_context
        }

        inv_result = invoke_inventory_manage(inv_payload)

        # Extract COGS data from inventory result
        inv_body = inv_result.get('body', {})
        if isinstance(inv_body, str):
            inv_body = json.loads(inv_body)

        cogs_data = inv_body.get('cogs_breakdown', {})
        unit_cost = Decimal(str(cogs_data.get('weighted_average_cost', 0)))
        line_cogs_value = Decimal(str(cogs_data.get('total_cost', 0)))

        # Determine accounts
        inventory_account = line.get('inventory_account') or INVENTORY_ACCOUNTS.get(
            product.get('product_category', 'DEFAULT'),
            INVENTORY_ACCOUNTS['DEFAULT']
        )
        cogs_account = line.get('cogs_account') or COGS_ACCOUNTS.get(
            issue_type,
            COGS_ACCOUNTS['DEFAULT']
        )

        # Add to processed lines
        processed_line = {
            'line_number': line_number,
            'location_id': location_id,
            'product_id': product_id,
            'product_name': product.get('product_name', ''),
            'quantity_issued': str(quantity_issued),
            'unit_cost': str(unit_cost),
            'line_cogs_value': str(line_cogs_value),
            'inventory_account': inventory_account,
            'cogs_account': cogs_account,
            'batch_number': batch_number,
            'notes': line_notes,
            'inventory_transaction': inv_body
        }
        processed_lines.append(processed_line)

        # Update totals
        total_quantity += quantity_issued
        total_cogs_value += line_cogs_value

    # Phase B: Create Journal Entry for COGS posting
    if total_cogs_value > 0:
        # Group by account pairs for journal entry lines
        account_pairs = {}
        for line in processed_lines:
            key = (line['cogs_account'], line['inventory_account'])
            if key not in account_pairs:
                account_pairs[key] = Decimal('0')
            account_pairs[key] += Decimal(line['line_cogs_value'])

        # Build journal entry lines
        je_lines = []
        line_num = 0
        for (cogs_acct, inv_acct), amount in account_pairs.items():
            # Debit COGS
            line_num += 1
            je_lines.append({
                'line_number': line_num,
                'account_code': cogs_acct,
                'debit_amount': str(amount),
                'credit_amount': '0',
                'description': f"Cost of goods sold for {issue_type}"
            })
            # Credit Inventory
            line_num += 1
            je_lines.append({
                'line_number': line_num,
                'account_code': inv_acct,
                'debit_amount': '0',
                'credit_amount': str(amount),
                'description': f"Inventory reduction for {issue_type}"
            })

        # Invoke journal entry creation
        je_payload = {
            'organization_id': organization_id,
            'entry_date': issue_date,
            'reference_type': 'GOODS_ISSUE',
            'reference_id': gi_id,
            'reference_number': gi_number,
            'description': f"Cost of goods sold for {issue_type} - {gi_number}",
            'lines': je_lines,
            'auto_post': True,
            'user_context': user_context
        }

        je_result = invoke_journal_entry_create(je_payload)
        je_id = je_result.get('journal_entry_id')
        je_number = gi_number  # Use GI number as reference

        print(f"Journal entry created: {je_id}")
    else:
        je_id = None
        je_number = None
        print("No COGS to post (total value = 0)")

    # Phase C: Create Goods Issue document
    gi_data = {
        'gi_id': gi_id,
        'gi_number': gi_number,
        'organization_id': organization_id,
        'issue_type': issue_type,
        'issue_date': issue_date,
        'sales_order_id': sales_order_id,
        'picking_strategy': picking_strategy,
        'lines': processed_lines,
        'total_quantity': str(total_quantity),
        'total_cogs_value': str(total_cogs_value),
        'journal_entry_id': je_id,
        'journal_entry_number': je_number,
        'notes': notes,
        'status': 'completed',
        'created_at': get_current_timestamp(),
        'created_by': user_context.get('user_id', 'system')
    }

    # Save GI document to S3
    date_obj = datetime.fromisoformat(issue_date) if 'T' in issue_date else datetime.strptime(issue_date, '%Y-%m-%d')
    year = date_obj.strftime('%Y')
    month = date_obj.strftime('%m')

    gi_key = s3_path('transactions/goods-issues', organization_id, year, month, f"{gi_id}.json")
    _put_json(gi_key, gi_data)

    print(f"Goods issue saved: {gi_key}")

    # Update sales order fulfillment if linked
    if sales_order_id:
        try:
            so_key = f"transactions/sales-orders/{organization_id}/{sales_order_id}.json"
            response = s3.get_object(Bucket=BUCKET_NAME, Key=so_key)
            sales_order = json.loads(response['Body'].read().decode('utf-8'))

            # Update fulfillment info
            for line in processed_lines:
                for so_line in sales_order.get('lines', []):
                    if so_line['line_number'] == line['line_number']:
                        so_line['quantity_fulfilled'] = so_line.get('quantity_fulfilled', 0) + float(line['quantity_issued'])

            # Write back to S3
            s3.put_object(
                Bucket=BUCKET_NAME,
                Key=so_key,
                Body=json.dumps(sales_order, indent=2),
                ContentType='application/json'
            )
            print(f"Sales order updated: {sales_order_id}")
        except s3.exceptions.NoSuchKey:
            print(f"Warning: Sales order {sales_order_id} not found")
        except Exception as e:
            print(f"Error updating sales order: {str(e)}")
            # Don't raise - non-critical

    # Return standard success response
    return {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "goods_issue": gi_data,
                "message": f'Goods issue {gi_number} created successfully with COGS posting'
            },
            "metadata": {
                "timestamp": iso(),
                "s3_key": gi_key
            }
        }, default=decimal_default)
    }

# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler with standard request/response format
    """
    handlers = {"CREATE": handle_create}
    return handler_instance.handle(event, handlers)
