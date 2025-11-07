#!/usr/bin/env python3
"""
Convert Lambda functions from direct Lambda invocations to Step Functions
Automatically replaces lambda_client.invoke with stepfunctions_client.start_execution
"""

import os
import re
from pathlib import Path

# Mapping of Lambda function names to Step Functions state machines
FUNCTION_TO_WORKFLOW_MAP = {
    'journal_entry_create': {
        'invoice_create': 'InvoicePostingWorkflow',
        'sales_invoice_create': 'InvoicePostingWorkflow',
        'sales_invoice_create_multicurrency': 'MultiCurrencyInvoicePostingWorkflow',
        'bill_create': 'BillPostingWorkflow',
        'bill_create_multicurrency': 'MultiCurrencyBillPostingWorkflow',
        'payment_receive': 'PaymentReceiveWorkflow',
        'payment_receive_multicurrency': 'MultiCurrencyPaymentReceivePostingWorkflow',
        'payment_make': 'PaymentMakePostingWorkflow',
        'payment_make_multicurrency': 'MultiCurrencyPaymentMakePostingWorkflow',
        'goods_receipt_create': 'GoodsReceiptPostingWorkflow',
        'goods_issue_create': 'GoodsIssuePostingWorkflow',
        'goods_return_create': 'GoodsReturnPostingWorkflow',
        'inventory_adjustment_create': 'InventoryAdjustmentPostingWorkflow',
        'depreciation_run': 'DepreciationPostingWorkflow',
    },
    'inventory_manage': {
        'goods_receipt_create': 'GoodsReceiptInventoryWorkflow',
        'goods_issue_create': 'GoodsIssueInventoryWorkflow',
        'goods_return_create': 'GoodsReturnInventoryWorkflow',
        'inventory_adjustment_create': 'InventoryAdjustmentWorkflow',
    },
    'exchange_rate_manage': {
        'asset_create': 'AssetCreationWorkflow',
        'sales_invoice_create_multicurrency': 'MultiCurrencyInvoicePostingWorkflow',
        'bill_create_multicurrency': 'MultiCurrencyBillPostingWorkflow',
        'payment_receive_multicurrency': 'MultiCurrencyPaymentReceivePostingWorkflow',
        'payment_make_multicurrency': 'MultiCurrencyPaymentMakePostingWorkflow',
        'multicurrency_reporting': 'MultiCurrencyReportingWorkflow',
    },
    'sales_order_create': {
        'sales_invoice_create': 'InvoicePostingWorkflow',  # Will use SalesOrderPostingWorkflow
        'goods_issue_create': 'GoodsIssuePostingWorkflow',
    },
    'reconciliation_auto_match': {
        'bank_statement_import': 'BankReconciliationPostingWorkflow',
    },
    'depreciation_calculate': {
        'depreciation_run': 'MonthlyDepreciationBatchWorkflow',
    },
}

# AWS account and region
ACCOUNT_ID = '838559287915'
REGION = 'eu-central-1'

def get_workflow_for_invocation(source_function, target_function):
    """Get the Step Functions workflow ARN for a Lambda invocation"""
    if target_function in FUNCTION_TO_WORKFLOW_MAP:
        if source_function in FUNCTION_TO_WORKFLOW_MAP[target_function]:
            workflow_name = FUNCTION_TO_WORKFLOW_MAP[target_function][source_function]
            return f'arn:aws:states:{REGION}:{ACCOUNT_ID}:stateMachine:{workflow_name}'
    return None

