"""
Asset Get Lambda Function
Retrieves a single fixed asset by ID or code
"""

import json
import boto3
import os
from botocore.exceptions import ClientError

# ---------- ENV ----------
BUCKET = os.environ.get('''BUCKET_NAME''', '''erp-serv-acc-dev-europe-frankfurt''')
REGION = os.environ.get('''AWS_REGION''', '''eu-central-1''')

# ---------- S3 CLIENT ----------
s3 = boto3.client('''s3''', region_name=REGION)

def _get_json(key):
    """Read and parse JSON from S3"""
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
        return json.loads(obj['''Body'''].read().decode('''utf-8'''))
    except ClientError as e:
        if e.response['''Error''']['''Code'''] in ('''404''', '''NoSuchKey'''):
            return None
        raise

def lambda_handler(event, context):
    """
    Get Fixed Asset

    Input:
    {
        "organization_id": "ORG001",
        "asset_code": "ASSET-001"  (or "asset_id" for backward compatibility)
    }
    """

    try:
        # Parse input
        if isinstance(event, str):
            payload = json.loads(event)
        elif isinstance(event, dict):
            if '''body''' in event:
                payload = json.loads(event['''body'''])
            else:
                payload = event
        else:
            return {
                '''statusCode''': 400,
                '''body''': json.dumps({'''error''': '''Invalid input format'''})
            }

        # Validate required fields
        # Accept either asset_code (preferred) or asset_id for backward compatibility
        if '''organization_id''' not in payload:
            return {
                '''statusCode''': 400,
                '''body''': json.dumps({'''error''': '''organization_id is required'''})
            }

        if '''asset_code''' not in payload and '''asset_id''' not in payload:
            return {
                '''statusCode''': 400,
                '''body''': json.dumps({'''error''': '''Either asset_code or asset_id is required'''})
            }

        org_id = payload['''organization_id''']
        asset_code = payload.get('''asset_code''') or payload.get('''asset_id''')

        # Get asset - FIX: Use correct path matching asset_create
        asset_key = f"master-data/assets/{org_id}/{asset_code}.json"
        asset = _get_json(asset_key)

        if not asset:
            return {
                '''statusCode''': 404,
                '''body''': json.dumps({'''error''': f'''Asset {asset_code} not found'''})
            }

        return {
            '''statusCode''': 200,
            '''body''': json.dumps({'''asset''': asset})
        }

    except Exception as e:
        return {
            '''statusCode''': 500,
            '''body''': json.dumps({
                '''error''': '''Internal server error''',
                '''message''': str(e)
            })
        }
