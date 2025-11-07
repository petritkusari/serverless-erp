import json
import os
import uuid
import secrets
import datetime
from s3_paths import get_account_path
import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

# Import standard handler for request/response formatting
from standard_handler import StandardHandler

# Initialize standard handler
handler_instance = StandardHandler("bank_statement_import", "bank_statement")

def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')

import base64
import csv
import io
from decimal import Decimal
from botocore.exceptions import ClientError

# ---------- ENV ----------
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")

# ---------- CLIENTS ----------
s3_client = boto3.client("s3", region_name=REGION)

# ---------- CONSTANTS ----------
TRANSACTION_TYPE_CREDIT = 'CREDIT'
TRANSACTION_TYPE_DEBIT = 'DEBIT'
STATUS_UNMATCHED = 'UNMATCHED'
STATUS_MATCHED = 'MATCHED'
STATUS_REVIEWED = 'REVIEWED'


@xray_recorder.capture("lambda_handler")
def handle_create_internal(event, context):
    """
    Import bank statement from CSV/OFX/QBO file

    Supports:
    - CSV (Chase, Wells Fargo, Bank of America, generic)
    - OFX (Quicken format) - TODO
    - QBO (QuickBooks) - TODO

    Example:
    {
        "operation": "IMPORT_CSV",
        "bank_account_id": "bank-acc-xxx",
        "file_content_base64": "...",
        "file_format": "CSV",
        "bank_format": "CHASE",
        "column_mapping": {
            "date_column": 0,
            "description_column": 1,
            "amount_column": 2,
            "balance_column": 3
        },
        "date_format": "MM/DD/YYYY",
        "skip_first_row": true,
        "auto_match": true
    }
    """

    try:
        # Parse event
        if isinstance(event, str):
            data = json.loads(event)
        elif isinstance(event, dict):
            data = event.get('body')
            if isinstance(data, str):
                data = json.loads(data)
            else:
                data = event
        else:
            return error_response(400, 'Invalid event format')

        operation = data.get('operation', 'IMPORT_CSV')

        if operation == 'IMPORT_CSV':
            return import_csv(data)
        elif operation == 'GET_BATCH':
            return get_batch(data)
        elif operation == 'LIST_BATCHES':
            return list_batches(data)
        else:
            return error_response(400, f'Unknown operation: {operation}')

    except Exception as e:
        print(f"Error in lambda_handler: {str(e)}")
        import traceback
        traceback.print_exc()
        return error_response(500, f'Internal server error: {str(e)}')


