@echo off
REM Deploy Phase 1 Fixed Asset Lambda Functions
echo ========================================
echo Deploying Fixed Asset Module - Phase 1
echo ========================================
echo.

set REGION=eu-central-1
set ROLE_ARN=arn:aws:iam::838559287915:role/FixedAssetLambdaRole
set BUCKET=erp-serv-acc-dev-europe-frankfurt

REM Function 1: asset_category_manage
echo [1/8] Deploying asset_category_manage...
cd lambda\asset_category_manage
python -m zipfile -c asset_category_manage.zip lambda_function.py
aws lambda create-function --function-name asset_category_manage --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --zip-file fileb://asset_category_manage.zip --timeout 30 --memory-size 256 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%} 2>nul
if errorlevel 1 (
    echo Updating existing function...
    aws lambda update-function-code --function-name asset_category_manage --zip-file fileb://asset_category_manage.zip --region %REGION%
    aws lambda update-function-configuration --function-name asset_category_manage --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --timeout 30 --memory-size 256 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%}
)
cd ..\..
echo Done.
echo.

REM Function 2: asset_location_manage
echo [2/8] Deploying asset_location_manage...
cd lambda\asset_location_manage
python -m zipfile -c asset_location_manage.zip lambda_function.py
aws lambda create-function --function-name asset_location_manage --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --zip-file fileb://asset_location_manage.zip --timeout 30 --memory-size 256 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%} 2>nul
if errorlevel 1 (
    echo Updating existing function...
    aws lambda update-function-code --function-name asset_location_manage --zip-file fileb://asset_location_manage.zip --region %REGION%
    aws lambda update-function-configuration --function-name asset_location_manage --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --timeout 30 --memory-size 256 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%}
)
cd ..\..
echo Done.
echo.

REM Function 3: asset_create
echo [3/8] Deploying asset_create...
cd lambda\asset_create
python -m zipfile -c asset_create.zip lambda_function.py
aws lambda create-function --function-name asset_create --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --zip-file fileb://asset_create.zip --timeout 60 --memory-size 512 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%,BASE_CURRENCY=EUR} 2>nul
if errorlevel 1 (
    echo Updating existing function...
    aws lambda update-function-code --function-name asset_create --zip-file fileb://asset_create.zip --region %REGION%
    aws lambda update-function-configuration --function-name asset_create --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --timeout 60 --memory-size 512 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%,BASE_CURRENCY=EUR}
)
cd ..\..
echo Done.
echo.

REM Function 4: asset_update
echo [4/8] Deploying asset_update...
cd lambda\asset_update
python -m zipfile -c asset_update.zip lambda_function.py
aws lambda create-function --function-name asset_update --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --zip-file fileb://asset_update.zip --timeout 30 --memory-size 256 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%} 2>nul
if errorlevel 1 (
    echo Updating existing function...
    aws lambda update-function-code --function-name asset_update --zip-file fileb://asset_update.zip --region %REGION%
    aws lambda update-function-configuration --function-name asset_update --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --timeout 30 --memory-size 256 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%}
)
cd ..\..
echo Done.
echo.

REM Function 5: asset_get
echo [5/8] Deploying asset_get...
cd lambda\asset_get
python -m zipfile -c asset_get.zip lambda_function.py
aws lambda create-function --function-name asset_get --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --zip-file fileb://asset_get.zip --timeout 15 --memory-size 256 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%} 2>nul
if errorlevel 1 (
    echo Updating existing function...
    aws lambda update-function-code --function-name asset_get --zip-file fileb://asset_get.zip --region %REGION%
    aws lambda update-function-configuration --function-name asset_get --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --timeout 15 --memory-size 256 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%}
)
cd ..\..
echo Done.
echo.

REM Function 6: asset_list
echo [6/8] Deploying asset_list...
cd lambda\asset_list
python -m zipfile -c asset_list.zip lambda_function.py
aws lambda create-function --function-name asset_list --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --zip-file fileb://asset_list.zip --timeout 60 --memory-size 512 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%} 2>nul
if errorlevel 1 (
    echo Updating existing function...
    aws lambda update-function-code --function-name asset_list --zip-file fileb://asset_list.zip --region %REGION%
    aws lambda update-function-configuration --function-name asset_list --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --timeout 60 --memory-size 512 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%}
)
cd ..\..
echo Done.
echo.

REM Function 7: depreciation_calculate
echo [7/8] Deploying depreciation_calculate...
cd lambda\depreciation_calculate
python -m zipfile -c depreciation_calculate.zip lambda_function.py
aws lambda create-function --function-name depreciation_calculate --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --zip-file fileb://depreciation_calculate.zip --timeout 30 --memory-size 256 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%} 2>nul
if errorlevel 1 (
    echo Updating existing function...
    aws lambda update-function-code --function-name depreciation_calculate --zip-file fileb://depreciation_calculate.zip --region %REGION%
    aws lambda update-function-configuration --function-name depreciation_calculate --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --timeout 30 --memory-size 256 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%}
)
cd ..\..
echo Done.
echo.

REM Function 8: depreciation_run
echo [8/8] Deploying depreciation_run...
cd lambda\depreciation_run
python -m zipfile -c depreciation_run.zip lambda_function.py
aws lambda create-function --function-name depreciation_run --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --zip-file fileb://depreciation_run.zip --timeout 900 --memory-size 1024 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%} 2>nul
if errorlevel 1 (
    echo Updating existing function...
    aws lambda update-function-code --function-name depreciation_run --zip-file fileb://depreciation_run.zip --region %REGION%
    aws lambda update-function-configuration --function-name depreciation_run --runtime python3.10 --role %ROLE_ARN% --handler lambda_function.lambda_handler --timeout 900 --memory-size 1024 --region %REGION% --environment Variables={BUCKET_NAME=%BUCKET%,AWS_REGION=%REGION%}
)
cd ..\..
echo Done.
echo.

echo ========================================
echo Deployment Complete!
echo ========================================
echo.
echo All 8 Phase 1 Lambda functions deployed.
echo.
echo Next steps:
echo 1. Run test_phase1.bat to test the functions
echo 2. Check AWS Console for function status
echo.
pause
