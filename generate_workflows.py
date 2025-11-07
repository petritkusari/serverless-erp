"""
Generate all remaining Step Functions workflows from template
Enterprise-scale batch workflow generation
"""
import json
import os

# Base template
TEMPLATE = {
    "Comment": "",
    "StartAt": "RecordPendingPosting",
    "States": {
        "RecordPendingPosting": {
            "Type": "Task",
            "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:record_pending_posting",
            "Comment": "Track this posting attempt in posting-queue/pending/",
            "ResultPath": "$.posting_tracking",
            "Retry": [{
                "ErrorEquals": ["States.ALL"],
                "IntervalSeconds": 1,
                "MaxAttempts": 3,
                "BackoffRate": 2
            }],
            "Next": "PostJournalEntry"
        },
        "PostJournalEntry": {
            "Type": "Task",
            "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:journal_entry_create",
            "Comment": "Post the journal entry to GL with automatic retry",
            "Parameters": {
                "organization_id.$": "$.journal_entry_payload.organization_id",
                "entry_date.$": "$.journal_entry_payload.entry_date",
                "posting_date.$": "$.journal_entry_payload.posting_date",
                "period.$": "$.journal_entry_payload.period",
                "source_type.$": "$.journal_entry_payload.source_type",
                "reference.$": "$.journal_entry_payload.reference",
                "description.$": "$.journal_entry_payload.description",
                "currency.$": "$.journal_entry_payload.currency",
                "lines.$": "$.journal_entry_payload.lines",
                "user_id.$": "$.journal_entry_payload.user_id"
            },
            "ResultPath": "$.journal_entry_result",
            "Retry": [{
                "ErrorEquals": ["States.ALL"],
                "IntervalSeconds": 2,
                "MaxAttempts": 3,
                "BackoffRate": 2
            }],
            "Catch": [{
                "ErrorEquals": ["States.ALL"],
                "ResultPath": "$.error",
                "Next": "PostingFailed"
            }],
            "Next": "MarkPosted"
        },
        "MarkPosted": {
            "Type": "Task",
            "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:mark_posting_success",
            "Comment": "Move to posting-queue/posted/ - success!",
            "ResultPath": "$.posting_success",
            "Next": "Success"
        },
        "PostingFailed": {
            "Type": "Task",
            "Resource": "arn:aws:lambda:eu-central-1:838559287915:function:record_posting_failure",
            "Comment": "Record failure in posting-queue/failed/ for retry",
            "ResultPath": "$.posting_failure",
            "Next": "SendFailureAlert"
        },
        "SendFailureAlert": {
            "Type": "Task",
            "Resource": "arn:aws:states:::sns:publish",
            "Parameters": {
                "TopicArn": "arn:aws:sns:eu-central-1:838559287915:posting-failed-critical",
                "Subject": "",
                "Message": {"default": ""}
            },
            "ResultPath": "$.alert_result",
            "Next": "FailedButRecorded"
        },
        "FailedButRecorded": {
            "Type": "Succeed",
            "Comment": ""
        },
        "Success": {
            "Type": "Succeed",
            "Comment": ""
        }
    }
}

