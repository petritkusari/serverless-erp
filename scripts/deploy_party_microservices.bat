@echo off
REM Deploy Party Microservices to AWS Lambda
echo ========================================
echo Deploying 7 Party Microservices
echo ========================================

set REGION=eu-central-1
set ROLE=arn:aws:iam::838559287915:role/ERP-Lambda-Execution-Role
set RUNTIME=python3.12
set TIMEOUT=30
set MEMORY=512

REM Array of party functions
set FUNCTIONS=party_get party_get_by_code party_list party_search party_update party_delete party_statistics

for %%f in (%FUNCTIONS%) do (
    echo.
    echo [%%f] Packaging...
    cd /d C:\aws\lambda\%%f
    python -m zipfile -c C:\aws\%%f.zip .

    echo [%%f] Checking if function exists...
    aws lambda get-function --function-name %%f --region %REGION% >nul 2>&1
    if errorlevel 1 (
        echo [%%f] Creating new function...
        aws lambda create-function ^
            --function-name %%f ^
            --runtime %RUNTIME% ^
            --role %ROLE% ^
            --handler lambda_function.lambda_handler ^
            --zip-file fileb://C:\aws\%%f.zip ^
            --timeout %TIMEOUT% ^
            --memory-size %MEMORY% ^
            --region %REGION% ^
            --environment Variables={ERP_BUCKET=erp-serv-acc-dev-europe-frankfurt} ^
            --output text | findstr /C:"FunctionArn"
    ) else (
        echo [%%f] Updating existing function...
        aws lambda update-function-code ^
            --function-name %%f ^
            --zip-file fileb://C:\aws\%%f.zip ^
            --region %REGION% ^
            --output text | findstr /C:"FunctionArn"
    )

    echo [%%f] Cleaning up...
    del C:\aws\%%f.zip

    echo [%%f] ✅ Deployed
)

echo.
echo ========================================
echo All 7 Party Microservices Deployed!
echo ========================================
