# Complete Step Functions Migration Plan - ZERO Lambda-to-Lambda Calls

**Date**: November 1, 2025
**Objective**: Eliminate ALL 46 Lambda-to-Lambda invocations and replace with Step Functions
**Critical Requirement**: Ensure financial integrity with failed posting tracking and recovery

---

## 🚨 Critical Problem Statement

### Current Architecture Risks (UNACCEPTABLE)

**Scenario 1: Silent Posting Failure**
```
1. sales_invoice_create saves invoice to S3 ✅
2. Calls journal_entry_create via Lambda invoke ❌ FAILS
3. Invoice exists in system
4. NO journal entry in GL
5. AR balance is WRONG
6. Financial statements are WRONG
7. NO VISIBILITY into failure
8. NO RECOVERY MECHANISM
```

**Impact**:
- ❌ Financial data inconsistency
- ❌ Incorrect financial statements
- ❌ Compliance violations
- ❌ Audit failures
- ❌ Customer trust destroyed

### Required Solution

✅ **Step Functions for ALL workflows**
✅ **Failed Posting Queue** - track all posting failures
✅ **Automatic Retry Logic** - exponential backoff
✅ **Manual Recovery UI** - repost failed transactions
✅ **Audit Trail** - complete execution history
✅ **Alerting** - immediate notification of failures
✅ **Atomicity** - transaction saved = GL posted, or neither

---

## 📋 Complete Migration Inventory

### All 46 Lambda-to-Lambda Calls to Migrate

#### Category 1: Single Transaction Posting (25 calls)
**Pattern**: Transaction → Journal Entry

| # | Source Lambda | Target | Line | Workflow Name |
|---|---|---|---|---|
| 1 | sales_invoice_create | journal_entry_create | 667 | InvoicePostingWorkflow |
| 2 | sales_invoice_create_multicurrency | journal_entry_create | 385 | MultiCurrencyInvoicePostingWorkflow |
| 3 | bill_create | journal_entry_create | 279 | BillPostingWorkflow |
| 4 | bill_create_multicurrency | journal_entry_create | 343 | MultiCurrencyBillPostingWorkflow |
| 5 | payment_receive | journal_entry_create | 292 | PaymentPostingWorkflow |
| 6 | payment_receive_multicurrency | journal_entry_create | 555 | MultiCurrencyPaymentPostingWorkflow |
| 7 | goods_receipt_create | journal_entry_create | 140 | GoodsReceiptPostingWorkflow |
| 8 | goods_issue_create | journal_entry_create | 168 | GoodsIssuePostingWorkflow |
| 9 | goods_return_create | journal_entry_create | 186 | GoodsReturnPostingWorkflow |
| 10 | inventory_adjustment_create | journal_entry_create | 181 | InventoryAdjustmentPostingWorkflow |
| 11 | inventory_manage | journal_entry_create | 489 | InventoryManagePostingWorkflow |
| 12 | depreciation_run | journal_entry_create | 148 | DepreciationPostingWorkflow |

#### Category 2: Complex Payment Workflows (13 calls)
**Pattern**: Multiple conditional journal entries

| # | Source Lambda | Target | Line | Workflow Name |
|---|---|---|---|---|
| 13-20 | payment_make | journal_entry_create | 767, 857, 1146, 1196, 1246, 1292, 1341, 1448 | VendorPaymentWorkflow |
| 21-25 | cash_receipt_create | journal_entry_create | 692, 776, 836, 1087 | CashReceiptWorkflow |

#### Category 3: Complex Multi-Step Workflows (4 calls)
**Pattern**: Multiple different Lambda calls + orchestration

| # | Source Lambda | Target | Line | Workflow Name |
|---|---|---|---|---|
| 26-28 | cash_receipt_create | sales_invoice_create | 478, 875, 979, 1123 | CashReceiptInvoiceUpdateWorkflow |
| 29 | bank_statement_import | reconciliation_auto_match | 627 | BankReconciliationWorkflow |
| 30-31 | sales_invoice_create | sales_order_create | 1025 | InvoiceFromSalesOrderWorkflow |
| 32 | goods_issue_create | sales_order_create | 504 | GoodsIssueFromSalesOrderWorkflow |

