@echo off
REM Redeploy all updated Lambda functions
echo ========================================
echo Redeploying Updated Lambda Functions
echo ========================================

set REGION=eu-central-1
set PYTHON=/c/Users/User/AppData/Local/Programs/Python/Python310/python

REM List of Lambda functions to redeploy
set LAMBDAS=create_party currency_manage exchange_rate_manage get_party inventory_manage mark_posting_success posting_queue_manage products_get record_pending_posting record_posting_failure sales_invoice_create update-party

for %%L in (%LAMBDAS%) do (
    echo.
    echo [%%L] Processing...
    cd C:\aws\lambda\%%L

    REM Package Lambda
    echo   - Packaging...
    %PYTHON% -m zipfile -c %%L.zip lambda_function.py
    if exist s3_paths.py (
        %PYTHON% -m zipfile -u %%L.zip s3_paths.py
    )

    REM Deploy to AWS
    echo   - Deploying...
    aws lambda update-function-code --function-name %%L --zip-file fileb://%%L.zip --region %REGION% --output text > nul

    REM Clean up
    del %%L.zip

    echo   - Done!
)

echo.
echo ========================================
echo Waiting for all deployments to complete...
echo ========================================

REM Wait for each function to be updated
for %%L in (%LAMBDAS%) do (
    echo [%%L] Waiting...
    aws lambda wait function-updated --function-name %%L --region %REGION%
    echo [%%L] Ready!
)

echo.
echo ========================================
echo All Lambda functions deployed successfully!
echo ========================================
