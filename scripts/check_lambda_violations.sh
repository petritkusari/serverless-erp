#!/bin/bash

# Check for Lambda-to-Lambda violations
# NO lambda_client.invoke() calls allowed

echo "================================================"
echo "CHECKING FOR LAMBDA-TO-LAMBDA VIOLATIONS"
echo "================================================"
echo ""

VIOLATIONS_FOUND=0

# Check for lambda_client initialization
echo "[1] Checking for lambda_client initialization..."
LAMBDA_CLIENT_FILES=$(grep -r "boto3.client('lambda')" /c/aws/lambda/ --include="*.py" -l | wc -l)

if [ $LAMBDA_CLIENT_FILES -gt 0 ]; then
    echo "❌ VIOLATION: Found $LAMBDA_CLIENT_FILES files with lambda_client initialization"
    grep -r "boto3.client('lambda')" /c/aws/lambda/ --include="*.py" -l
    VIOLATIONS_FOUND=1
else
    echo "✅ OK: No lambda_client initialization found"
fi

echo ""

# Check for lambda_client.invoke() calls
echo "[2] Checking for lambda_client.invoke() calls..."
INVOKE_COUNT=$(grep -r "lambda_client.invoke" /c/aws/lambda/ --include="*.py" | wc -l)

if [ $INVOKE_COUNT -gt 0 ]; then
    echo "❌ VIOLATION: Found $INVOKE_COUNT lambda_client.invoke() calls"
    grep -r "lambda_client.invoke" /c/aws/lambda/ --include="*.py" -l | sort | uniq
    VIOLATIONS_FOUND=1
else
    echo "✅ OK: No lambda_client.invoke() calls found"
fi

echo ""
echo "================================================"

if [ $VIOLATIONS_FOUND -eq 1 ]; then
    echo "❌ VIOLATIONS FOUND - MUST FIX BEFORE DEPLOYMENT"
    echo "================================================"
    echo ""
    echo "See ARCHITECTURAL_RULES.md for remediation steps"
    echo "See LAMBDA_TO_LAMBDA_VIOLATIONS.md for complete list"
    exit 1
else
    echo "✅ NO VIOLATIONS - CODE IS COMPLIANT"
    echo "================================================"
    exit 0
fi