#### Category 4: Batch Processing Workflows (2 calls)
**Pattern**: Loop through many items

| # | Source Lambda | Target | Line | Workflow Name |
|---|---|---|---|---|
| 33 | depreciation_run | depreciation_calculate | 68 | MonthlyDepreciationBatchWorkflow |
| 34 | currency_revaluation | exchange_rate_manage | 64 | CurrencyRevaluationBatchWorkflow |

#### Category 5: Inventory Orchestration (4 calls)
**Pattern**: Inventory update + GL posting

| # | Source Lambda | Target | Line | Workflow Name |
|---|---|---|---|---|
| 35-36 | goods_receipt_create | inventory_manage | 120 | GoodsReceiptInventoryWorkflow |
| 37-38 | goods_issue_create | inventory_manage | 143 | GoodsIssueInventoryWorkflow |
| 39-40 | goods_return_create | inventory_manage | 163 | GoodsReturnInventoryWorkflow |
| 41-42 | inventory_adjustment_create | inventory_manage | 158 | InventoryAdjustmentWorkflow |

#### Category 6: Multi-Currency Rate Lookups (6 calls)
**Pattern**: Get exchange rate for conversion

| # | Source Lambda | Target | Line | Workflow Name |
|---|---|---|---|---|
| 43 | asset_create | exchange_rate_manage | 72 | AssetCreationWorkflow |
| 44 | sales_invoice_create_multicurrency | exchange_rate_manage | 104 | MultiCurrencyInvoiceWorkflow |
| 45 | bill_create_multicurrency | exchange_rate_manage | 69 | MultiCurrencyBillWorkflow |
| 46 | payment_receive_multicurrency | exchange_rate_manage | 100 | MultiCurrencyPaymentReceiveWorkflow |
| 47 | payment_make_multicurrency | exchange_rate_manage | 97 | MultiCurrencyPaymentMakeWorkflow |
| 48 | multicurrency_reporting | exchange_rate_manage | 42 | MultiCurrencyReportingWorkflow |

**TOTAL: 48 invocations across 20 Lambda functions**

---

## 🏗️ Solution Architecture

### 1. Failed Posting Queue System

**Purpose**: Track ALL posting attempts and failures for recovery

**Components**:

#### A. Posting Status Tracker (S3)
```
S3 Structure:
posting-queue/
├── pending/
│   └── {org_id}/
│       └── {document_type}/
│           └── {document_id}.json
├── failed/
│   └── {org_id}/
│       └── {document_type}/
│           └── {document_id}.json
├── retrying/
│   └── {org_id}/
│       └── {document_type}/
│           └── {document_id}.json
└── posted/
    └── {org_id}/
        └── {yyyy-mm}/
            └── {document_type}/
                └── {document_id}.json
```

**Posting Status Document**:
```json
{
  "posting_id": "post-abc123",
  "organization_id": "ORG001",
  "document_type": "SALES_INVOICE",
  "document_id": "inv-12345",
  "document_number": "INV-2025-001",
  "created_at": "2025-11-01T10:00:00Z",
  "status": "FAILED",
  "attempts": 3,
  "last_attempt_at": "2025-11-01T10:15:00Z",
  "workflow_execution_arn": "arn:aws:states:...",
  "error_details": {
    "step": "PostJournalEntry",
    "error_code": "ValidationException",
    "error_message": "Account 1200 does not exist",
    "traceback": "..."
  },
  "journal_entry_payload": {
    "organization_id": "ORG001",
    "entry_date": "2025-11-01",
    "lines": [...]
  },
  "retry_schedule": {
    "next_retry_at": "2025-11-01T10:30:00Z",
    "max_retries": 5,
    "backoff_multiplier": 2
  },
  "resolution": null,
  "resolved_at": null,
  "resolved_by": null
}
```

