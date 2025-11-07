@echo off
REM Enable X-Ray active tracing on all Lambda functions

echo ========================================
echo Enabling X-Ray Tracing on All Lambdas
echo ========================================

set REGION=eu-central-1
set COUNT=0

REM Get all Lambda function names
for /f "tokens=*" %%F in ('aws lambda list-functions --region %REGION% --query "Functions[].FunctionName" --output text') do (
    echo Enabling X-Ray for: %%F
    aws lambda update-function-configuration --function-name %%F --tracing-config Mode=Active --region %REGION% --output text > nul 2>&1
    if %ERRORLEVEL% == 0 (
        echo   [OK] X-Ray enabled
        set /a COUNT+=1
    ) else (
        echo   [ERROR] Failed to enable X-Ray
    )
)

echo.
echo ========================================
echo X-Ray Enabled on %COUNT% Lambda functions
echo ========================================
