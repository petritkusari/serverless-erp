"""
Debug Concurrent Updates - Capture Full Error Details
"""

import json
import boto3
from concurrent.futures import ThreadPoolExecutor, as_completed
import time

lambda_client = boto3.client('lambda', region_name='eu-central-1')

def concurrent_receipt(num):
    """Perform a concurrent receipt with full error capture"""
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
        response = lambda_client.invoke(
            FunctionName='inventory_manage',
            InvocationType='RequestResponse',
            Payload=json.dumps(payload)
        )

        result = json.loads(response['Payload'].read().decode('utf-8'))

        return {
            'num': num,
            'status': result['statusCode'],
            'success': result['statusCode'] in [200, 201],
            'body': result.get('body'),
            'full_response': result
        }
    except Exception as e:
        return {
            'num': num,
            'status': 'EXCEPTION',
            'success': False,
            'error': str(e)
        }

print("="*60)
print("DEBUG CONCURRENT UPDATE TEST")
print("="*60)
print("\nLaunching 5 simultaneous receipts...\n")

# Launch 5 concurrent receipts
start_time = time.time()
with ThreadPoolExecutor(max_workers=5) as executor:
    futures = [executor.submit(concurrent_receipt, i) for i in range(1, 6)]

    results = []
    for future in as_completed(futures):
        result = future.result()
        results.append(result)
        status = "SUCCESS" if result['success'] else "FAILED"
        print(f"\nReceipt {result['num']}: {status} (Status: {result['status']})")

        if not result['success']:
            print(f"  Error Body: {result.get('body', 'N/A')}")
            if 'full_response' in result:
                print(f"  Full Response: {json.dumps(result['full_response'], indent=2)}")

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