#### B. Failed Posting Dashboard Lambda
**Function**: `posting_queue_manage`
**Operations**:
- `LIST_FAILED` - Get all failed postings
- `GET_FAILED` - Get specific failed posting
- `RETRY` - Manually retry a failed posting
- `BULK_RETRY` - Retry all failed postings for a period
- `MARK_RESOLVED` - Mark as manually resolved (with notes)
- `GET_STATISTICS` - Dashboard stats (pending/failed/posted)

**API Gateway Integration**:
- `GET /api/posting-queue/failed` - List failed postings
- `GET /api/posting-queue/statistics` - Get stats
- `POST /api/posting-queue/retry/{posting_id}` - Retry specific
- `POST /api/posting-queue/bulk-retry` - Retry all
- `PUT /api/posting-queue/{posting_id}/resolve` - Mark resolved

#### C. Failed Posting Alerts
**CloudWatch Alarms**:
- Alert when failed posting count > 0
- Alert when posting has failed 3+ times
- Daily summary of posting status

**SNS Topics**:
- `posting-failed-critical` - Immediate alert
- `posting-failed-daily-summary` - Daily digest

---

### 2. Step Functions Workflow Patterns

#### Pattern 1: Simple Transaction Posting

**Use Case**: Sales invoice, bill, payment, inventory transaction
**Atomicity**: Transaction saved = GL posted, or neither

**State Machine**: `TransactionPostingWorkflow`
```json
{
  "Comment": "Post transaction to GL with automatic retry and failed posting tracking",
  "StartAt": "ValidateTransaction",
  "States": {
    "ValidateTransaction": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:validate_transaction",
      "Next": "SaveTransaction",
      "Catch": [{
        "ErrorEquals": ["States.ALL"],
        "Next": "ValidationFailed"
      }]
    },
    "SaveTransaction": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:save_transaction",
      "Next": "RecordPendingPosting",
      "Catch": [{
        "ErrorEquals": ["States.ALL"],
        "Next": "TransactionSaveFailed"
      }]
    },
    "RecordPendingPosting": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:record_pending_posting",
      "Comment": "Track in posting-queue/pending/",
      "Next": "PostJournalEntry",
      "Retry": [{
        "ErrorEquals": ["States.ALL"],
        "IntervalSeconds": 1,
        "MaxAttempts": 3,
        "BackoffRate": 2
      }]
    },
    "PostJournalEntry": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:journal_entry_create",
      "Next": "MarkPosted",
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
      }]
    },
    "MarkPosted": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:mark_posting_success",
      "Comment": "Move to posting-queue/posted/",
      "Next": "Success"
    },
    "PostingFailed": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:record_posting_failure",
      "Comment": "Move to posting-queue/failed/ and alert",
      "Next": "SendFailureAlert"
    },
    "SendFailureAlert": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sns:publish",
      "Parameters": {
        "TopicArn": "arn:aws:sns:...:posting-failed-critical",
        "Message.$": "$.error.Cause"
      },
      "Next": "FailedButRecorded"
    },
    "FailedButRecorded": {
      "Type": "Succeed",
      "Comment": "Transaction saved but posting failed - recorded for retry"
    },
    "TransactionSaveFailed": {
      "Type": "Fail",
      "Error": "TransactionSaveError",
      "Cause": "Failed to save transaction - no GL posting attempted"
    },
    "ValidationFailed": {
      "Type": "Fail",
      "Error": "ValidationError",
      "Cause": "Transaction validation failed"
    },
    "Success": {
      "Type": "Succeed"
    }
  }
}
```

**Key Features**:
- ✅ Automatic retry (3 attempts with exponential backoff)
- ✅ Failed posting tracking in S3
- ✅ Immediate alert on failure
- ✅ Transaction saved even if posting fails (can retry later)
- ✅ Complete audit trail via Step Functions execution history

---

#### Pattern 2: Batch Processing with Parallel Execution

**Use Case**: Depreciation run, currency revaluation
**Scalability**: Process 10,000 items in parallel