def import_csv(data):
    """Import bank statement from CSV"""

    bank_account_id = data.get('bank_account_id')
    if not bank_account_id:
        return error_response(400, 'bank_account_id is required')

    file_content_base64 = data.get('file_content_base64')
    if not file_content_base64:
        return error_response(400, 'file_content_base64 is required')

    # Get bank account
    bank_account = get_bank_account(bank_account_id)
    if not bank_account:
        return error_response(404, f'Bank account {bank_account_id} not found')

    organization_id = bank_account['organization_id']

    # Decode file content
    try:
        file_content = base64.b64decode(file_content_base64).decode('utf-8')
    except Exception as e:
        return error_response(400, f'Invalid base64 content: {str(e)}')

    # Detect bank format if not specified
    bank_format = data.get('bank_format')
    if not bank_format:
        bank_format = detect_csv_format(file_content)
        print(f"Auto-detected bank format: {bank_format}")

    # Parse CSV
    try:
        transactions = parse_csv(file_content, bank_format, data)
    except Exception as e:
        return error_response(400, f'Error parsing CSV: {str(e)}')

    if not transactions:
        return error_response(400, 'No transactions found in file')

    # Create import batch
    batch_id = f"batch-{secrets.token_hex(6)}"
    batch_date = get_current_timestamp()

    user_context = data.get('user_context', {})
    imported_by = user_context.get('user_id', user_context.get('username', 'system'))

    # Check for duplicates
    duplicates = []
    new_transactions = []

    for txn in transactions:
        if is_duplicate(bank_account_id, txn):
            duplicates.append(txn)
        else:
            new_transactions.append(txn)

    # Save new transactions
    saved_transactions = []
    for txn in new_transactions:
        bank_txn_id = f"btxn-{secrets.token_hex(8)}"

        bank_transaction = {
            'bank_transaction_id': bank_txn_id,
            'bank_account_id': bank_account_id,
            'organization_id': organization_id,

            'source': 'CSV_IMPORT',
            'source_id': None,
            'import_batch_id': batch_id,

            'transaction_date': txn['date'],
            'posted_date': txn['date'],
            'description': txn['description'],
            'description_normalized': normalize_description(txn['description']),

            'amount': txn['amount'],
            'transaction_type': txn['type'],
            'currency': bank_account.get('currency', 'USD'),

            'reference_number': txn.get('reference', ''),
            'check_number': txn.get('check_number'),
            'bank_category': txn.get('category', ''),

            'running_balance': txn.get('balance'),

            'reconciliation_status': STATUS_UNMATCHED,
            'matched_erp_transaction_id': None,
            'matched_erp_transaction_type': None,
            'match_confidence': None,
            'match_method': None,
            'matched_by': None,
            'matched_at': None,

            'reconciliation_action': None,
            'reconciliation_notes': '',

            'metadata': {
                'imported_at': batch_date,
                'imported_by': imported_by
            }
        }

        # Save transaction
        save_bank_transaction(bank_transaction)
        saved_transactions.append(bank_transaction)

    # Create batch record
    batch = {
        'batch_id': batch_id,
        'bank_account_id': bank_account_id,
        'organization_id': organization_id,

        'import_date': batch_date,
        'imported_by': imported_by,

        'file_format': 'CSV',
        'bank_format': bank_format,

        'transactions_total': len(transactions),
        'transactions_new': len(new_transactions),
        'transactions_duplicate': len(duplicates),

        'date_range': {
            'start': min(t['date'] for t in transactions),
            'end': max(t['date'] for t in transactions)
        },

        'status': 'IMPORTED',

        'metadata': {
            'created_at': batch_date
        }
    }

    # Save batch
    save_batch(batch)

    # Save original file
    save_original_file(batch_id, file_content)

    # Auto-match if requested
    auto_match_results = None
    if data.get('auto_match', True):
        try:
            print(f"Triggering auto-match for batch {batch_id}")
            auto_match_results = trigger_auto_match(bank_account_id, batch_id)
        except Exception as e:
            print(f"Auto-match failed: {e}")
            # Don't fail the import if auto-match fails

    print(f"Import completed: {batch_id} - {len(new_transactions)} new, {len(duplicates)} duplicates")

    return {
        'statusCode': 201,
        'body': json.dumps({
            'message': 'Bank statement imported successfully',
            'batch_id': batch_id,
            'bank_account_id': bank_account_id,
            'transactions_total': len(transactions),
            'transactions_new': len(new_transactions),
            'transactions_duplicate': len(duplicates),
            'date_range': batch['date_range'],
            'auto_match_triggered': data.get('auto_match', True),
            'auto_match_results': auto_match_results,
            'batch': batch
        }, default=str)
    }


def detect_csv_format(file_content):
    """Auto-detect bank CSV format"""

    # Read first few lines
    lines = file_content.strip().split('\n')[:5]

    # Check for Chase format
    if any('chase' in line.lower() for line in lines):
        return 'CHASE'

    # Check for Wells Fargo format
    if any('wells fargo' in line.lower() for line in lines):
        return 'WELLS_FARGO'

    # Check for Bank of America format
    if any('bank of america' in line.lower() for line in lines):
        return 'BANK_OF_AMERICA'

    # Default to generic
    return 'GENERIC'


def parse_csv(file_content, bank_format, config):
    """Parse CSV based on bank format"""

    if bank_format == 'CHASE':
        return parse_chase_csv(file_content)
    elif bank_format == 'WELLS_FARGO':
        return parse_wells_fargo_csv(file_content)
    elif bank_format == 'BANK_OF_AMERICA':
        return parse_bofa_csv(file_content)
    else:
        return parse_generic_csv(file_content, config)


def parse_chase_csv(file_content):
    """
    Parse Chase bank CSV format

    Format: Date, Description, Amount, Type, Balance
    Example: 10/29/2025, "Wire Transfer", 5000.00, CREDIT, 125000.00
    """

    transactions = []
    reader = csv.reader(io.StringIO(file_content))

    # Skip header
    next(reader, None)

    for row in reader:
        if len(row) < 4:
            continue

        try:
            date_str = row[0].strip()
            description = row[1].strip()
            amount_str = row[2].strip()
            txn_type = row[3].strip().upper() if len(row) > 3 else 'DEBIT'
            balance = float(row[4].strip()) if len(row) > 4 else None

            # Parse date (MM/DD/YYYY)
            date_parts = date_str.split('/')
            if len(date_parts) == 3:
                month, day, year = date_parts
                date_iso = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
            else:
                continue

            # Parse amount
            amount = abs(float(amount_str.replace(',', '')))

            # Determine transaction type
            if 'CREDIT' in txn_type or amount_str.startswith('+'):
                txn_type = TRANSACTION_TYPE_CREDIT
            else:
                txn_type = TRANSACTION_TYPE_DEBIT

            transactions.append({
                'date': date_iso,
                'description': description,
                'amount': amount,
                'type': txn_type,
                'balance': balance,
                'reference': '',
                'check_number': None
            })

        except Exception as e:
            print(f"Error parsing row: {row}, error: {e}")
            continue

    return transactions


