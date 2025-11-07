#!/usr/bin/env python3
"""Enable X-Ray active tracing on all Lambda functions"""

import boto3
import time

# Initialize Lambda client
lambda_client = boto3.client('lambda', region_name='eu-central-1')

def enable_xray_on_all_lambdas():
    print("=" * 80)
    print("Enabling X-Ray Active Tracing on All Lambda Functions")
    print("=" * 80)

    # Get all Lambda functions
    response = lambda_client.list_functions()
    functions = response['Functions']

    # Handle pagination if more than 50 functions
    while 'NextMarker' in response:
        response = lambda_client.list_functions(Marker=response['NextMarker'])
        functions.extend(response['Functions'])

    print(f"\nFound {len(functions)} Lambda functions")
    print("\nEnabling X-Ray tracing...\n")

    success_count = 0
    already_enabled = 0
    error_count = 0

    for func in functions:
        func_name = func['FunctionName']
        current_mode = func.get('TracingConfig', {}).get('Mode', 'PassThrough')

        if current_mode == 'Active':
            print(f"[SKIP] {func_name} - Already Active")
            already_enabled += 1
            continue

        try:
            lambda_client.update_function_configuration(
                FunctionName=func_name,
                TracingConfig={'Mode': 'Active'}
            )
            print(f"[OK] {func_name} - X-Ray enabled")
            success_count += 1
            time.sleep(0.2)  # Rate limiting
        except Exception as e:
            print(f"[ERROR] {func_name} - {str(e)}")
            error_count += 1

    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Total functions: {len(functions)}")
    print(f"Newly enabled: {success_count}")
    print(f"Already enabled: {already_enabled}")
    print(f"Errors: {error_count}")
    print(f"\nX-Ray Active on: {success_count + already_enabled}/{len(functions)} functions")

if __name__ == '__main__':
    enable_xray_on_all_lambdas()