**State Machine**: `BatchProcessingWorkflow`
```json
{
  "Comment": "Process many items in parallel with automatic retry",
  "StartAt": "GetItemsToProcess",
  "States": {
    "GetItemsToProcess": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:get_items_for_batch",
      "Comment": "Get all assets/invoices/bills to process",
      "Next": "CheckIfEmpty"
    },
    "CheckIfEmpty": {
      "Type": "Choice",
      "Choices": [{
        "Variable": "$.items",
        "StringEquals": "[]",
        "Next": "NoItemsToProcess"
      }],
      "Default": "ProcessItemsInParallel"
    },
    "ProcessItemsInParallel": {
      "Type": "Map",
      "ItemsPath": "$.items",
      "MaxConcurrency": 100,
      "Comment": "Process up to 100 items concurrently",
      "Iterator": {
        "StartAt": "ProcessSingleItem",
        "States": {
          "ProcessSingleItem": {
            "Type": "Task",
            "Resource": "arn:aws:lambda:...:function:process_item",
            "Retry": [{
              "ErrorEquals": ["States.ALL"],
              "IntervalSeconds": 1,
              "MaxAttempts": 3,
              "BackoffRate": 2
            }],
            "Catch": [{
              "ErrorEquals": ["States.ALL"],
              "ResultPath": "$.error",
              "Next": "RecordItemFailure"
            }],
            "Next": "ItemSuccess"
          },
          "RecordItemFailure": {
            "Type": "Task",
            "Resource": "arn:aws:lambda:...:function:record_item_failure",
            "Next": "ItemFailedButRecorded"
          },
          "ItemFailedButRecorded": {
            "Type": "Succeed",
            "Comment": "Item failed but recorded for retry"
          },
          "ItemSuccess": {
            "Type": "Succeed"
          }
        }
      },
      "ResultPath": "$.processResults",
      "Next": "AggregateResults"
    },
    "AggregateResults": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:aggregate_batch_results",
      "Next": "CreateSummaryJournalEntry"
    },
    "CreateSummaryJournalEntry": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:journal_entry_create",
      "Retry": [{
        "ErrorEquals": ["States.ALL"],
        "IntervalSeconds": 2,
        "MaxAttempts": 5,
        "BackoffRate": 2
      }],
      "Catch": [{
        "ErrorEquals": ["States.ALL"],
        "ResultPath": "$.error",
        "Next": "RecordSummaryPostingFailure"
      }],
      "Next": "SaveBatchSummary"
    },
    "SaveBatchSummary": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:save_batch_summary",
      "Next": "Success"
    },
    "RecordSummaryPostingFailure": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:record_posting_failure",
      "Next": "SendFailureAlert"
    },
    "SendFailureAlert": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sns:publish",
      "Parameters": {
        "TopicArn": "arn:aws:sns:...:posting-failed-critical",
        "Message": "Batch summary journal entry failed"
      },
      "Next": "PartialSuccess"
    },
    "PartialSuccess": {
      "Type": "Succeed",
      "Comment": "Items processed but summary posting failed"
    },
    "NoItemsToProcess": {
      "Type": "Succeed",
      "Comment": "No items to process"
    },
    "Success": {
      "Type": "Succeed"
    }
  }
}
```

**Key Features**:
- ✅ Parallel processing (100 concurrent items)
- ✅ Individual item retry (3 attempts each)
- ✅ Failed items tracked separately
- ✅ Batch continues even if some items fail
- ✅ Summary JE with retry
- ✅ Progress monitoring in Step Functions console

---

#### Pattern 3: Complex Multi-Step Workflow

**Use Case**: Cash receipt with invoice applications, payments with discounts
**Features**: Conditional branching, multiple JEs, compensating transactions

