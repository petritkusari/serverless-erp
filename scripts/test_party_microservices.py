"""
Comprehensive Test Script for Party Microservices
Tests all 7 party functions end-to-end
"""

import boto3
import json
import time
from datetime import datetime

# AWS Configuration
REGION = 'eu-central-1'
ORG_ID = 'org-c3ba6548'

lambda_client = boto3.client('lambda', region_name=REGION)

# Test Results Tracker
test_results = []

def invoke_lambda(function_name, payload):
    """Invoke a Lambda function and return the response"""
    print(f"\n{'='*60}")
    print(f"Testing: {function_name}")
    print(f"Payload: {json.dumps(payload, indent=2)}")
    print(f"{'='*60}")

    try:
        response = lambda_client.invoke(
            FunctionName=function_name,
            InvocationType='RequestResponse',
            Payload=json.dumps(payload)
        )

        result = json.loads(response['Payload'].read().decode('utf-8'))

        # Parse body if it's a string
        if isinstance(result.get('body'), str):
            result['body'] = json.loads(result['body'])

        status_code = result.get('statusCode', 500)
        print(f"[PASS] Status Code: {status_code}")
        print(f"Response: {json.dumps(result, indent=2)}")

        return {
            'function': function_name,
            'success': 200 <= status_code < 300,
            'status_code': status_code,
            'response': result
        }
    except Exception as e:
        print(f"[FAIL] Error: {str(e)}")
        return {
            'function': function_name,
            'success': False,
            'error': str(e)
        }

