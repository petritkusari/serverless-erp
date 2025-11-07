# Chart of Accounts - Test Plan

## Overview
This document provides test scenarios and example payloads for testing the Chart of Accounts Lambda functions.

## Test Environment
- **Bucket:** erp-serv-acc-dev-europe-frankfurt
- **Region:** eu-central-1
- **Organization ID:** org-c3ba6548

## Lambda Functions to Test
1. `account_create` - Create new GL accounts
2. `account_update` - Update existing accounts with optimistic locking
3. `account_list` - List/search accounts with filtering

---

## Test Scenario 1: Create Top-Level Asset Account

**Function:** `account_create`

**Payload:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1110",
  "account_name": "Petty Cash",
  "account_type": "Asset",
  "account_subtype": "Current Asset",
  "description": "Small cash on hand for minor expenses",
  "currency_code": "EUR",
  "user_id": "test-user-001"
}
```

**Expected Result:**
- Status Code: 201
- Account created at: `master-data/accounts/org-c3ba6548/1110.json`
- Normal balance automatically set to "Debit"
- Level set to 1 (no parent)
- Indexes created:
  - `indexes/accounts-by-type/org-c3ba6548/Asset/1110.json`
  - `indexes/accounts-by-status/org-c3ba6548/active/1110.json`
- Audit log created in `audit-logs/YYYY/MM/DD/AccountCreated/`

**Verification:**
```bash
aws s3 cp s3://erp-serv-acc-dev-europe-frankfurt/master-data/accounts/org-c3ba6548/1110.json - --region eu-central-1
```

---

## Test Scenario 2: Create Child Account with Parent

**Function:** `account_create`

**Payload:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1111",
  "account_name": "Petty Cash - Main Office",
  "account_type": "Asset",
  "account_subtype": "Current Asset",
  "parent_account_code": "1110",
  "description": "Petty cash for main office location",
  "currency_code": "EUR",
  "user_id": "test-user-001"
}
```

**Expected Result:**
- Status Code: 201
- Level set to 2 (parent is level 1)
- parent_account_code = "1110"
- Index created: `indexes/accounts-by-parent/org-c3ba6548/1110/1111.json`

---

## Test Scenario 3: Create Revenue Account (Test Normal Balance)

**Function:** `account_create`

**Payload:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "4100",
  "account_name": "Product Sales Revenue",
  "account_type": "Revenue",
  "description": "Revenue from product sales",
  "currency_code": "EUR",
  "user_id": "test-user-001"
}
```

**Expected Result:**
- Status Code: 201
- Normal balance automatically set to "Credit" (Revenue accounts have credit normal balance)
- Level set to 1

---

## Test Scenario 4: Duplicate Account Code (Error Case)

**Function:** `account_create`

**Payload:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1110",
  "account_name": "Duplicate Test",
  "account_type": "Asset",
  "user_id": "test-user-001"
}
```

**Expected Result:**
- Status Code: 409 Conflict
- Error message: "Account code '1110' already exists"

---

## Test Scenario 5: Invalid Parent Account (Error Case)

**Function:** `account_create`

**Payload:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1115",
  "account_name": "Test Account",
  "account_type": "Asset",
  "parent_account_code": "9999",
  "user_id": "test-user-001"
}
```

**Expected Result:**
- Status Code: 400
- Error message: "Parent account '9999' not found"

---

## Test Scenario 6: Update Account Name

**Function:** `account_update`

**Payload:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1110",
  "version": 1,
  "updates": {
    "account_name": "Petty Cash Fund",
    "description": "Updated description for petty cash"
  },
  "user_id": "test-user-002"
}
```

**Expected Result:**
- Status Code: 200
- Version incremented to 2
- updated_by = "test-user-002"
- updated_at timestamp updated
- Changes tracked in audit log

**Verification:**
```bash
aws s3 cp s3://erp-serv-acc-dev-europe-frankfurt/master-data/accounts/org-c3ba6548/1110.json - --region eu-central-1 | grep version
```

---

## Test Scenario 7: Deactivate Account

**Function:** `account_update`

