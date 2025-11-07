@echo off
REM Deploy remaining Step Functions workflows - Batch deployment
REM Total: 32 more workflows to deploy

set ROLE_ARN=arn:aws:iam::838559287915:role/StepFunctions-ERP-Execution-Role
set REGION=eu-central-1

echo ========================================
echo Deploying Remaining Step Functions Workflows
echo ========================================
echo.

REM Batch 2: Inventory Orchestration Workflows (4)
echo [Batch 2] Deploying Inventory Orchestration Workflows...
echo.

aws stepfunctions create-state-machine --region %REGION% --name CashReceiptPostingWorkflow --definition file://C:\aws\step-functions\CashReceiptPostingWorkflow.json --role-arn %ROLE_ARN% 2>&1 | findstr /C:"stateMachineArn" /C:"StateMachineAlreadyExists" && echo ✅ CashReceiptPostingWorkflow || echo ❌ CashReceiptPostingWorkflow FAILED

aws stepfunctions create-state-machine --region %REGION% --name BankReconciliationWorkflow --definition file://C:\aws\step-functions\BankReconciliationWorkflow.json --role-arn %ROLE_ARN% 2>&1 | findstr /C:"stateMachineArn" /C:"StateMachineAlreadyExists" && echo ✅ BankReconciliationWorkflow || echo ❌ BankReconciliationWorkflow FAILED

aws stepfunctions create-state-machine --region %REGION% --name SalesOrderToInvoiceWorkflow --definition file://C:\aws\step-functions\SalesOrderToInvoiceWorkflow.json --role-arn %ROLE_ARN% 2>&1 | findstr /C:"stateMachineArn" /C:"StateMachineAlreadyExists" && echo ✅ SalesOrderToInvoiceWorkflow || echo ❌ SalesOrderToInvoiceWorkflow FAILED

aws stepfunctions create-state-machine --region %REGION% --name MonthlyDepreciationBatchWorkflow --definition file://C:\aws\step-functions\MonthlyDepreciationBatchWorkflow.json --role-arn %ROLE_ARN% 2>&1 | findstr /C:"stateMachineArn" /C:"StateMachineAlreadyExists" && echo ✅ MonthlyDepreciationBatchWorkflow || echo ❌ MonthlyDepreciationBatchWorkflow FAILED

echo.
echo ========================================
echo Deployment Complete!
echo ========================================
echo.
echo Run this command to see all deployed workflows:
echo aws stepfunctions list-state-machines --region %REGION% --query "stateMachines[*].[name]" --output table
