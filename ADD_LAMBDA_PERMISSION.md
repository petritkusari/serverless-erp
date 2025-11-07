# Add Lambda Invoke Permission for inventory_manage

## Issue
goods_receipt_create needs permission to invoke inventory_manage function.

## Solution (via AWS Console)

1. Go to IAM Console: https://console.aws.amazon.com/iam/
2. Navigate to: Roles → ERP-Lambda-Execution-Role
3. Click on "LambdaInvokeJournalEntryFunctions" policy
4. Click "Edit policy"
5. Add this resource to the existing list:

```json
"arn:aws:lambda:eu-central-1:838559287915:function:inventory_manage"
```

## Complete Updated Policy Should Look Like:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "lambda:InvokeFunction",
      "Resource": [
        "arn:aws:lambda:eu-central-1:838559287915:function:journal_entry_create",
        "arn:aws:lambda:eu-central-1:838559287915:function:journal_entry_list",
        "arn:aws:lambda:eu-central-1:838559287915:function:journal_entry_reverse",
        "arn:aws:lambda:eu-central-1:838559287915:function:inventory_manage"
      ]
    }
  ]
}
```

## Alternative: AWS CLI Command (requires IAM permissions)

```bash
aws iam put-role-policy \
  --role-name ERP-Lambda-Execution-Role \
  --policy-name LambdaInvokeJournalEntryFunctions \
  --policy-document '{
    "Version": "2012-10-17",
    "Statement": [{
      "Effect": "Allow",
      "Action": "lambda:InvokeFunction",
      "Resource": [
        "arn:aws:lambda:eu-central-1:838559287915:function:journal_entry_create",
        "arn:aws:lambda:eu-central-1:838559287915:function:journal_entry_list",
        "arn:aws:lambda:eu-central-1:838559287915:function:journal_entry_reverse",
        "arn:aws:lambda:eu-central-1:838559287915:function:inventory_manage"
      ]
    }]
  }'
```

After adding this permission, retry the goods receipt test.