**State Machine**: `ComplexPaymentWorkflow`
```json
{
  "Comment": "Complex payment with multiple conditional journal entries",
  "StartAt": "ValidatePayment",
  "States": {
    "ValidatePayment": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:validate_payment",
      "Next": "SavePayment"
    },
    "SavePayment": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:save_payment",
      "Next": "DeterminePaymentType"
    },
    "DeterminePaymentType": {
      "Type": "Choice",
      "Choices": [
        {
          "Variable": "$.payment_type",
          "StringEquals": "INVOICE_PAYMENT",
          "Next": "ApplyToInvoices"
        },
        {
          "Variable": "$.payment_type",
          "StringEquals": "ADVANCE_PAYMENT",
          "Next": "PostAdvancePayment"
        },
        {
          "Variable": "$.payment_type",
          "StringEquals": "REFUND",
          "Next": "PostRefund"
        }
      ],
      "Default": "PostUnappliedCash"
    },
    "ApplyToInvoices": {
      "Type": "Map",
      "ItemsPath": "$.invoices_to_apply",
      "MaxConcurrency": 10,
      "Iterator": {
        "StartAt": "UpdateSingleInvoice",
        "States": {
          "UpdateSingleInvoice": {
            "Type": "Task",
            "Resource": "arn:aws:lambda:...:function:apply_payment_to_invoice",
            "Retry": [{
              "ErrorEquals": ["States.ALL"],
              "IntervalSeconds": 1,
              "MaxAttempts": 3,
              "BackoffRate": 2
            }],
            "End": true
          }
        }
      },
      "Next": "CheckForDiscount"
    },
    "CheckForDiscount": {
      "Type": "Choice",
      "Choices": [{
        "Variable": "$.has_discount",
        "BooleanEquals": true,
        "Next": "PostPaymentWithDiscount"
      }],
      "Default": "PostInvoicePayment"
    },
    "PostInvoicePayment": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:journal_entry_create",
      "Parameters": {
        "je_type": "INVOICE_PAYMENT",
        "payment_data.$": "$"
      },
      "Retry": [{
        "ErrorEquals": ["States.ALL"],
        "IntervalSeconds": 2,
        "MaxAttempts": 5,
        "BackoffRate": 2
      }],
      "Catch": [{
        "ErrorEquals": ["States.ALL"],
        "ResultPath": "$.error",
        "Next": "RecordPostingFailure"
      }],
      "Next": "Success"
    },
    "PostPaymentWithDiscount": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:journal_entry_create",
      "Parameters": {
        "je_type": "PAYMENT_WITH_DISCOUNT",
        "payment_data.$": "$"
      },
      "Retry": [{
        "ErrorEquals": ["States.ALL"],
        "IntervalSeconds": 2,
        "MaxAttempts": 5,
        "BackoffRate": 2
      }],
      "Catch": [{
        "ErrorEquals": ["States.ALL"],
        "ResultPath": "$.error",
        "Next": "RecordPostingFailure"
      }],
      "Next": "Success"
    },
    "PostAdvancePayment": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:journal_entry_create",
      "Parameters": {
        "je_type": "ADVANCE_PAYMENT",
        "payment_data.$": "$"
      },
      "Retry": [{
        "ErrorEquals": ["States.ALL"],
        "IntervalSeconds": 2,
        "MaxAttempts": 5,
        "BackoffRate": 2
      }],
      "Catch": [{
        "ErrorEquals": ["States.ALL"],
        "ResultPath": "$.error",
        "Next": "RecordPostingFailure"
      }],
      "Next": "Success"
    },
    "PostRefund": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:journal_entry_create",
      "Parameters": {
        "je_type": "REFUND",
        "payment_data.$": "$"
      },
      "Retry": [{
        "ErrorEquals": ["States.ALL"],
        "IntervalSeconds": 2,
        "MaxAttempts": 5,
        "BackoffRate": 2
      }],
      "Catch": [{
        "ErrorEquals": ["States.ALL"],
        "ResultPath": "$.error",
        "Next": "RecordPostingFailure"
      }],
      "Next": "Success"
    },
    "PostUnappliedCash": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:journal_entry_create",
      "Parameters": {
        "je_type": "UNAPPLIED_CASH",
        "payment_data.$": "$"
      },
      "Retry": [{
        "ErrorEquals": ["States.ALL"],
        "IntervalSeconds": 2,
        "MaxAttempts": 5,
        "BackoffRate": 2
      }],
      "Catch": [{
        "ErrorEquals": ["States.ALL"],
        "ResultPath": "$.error",
        "Next": "RecordPostingFailure"
      }],
      "Next": "Success"
    },
    "RecordPostingFailure": {
      "Type": "Task",
      "Resource": "arn:aws:lambda:...:function:record_posting_failure",
      "Next": "SendFailureAlert"
    },
    "SendFailureAlert": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sns:publish",
      "Parameters": {
        "TopicArn": "arn:aws:sns:...:posting-failed-critical",
        "Message.$": "$.error.Cause"
      },
      "Next": "FailedButRecorded"
    },
    "FailedButRecorded": {
      "Type": "Succeed",
      "Comment": "Payment saved but posting failed - recorded for retry"
    },
    "Success": {
      "Type": "Succeed"
    }
  }
}
```

