"""
Test Sequential Receipts - Debug Individual Receipts
"""

import json
import boto3
import time

lambda_client = boto3.client('lambda', region_name='eu-central-1')

def single_receipt(num):
    """Perform a single receipt"""
    payload = {
        'operation': 'receipt',
        'data': {
            'location_id': 'loc-8cf2cfcb-e53',
            'product_id': 'prd-test-001',
            'quantity': 10,
            'batch_info': {
                'batch_number': 'BATCH-TEST-001',
                'expiry_date': '2026-12-31',
                'cost_per_unit': '10.00'
            }
        },
        'user_context': {'user_id': f'user-{num}'}
    }

    try:
        print(f"\nAttempt {num}:")
        print(f"  Invoking Lambda...")

        response = lambda_client.invoke(
            FunctionName='inventory_manage',
            InvocationType='RequestResponse',
            Payload=json.dumps(payload)
        )

        result = json.loads(response['Payload'].read().decode('utf-8'))

        print(f"  Status: {result['statusCode']}")

        if result['statusCode'] in [200, 201]:
            body = json.loads(result['body'])
            print(f"  SUCCESS - Balance: {body.get('balance', {}).get('quantity_on_hand')}")
            return True
        else:
            print(f"  FAILED - Body: {result.get('body')}")
            return False

    except Exception as e:
        print(f"  EXCEPTION: {str(e)}")
        return False

print("="*60)
print("SEQUENTIAL RECEIPT TEST")
print("="*60)
print("\nRunning 5 receipts sequentially (one at a time)...\n")

results = []
for i in range(1, 6):
    success = single_receipt(i)
    results.append(success)
    time.sleep(0.5)  # Small delay between calls

successful = sum(1 for r in results if r)
failed = len(results) - successful

print(f"\n{'='*60}")
print("RESULTS:")
print(f"  Total: {len(results)}")
print(f"  Successful: {successful}")
print(f"  Failed: {failed}")

if successful == len(results):
    print("\n✓ All sequential receipts succeeded")
    print("  This means the issue is concurrency-related")
else:
    print(f"\n✗ {failed} receipts failed even when run sequentially")
    print("  This indicates a more fundamental issue")
