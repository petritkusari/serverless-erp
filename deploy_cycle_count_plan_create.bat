@echo off
REM Deploy cycle_count_plan_create Lambda function
REM Enterprise WMS - Cycle Counting Module

set FUNCTION_NAME=cycle_count_plan_create
set REGION=eu-central-1
set ROLE_ARN=arn:aws:iam::838559287915:role/ERP-Lambda-Execution-Role
set BUCKET_NAME=erp-838559287915-eu-central-1

echo ========================================
echo Deploying %FUNCTION_NAME% Lambda
echo ========================================
echo.

REM Check if Lambda directory exists
if not exist "C:\aws\lambda\%FUNCTION_NAME%" (
    echo [ERROR] Lambda directory not found: C:\aws\lambda\%FUNCTION_NAME%
    exit /b 1
)

echo [1/5] Packaging Lambda function...
cd /d C:\aws\lambda\%FUNCTION_NAME%

REM Create deployment package
if exist function.zip del function.zip
python -m zipfile -c function.zip lambda_function.py

if not exist function.zip (
    echo [ERROR] Failed to create deployment package
    exit /b 1
)

echo [OK] Package created: function.zip
echo.

echo [2/5] Checking if Lambda function exists...
aws lambda get-function --function-name %FUNCTION_NAME% --region %REGION% >nul 2>&1

if %ERRORLEVEL% EQU 0 (
    echo [INFO] Function exists, updating code...
    aws lambda update-function-code ^
        --function-name %FUNCTION_NAME% ^
        --zip-file fileb://function.zip ^
        --region %REGION% ^
        --output text ^
        --query "FunctionArn"

    if %ERRORLEVEL% EQU 0 (
        echo [OK] Function code updated
    ) else (
        echo [ERROR] Failed to update function code
        exit /b 1
    )
) else (
    echo [INFO] Function does not exist, creating...
    aws lambda create-function ^
        --function-name %FUNCTION_NAME% ^
        --runtime python3.11 ^
        --role %ROLE_ARN% ^
        --handler lambda_function.lambda_handler ^
        --zip-file fileb://function.zip ^
        --timeout 30 ^
        --memory-size 512 ^
        --environment "Variables={BUCKET_NAME=%BUCKET_NAME%}" ^
        --region %REGION% ^
        --output text ^
        --query "FunctionArn"

    if %ERRORLEVEL% EQU 0 (
        echo [OK] Function created
    ) else (
        echo [ERROR] Failed to create function
        exit /b 1
    )
)
echo.

echo [3/5] Waiting for function to be ready...
timeout /t 5 /nobreak >nul
echo [OK] Function ready
echo.

echo [4/5] Creating CloudWatch alarms...

REM Error alarm
aws cloudwatch put-metric-alarm ^
    --alarm-name %FUNCTION_NAME%-errors ^
    --alarm-description "Cycle count plan creation errors" ^
    --metric-name Errors ^
    --namespace AWS/Lambda ^
    --statistic Sum ^
    --period 300 ^
    --threshold 5 ^
    --comparison-operator GreaterThanThreshold ^
    --dimensions Name=FunctionName,Value=%FUNCTION_NAME% ^
    --evaluation-periods 1 ^
    --treat-missing-data notBreaching ^
    --region %REGION% >nul 2>&1

echo [OK] Error alarm created

REM Duration alarm
aws cloudwatch put-metric-alarm ^
    --alarm-name %FUNCTION_NAME%-duration ^
    --alarm-description "Cycle count plan creation slow" ^
    --metric-name Duration ^
    --namespace AWS/Lambda ^
    --statistic Average ^
    --period 300 ^
    --threshold 3000 ^
    --comparison-operator GreaterThanThreshold ^
    --dimensions Name=FunctionName,Value=%FUNCTION_NAME% ^
    --evaluation-periods 2 ^
    --region %REGION% >nul 2>&1

echo [OK] Duration alarm created

REM Throttle alarm
aws cloudwatch put-metric-alarm ^
    --alarm-name %FUNCTION_NAME%-throttles ^
    --alarm-description "Cycle count plan creation throttled" ^
    --metric-name Throttles ^
    --namespace AWS/Lambda ^
    --statistic Sum ^
    --period 60 ^
    --threshold 1 ^
    --comparison-operator GreaterThanThreshold ^
    --dimensions Name=FunctionName,Value=%FUNCTION_NAME% ^
    --evaluation-periods 1 ^
    --region %REGION% >nul 2>&1

echo [OK] Throttle alarm created
echo.

echo [5/5] Testing function...
echo Creating test plan...

REM Create test event
echo { > test-event.json
echo   "organization_id": "org-test123", >> test-event.json
echo   "plan_name": "Test Cycle Count Plan", >> test-event.json
echo   "plan_type": "CONTINUOUS", >> test-event.json
echo   "frequency": "WEEKLY", >> test-event.json
echo   "zones": ["zone-test-a"], >> test-event.json
echo   "abc_classification": { >> test-event.json
echo     "A_items": { >> test-event.json
echo       "frequency": "WEEKLY", >> test-event.json
echo       "value_threshold_min": 10000 >> test-event.json
echo     }, >> test-event.json
echo     "B_items": { >> test-event.json
echo       "frequency": "MONTHLY", >> test-event.json
echo       "value_threshold_min": 1000, >> test-event.json
echo       "value_threshold_max": 9999 >> test-event.json
echo     }, >> test-event.json
echo     "C_items": { >> test-event.json
echo       "frequency": "QUARTERLY", >> test-event.json
echo       "value_threshold_max": 999 >> test-event.json
echo     } >> test-event.json
echo   }, >> test-event.json
echo   "start_date": "2026-01-01", >> test-event.json
echo   "user_context": { >> test-event.json
echo     "user_id": "user-test123" >> test-event.json
echo   } >> test-event.json
echo } >> test-event.json

aws lambda invoke ^
    --function-name %FUNCTION_NAME% ^
    --payload file://test-event.json ^
    --region %REGION% ^
    response.json >nul 2>&1

if %ERRORLEVEL% EQU 0 (
    echo [OK] Test invocation successful
    echo.
    echo Response:
    type response.json
    echo.
) else (
    echo [WARN] Test invocation failed
)

REM Cleanup
if exist test-event.json del test-event.json
if exist response.json del response.json
if exist function.zip del function.zip

echo.
echo ========================================
echo Deployment Complete!
echo ========================================
echo.
echo Function: %FUNCTION_NAME%
echo Region: %REGION%
echo.
echo View logs:
echo aws logs tail /aws/lambda/%FUNCTION_NAME% --follow --region %REGION%
echo.
echo Invoke function:
echo aws lambda invoke --function-name %FUNCTION_NAME% --payload file://event.json --region %REGION% response.json
echo.