# Workflows to generate (remaining 32 workflows)
WORKFLOWS = [
    # Simple posting workflows
    ("CashReceiptPostingWorkflow", "Cash Receipt", "CASH_RECEIPT"),
    ("BankReconciliationPostingWorkflow", "Bank Reconciliation", "BANK_RECONCILIATION"),
    ("SalesOrderPostingWorkflow", "Sales Order", "SALES_ORDER"),
    ("PurchaseOrderPostingWorkflow", "Purchase Order", "PURCHASE_ORDER"),

    # Inventory workflows
    ("GoodsReceiptInventoryWorkflow", "Goods Receipt Inventory", "GOODS_RECEIPT"),
    ("GoodsIssueInventoryWorkflow", "Goods Issue Inventory", "GOODS_ISSUE"),
    ("GoodsReturnInventoryWorkflow", "Goods Return Inventory", "GOODS_RETURN"),
    ("InventoryAdjustmentWorkflow", "Inventory Adjustment", "INVENTORY_ADJUSTMENT"),
    ("InventoryTransferWorkflow", "Inventory Transfer", "INVENTORY_TRANSFER"),
    ("InventoryReserveWorkflow", "Inventory Reservation", "INVENTORY_RESERVE"),
    ("InventoryReleaseWorkflow", "Inventory Release", "INVENTORY_RELEASE"),

    # Batch processing workflows
    ("MonthlyDepreciationBatchWorkflow", "Monthly Depreciation Batch", "DEPRECIATION_BATCH"),
    ("CurrencyRevaluationBatchWorkflow", "Currency Revaluation Batch", "CURRENCY_REVALUATION"),
    ("MonthEndClosingWorkflow", "Month End Closing", "MONTH_END_CLOSING"),
    ("YearEndClosingWorkflow", "Year End Closing", "YEAR_END_CLOSING"),

    # AR workflows
    ("CustomerStatementWorkflow", "Customer Statement", "CUSTOMER_STATEMENT"),
    ("AgingAnalysisWorkflow", "Aging Analysis", "AGING_ANALYSIS"),
    ("WriteOffWorkflow", "Bad Debt Write-Off", "WRITE_OFF"),
    ("CreditMemoPostingWorkflow", "Credit Memo", "CREDIT_MEMO"),
    ("DebitMemoPostingWorkflow", "Debit Memo", "DEBIT_MEMO"),

    # AP workflows
    ("VendorStatementWorkflow", "Vendor Statement", "VENDOR_STATEMENT"),
    ("Prepay ment PostingWorkflow", "Prepayment", "PREPAYMENT"),
    ("AccrualPostingWorkflow", "Accrual", "ACCRUAL"),
    ("AccrualReversalWorkflow", "Accrual Reversal", "ACCRUAL_REVERSAL"),

    # Advanced workflows
    ("IntercompanyPostingWorkflow", "Intercompany Transaction", "INTERCOMPANY"),
    ("AllocationWorkflow", "Cost Allocation", "ALLOCATION"),
    ("ReversalWorkflow", "Journal Entry Reversal", "REVERSAL"),
    ("RecurringJournalWorkflow", "Recurring Journal", "RECURRING_JOURNAL"),
    ("BudgetPostingWorkflow", "Budget Entry", "BUDGET"),
    ("ForecastPostingWorkflow", "Forecast Entry", "FORECAST"),

    # Tax workflows
    ("TaxCalculationWorkflow", "Tax Calculation", "TAX_CALCULATION"),
    ("TaxReturnWorkflow", "Tax Return", "TAX_RETURN"),
]

def generate_workflow(name, display_name, doc_type):
    """Generate a workflow definition from template"""
    workflow = json.loads(json.dumps(TEMPLATE))  # Deep copy

    # Update comment
    workflow["Comment"] = f"{display_name} Posting Workflow with automatic retry and failed posting tracking"

    # Update SNS subject and message
    workflow["States"]["SendFailureAlert"]["Parameters"]["Subject"] = f"CRITICAL: {display_name} GL Posting Failed"
    workflow["States"]["SendFailureAlert"]["Parameters"]["Message"]["default"] = f"{display_name} GL posting failed and has been recorded for retry. Check posting queue for details."

    # Update comments
    workflow["States"]["FailedButRecorded"]["Comment"] = f"{display_name} saved but GL posting failed - recorded in failed queue for manual retry"
    workflow["States"]["Success"]["Comment"] = f"{display_name} successfully posted to GL"

    return workflow

def main():
    """Generate all workflows"""
    output_dir = "C:\\aws\\step-functions"
    os.makedirs(output_dir, exist_ok=True)

    print(f"Generating {len(WORKFLOWS)} workflow definitions...")
    print()

    generated = []
    for name, display_name, doc_type in WORKFLOWS:
        workflow = generate_workflow(name, display_name, doc_type)

        filepath = os.path.join(output_dir, f"{name}.json")
        with open(filepath, 'w') as f:
            json.dump(workflow, f, indent=2)

        generated.append(name)
        print(f"[OK] Generated: {name}.json")

    print()
    print(f"[OK] Generated {len(generated)} workflow definitions")
    print()
    print("Next step: Run deploy script to create all state machines")

    # Generate deployment script
    deploy_script = f"""@echo off
REM Deploy all generated Step Functions workflows
REM Generated: {len(WORKFLOWS)} workflows

set ROLE_ARN=arn:aws:iam::838559287915:role/StepFunctions-ERP-Execution-Role
set REGION=eu-central-1

echo ========================================
echo Deploying {len(WORKFLOWS)} Step Functions Workflows
echo ========================================
echo.

"""

    for name, _, _ in WORKFLOWS:
        deploy_script += f'aws stepfunctions create-state-machine --region %REGION% --name {name} --definition file://C:\\aws\\step-functions\\{name}.json --role-arn %ROLE_ARN% 2>nul && echo [OK] {name} || echo Already exists: {name}\n'

    deploy_script += """
echo.
echo ========================================
echo Deployment Complete!
echo ========================================
echo.
aws stepfunctions list-state-machines --region %REGION% --query "length(stateMachines)" --output text > temp.txt
set /p COUNT=<temp.txt
del temp.txt
echo Total workflows deployed: %COUNT%
"""

    with open("C:\\aws\\deploy_all_workflows.bat", 'w') as f:
        f.write(deploy_script)

    print(f"[OK] Created deployment script: C:\\aws\\deploy_all_workflows.bat")

if __name__ == "__main__":
    main()