def parse_wells_fargo_csv(file_content):
    """
    Parse Wells Fargo CSV format

    Format: Date, Amount, *, *, Description
    """

    transactions = []
    reader = csv.reader(io.StringIO(file_content))

    # Skip header
    next(reader, None)

    for row in reader:
        if len(row) < 5:
            continue

        try:
            date_str = row[0].strip()
            amount_str = row[1].strip()
            description = row[4].strip() if len(row) > 4 else row[1].strip()

            # Parse date
            date_parts = date_str.split('/')
            if len(date_parts) == 3:
                month, day, year = date_parts
                date_iso = f"{year}-{month.zfill(2)}-{day.zfill(2)}"
            else:
                continue

            # Parse amount (negative = debit, positive = credit)
            amount = float(amount_str.replace(',', ''))
            if amount >= 0:
                txn_type = TRANSACTION_TYPE_CREDIT
            else:
                txn_type = TRANSACTION_TYPE_DEBIT
                amount = abs(amount)

            transactions.append({
                'date': date_iso,
                'description': description,
                'amount': amount,
                'type': txn_type,
                'balance': None,
                'reference': '',
                'check_number': None
            })

        except Exception as e:
            print(f"Error parsing row: {row}, error: {e}")
            continue

    return transactions


def parse_bofa_csv(file_content):
    """Parse Bank of America CSV format"""

    # Similar to Wells Fargo format
    return parse_wells_fargo_csv(file_content)


def parse_generic_csv(file_content, config):
    """
    Parse generic CSV with custom column mapping

    config = {
        "column_mapping": {
            "date_column": 0,
            "description_column": 1,
            "amount_column": 2,
            "balance_column": 3
        },
        "date_format": "MM/DD/YYYY",
        "skip_first_row": true
    }
    """

    transactions = []
    reader = csv.reader(io.StringIO(file_content))

    # Skip header if requested
    if config.get('skip_first_row', True):
        next(reader, None)

    column_mapping = config.get('column_mapping', {
        'date_column': 0,
        'description_column': 1,
        'amount_column': 2,
        'balance_column': 3
    })

    date_col = column_mapping.get('date_column', 0)
    desc_col = column_mapping.get('description_column', 1)
    amount_col = column_mapping.get('amount_column', 2)
    balance_col = column_mapping.get('balance_column', 3)

    for row in reader:
        if len(row) <= max(date_col, desc_col, amount_col):
            continue

        try:
            date_str = row[date_col].strip()
            description = row[desc_col].strip()
            amount_str = row[amount_col].strip()
            balance = float(row[balance_col].strip()) if balance_col < len(row) else None

            # Parse date
            date_iso = parse_date(date_str, config.get('date_format', 'MM/DD/YYYY'))

            # Parse amount
            amount = float(amount_str.replace(',', '').replace('$', ''))
            if amount >= 0:
                txn_type = TRANSACTION_TYPE_CREDIT
            else:
                txn_type = TRANSACTION_TYPE_DEBIT
                amount = abs(amount)

            transactions.append({
                'date': date_iso,
                'description': description,
                'amount': amount,
                'type': txn_type,
                'balance': balance,
                'reference': '',
                'check_number': None
            })

        except Exception as e:
            print(f"Error parsing row: {row}, error: {e}")
            continue

    return transactions


def parse_date(date_str, date_format):
    """Parse date string to ISO format"""

    if date_format == 'MM/DD/YYYY':
        parts = date_str.split('/')
        if len(parts) == 3:
            month, day, year = parts
            return f"{year}-{month.zfill(2)}-{day.zfill(2)}"

    elif date_format == 'DD/MM/YYYY':
        parts = date_str.split('/')
        if len(parts) == 3:
            day, month, year = parts
            return f"{year}-{month.zfill(2)}-{day.zfill(2)}"

    elif date_format == 'YYYY-MM-DD':
        return date_str

    # Try to parse with datetime
    try:
        dt = datetime.datetime.strptime(date_str, date_format)
        return dt.strftime('%Y-%m-%d')
    except:
        pass

    return date_str


