@echo off
REM Deploy all generated Step Functions workflows
REM Generated: 32 workflows

set ROLE_ARN=arn:aws:iam::838559287915:role/StepFunctions-ERP-Execution-Role
set REGION=eu-central-1

echo ========================================
echo Deploying 32 Step Functions Workflows
echo ========================================
echo.

aws stepfunctions create-state-machine --region %REGION% --name CashReceiptPostingWorkflow --definition file://C:\aws\step-functions\CashReceiptPostingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] CashReceiptPostingWorkflow || echo Already exists: CashReceiptPostingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name BankReconciliationPostingWorkflow --definition file://C:\aws\step-functions\BankReconciliationPostingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] BankReconciliationPostingWorkflow || echo Already exists: BankReconciliationPostingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name SalesOrderPostingWorkflow --definition file://C:\aws\step-functions\SalesOrderPostingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] SalesOrderPostingWorkflow || echo Already exists: SalesOrderPostingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name PurchaseOrderPostingWorkflow --definition file://C:\aws\step-functions\PurchaseOrderPostingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] PurchaseOrderPostingWorkflow || echo Already exists: PurchaseOrderPostingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name GoodsReceiptInventoryWorkflow --definition file://C:\aws\step-functions\GoodsReceiptInventoryWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] GoodsReceiptInventoryWorkflow || echo Already exists: GoodsReceiptInventoryWorkflow
aws stepfunctions create-state-machine --region %REGION% --name GoodsIssueInventoryWorkflow --definition file://C:\aws\step-functions\GoodsIssueInventoryWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] GoodsIssueInventoryWorkflow || echo Already exists: GoodsIssueInventoryWorkflow
aws stepfunctions create-state-machine --region %REGION% --name GoodsReturnInventoryWorkflow --definition file://C:\aws\step-functions\GoodsReturnInventoryWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] GoodsReturnInventoryWorkflow || echo Already exists: GoodsReturnInventoryWorkflow
aws stepfunctions create-state-machine --region %REGION% --name InventoryAdjustmentWorkflow --definition file://C:\aws\step-functions\InventoryAdjustmentWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] InventoryAdjustmentWorkflow || echo Already exists: InventoryAdjustmentWorkflow
aws stepfunctions create-state-machine --region %REGION% --name InventoryTransferWorkflow --definition file://C:\aws\step-functions\InventoryTransferWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] InventoryTransferWorkflow || echo Already exists: InventoryTransferWorkflow
aws stepfunctions create-state-machine --region %REGION% --name InventoryReserveWorkflow --definition file://C:\aws\step-functions\InventoryReserveWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] InventoryReserveWorkflow || echo Already exists: InventoryReserveWorkflow
aws stepfunctions create-state-machine --region %REGION% --name InventoryReleaseWorkflow --definition file://C:\aws\step-functions\InventoryReleaseWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] InventoryReleaseWorkflow || echo Already exists: InventoryReleaseWorkflow
aws stepfunctions create-state-machine --region %REGION% --name MonthlyDepreciationBatchWorkflow --definition file://C:\aws\step-functions\MonthlyDepreciationBatchWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] MonthlyDepreciationBatchWorkflow || echo Already exists: MonthlyDepreciationBatchWorkflow
aws stepfunctions create-state-machine --region %REGION% --name CurrencyRevaluationBatchWorkflow --definition file://C:\aws\step-functions\CurrencyRevaluationBatchWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] CurrencyRevaluationBatchWorkflow || echo Already exists: CurrencyRevaluationBatchWorkflow
aws stepfunctions create-state-machine --region %REGION% --name MonthEndClosingWorkflow --definition file://C:\aws\step-functions\MonthEndClosingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] MonthEndClosingWorkflow || echo Already exists: MonthEndClosingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name YearEndClosingWorkflow --definition file://C:\aws\step-functions\YearEndClosingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] YearEndClosingWorkflow || echo Already exists: YearEndClosingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name CustomerStatementWorkflow --definition file://C:\aws\step-functions\CustomerStatementWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] CustomerStatementWorkflow || echo Already exists: CustomerStatementWorkflow
aws stepfunctions create-state-machine --region %REGION% --name AgingAnalysisWorkflow --definition file://C:\aws\step-functions\AgingAnalysisWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] AgingAnalysisWorkflow || echo Already exists: AgingAnalysisWorkflow
aws stepfunctions create-state-machine --region %REGION% --name WriteOffWorkflow --definition file://C:\aws\step-functions\WriteOffWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] WriteOffWorkflow || echo Already exists: WriteOffWorkflow
aws stepfunctions create-state-machine --region %REGION% --name CreditMemoPostingWorkflow --definition file://C:\aws\step-functions\CreditMemoPostingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] CreditMemoPostingWorkflow || echo Already exists: CreditMemoPostingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name DebitMemoPostingWorkflow --definition file://C:\aws\step-functions\DebitMemoPostingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] DebitMemoPostingWorkflow || echo Already exists: DebitMemoPostingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name VendorStatementWorkflow --definition file://C:\aws\step-functions\VendorStatementWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] VendorStatementWorkflow || echo Already exists: VendorStatementWorkflow
aws stepfunctions create-state-machine --region %REGION% --name Prepay ment PostingWorkflow --definition file://C:\aws\step-functions\Prepay ment PostingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] Prepay ment PostingWorkflow || echo Already exists: Prepay ment PostingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name AccrualPostingWorkflow --definition file://C:\aws\step-functions\AccrualPostingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] AccrualPostingWorkflow || echo Already exists: AccrualPostingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name AccrualReversalWorkflow --definition file://C:\aws\step-functions\AccrualReversalWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] AccrualReversalWorkflow || echo Already exists: AccrualReversalWorkflow
aws stepfunctions create-state-machine --region %REGION% --name IntercompanyPostingWorkflow --definition file://C:\aws\step-functions\IntercompanyPostingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] IntercompanyPostingWorkflow || echo Already exists: IntercompanyPostingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name AllocationWorkflow --definition file://C:\aws\step-functions\AllocationWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] AllocationWorkflow || echo Already exists: AllocationWorkflow
aws stepfunctions create-state-machine --region %REGION% --name ReversalWorkflow --definition file://C:\aws\step-functions\ReversalWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] ReversalWorkflow || echo Already exists: ReversalWorkflow
aws stepfunctions create-state-machine --region %REGION% --name RecurringJournalWorkflow --definition file://C:\aws\step-functions\RecurringJournalWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] RecurringJournalWorkflow || echo Already exists: RecurringJournalWorkflow
aws stepfunctions create-state-machine --region %REGION% --name BudgetPostingWorkflow --definition file://C:\aws\step-functions\BudgetPostingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] BudgetPostingWorkflow || echo Already exists: BudgetPostingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name ForecastPostingWorkflow --definition file://C:\aws\step-functions\ForecastPostingWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] ForecastPostingWorkflow || echo Already exists: ForecastPostingWorkflow
aws stepfunctions create-state-machine --region %REGION% --name TaxCalculationWorkflow --definition file://C:\aws\step-functions\TaxCalculationWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] TaxCalculationWorkflow || echo Already exists: TaxCalculationWorkflow
aws stepfunctions create-state-machine --region %REGION% --name TaxReturnWorkflow --definition file://C:\aws\step-functions\TaxReturnWorkflow.json --role-arn %ROLE_ARN% 2>nul && echo [OK] TaxReturnWorkflow || echo Already exists: TaxReturnWorkflow

echo.
echo ========================================
echo Deployment Complete!
echo ========================================
echo.
aws stepfunctions list-state-machines --region %REGION% --query "length(stateMachines)" --output text > temp.txt
set /p COUNT=<temp.txt
del temp.txt
echo Total workflows deployed: %COUNT%
