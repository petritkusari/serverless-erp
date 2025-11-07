# Step-by-Step Guide: Add IAM Permissions for Step Functions Development

**Date**: November 1, 2025
**Purpose**: Grant `erp-dev-user` permissions to create and manage Step Functions, IAM roles, and related services
**Time Required**: 10-15 minutes

---

## Prerequisites

- [ ] AWS Console access with admin/IAM permissions
- [ ] Access to account: `838559287915`
- [ ] IAM user to update: `erp-dev-user`

---

## Step 1: Login to AWS Console

### Instructions:

1. Open your web browser
2. Go to: https://console.aws.amazon.com/
3. Sign in with **admin credentials** (not erp-dev-user - you need admin access to modify IAM)
4. Verify you're in the correct region: **eu-central-1 (Frankfurt)**

**Verify**:
- Top-right corner shows your account: `838559287915`
- Region dropdown shows: `Europe (Frankfurt) eu-central-1`

---

## Step 2: Navigate to IAM Service

### Instructions:

1. In the AWS Console search bar (top), type: `IAM`
2. Click on **IAM** service
3. From the left sidebar, click **Users**
4. Find and click on user: `erp-dev-user`

**Verify**:
- You see user details page for `erp-dev-user`
- ARN shows: `arn:aws:iam::838559287915:user/erp-dev-user`

---

## Step 3: Create the New Policy

### Instructions:

1. In the left sidebar, click **Policies** (under Access management)
2. Click the **Create policy** button (orange button, top-right)
3. Click the **JSON** tab
4. **Delete all existing text** in the editor
5. Open the file: `C:\aws\iam\step-functions-developer-policy.json`
6. **Copy the entire contents** of that file
7. **Paste** it into the AWS policy editor
8. Click **Next: Tags** button (bottom-right)
9. Click **Next: Review** button (skip tags for now)
10. Enter policy name: `ERP-StepFunctions-Developer-Policy`
11. Enter description: `Allows development and management of Step Functions, IAM roles, SNS topics, and related services for ERP Step Functions migration`
12. Click **Create policy** button

**Verify**:
- You see a green success message: "Policy ERP-StepFunctions-Developer-Policy has been created"
- The new policy appears in the policies list

---

## Step 4: Attach Policy to User

### Instructions:

1. In the left sidebar, click **Users**
2. Click on user: `erp-dev-user`
3. Click the **Permissions** tab
4. Click **Add permissions** button (dropdown)
5. Select **Attach policies directly**
6. In the search box, type: `ERP-StepFunctions-Developer-Policy`
7. Check the checkbox next to `ERP-StepFunctions-Developer-Policy`
8. Click **Next** button
9. Review the permissions being added
10. Click **Add permissions** button

**Verify**:
- You see a green success message
- Under "Permissions policies", you now see:
  - `ERP-StepFunctions-Developer-Policy` (Customer managed)
  - Other existing policies

---

## Step 5: Verify Permissions (In Windows Terminal)

### Instructions:

1. Open your terminal (where AWS CLI is configured)
2. Run these verification commands:

```bash
# Test 1: List IAM roles
aws iam list-roles --query "Roles[0].RoleName"

# Test 2: Create a test Step Functions role (then delete it)
aws iam create-role \
  --role-name StepFunctions-TEST-DeleteMe \
  --assume-role-policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"states.amazonaws.com\"},\"Action\":\"sts:AssumeRole\"}]}"

# Test 3: Verify role was created
aws iam get-role --role-name StepFunctions-TEST-DeleteMe

# Test 4: Delete test role
aws iam delete-role --role-name StepFunctions-TEST-DeleteMe

# Test 5: List Step Functions state machines (should work even if empty)
aws stepfunctions list-state-machines --region eu-central-1

# Test 6: List SNS topics
aws sns list-topics --region eu-central-1
```

**Expected Results**:
- ✅ All commands succeed (no "AccessDenied" errors)
- ✅ Test role is created and deleted successfully
- ✅ Step Functions list returns (may be empty `[]`)
- ✅ SNS list returns existing topics

**If ANY command shows "AccessDenied"**:
- ❌ Policy not attached correctly
- Go back to Step 4 and verify

---

## Step 6: Confirm Everything Works

Run this comprehensive check:

```bash
# Check your current identity
aws sts get-caller-identity

# Should show:
# "Arn": "arn:aws:iam::838559287915:user/erp-dev-user"

# Try creating a policy (test only)
aws iam create-policy \
  --policy-name ERP-TEST-Policy-DeleteMe \
  --policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"s3:GetObject\",\"Resource\":\"*\"}]}" \
  2>&1 | grep -q "AccessDenied" && echo "❌ FAILED" || echo "✅ SUCCESS"

# Clean up test policy
aws iam delete-policy --policy-arn "arn:aws:iam::838559287915:policy/ERP-TEST-Policy-DeleteMe"
```