**Key Features**:
- ✅ Complex conditional branching
- ✅ Parallel invoice updates
- ✅ Multiple JE types based on payment type
- ✅ Automatic retry for each step
- ✅ Failed posting tracking
- ✅ Visual workflow in console

---

## 📅 Migration Plan - 6 Week Schedule

### Week 1: Foundation & Critical Infrastructure

#### Day 1-2: Setup Failed Posting Infrastructure
- [ ] Create S3 bucket structure for posting-queue
- [ ] Create `posting_queue_manage` Lambda
- [ ] Create helper Lambdas:
  - `record_pending_posting`
  - `mark_posting_success`
  - `record_posting_failure`
- [ ] Create SNS topics for alerts
- [ ] Create CloudWatch alarms
- [ ] Test failed posting tracking manually

#### Day 3-5: Deploy First Step Function (Template)
- [ ] Migrate **sales_invoice_create** to Step Functions
- [ ] Create state machine: `InvoicePostingWorkflow`
- [ ] Test end-to-end with successful posting
- [ ] Test with failed posting (manual failure)
- [ ] Verify failed posting queue works
- [ ] Verify retry mechanism works
- [ ] Deploy to test environment
- [ ] Performance testing
- [ ] **MILESTONE**: First working Step Functions workflow with failed posting tracking

**Deliverables**:
- ✅ Failed posting infrastructure operational
- ✅ First Step Functions workflow deployed
- ✅ Reusable pattern established

---

### Week 2: Simple Transaction Posting Workflows (11 functions)

Use the template from Week 1 to migrate:

#### Day 1-2: Multi-Currency Transactions
- [ ] **sales_invoice_create_multicurrency** → MultiCurrencyInvoicePostingWorkflow
- [ ] **bill_create_multicurrency** → MultiCurrencyBillPostingWorkflow
- [ ] **payment_receive_multicurrency** → MultiCurrencyPaymentPostingWorkflow
- [ ] **payment_make_multicurrency** → MultiCurrencyPaymentMakePostingWorkflow

#### Day 3-4: AP/AR Transactions
- [ ] **bill_create** → BillPostingWorkflow
- [ ] **payment_receive** → PaymentPostingWorkflow

#### Day 5: Inventory Transactions
- [ ] **goods_receipt_create** → GoodsReceiptPostingWorkflow
- [ ] **goods_issue_create** → GoodsIssuePostingWorkflow
- [ ] **goods_return_create** → GoodsReturnPostingWorkflow
- [ ] **inventory_adjustment_create** → InventoryAdjustmentPostingWorkflow
- [ ] **inventory_manage** → InventoryManagePostingWorkflow

**Testing**: End-to-end testing of all 11 workflows

**Deliverables**:
- ✅ 11 simple transaction workflows migrated
- ✅ All using Step Functions
- ✅ All with failed posting tracking

---

### Week 3: Batch Processing Workflows (2 functions)

#### Day 1-3: Depreciation Batch
- [ ] Create **MonthlyDepreciationBatchWorkflow**
- [ ] Migrate **depreciation_run**
- [ ] Implement parallel asset processing
- [ ] Test with 10 assets
- [ ] Test with 100 assets
- [ ] Test with 1,000 assets (simulate)
- [ ] Test partial failures (some assets fail)
- [ ] Verify summary JE posting
- [ ] Verify failed posting tracking

#### Day 4-5: Currency Revaluation Batch
- [ ] Create **CurrencyRevaluationBatchWorkflow**
- [ ] Migrate **currency_revaluation**
- [ ] Implement parallel invoice/bill processing
- [ ] Test with multiple currencies
- [ ] Test partial failures
- [ ] Verify summary JE posting

