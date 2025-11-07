#!/bin/bash

# Lambda Function Test Suite
# Tests all updated Lambda functions

set -e

echo "═══════════════════════════════════════════════════════════"
echo "   Lambda Function Test Suite"
echo "   Testing Production-Ready Updates"
echo "═══════════════════════════════════════════════════════════"
echo ""

# Configuration
REGION="eu-central-1"
TEST_DIR="/c/aws/tests"
RESULTS_DIR="/c/aws/test-results"

# Create results directory
mkdir -p "$RESULTS_DIR"

# Test counter
PASS_COUNT=0
FAIL_COUNT=0

# Color codes
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Function to test a Lambda
test_lambda() {
  local FUNC_NAME=$1
  local TEST_FILE=$2
  local TEST_NAME=$3

  echo "────────────────────────────────────────────────────────────"
  echo "🧪 Testing: $TEST_NAME"
  echo "   Function: $FUNC_NAME"
  echo "   Payload: $TEST_FILE"
  echo "────────────────────────────────────────────────────────────"

  # Check if test file exists
  if [ ! -f "$TEST_DIR/$TEST_FILE" ]; then
    echo -e "${RED}❌ FAIL${NC}: Test file not found: $TEST_FILE"
    ((FAIL_COUNT++))
    return 1
  fi

  # Invoke Lambda
  RESPONSE_FILE="$RESULTS_DIR/response-$FUNC_NAME-$(date +%s).json"

  if aws lambda invoke \
    --function-name "$FUNC_NAME" \
    --payload "file://$TEST_DIR/$TEST_FILE" \
    --region "$REGION" \
    --cli-binary-format raw-in-base64-out \
    "$RESPONSE_FILE" > /dev/null 2>&1; then

    echo "   ✅ Lambda invoked successfully"

    # Check response
    if [ -f "$RESPONSE_FILE" ]; then
      STATUS_CODE=$(cat "$RESPONSE_FILE" | python -c "import json,sys; print(json.load(sys.stdin).get('statusCode', 0))" 2>/dev/null || echo "0")

      if [ "$STATUS_CODE" -eq 200 ] || [ "$STATUS_CODE" -eq 201 ]; then
        echo -e "   ${GREEN}✅ PASS${NC}: Status code $STATUS_CODE"
        ((PASS_COUNT++))

        # Show response snippet
        echo "   📄 Response:"
        cat "$RESPONSE_FILE" | python -m json.tool 2>/dev/null | head -20
      else
        echo -e "   ${RED}❌ FAIL${NC}: Status code $STATUS_CODE"
        ((FAIL_COUNT++))

        # Show error
        echo "   ❌ Error:"
        cat "$RESPONSE_FILE" | python -m json.tool 2>/dev/null | head -30
      fi
    else
      echo -e "   ${RED}❌ FAIL${NC}: No response file"
      ((FAIL_COUNT++))
    fi
  else
    echo -e "   ${RED}❌ FAIL${NC}: Lambda invocation failed"
    ((FAIL_COUNT++))
  fi

  echo ""
}

# Run Tests

echo "📋 Running test suite..."
echo ""

# Test 1: goods_issue_create
test_lambda "goods_issue_create" "test-goods-issue-v2.json" "Goods Issue"

# Test 2: goods_receipt_create
test_lambda "goods_receipt_create" "test-goods-receipt.json" "Goods Receipt"

# Test 3: goods_return_create
test_lambda "goods_return_create" "test-goods-return.json" "Goods Return"

# Test 4: inventory_adjustment_create
test_lambda "inventory_adjustment_create" "test-inventory-adjustment.json" "Inventory Adjustment"

echo "═══════════════════════════════════════════════════════════"
echo "   Test Summary"
echo "═══════════════════════════════════════════════════════════"
echo ""
echo -e "${GREEN}✅ Tests Passed: $PASS_COUNT${NC}"
echo -e "${RED}❌ Tests Failed: $FAIL_COUNT${NC}"
echo ""

# Check Step Functions executions
echo "🔍 Checking Step Functions executions..."
echo ""

aws stepfunctions list-executions \
  --state-machine-arn arn:aws:states:eu-central-1:838559287915:stateMachine:GoodsIssuePostingWorkflow \
  --max-results 5 \
  --region "$REGION" \
  --query 'executions[].{Name:name,Status:status,StartDate:startDate}' \
  --output table 2>/dev/null || echo "No executions found"

echo ""

if [ $FAIL_COUNT -eq 0 ]; then
  echo -e "${GREEN}🎉 ALL TESTS PASSED!${NC}"
  exit 0
else
  echo -e "${RED}⚠️  SOME TESTS FAILED${NC}"
  echo "Check results in: $RESULTS_DIR"
  exit 1
fi
