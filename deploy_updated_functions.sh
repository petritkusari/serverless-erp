#!/bin/bash

# Deploy Updated Lambda Functions
# This script packages and deploys all updated Lambda functions

set -e  # Exit on error

echo "═══════════════════════════════════════════════════════════"
echo "   Lambda Function Deployment Script"
echo "   Deploying Production-Ready Updates"
echo "═══════════════════════════════════════════════════════════"
echo ""

# Configuration
REGION="eu-central-1"
LAMBDA_DIR="/c/aws/lambda"
DEPLOY_DIR="/c/aws/deploy"

# List of functions to deploy
FUNCTIONS=(
  "goods_issue_create"
  "goods_receipt_create"
  "goods_return_create"
  "inventory_adjustment_create"
  "cash_receipt_create"
  "bank_statement_import"
)

# Create deploy directory
mkdir -p "$DEPLOY_DIR"

echo "📋 Functions to deploy: ${#FUNCTIONS[@]}"
echo ""

# Deployment counter
SUCCESS_COUNT=0
FAIL_COUNT=0

# Deploy each function
for FUNC in "${FUNCTIONS[@]}"; do
  echo "────────────────────────────────────────────────────────────"
  echo "📦 Processing: $FUNC"
  echo "────────────────────────────────────────────────────────────"

  FUNC_DIR="$LAMBDA_DIR/$FUNC"
  ZIP_FILE="$DEPLOY_DIR/$FUNC.zip"

  # Check if function directory exists
  if [ ! -d "$FUNC_DIR" ]; then
    echo "❌ ERROR: Directory not found: $FUNC_DIR"
    ((FAIL_COUNT++))
    continue
  fi

  cd "$FUNC_DIR"

  # Clean up old zip
  rm -f "$ZIP_FILE"

  echo "   📄 Creating deployment package..."

  # Create zip file (exclude unnecessary files)
  zip -r "$ZIP_FILE" . \
    -x "*.git*" \
    -x "*.pyc" \
    -x "__pycache__/*" \
    -x "*.backup" \
    -x "*.pre-xray-backup" \
    -x "test_*" \
    > /dev/null

  if [ ! -f "$ZIP_FILE" ]; then
    echo "   ❌ ERROR: Failed to create zip file"
    ((FAIL_COUNT++))
    continue
  fi

  ZIP_SIZE=$(du -h "$ZIP_FILE" | cut -f1)
  echo "   ✅ Package created: $ZIP_SIZE"

  echo "   🚀 Deploying to AWS Lambda..."

  # Deploy to AWS
  if aws lambda update-function-code \
    --function-name "$FUNC" \
    --zip-file "fileb://$ZIP_FILE" \
    --region "$REGION" \
    --output json > /tmp/deploy-$FUNC.json 2>&1; then

    echo "   ✅ Deployed successfully"
    ((SUCCESS_COUNT++))

    # Wait for function to be ready
    echo "   ⏳ Waiting for function to be ready..."
    if aws lambda wait function-updated \
      --function-name "$FUNC" \
      --region "$REGION" 2>&1; then
      echo "   ✅ Function ready"
    else
      echo "   ⚠️  Timeout waiting for function"
    fi

  else
    echo "   ❌ ERROR: Deployment failed"
    cat /tmp/deploy-$FUNC.json
    ((FAIL_COUNT++))
  fi

  echo ""
done

echo "═══════════════════════════════════════════════════════════"
echo "   Deployment Summary"
echo "═══════════════════════════════════════════════════════════"
echo ""
echo "✅ Successfully deployed: $SUCCESS_COUNT"
echo "❌ Failed deployments: $FAIL_COUNT"
echo ""

if [ $FAIL_COUNT -eq 0 ]; then
  echo "🎉 ALL FUNCTIONS DEPLOYED SUCCESSFULLY!"
  echo ""
  echo "Next steps:"
  echo "  1. Run test suite: ./run_tests.sh"
  echo "  2. Check CloudWatch logs"
  echo "  3. Verify Step Functions executions"
  exit 0
else
  echo "⚠️  SOME DEPLOYMENTS FAILED"
  echo "Please check error messages above"
  exit 1
fi