def convert_lambda_invocation_to_stepfunctions(content, source_function):
    """Convert lambda_client.invoke to stepfunctions_client.start_execution"""

    # Add Step Functions import if not present
    if 'import boto3' in content and 'stepfunctions' not in content:
        content = content.replace(
            'import boto3',
            'import boto3\nimport uuid  # For Step Functions execution names'
        )

    # Add Step Functions client initialization if not present
    if 'lambda_client = boto3.client' in content and 'stepfunctions_client' not in content:
        content = content.replace(
            "lambda_client = boto3.client('lambda')",
            "lambda_client = boto3.client('lambda')\nstepfunctions_client = boto3.client('stepfunctions')"
        )

    # Find all lambda_client.invoke calls
    pattern = r"response = lambda_client\.invoke\(\s*FunctionName='([^']+)',\s*InvocationType='RequestResponse',\s*Payload=json\.dumps\(([^)]+)\)\s*\)"

    def replace_invocation(match):
        target_function = match.group(1)
        payload_var = match.group(2)

        workflow_arn = get_workflow_for_invocation(source_function, target_function)

        if not workflow_arn:
            # Can't convert, return original
            return match.group(0)

        # Create Step Functions invocation
        replacement = f'''# Start Step Functions workflow instead of direct Lambda invocation
        execution_name = f"{source_function}-{{uuid.uuid4().hex[:8]}}"
        response = stepfunctions_client.start_execution(
            stateMachineArn='{workflow_arn}',
            name=execution_name,
            input=json.dumps({payload_var})
        )

        # Note: Step Functions is async - execution continues in background
        # The workflow will handle posting to GL with automatic retry
        # Check execution status via: stepfunctions_client.describe_execution(executionArn=response['executionArn'])'''

        return replacement

    content = re.sub(pattern, replace_invocation, content, flags=re.DOTALL)

    return content

def process_lambda_file(file_path):
    """Process a single Lambda function file"""

    # Extract function name from path
    parts = file_path.parts
    if 'lambda' in parts:
        idx = parts.index('lambda')
        if idx + 1 < len(parts):
            source_function = parts[idx + 1]
        else:
            source_function = 'unknown'
    else:
        source_function = 'unknown'

    print(f"\nProcessing: {file_path}")
    print(f"  Source function: {source_function}")

    # Read file
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()

    # Check if it has lambda_client.invoke
    if 'lambda_client.invoke' not in content:
        print("  [SKIP] No Lambda invocations found")
        return False

    # Backup original
    backup_path = str(file_path) + '.pre-stepfunctions-backup'
    with open(backup_path, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f"  [BACKUP] Created: {backup_path}")

    # Convert
    new_content = convert_lambda_invocation_to_stepfunctions(content, source_function)

    if new_content != content:
        # Write updated content
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(new_content)
        print(f"  [CONVERTED] Updated to use Step Functions")
        return True
    else:
        print(f"  [NO CHANGE] Could not convert invocations")
        return False

def main():
    print("=" * 80)
    print("Lambda to Step Functions Converter")
    print("=" * 80)
    print("\nConverting Lambda functions to use Step Functions instead of direct invocations...")

    # Lambda files to process
    lambda_dir = Path('C:/aws/lambda')

    # Find all Lambda files with lambda_client.invoke
    import subprocess
    result = subprocess.run(
        ['find', str(lambda_dir), '-name', 'lambda_function.py', '-type', 'f'],
        capture_output=True,
        text=True
    )

    all_files = result.stdout.strip().split('\n')

    # Filter to only those with lambda_client.invoke
    result = subprocess.run(
        ['grep', '-l', 'lambda_client.invoke'] + all_files,
        capture_output=True,
        text=True
    )

    files_with_invocations = result.stdout.strip().split('\n')

    print(f"\nFound {len(files_with_invocations)} Lambda functions with direct invocations")

    converted_count = 0

    for file_path in files_with_invocations:
        if file_path and os.path.exists(file_path):
            if process_lambda_file(Path(file_path)):
                converted_count += 1

    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"Processed: {len(files_with_invocations)} files")
    print(f"Converted: {converted_count} files")
    print(f"Unchanged: {len(files_with_invocations) - converted_count} files")
    print("\n[NEXT STEP] Redeploy all converted Lambda functions")
    print("\nNote: Converted functions now use Step Functions for orchestration.")
    print("This provides automatic retry, error tracking, and complete audit trails.")

if __name__ == '__main__':
    main()
