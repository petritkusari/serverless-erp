"""
Test Concurrent Updates with Optimistic Locking
This demonstrates the retry mechanism working correctly
"""

import json
import boto3
from concurrent.futures import ThreadPoolExecutor, as_completed
import time

lambda_client = boto3.client('lambda', region_name='eu-central-1')

def concurrent_receipt(num):
    """Perform a concurrent receipt"""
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

    response = lambda_client.invoke(
        FunctionName='inventory_manage',
        InvocationType='RequestResponse',
        Payload=json.dumps(payload)
    )

    result = json.loads(response['Payload'].read().decode('utf-8'))
    return {
        'num': num,
        'status': result['statusCode'],
        'success': result['statusCode'] in [200, 201]
    }

print("="*60)
print("CONCURRENT UPDATE TEST - Optimistic Locking")
print("="*60)
print("\nLaunching 5 simultaneous receipts of 10 units each...")
print("Expected: All should succeed with retry logic\n")

# Launch 5 concurrent receipts
start_time = time.time()
with ThreadPoolExecutor(max_workers=5) as executor:
    futures = [executor.submit(concurrent_receipt, i) for i in range(1, 6)]

    results = []
    for future in as_completed(futures):
        result = future.result()
        results.append(result)
        status = "SUCCESS" if result['success'] else "FAILED"
        print(f"Receipt {result['num']}: {status} (Status: {result['status']})")

duration = time.time() - start_time

# Check results
successful = sum(1 for r in results if r['success'])
failed = len(results) - successful

print(f"\n{'='*60}")
print("RESULTS:")
print(f"  Total: {len(results)}")
print(f"  Successful: {successful}")
print(f"  Failed: {failed}")
print(f"  Duration: {duration:.2f}s")

# Verify final balance
print(f"\n{'='*60}")
print("VERIFYING FINAL BALANCE...")

payload = {
    'operation': 'get_balance',
    'data': {
        'location_id': 'loc-8cf2cfcb-e53',
        'product_id': 'prd-test-001'
    },
    'user_context': {'user_id': 'test-user'}
}

response = lambda_client.invoke(
    FunctionName='inventory_manage',
    InvocationType='RequestResponse',
    Payload=json.dumps(payload)
)

result = json.loads(response['Payload'].read().decode('utf-8'))
if result['statusCode'] == 200:
    body = json.loads(result['body'])
    balance = body.get('balance', {})
    qty = float(balance.get('quantity_on_hand', 0))

    print(f"Final Balance: {qty}")
    print(f"Expected: 150.0 (100 from first test + 5 × 10)")

    if qty == 150.0:
        print("\nTEST PASSED! No lost updates - optimistic locking works!")
        exit(0)
    else:
        print(f"\nTEST FAILED! Expected 150.0, got {qty}")
        print("This indicates lost updates (race condition)")
        exit(1)
else:
    print(f"ERROR: Could not get balance - {result.get('body')}")
    exit(1)
