#!/usr/bin/env python3
"""
Deploy cycle count Lambda functions
"""
import boto3
import os
import zipfile
from pathlib import Path

lambda_client = boto3.client('lambda', region_name='eu-central-1')

# Lambda Layer ARN (common utils)
LAYER_ARN = 'arn:aws:lambda:eu-central-1:838559287915:layer:erp-common-utils:5'

# Lambda functions to deploy
FUNCTIONS = [
    {
        'name': 'cycle_count_sheet_update',
        'description': 'Update cycle count sheet with counted quantities',
        'handler': 'lambda_function.lambda_handler',
        'memory': 256,
        'timeout': 30
    },
    {
        'name': 'cycle_count_sheet_complete',
        'description': 'Complete cycle count sheet and calculate variances',
        'handler': 'lambda_function.lambda_handler',
        'memory': 256,
        'timeout': 30
    },
    {
        'name': 'cycle_count_variance_review',
        'description': 'Review and approve/reject cycle count variances',
        'handler': 'lambda_function.lambda_handler',
        'memory': 256,
        'timeout': 30
    },
    {
        'name': 'cycle_count_report',
        'description': 'Generate cycle count reports and analytics',
        'handler': 'lambda_function.lambda_handler',
        'memory': 512,  # More memory for report processing
        'timeout': 60   # Longer timeout for report generation
    }
]

# IAM Role ARN
ROLE_ARN = 'arn:aws:iam::838559287915:role/ERP-Lambda-Execution-Role'

def create_deployment_package(function_name):
    """Create ZIP deployment package"""
    lambda_dir = Path(f'C:/aws/lambda/{function_name}')
    zip_path = lambda_dir / 'function.zip'

    # Create ZIP file
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
        lambda_file = lambda_dir / 'lambda_function.py'
        s3_paths_file = lambda_dir / 's3_paths.py'

        if lambda_file.exists():
            zipf.write(lambda_file, 'lambda_function.py')
            print(f"  Added lambda_function.py to {function_name}.zip")
        else:
            print(f"  ERROR: lambda_function.py not found in {lambda_dir}")
            return None

        # Include s3_paths.py if it exists
        if s3_paths_file.exists():
            zipf.write(s3_paths_file, 's3_paths.py')
            print(f"  Added s3_paths.py to {function_name}.zip")
        else:
            print(f"  WARNING: s3_paths.py not found in {lambda_dir}")

    print(f"  Created {zip_path} ({zip_path.stat().st_size} bytes)")
    return zip_path


def deploy_function(func_config):
    """Deploy or update Lambda function"""
    func_name = func_config['name']
    print(f"\n[{func_name}]")

    # Create deployment package
    zip_path = create_deployment_package(func_name)
    if not zip_path:
        return False

    # Read ZIP file
    with open(zip_path, 'rb') as f:
        zip_bytes = f.read()

    # Check if function exists
    try:
        lambda_client.get_function(FunctionName=func_name)
        function_exists = True
        print(f"  Function exists, updating...")
    except lambda_client.exceptions.ResourceNotFoundException:
        function_exists = False
        print(f"  Function does not exist, creating...")

    try:
        if function_exists:
            # Update existing function
            response = lambda_client.update_function_code(
                FunctionName=func_name,
                ZipFile=zip_bytes
            )
            print(f"  Code updated: {response['FunctionArn']}")

            # Update configuration
            lambda_client.update_function_configuration(
                FunctionName=func_name,
                Description=func_config['description'],
                Timeout=func_config['timeout'],
                MemorySize=func_config['memory'],
                Environment={
                    'Variables': {
                        'BUCKET_NAME': 'erp-serv-acc-dev-europe-frankfurt'
                    }
                },
                Layers=[LAYER_ARN],
                TracingConfig={'Mode': 'Active'}  # X-Ray tracing
            )
            print(f"  Configuration updated")

        else:
            # Create new function
            response = lambda_client.create_function(
                FunctionName=func_name,
                Runtime='python3.11',
                Role=ROLE_ARN,
                Handler=func_config['handler'],
                Code={'ZipFile': zip_bytes},
                Description=func_config['description'],
                Timeout=func_config['timeout'],
                MemorySize=func_config['memory'],
                Environment={
                    'Variables': {
                        'BUCKET_NAME': 'erp-serv-acc-dev-europe-frankfurt'
                    }
                },
                Layers=[LAYER_ARN],
                TracingConfig={'Mode': 'Active'}
            )
            print(f"  Function created: {response['FunctionArn']}")

        print(f"  [SUCCESS] Deployed {func_name}")
        return True

    except Exception as e:
        print(f"  [ERROR] Failed to deploy {func_name}: {str(e)}")
        return False


def main():
    print("=" * 80)
    print("DEPLOYING CYCLE COUNT LAMBDA FUNCTIONS")
    print("=" * 80)

    results = []
    for func_config in FUNCTIONS:
        success = deploy_function(func_config)
        results.append((func_config['name'], success))

    print("\n" + "=" * 80)
    print("DEPLOYMENT SUMMARY")
    print("=" * 80)

    for func_name, success in results:
        status = "[SUCCESS]" if success else "[FAILED]"
        print(f"{status} {func_name}")

    success_count = sum(1 for _, success in results if success)
    print(f"\nDeployed: {success_count}/{len(results)} functions")

    if success_count == len(results):
        print("\n[SUCCESS] All functions deployed successfully!")
    else:
        print(f"\n[WARNING] {len(results) - success_count} function(s) failed to deploy")


if __name__ == '__main__':
    main()