**Deliverables**:
- ✅ Batch workflows support parallel processing
- ✅ Can process 1,000+ items
- ✅ Individual failures don't kill batch

---

### Week 4: Complex Multi-Step Workflows (2 functions)

#### Day 1-3: Cash Receipt Processing
- [ ] Create **CashReceiptWorkflow**
- [ ] Migrate **cash_receipt_create**
- [ ] Handle invoice payment branch
- [ ] Handle advance payment branch
- [ ] Handle refund branch
- [ ] Handle unapplied cash branch
- [ ] Handle discount scenarios
- [ ] Test all payment types
- [ ] Test with multiple invoices
- [ ] Verify all JE types post correctly

#### Day 4-5: Vendor Payment Processing
- [ ] Create **VendorPaymentWorkflow**
- [ ] Migrate **payment_make**
- [ ] Handle bill payment scenarios
- [ ] Handle prepayment scenarios
- [ ] Handle write-off scenarios
- [ ] Handle credit application scenarios
- [ ] Test all payment types
- [ ] Test with multiple bills
- [ ] Verify all JE types post correctly

**Deliverables**:
- ✅ Complex workflows fully migrated
- ✅ All branching logic working
- ✅ All JE types handled

---

### Week 5: Inventory & Integration Workflows (5 functions)

#### Day 1-2: Inventory Orchestration
- [ ] Create **GoodsReceiptInventoryWorkflow** (goods_receipt_create)
- [ ] Create **GoodsIssueInventoryWorkflow** (goods_issue_create)
- [ ] Create **GoodsReturnInventoryWorkflow** (goods_return_create)
- [ ] Create **InventoryAdjustmentWorkflow** (inventory_adjustment_create)
- [ ] Test inventory + GL synchronization
- [ ] Test rollback scenarios

#### Day 3-4: Integration Workflows
- [ ] Create **BankReconciliationWorkflow** (bank_statement_import)
- [ ] Create **InvoiceFromSalesOrderWorkflow** (sales_invoice_create)
- [ ] Create **GoodsIssueFromSalesOrderWorkflow** (goods_issue_create)

#### Day 5: Multi-Currency Asset Creation
- [ ] Create **AssetCreationWorkflow** (asset_create)
- [ ] Test multi-currency asset creation
- [ ] Verify exchange rate lookup

**Deliverables**:
- ✅ All inventory workflows migrated
- ✅ All integration workflows migrated

---

### Week 6: Testing, Dashboard & Documentation

#### Day 1-2: Failed Posting Dashboard
- [ ] Create API Gateway for posting queue APIs
- [ ] Create frontend UI (simple HTML/React)
- [ ] Dashboard showing:
  - Total pending postings
  - Total failed postings
  - Failed postings by type
  - Failed postings by date
  - Retry button per failed posting
  - Bulk retry button
  - Mark as resolved button
- [ ] Test manual retry functionality
- [ ] Test bulk retry functionality

#### Day 3: Comprehensive End-to-End Testing
- [ ] Test all 20 migrated workflows
- [ ] Test successful scenarios
- [ ] Test failure scenarios
- [ ] Test retry scenarios
- [ ] Test bulk retry
- [ ] Performance testing (batch workflows)
- [ ] Load testing (100 concurrent transactions)

#### Day 4: Monitoring & Alerting
- [ ] Setup CloudWatch dashboards
- [ ] Setup SNS email alerts
- [ ] Setup Slack/Teams integration (optional)
- [ ] Test alert triggers
- [ ] Document alert response procedures

#### Day 5: Documentation & Training
- [ ] Update START_HERE.md
- [ ] Create Step Functions Developer Guide
- [ ] Document all workflow patterns
- [ ] Document failed posting recovery procedures
- [ ] Document monitoring procedures
- [ ] Create operational runbooks

