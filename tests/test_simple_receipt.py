"""
Simple test to verify optimistic locking works
"""

import json
import boto3

lambda_client = boto3.client('lambda', region_name='eu-central-1')

# Test: Single Receipt
print("Testing simple receipt with optimistic locking...")

payload = {
    'operation': 'receipt',
    'data': {
        'location_id': 'loc-8cf2cfcb-e53',  # Our test location
        'product_id': 'prd-test-001',
        'quantity': 100,
        'batch_info': {
            'batch_number': 'BATCH-TEST-001',
            'expiry_date': '2026-12-31',
            'cost_per_unit': '10.00'
        },
        'reference_type': 'TEST',
        'reference_id': 'test-001'
    },
    'user_context': {
        'user_id': 'test-user'
    }
}

response = lambda_client.invoke(
    FunctionName='inventory_manage',
    InvocationType='RequestResponse',
    Payload=json.dumps(payload)
)

result = json.loads(response['Payload'].read().decode('utf-8'))
print(f"\nStatus Code: {result['statusCode']}")

if result['statusCode'] == 200 or result['statusCode'] == 201:
    body = json.loads(result['body'])
    print(f"SUCCESS! Transaction ID: {body.get('transaction_id')}")
    print(f"Balance: {body.get('balance', {}).get('quantity_on_hand')}")
else:
    print(f"FAILED: {result.get('body')}")