**Expected Output**: `✅ SUCCESS`

---

## What These Permissions Allow

### ✅ You CAN Now:

1. **IAM Role Management**:
   - Create roles with names starting with `StepFunctions*` or `ERP-*`
   - Modify existing ERP roles
   - Attach/detach policies
   - Delete roles

2. **IAM Policy Management**:
   - Create policies with names starting with `StepFunctions*` or `ERP-*`
   - Modify and delete these policies

3. **Step Functions**:
   - Create state machines
   - Update and delete state machines
   - Start and monitor executions
   - View execution history

4. **SNS (Notifications)**:
   - Create topics for posting alerts
   - Subscribe to topics
   - Publish messages
   - Delete topics

5. **CloudWatch**:
   - Create alarms for monitoring
   - Create log groups for Step Functions
   - View metrics

6. **EventBridge**:
   - Create rules for scheduled workflows
   - Set up event-driven triggers

7. **API Gateway**:
   - Create REST APIs
   - Configure endpoints for failed posting dashboard

### ❌ You CANNOT (Security Boundaries):

1. **IAM Restrictions**:
   - ❌ Cannot create roles/policies outside naming conventions (`StepFunctions*` or `ERP-*`)
   - ❌ Cannot modify other users or groups
   - ❌ Cannot change account-level policies
   - ❌ Cannot delete critical AWS-managed policies

2. **Resource Restrictions**:
   - ❌ SNS topics must start with `posting-*` or `erp-*`
   - ❌ CloudWatch alarms must start with `posting-*`
   - ❌ EventBridge rules must start with `erp-*`

**This is SECURE**: You can only create resources for the ERP/Step Functions project, not modify critical AWS infrastructure.

---

## Troubleshooting

### Problem: "AccessDenied" when testing

**Solution**:
1. Verify you attached the policy to the correct user (`erp-dev-user`)
2. In AWS Console → IAM → Users → erp-dev-user → Permissions tab
3. Confirm `ERP-StepFunctions-Developer-Policy` is listed
4. Wait 30 seconds for policy propagation
5. Try again

### Problem: Policy creation failed

**Possible Issues**:
1. **JSON syntax error**: Copy the policy file again, ensure no extra characters
2. **Policy already exists**: Delete the existing policy first, then recreate
3. **Account limits**: You may have hit IAM policy limits (rare)

**Solution**:
```bash
# Delete existing policy if it exists
aws iam delete-policy --policy-arn "arn:aws:iam::838559287915:policy/ERP-StepFunctions-Developer-Policy"

# Try creating again through AWS Console (Step 3)
```

### Problem: Can create roles but not Step Functions

**Solution**:
1. Verify region is `eu-central-1`
2. Step Functions service might be disabled (rare)
3. Check AWS Service Health Dashboard

---

## Security Notes

### Why These Permissions Are Safe

1. **Scoped to ERP Project**:
   - Can only create resources with specific name prefixes
   - Cannot affect other AWS services or accounts

2. **No Data Access**:
   - Does not grant access to S3 data
   - Does not grant access to Lambda function code
   - Only infrastructure management

3. **No Billing Impact**:
   - Cannot modify billing settings
   - Cannot create expensive resources (EC2, RDS, etc.)
   - Step Functions cost is minimal (~$7/month)

4. **Audit Trail**:
   - All IAM actions are logged in CloudTrail
   - Can see who created what and when

### Best Practices

1. ✅ **Use this user only for development**
2. ✅ **Create separate production deployment user** (later)
3. ✅ **Review IAM activity monthly** in CloudTrail
4. ✅ **Rotate access keys regularly** (every 90 days)

---

## Next Steps After Permissions Added

Once you confirm permissions are working:

1. ✅ I will create Step Functions execution roles
2. ✅ I will create the first state machine
3. ✅ We start Week 1 Day 1 of migration plan

---

## Quick Reference Commands

```bash
# Verify your identity
aws sts get-caller-identity

# Test IAM role creation permission
aws iam create-role --role-name StepFunctions-TEST --assume-role-policy-document file://C:/aws/iam/fixed-asset-role/trust-policy.json

# Test IAM role deletion permission
aws iam delete-role --role-name StepFunctions-TEST

# List Step Functions state machines
aws stepfunctions list-state-machines --region eu-central-1

# List SNS topics
aws sns list-topics --region eu-central-1
```

---

## Support

If you encounter any issues:

1. **Check the error message** carefully
2. **Verify the policy is attached** to erp-dev-user
3. **Wait 30 seconds** for AWS IAM propagation
4. **Try the verification commands** in Step 5
5. **Let me know** what error you're seeing

---

**Ready?** Let's add these permissions and start building! 🚀