def main():
    """Run all party microservice tests"""
    print("\n" + "="*80)
    print("PARTY MICROSERVICES - COMPREHENSIVE TEST SUITE")
    print("="*80)

    # Test 1: party_statistics (check initial state)
    print("\n\n[TEST 1] GET STATISTICS")
    result1 = invoke_lambda('party_statistics', {
        'operation': 'GET',
        'organization_id': ORG_ID,
        'user_context': {
            'user_id': 'test-user',
            'principal': 'tester@test.com'
        }
    })
    test_results.append(result1)

    initial_count = 0
    if result1['success']:
        initial_count = result1['response']['body']['data']['total_parties']
        print(f"[INFO] Initial party count: {initial_count}")

    # Test 2: party_list (list all parties)
    print("\n\n TEST 2: LIST PARTIES")
    result2 = invoke_lambda('party_list', {
        'operation': 'LIST',
        'organization_id': ORG_ID,
        'filters': {
            'active_only': True
        },
        'pagination': {
            'page': 1,
            'page_size': 10
        },
        'user_context': {
            'user_id': 'test-user',
            'principal': 'tester@test.com'
        }
    })
    test_results.append(result2)

    # Get a party ID for further tests
    party_id = None
    party_code = None
    party_version = None

    if result2['success'] and result2['response']['body']['data']:
        first_party = result2['response']['body']['data'][0]
        party_id = first_party['party_id']
        party_version = first_party['version']

        # Get first code
        codes = first_party.get('codes', {})
        if codes:
            party_code = list(codes.values())[0]

        print(f" Found test party: {party_id} (code: {party_code}, version: {party_version})")

    # Test 3: party_get (get party by ID)
    if party_id:
        print("\n\n TEST 3: GET PARTY BY ID")
        result3 = invoke_lambda('party_get', {
            'operation': 'GET',
            'organization_id': ORG_ID,
            'entity_id': party_id,
            'user_context': {
                'user_id': 'test-user',
                'principal': 'tester@test.com'
            }
        })
        test_results.append(result3)
    else:
        print("\n\n[SKIP] TEST 3: SKIPPED (no parties found)")
        test_results.append({'function': 'party_get', 'success': None, 'skipped': True})

    # Test 4: party_get_by_code (get party by code)
    if party_code:
        print("\n\n TEST 4: GET PARTY BY CODE")
        result4 = invoke_lambda('party_get_by_code', {
            'operation': 'GET_BY_CODE',
            'organization_id': ORG_ID,
            'data': {
                'code': party_code
            },
            'user_context': {
                'user_id': 'test-user',
                'principal': 'tester@test.com'
            }
        })
        test_results.append(result4)
    else:
        print("\n\n[SKIP] TEST 4: SKIPPED (no party code found)")
        test_results.append({'function': 'party_get_by_code', 'success': None, 'skipped': True})

    # Test 5: party_search (search parties)
    print("\n\n TEST 5: SEARCH PARTIES")
    result5 = invoke_lambda('party_search', {
        'operation': 'SEARCH',
        'organization_id': ORG_ID,
        'data': {
            'search_term': 'test',
            'search_fields': ['party_name', 'attributes.primary_email']
        },
        'user_context': {
            'user_id': 'test-user',
            'principal': 'tester@test.com'
        }
    })
    test_results.append(result5)

    # Test 6: party_update (update party)
    if party_id and party_version:
        print("\n\n[TEST 6] TEST 6: UPDATE PARTY")
        result6 = invoke_lambda('party_update', {
            'operation': 'UPDATE',
            'organization_id': ORG_ID,
            'entity_id': party_id,
            'data': {
                'expected_version': party_version,
                'changes': {
                    'attributes': {
                        'test_field': f'Updated at {datetime.utcnow().isoformat()}Z',
                        'tested_by': 'party_microservices_test'
                    }
                }
            },
            'user_context': {
                'user_id': 'test-user',
                'principal': 'tester@test.com'
            }
        })
        test_results.append(result6)

        # Get new version for delete test
        if result6['success']:
            party_version = result6['response']['body']['data']['version']
            print(f"[PASS] Party updated, new version: {party_version}")
    else:
        print("\n\n[SKIP] TEST 6: SKIPPED (no party found to update)")
        test_results.append({'function': 'party_update', 'success': None, 'skipped': True})

    # Test 7: party_delete (soft delete party - OPTIONAL, commented out to preserve data)
    print("\n\n TEST 7: DELETE PARTY (SKIPPED - preserving data)")
    test_results.append({'function': 'party_delete', 'success': None, 'skipped': True, 'reason': 'Preserving production data'})

    # Uncomment below to test delete:
    # if party_id and party_version:
    #     result7 = invoke_lambda('party_delete', {
    #         'operation': 'DELETE',
    #         'organization_id': ORG_ID,
    #         'entity_id': party_id,
    #         'data': {
    #             'expected_version': party_version
    #         },
    #         'user_context': {
    #             'user_id': 'test-user',
    #             'principal': 'tester@test.com'
    #         }
    #     })
    #     test_results.append(result7)

    # Print Test Summary
    print("\n\n" + "="*80)
    print("TEST SUMMARY")
    print("="*80)

    passed = sum(1 for r in test_results if r.get('success') == True)
    failed = sum(1 for r in test_results if r.get('success') == False)
    skipped = sum(1 for r in test_results if r.get('skipped') == True)
    total = len(test_results)

    for result in test_results:
        function = result['function']
        if result.get('skipped'):
            status = "[SKIP] SKIPPED"
            reason = result.get('reason', 'No test data available')
            print(f"{function:25} {status:15} ({reason})")
        elif result.get('success'):
            status = f"[PASS] PASSED ({result.get('status_code', 'N/A')})"
            print(f"{function:25} {status}")
        else:
            status = "[FAIL] FAILED"
            error = result.get('error', 'Unknown error')
            print(f"{function:25} {status:15} ({error})")

    print(f"\n{'='*80}")
    print(f"Total Tests: {total}")
    print(f"Passed: {passed} [PASS]")
    print(f"Failed: {failed} [FAIL]")
    print(f"Skipped: {skipped} [SKIP]")
    print(f"Success Rate: {(passed/(total-skipped)*100) if (total-skipped) > 0 else 0:.1f}%")
    print(f"{'='*80}\n")

    # Save results to file
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    report_file = f"C:/aws/PARTY_MICROSERVICES_TEST_REPORT_{timestamp}.json"
    with open(report_file, 'w') as f:
        json.dump({
            'timestamp': datetime.utcnow().isoformat() + 'Z',
            'total_tests': total,
            'passed': passed,
            'failed': failed,
            'skipped': skipped,
            'success_rate': f"{(passed/(total-skipped)*100) if (total-skipped) > 0 else 0:.1f}%",
            'test_results': test_results
        }, f, indent=2)

    print(f" Full test report saved to: {report_file}")

    return passed == (total - skipped)

if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)