**Payload:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1110",
  "version": 2,
  "updates": {
    "is_active": false
  },
  "user_id": "test-user-002"
}
```

**Expected Result:**
- Status Code: 200
- is_active set to false
- Account moved from active index to inactive index
- Active index removed: `indexes/accounts-by-status/org-c3ba6548/active/1110.json`
- Inactive index created: `indexes/accounts-by-status/org-c3ba6548/inactive/1110.json`

---

## Test Scenario 8: Concurrent Update (Optimistic Locking)

**Setup:**
1. User A reads account 1110 (version 2)
2. User B reads account 1110 (version 2)
3. User A updates account 1110 successfully (version becomes 3)
4. User B tries to update with version 2 (should fail)

**User B Payload:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1110",
  "version": 2,
  "updates": {
    "description": "This should fail"
  },
  "user_id": "test-user-003"
}
```

**Expected Result:**
- Status Code: 409 Conflict
- Error: "Version mismatch"
- Message: "Expected version 2, but current version is 3"

---

## Test Scenario 9: Attempt to Update Immutable Field (Error Case)

**Function:** `account_update`

**Payload:**
```json
{
  "organization_id": "org-c3ba6548",
  "account_code": "1110",
  "updates": {
    "account_code": "1120",
    "account_type": "Liability"
  },
  "user_id": "test-user-002"
}
```

**Expected Result:**
- Status Code: 400
- Error: "Cannot update immutable/system fields: account_code, account_type"

---

## Test Scenario 10: List All Accounts

**Function:** `account_list`

**Payload (Query Parameters):**
```
organization_id=org-c3ba6548
```

**Expected Result:**
- Status Code: 200
- Returns all accounts for organization
- Includes pagination info (total_count, page, page_size, total_pages)

---

## Test Scenario 11: Filter Accounts by Type

**Function:** `account_list`

**Payload (Query Parameters):**
```
organization_id=org-c3ba6548
account_type=Asset
```

**Expected Result:**
- Status Code: 200
- Returns only Asset accounts
- Uses `indexes/accounts-by-type/org-c3ba6548/Asset/` for optimization

---

## Test Scenario 12: Filter Accounts by Parent

**Function:** `account_list`

**Payload (Query Parameters):**
```
organization_id=org-c3ba6548
parent_account_code=1110
```

**Expected Result:**
- Status Code: 200
- Returns only child accounts of 1110 (e.g., 1111)
- Uses `indexes/accounts-by-parent/` for optimization

---

## Test Scenario 13: Search Accounts

**Function:** `account_list`

**Payload (Query Parameters):**
```
organization_id=org-c3ba6548
search=cash
```

**Expected Result:**
- Status Code: 200
- Returns accounts with "cash" in code, name, or description
- E.g., "Petty Cash", "Cash and Bank"

---

## Test Scenario 14: Filter Active Accounts Only

**Function:** `account_list`

**Payload (Query Parameters):**
```
organization_id=org-c3ba6548
is_active=true
```

**Expected Result:**
- Status Code: 200
- Returns only active accounts
- Uses `indexes/accounts-by-status/org-c3ba6548/active/` for optimization

---

## Test Scenario 15: Pagination

**Function:** `account_list`

**Payload (Query Parameters):**
```
organization_id=org-c3ba6548
page=1
page_size=10
```

**Expected Result:**
- Status Code: 200
- Returns first 10 accounts
- Response includes:
  - total_count: total number of accounts
  - page: 1
  - page_size: 10
  - total_pages: calculated based on total_count

---

## Automated Test Script

Here's a bash script to run all tests:

