import boto3
# X-Ray SDK temporarily disabled for testing
# from aws_xray_sdk.core import xray_recorder
# from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
# patch_all()

# Mock xray_recorder for compatibility
class MockXRayRecorder:
    def capture(self, name):
        def decorator(func):
            return func
        return decorator

xray_recorder = MockXRayRecorder()

# Import standard handler for request/response formatting
from standard_handler import StandardHandler

# Initialize standard handler
handler_instance = StandardHandler("journal_entry_reverse", "journal_entry")

def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


import json, os, uuid, datetime, boto3
from s3_paths import get_account_path, get_journal_entry_path
from decimal import Decimal
from botocore.exceptions import ClientError

# ---------- ENV ----------
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")

# ---------- S3 CLIENT ----------
s3 = boto3.client("s3", region_name=REGION)

# ---------- CONSTANTS ----------
STATUS_POSTED = "posted"
STATUS_REVERSED = "reversed"

# ---------- UTILS ----------
def _now():
    return datetime.datetime.utcnow()

def _iso():
    return _now().isoformat() + "Z"

def _ymd():
    t = _now()
    return t.strftime("%Y"), t.strftime("%m"), t.strftime("%d")

def _period_from_date(date_str):
    """Extract period (YYYY-MM) from date (YYYY-MM-DD)"""
    return date_str[:7]

def _get_json(key):
    """Read and parse JSON from S3"""
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
        return json.loads(obj["Body"].read().decode("utf-8"))
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise

def _get_json_with_etag(key):
    """Read JSON from S3 and return data with ETag"""
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
        data = json.loads(obj["Body"].read().decode("utf-8"))
        etag = obj.get("ETag", "").strip('"')
        return data, etag
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None, None
        raise

def _put_json(key, data):
    """Write JSON to S3"""
    resp = s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=json.dumps(data, ensure_ascii=False, indent=2, default=str).encode("utf-8"),
        ContentType="application/json"
    )
    return resp.get("ETag", "").strip('"')

def _put_json_with_etag(key, data, if_match_etag):
    """Write JSON to S3 with optimistic locking"""
    try:
        resp = s3.put_object(
            Bucket=BUCKET,
            Key=key,
            Body=json.dumps(data, ensure_ascii=False, indent=2, default=str).encode("utf-8"),
            ContentType="application/json",
            IfMatch=if_match_etag
        )
        return resp.get("ETag", "").strip('"')
    except ClientError as e:
        if e.response["Error"]["Code"] == "PreconditionFailed":
            raise ValueError("Concurrent modification detected. Please retry.")
        raise

def get_journal_entry(org_id, entry_id, entry_date):
    """Get journal entry from S3"""
    yyyy, mm, dd = entry_date.split('-')
    je_key = f"transactions/journal-entries/{org_id}/{yyyy}/{mm}/{dd}/{entry_id}.json"
    return _get_json(je_key)

def validate_original_entry(original_entry):
    """Validate original entry can be reversed"""
    if not original_entry:
        return False, "Original journal entry not found"

    if original_entry.get("status") != STATUS_POSTED:
        return False, f"Cannot reverse entry with status '{original_entry.get('status')}'. Only posted entries can be reversed."

    if original_entry.get("reversal_info", {}).get("reversed_by"):
        reversed_by = original_entry["reversal_info"]["reversed_by"]
        return False, f"Entry has already been reversed by {reversed_by}"

    return True, None

def create_reversal_lines(original_lines):
    """Create reversal lines by swapping debits and credits"""
    reversal_lines = []

    for line in original_lines:
        reversal_line = {
            "line_number": line["line_number"],
            "account_code": line["account_code"],
            "account_id": line["account_id"],
            "account_name": line["account_name"],
            # Swap debit and credit
            "debit": line["credit"],
            "credit": line["debit"],
            "description": f"REVERSAL: {line.get('description', '')}",
            "currency_code": line.get("currency_code", "EUR")
        }
        reversal_lines.append(reversal_line)

    return reversal_lines

def create_reversal_entry(original_entry, reversal_date, reversal_reason, user_id):
    """Create reversal journal entry"""
    reversal_id = f"je-{str(uuid.uuid4())[:12]}"
    reversal_period = _period_from_date(reversal_date)

    reversal_lines = create_reversal_lines(original_entry["lines"])

    reversal_entry = {
        "journal_entry_id": reversal_id,
        "organization_id": original_entry["organization_id"],
        "entry_date": reversal_date,
        "posting_date": datetime.date.today().isoformat(),
        "period": reversal_period,
        "description": f"REVERSAL of {original_entry['journal_entry_id']}: {reversal_reason}",
        "reference_number": f"REV-{original_entry.get('reference_number', original_entry['journal_entry_id'])}",
        "source_type": "REVERSAL",
        "status": STATUS_POSTED,

        "lines": reversal_lines,

        "totals": original_entry["totals"],  # Totals are same, just swapped

        "reversal_info": {
            "is_reversal": True,
            "reversed_entry_id": original_entry["journal_entry_id"],
            "reversal_reason": reversal_reason,
            "original_entry_date": original_entry["entry_date"],
            "reversal_date": reversal_date
        },

        "metadata": {
            "created_by": user_id,
            "created_at": _iso(),
            "posted_by": user_id,
            "posted_at": _iso(),
            "version": 1
        },

        "attachments": [],
        "tags": ["reversal"] + original_entry.get("tags", []),
        "custom_fields": original_entry.get("custom_fields", {})
    }

    return reversal_entry