def is_duplicate(bank_account_id, transaction):
    """Check if transaction already exists"""

    # Check S3 for existing transaction with same date + amount + description
    try:
        date_parts = transaction['date'].split('-')
        if len(date_parts) != 3:
            return False

        year, month, day = date_parts
        prefix = f"transactions/bank-transactions/{bank_account_id}/{year}/{month}/"

        paginator = s3_client.get_paginator('list_objects_v2')

        for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix):
            if 'Contents' not in page:
                continue

            for obj in page['Contents']:
                response = s3_client.get_object(Bucket=BUCKET, Key=obj['Key'])
                existing = json.loads(response['Body'].read().decode('utf-8'))

                if (existing['transaction_date'] == transaction['date'] and
                    abs(existing['amount'] - transaction['amount']) < 0.01 and
                    existing['description'] == transaction['description']):
                    return True

        return False

    except Exception as e:
        print(f"Error checking duplicate: {e}")
        return False


def normalize_description(description):
    """Normalize description for matching"""
    return description.lower().strip()


def get_bank_account(bank_account_id):
    """Get bank account from S3"""
    try:
        paginator = s3_client.get_paginator('list_objects_v2')
        prefix = 'master-data/bank-accounts/'

        for page in paginator.paginate(Bucket=BUCKET, Prefix=prefix):
            if 'Contents' not in page:
                continue

            for obj in page['Contents']:
                if bank_account_id in obj['Key']:
                    response = s3_client.get_object(Bucket=BUCKET, Key=obj['Key'])
                    account = json.loads(response['Body'].read().decode('utf-8'))

                    if account['bank_account_id'] == bank_account_id:
                        return account

        return None

    except Exception as e:
        print(f"Error getting bank account: {e}")
        return None


def save_bank_transaction(transaction):
    """Save bank transaction to S3"""

    bank_account_id = transaction['bank_account_id']
    txn_date = transaction['transaction_date']
    yyyy, mm, dd = txn_date.split('-')

    key = f"transactions/bank-transactions/{bank_account_id}/{yyyy}/{mm}/{transaction['bank_transaction_id']}.json"

    s3_client.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=json.dumps(transaction, indent=2, default=str),
        ContentType='application/json'
    )


def save_batch(batch):
    """Save import batch"""

    key = f"imports/bank-statements/{batch['organization_id']}/{batch['batch_id']}/metadata.json"

    s3_client.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=json.dumps(batch, indent=2, default=str),
        ContentType='application/json'
    )


def save_original_file(batch_id, file_content):
    """Save original CSV file"""

    # Extract org_id from batch - simplified, should get from batch record
    key = f"imports/bank-statements/original-files/{batch_id}.csv"

    s3_client.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=file_content,
        ContentType='text/csv'
    )


def trigger_auto_match(bank_account_id, batch_id):
    """
    ✅ COMPLIANT - Trigger bank reconciliation via Step Functions workflow

    Starts BankReconciliationPostingWorkflow to automatically match imported transactions
    with existing transactions.
    """
    try:
        import time
        import boto3

        # Initialize Step Functions client if not already done
        stepfunctions_client = boto3.client('stepfunctions', region_name=REGION)

        # Start BankReconciliationPostingWorkflow
        execution = stepfunctions_client.start_execution(
            stateMachineArn='arn:aws:states:eu-central-1:838559287915:stateMachine:BankReconciliationPostingWorkflow',
            name=f'bank-recon-{bank_account_id}-{batch_id}-{int(time.time())}',
            input=json.dumps({
                'bank_account_id': bank_account_id,
                'batch_id': batch_id,
                'operation': 'AUTO_MATCH'
            })
        )

        print(f"✅ Started BankReconciliationPostingWorkflow: {execution['executionArn']}")

        return {
            'execution_arn': execution['executionArn'],
            'status': 'started',
            'message': 'Bank reconciliation workflow started successfully'
        }

    except Exception as e:
        print(f"⚠️ Failed to start BankReconciliationPostingWorkflow: {str(e)}")
        return None


def get_batch(data):
    """Get batch details"""
    # TODO: Implement
    return error_response(501, 'Not implemented yet')


def list_batches(data):
    """List import batches"""
    # TODO: Implement
    return error_response(501, 'Not implemented yet')


def get_current_timestamp():
    """Get current timestamp"""
    return datetime.datetime.utcnow().isoformat() + 'Z'


def error_response(status_code, message):
    """Return error response"""
    return {
        'statusCode': status_code,
        'body': json.dumps({
            'error': message
        })
    }


def lambda_handler(event, context):
    """Standard format wrapper for bank_statement_import"""
    try:
        if 'operation' in event and 'data' in event:
            internal_event = {
                'organization_id': event.get('organization_id'),
                **event.get('data', {}),
                'user_context': event.get('user_context', {})
            }
        else:
            internal_event = event

        result = handle_create_internal(internal_event, context)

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