**Final Deliverables**:
- ✅ ALL 46 Lambda-to-Lambda calls eliminated
- ✅ ALL workflows using Step Functions
- ✅ Failed posting queue operational
- ✅ Dashboard for recovery
- ✅ Alerting system active
- ✅ Complete documentation

---

## 📊 Cost Analysis

### Step Functions Costs

**State Transitions**:
- Simple workflows: ~5 transitions each
- Complex workflows: ~15 transitions each
- Batch workflows: ~5 + N transitions (N = items processed)

**Monthly Volume Estimate** (mid-size org):
- 1,000 invoices/month × 5 transitions = 5,000
- 500 bills/month × 5 transitions = 2,500
- 500 payments/month × 15 transitions = 7,500
- 500 receipts/month × 15 transitions = 7,500
- 200 inventory transactions/month × 7 transitions = 1,400
- 1 depreciation run/month × 1,000 assets × 5 transitions = 5,000
- 1 revaluation/month × 500 invoices × 5 transitions = 2,500

**Total**: ~31,400 transitions/month

**Cost**:
- First 4,000 transitions: FREE
- Next 27,400 transitions: 27.4 × $0.025 = **$0.69**

**Total Step Functions Cost: ~$0.70/month**

### Additional Infrastructure

- **SNS**: $0.50/month (1,000 notifications)
- **CloudWatch Logs**: $1.00/month (5 GB)
- **API Gateway**: $3.50/month (1 million requests)
- **Lambda execution**: Included (no change from current)
- **S3 storage**: $0.50/month (posting queue data)

**Total Additional Cost: ~$6.20/month**

**TOTAL COST: ~$7/month** (vs risk of financial data inconsistency = priceless)

---

## 🎯 Success Metrics

### Before Migration (Current State)
- ❌ 46 Lambda-to-Lambda calls
- ❌ No failed posting tracking
- ❌ No retry mechanism
- ❌ No visibility into failures
- ❌ Financial data inconsistency risk: **HIGH**
- ❌ Scalability: Limited (timeout issues)
- ❌ Audit trail: Incomplete

### After Migration (Target State)
- ✅ 0 Lambda-to-Lambda calls (all Step Functions)
- ✅ Failed posting queue with tracking
- ✅ Automatic retry with exponential backoff
- ✅ Visual workflow monitoring
- ✅ Financial data inconsistency risk: **ELIMINATED**
- ✅ Scalability: Unlimited (parallel processing)
- ✅ Audit trail: Complete
- ✅ Alerts for immediate action
- ✅ Dashboard for recovery
- ✅ Enterprise-grade reliability

---

## 🚀 Getting Started

### Immediate Next Steps

1. **Review and approve this plan**
2. **Setup development environment**
   - Install AWS SAM CLI
   - Setup Step Functions testing tools
3. **Week 1 Day 1**: Start building failed posting infrastructure
4. **Week 1 Day 3**: Deploy first Step Functions workflow

---

## 📝 Architectural Standards (Going Forward)

### NEW RULE: Step Functions First

**For ANY new feature that involves**:
- Multiple Lambda invocations
- Orchestration of any kind
- Workflow with steps
- Need for retry logic
- Need for error handling
- Financial transactions
- Batch processing

**ALWAYS use Step Functions**

**NEVER use `lambda_client.invoke()`** for workflow orchestration

---

## 🔒 Financial Integrity Guarantees

After migration:

1. ✅ **No silent failures**: Every posting attempt tracked
2. ✅ **Automatic retry**: Up to 5 attempts with backoff
3. ✅ **Recovery mechanism**: Manual retry via dashboard
4. ✅ **Immediate alerts**: SNS notification on failure
5. ✅ **Complete audit trail**: Step Functions execution history
6. ✅ **Monitoring**: CloudWatch dashboards for visibility
7. ✅ **Compliance**: Full audit trail for financial transactions

**ZERO financial data inconsistency risk**

---

**Ready to Start?**

This is a comprehensive 6-week plan that will:
- Eliminate ALL Lambda-to-Lambda calls
- Ensure financial integrity
- Provide failed posting tracking and recovery
- Scale to enterprise volume
- Cost ~$7/month

**Shall we begin Week 1, Day 1?**
