@echo off
REM Create CloudWatch Alarms for all 16 microservices

set SNS_TOPIC=arn:aws:sns:eu-central-1:838559287915:erp-microservices-alarms
set REGION=eu-central-1

REM Inventory Module Functions
set FUNCTIONS=inventory-receipt inventory-issue inventory-adjustment inventory-transfer inventory-balance inventory-reserve inventory-release inventory-expiring warehouse-create warehouse-get warehouse-get-by-code warehouse-list warehouse-search warehouse-update warehouse-delete warehouse-statistics

echo Creating error rate alarms...
for %%F in (%FUNCTIONS%) do (
    echo Creating error alarm for %%F
    aws cloudwatch put-metric-alarm ^
        --alarm-name "%%F-errors" ^
        --alarm-description "Error rate alarm for %%F" ^
        --metric-name Errors ^
        --namespace AWS/Lambda ^
        --statistic Sum ^
        --period 300 ^
        --evaluation-periods 1 ^
        --threshold 5 ^
        --comparison-operator GreaterThanThreshold ^
        --dimensions Name=FunctionName,Value=%%F ^
        --alarm-actions %SNS_TOPIC% ^
        --region %REGION% ^
        --output text
)

echo.
echo Error alarms created successfully!