def update_original_entry_status(org_id, original_entry, reversal_entry_id, reversal_date):
    """Mark original entry as reversed"""
    entry_date = original_entry["entry_date"]
    yyyy, mm, dd = entry_date.split('-')
    je_key = f"transactions/journal-entries/{org_id}/{yyyy}/{mm}/{dd}/{original_entry['journal_entry_id']}.json"

    # Update reversal info
    original_entry["status"] = STATUS_REVERSED
    original_entry["reversal_info"]["reversed_by"] = reversal_entry_id
    original_entry["reversal_info"]["reversal_entry_id"] = reversal_entry_id
    original_entry["reversal_info"]["reversal_date"] = reversal_date

    # Update metadata
    original_entry["metadata"]["updated_at"] = _iso()
    original_entry["metadata"]["version"] += 1

    # Write back
    _put_json(je_key, original_entry)

def update_account_balance(org_id, account_code, account, debit_amount, credit_amount, entry_id, entry_date, period):
    """Update account balance (same logic as posting)"""
    balance_key = f"transactions/account-balances/{org_id}/{account_code}.json"
    balance_data, etag = _get_json_with_etag(balance_key)

    if not balance_data:
        # This shouldn't happen for reversal, but handle it
        raise ValueError(f"Balance record not found for account {account_code}")

    # Update totals
    balance_data["balance"]["debit_total"] += debit_amount
    balance_data["balance"]["credit_total"] += credit_amount

    # Calculate net balance
    if balance_data["normal_balance"] == "Debit":
        net_balance = balance_data["balance"]["debit_total"] - balance_data["balance"]["credit_total"]
    else:
        net_balance = balance_data["balance"]["credit_total"] - balance_data["balance"]["debit_total"]

    balance_data["balance"]["net_balance"] = net_balance
    balance_data["balance"]["last_updated"] = _iso()
    balance_data["balance"]["last_entry_id"] = entry_id

    # Update period balance
    if period not in balance_data["period_balances"]:
        balance_data["period_balances"][period] = {
            "opening_balance": net_balance - debit_amount + credit_amount,
            "period_debits": 0.0,
            "period_credits": 0.0,
            "closing_balance": 0.0
        }

    balance_data["period_balances"][period]["period_debits"] += debit_amount
    balance_data["period_balances"][period]["period_credits"] += credit_amount
    balance_data["period_balances"][period]["closing_balance"] = net_balance

    # Update metadata
    balance_data["metadata"]["last_updated"] = _iso()
    balance_data["metadata"]["version"] += 1

    # Write back with optimistic locking
    if etag:
        try:
            _put_json_with_etag(balance_key, balance_data, etag)
        except ValueError:
            # Retry once
            return update_account_balance(org_id, account_code, account, debit_amount, credit_amount, entry_id, entry_date, period)
    else:
        _put_json(balance_key, balance_data)

    # Also update master account
    account_key = f"master-data/accounts/{org_id}/{account_code}.json"
    account_data, account_etag = _get_json_with_etag(account_key)
    if account_data:
        account_data["balance"] = balance_data["balance"]
        account_data["metadata"]["updated_at"] = _iso()
        account_data["metadata"]["version"] += 1
        try:
            _put_json_with_etag(account_key, account_data, account_etag)
        except ValueError:
            pass

    return net_balance

def create_indexes(org_id, entry_id, entry_date, status, lines):
    """Create index files"""
    yyyy, mm, dd = entry_date.split("-")

    # Index by status
    status_index_key = f"indexes/journal-entries-by-status/{org_id}/{status}/{entry_id}.json"
    _put_json(status_index_key, {"journal_entry_id": entry_id, "entry_date": entry_date})

    # Index by account
    for line in lines:
        account_code = line["account_code"]
        account_index_key = f"indexes/journal-entries-by-account/{org_id}/{account_code}/{yyyy}/{mm}/{entry_id}.json"
        _put_json(account_index_key, {"journal_entry_id": entry_id, "entry_date": entry_date})

def update_original_entry_indexes(org_id, original_entry):
    """Update indexes for original entry (move from posted to reversed)"""
    entry_id = original_entry["journal_entry_id"]
    entry_date = original_entry["entry_date"]

    # Remove from posted index
    try:
        posted_index_key = f"indexes/journal-entries-by-status/{org_id}/posted/{entry_id}.json"
        s3.delete_object(Bucket=BUCKET, Key=posted_index_key)
    except:
        pass

    # Add to reversed index
    reversed_index_key = f"indexes/journal-entries-by-status/{org_id}/reversed/{entry_id}.json"
    _put_json(reversed_index_key, {"journal_entry_id": entry_id, "entry_date": entry_date})

