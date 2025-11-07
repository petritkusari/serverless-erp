@echo off
REM Create Throttle Alarms for all 16 microservices

set SNS_TOPIC=arn:aws:sns:eu-central-1:838559287915:erp-microservices-alarms
set REGION=eu-central-1

set FUNCTIONS=inventory-receipt inventory-issue inventory-adjustment inventory-transfer inventory-balance inventory-reserve inventory-release inventory-expiring warehouse-create warehouse-get warehouse-get-by-code warehouse-list warehouse-search warehouse-update warehouse-delete warehouse-statistics

echo Creating throttle alarms (alert on any throttle)...
for %%F in (%FUNCTIONS%) do (
    echo Creating throttle alarm for %%F
    aws cloudwatch put-metric-alarm ^
        --alarm-name "%%F-throttles" ^
        --alarm-description "Throttling detected for %%F" ^
        --metric-name Throttles ^
        --namespace AWS/Lambda ^
        --statistic Sum ^
        --period 300 ^
        --evaluation-periods 1 ^
        --threshold 1 ^
        --comparison-operator GreaterThanOrEqualToThreshold ^
        --dimensions Name=FunctionName,Value=%%F ^
        --alarm-actions %SNS_TOPIC% ^
        --region %REGION% ^
        --output text
)

echo.
echo Throttle alarms created successfully!