```bash
#!/bin/bash

BUCKET="erp-serv-acc-dev-europe-frankfurt"
REGION="eu-central-1"
ORG_ID="org-c3ba6548"

echo "=== Chart of Accounts Test Suite ==="
echo ""

# Test 1: Create top-level asset account
echo "Test 1: Create Petty Cash account..."
aws lambda invoke \
  --function-name account_create \
  --region $REGION \
  --payload '{"organization_id":"'$ORG_ID'","account_code":"1110","account_name":"Petty Cash","account_type":"Asset","user_id":"test-user"}' \
  /tmp/test1-response.json

cat /tmp/test1-response.json | jq .
echo ""

# Test 2: Create child account
echo "Test 2: Create child account..."
aws lambda invoke \
  --function-name account_create \
  --region $REGION \
  --payload '{"organization_id":"'$ORG_ID'","account_code":"1111","account_name":"Petty Cash - Main Office","account_type":"Asset","parent_account_code":"1110","user_id":"test-user"}' \
  /tmp/test2-response.json

cat /tmp/test2-response.json | jq .
echo ""

# Test 3: List all accounts
echo "Test 3: List all accounts..."
aws lambda invoke \
  --function-name account_list \
  --region $REGION \
  --payload '{"organization_id":"'$ORG_ID'"}' \
  /tmp/test3-response.json

cat /tmp/test3-response.json | jq .
echo ""

# Test 4: Update account
echo "Test 4: Update account name..."
aws lambda invoke \
  --function-name account_update \
  --region $REGION \
  --payload '{"organization_id":"'$ORG_ID'","account_code":"1110","version":1,"updates":{"account_name":"Petty Cash Fund"},"user_id":"test-user"}' \
  /tmp/test4-response.json

cat /tmp/test4-response.json | jq .
echo ""

# Test 5: Filter by type
echo "Test 5: List Asset accounts only..."
aws lambda invoke \
  --function-name account_list \
  --region $REGION \
  --payload '{"organization_id":"'$ORG_ID'","account_type":"Asset"}' \
  /tmp/test5-response.json

cat /tmp/test5-response.json | jq .
echo ""

echo "=== Test Suite Complete ==="
```

---

## Manual Verification Commands

### Check Account Record
```bash
aws s3 cp s3://erp-serv-acc-dev-europe-frankfurt/master-data/accounts/org-c3ba6548/1110.json - --region eu-central-1 | jq .
```

### Check Index Files
```bash
# By type
aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/indexes/accounts-by-type/org-c3ba6548/Asset/ --region eu-central-1

# By status
aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/indexes/accounts-by-status/org-c3ba6548/active/ --region eu-central-1

# By parent
aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/indexes/accounts-by-parent/org-c3ba6548/1110/ --region eu-central-1
```

### Check Audit Logs
```bash
aws s3 ls s3://erp-serv-acc-dev-europe-frankfurt/audit-logs/ --region eu-central-1 --recursive | grep AccountCreated
```

---

## Performance Test

### Create 100 Accounts
```bash
for i in {1..100}; do
  CODE="TEST-$(printf "%04d" $i)"
  aws lambda invoke \
    --function-name account_create \
    --region eu-central-1 \
    --payload "{\"organization_id\":\"org-c3ba6548\",\"account_code\":\"$CODE\",\"account_name\":\"Test Account $i\",\"account_type\":\"Expense\",\"user_id\":\"perf-test\"}" \
    /dev/null
  echo "Created $CODE"
done
```

### List Performance
```bash
time aws lambda invoke \
  --function-name account_list \
  --region eu-central-1 \
  --payload '{"organization_id":"org-c3ba6548","page_size":100}' \
  /tmp/perf-response.json
```

---

## Expected S3 Structure After Tests

```
master-data/accounts/org-c3ba6548/
  1110.json                # Petty Cash
  1111.json                # Petty Cash - Main Office
  4100.json                # Product Sales Revenue

indexes/accounts-by-type/org-c3ba6548/
  Asset/
    1110.json
    1111.json
  Revenue/
    4100.json

indexes/accounts-by-status/org-c3ba6548/
  active/
    1110.json
    1111.json
    4100.json

indexes/accounts-by-parent/org-c3ba6548/
  1110/
    1111.json

audit-logs/YYYY/MM/DD/
  AccountCreated/org-c3ba6548/
    {event-id}.json (multiple files)
  AccountUpdated/org-c3ba6548/
    {event-id}.json (if updates occurred)
```

---

## Next Steps After Testing

1. **Deploy Lambda Functions to AWS**
   - Package functions (no dependencies needed, boto3 is built-in)
   - Deploy to AWS Lambda
   - Set environment variables

2. **Set Up API Gateway**
   - Create REST API endpoints
   - Integrate with Lambda functions
   - Add authentication

3. **Implement Additional Functions**
   - `account_get` - Get single account details
   - `account_delete` - Soft delete (set is_active=false)

4. **Move to Journal Entries**
   - Now that COA is complete, implement journal posting
   - Update account balances from journal entries
   - Implement Trial Balance report