def create_audit_log(org_id, reversal_entry_id, original_entry_id, reversal_date, user_id):
    """Create audit log for reversal"""
    yyyy, mm, dd = reversal_date.split("-")

    audit_data = {
        "event_type": "JournalEntryReversed",
        "timestamp": _iso(),
        "organization_id": org_id,
        "reversal_entry_id": reversal_entry_id,
        "original_entry_id": original_entry_id,
        "reversal_date": reversal_date,
        "user_id": user_id,
        "event_id": str(uuid.uuid4())[:8]
    }

    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/JournalEntryReversed/{org_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)

@xray_recorder.capture("lambda_handler")
def handle_create_internal(event, context):
    """
    Reverse a posted journal entry

    Expected input:
    {
        "organization_id": "org-c3ba6548",
        "original_entry_id": "je-abc123",
        "original_entry_date": "2025-10-27",
        "reversal_date": "2025-10-28",
        "reversal_reason": "Correction - incorrect amount",
        "user_id": "user-123"
    }
    """

    try:
        # Parse input
        if isinstance(event, str):
            payload = json.loads(event)
        elif isinstance(event, dict):
            if "body" in event:
                payload = json.loads(event["body"])
            else:
                payload = event
        else:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": "Invalid input format"})
            }

        # Validate required fields
        required = ["organization_id", "original_entry_id", "original_entry_date", "reversal_date"]
        missing = [f for f in required if f not in payload]
        if missing:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Missing required fields: {', '.join(missing)}"})
            }

        org_id = payload["organization_id"]
        original_entry_id = payload["original_entry_id"]
        original_entry_date = payload["original_entry_date"]
        reversal_date = payload["reversal_date"]
        reversal_reason = payload.get("reversal_reason", "Entry reversal")
        user_id = payload.get("user_id", "system")

        # Get original entry
        original_entry = get_journal_entry(org_id, original_entry_id, original_entry_date)

        # Validate can be reversed
        valid, error = validate_original_entry(original_entry)
        if not valid:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": error})
            }

        # Create reversal entry
        reversal_entry = create_reversal_entry(
            original_entry, reversal_date, reversal_reason, user_id
        )

        # Write reversal entry to S3
        yyyy, mm, dd = reversal_date.split("-")
        reversal_key = f"transactions/journal-entries/{org_id}/{yyyy}/{mm}/{dd}/{reversal_entry['journal_entry_id']}.json"
        _put_json(reversal_key, reversal_entry)

        # Update account balances (reverse the effect)
        accounts_updated = []
        updated_balances = {}

        for line in reversal_entry["lines"]:
            account_code = line["account_code"]
            account = {
                "account_id": line["account_id"],
                "account_name": line["account_name"],
                "normal_balance": "Debit"  # We'll read this from master if needed
            }
            debit = line["debit"]
            credit = line["credit"]
            period = _period_from_date(reversal_date)

            new_balance = update_account_balance(
                org_id, account_code, account, debit, credit,
                reversal_entry["journal_entry_id"], reversal_date, period
            )

            accounts_updated.append(account_code)
            updated_balances[account_code] = new_balance

        # Update original entry status
        update_original_entry_status(
            org_id, original_entry,
            reversal_entry["journal_entry_id"], reversal_date
        )

        # Update indexes
        create_indexes(org_id, reversal_entry["journal_entry_id"], reversal_date, STATUS_POSTED, reversal_entry["lines"])
        update_original_entry_indexes(org_id, original_entry)

        # Create audit log
        create_audit_log(org_id, reversal_entry["journal_entry_id"], original_entry_id, reversal_date, user_id)

        # Success response
        return {
            "statusCode": 201,
            "body": json.dumps({
                "message": "Journal entry reversed successfully",
                "reversal_entry_id": reversal_entry["journal_entry_id"],
                "original_entry_id": original_entry_id,
                "reversal_date": reversal_date,
                "status": STATUS_POSTED,
                "accounts_updated": accounts_updated,
                "updated_balances": updated_balances,
                "s3_key": reversal_key
            })
        }

    except ClientError as e:
        error_code = e.response["Error"]["Code"]
        error_msg = e.response["Error"]["Message"]
        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": f"AWS Error: {error_code}",
                "message": error_msg
            })
        }

    except Exception as e:
        return {
            "statusCode": 500,
            "body": json.dumps({
                "error": "Internal server error",
                "message": str(e)
            })
        }


def lambda_handler(event, context):
    """Standard format wrapper"""
    try:
        # Debug: Log the incoming event
        print(f"[DEBUG] Incoming event: {json.dumps(event, default=str)}")

        if 'operation' in event and 'data' in event:
            internal_event = {
                'organization_id': event.get('organization_id'),
                **event.get('data', {}),
                'user_context': event.get('user_context', {})
            }
        else:
            internal_event = event

        # Debug: Log the internal event
        print(f"[DEBUG] Internal event: {json.dumps(internal_event, default=str)}")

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
