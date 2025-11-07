@echo off
REM Create Duration/Timeout Alarms for all 16 microservices

set SNS_TOPIC=arn:aws:sns:eu-central-1:838559287915:erp-microservices-alarms
set REGION=eu-central-1

set FUNCTIONS=inventory-receipt inventory-issue inventory-adjustment inventory-transfer inventory-balance inventory-reserve inventory-release inventory-expiring warehouse-create warehouse-get warehouse-get-by-code warehouse-list warehouse-search warehouse-update warehouse-delete warehouse-statistics

echo Creating duration alarms (warn at 25s, timeout is 30s)...
for %%F in (%FUNCTIONS%) do (
    echo Creating duration alarm for %%F
    aws cloudwatch put-metric-alarm ^
        --alarm-name "%%F-high-duration" ^
        --alarm-description "Duration approaching timeout for %%F" ^
        --metric-name Duration ^
        --namespace AWS/Lambda ^
        --statistic Average ^
        --period 300 ^
        --evaluation-periods 1 ^
        --threshold 25000 ^
        --comparison-operator GreaterThanThreshold ^
        --dimensions Name=FunctionName,Value=%%F ^
        --alarm-actions %SNS_TOPIC% ^
        --region %REGION% ^
        --output text
)

echo.
echo Duration alarms created successfully!
