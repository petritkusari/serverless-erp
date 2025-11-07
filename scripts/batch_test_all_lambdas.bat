@echo off
REM Batch Test All Lambda Functions
REM Tests all deployed Lambda functions with sample payloads

echo ============================================
echo BATCH TEST - ALL LAMBDA FUNCTIONS
echo ============================================
echo.

set ORG_ID=org-c3ba6548
set REGION=eu-central-1
set TEST_LOG=C:\aws\test_results_%date:~-4,4%%date:~-10,2%%date:~-7,2%_%time:~0,2%%time:~3,2%%time:~6,2%.log
set TEST_LOG=%TEST_LOG: =0%

echo Test Log: %TEST_LOG%
echo Test Started: %date% %time% > %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 1. ORGANIZATION FUNCTIONS
REM ============================================
echo.
echo [1/15] Testing Organization Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo ORGANIZATION FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing create_organization...
aws lambda invoke --function-name create_organization --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"organization_name\":\"Test Org Batch\",\"industry_type\":\"retail\",\"country\":\"US\",\"currency\":\"USD\"}" C:\aws\temp_org.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: create_organization) else (echo   FAIL: create_organization)
type C:\aws\temp_org.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 2. PRODUCT FUNCTIONS
REM ============================================
echo.
echo [2/15] Testing Product Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo PRODUCT FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing create_product...
aws lambda invoke --function-name create_product --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"create\",\"data\":{\"organization_id\":\"%ORG_ID%\",\"product_type\":\"STANDARD\",\"sku\":\"TEST-BATCH-001\",\"title\":\"Batch Test Product\"}}" C:\aws\temp_product.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: create_product) else (echo   FAIL: create_product)
type C:\aws\temp_product.json >> %TEST_LOG%
echo. >> %TEST_LOG%

echo Testing products_get...
aws lambda invoke --function-name products_get --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_products.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: products_get) else (echo   FAIL: products_get)
type C:\aws\temp_products.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 3. PARTY FUNCTIONS
REM ============================================
echo.
echo [3/15] Testing Party Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo PARTY FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing party_list...
aws lambda invoke --function-name party_list --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"organization_id\":\"%ORG_ID%\",\"operation\":\"list\"}" C:\aws\temp_party_list.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: party_list) else (echo   FAIL: party_list)
type C:\aws\temp_party_list.json >> %TEST_LOG%
echo. >> %TEST_LOG%

echo Testing party_statistics...
aws lambda invoke --function-name party_statistics --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"organization_id\":\"%ORG_ID%\",\"operation\":\"statistics\"}" C:\aws\temp_party_stats.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: party_statistics) else (echo   FAIL: party_statistics)
type C:\aws\temp_party_stats.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 4. WAREHOUSE FUNCTIONS
REM ============================================
echo.
echo [4/15] Testing Warehouse Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo WAREHOUSE FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing warehouse-list...
aws lambda invoke --function-name warehouse-list --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_warehouse_list.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: warehouse-list) else (echo   FAIL: warehouse-list)
type C:\aws\temp_warehouse_list.json >> %TEST_LOG%
echo. >> %TEST_LOG%

echo Testing warehouse-statistics...
aws lambda invoke --function-name warehouse-statistics --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_warehouse_stats.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: warehouse-statistics) else (echo   FAIL: warehouse-statistics)
type C:\aws\temp_warehouse_stats.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 5. INVENTORY FUNCTIONS
REM ============================================
echo.
echo [5/15] Testing Inventory Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo INVENTORY FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing inventory-balance...
aws lambda invoke --function-name inventory-balance --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_inv_balance.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: inventory-balance) else (echo   FAIL: inventory-balance)
type C:\aws\temp_inv_balance.json >> %TEST_LOG%
echo. >> %TEST_LOG%

echo Testing inventory-expiring...
aws lambda invoke --function-name inventory-expiring --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"organization_id\":\"%ORG_ID%\",\"days_threshold\":30}" C:\aws\temp_inv_expiring.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: inventory-expiring) else (echo   FAIL: inventory-expiring)
type C:\aws\temp_inv_expiring.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 6. ACCOUNTING FUNCTIONS
REM ============================================
echo.
echo [6/15] Testing Accounting Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo ACCOUNTING FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing account_list...
aws lambda invoke --function-name account_list --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"LIST\",\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_account_list.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: account_list) else (echo   FAIL: account_list)
type C:\aws\temp_account_list.json >> %TEST_LOG%
echo. >> %TEST_LOG%

echo Testing journal_entry_list...
aws lambda invoke --function-name journal_entry_list --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"LIST\",\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_journal_list.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: journal_entry_list) else (echo   FAIL: journal_entry_list)
type C:\aws\temp_journal_list.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 7. INVOICE/BILL FUNCTIONS
REM ============================================
echo.
echo [7/15] Testing Invoice/Bill Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo INVOICE/BILL FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing invoice_list...
aws lambda invoke --function-name invoice_list --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"LIST\",\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_invoice_list.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: invoice_list) else (echo   FAIL: invoice_list)
type C:\aws\temp_invoice_list.json >> %TEST_LOG%
echo. >> %TEST_LOG%

echo Testing bill_list...
aws lambda invoke --function-name bill_list --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"LIST\",\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_bill_list.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: bill_list) else (echo   FAIL: bill_list)
type C:\aws\temp_bill_list.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 8. REPORTING FUNCTIONS
REM ============================================
echo.
echo [8/15] Testing Reporting Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo REPORTING FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing customer_aging...
aws lambda invoke --function-name customer_aging --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"LIST\",\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_customer_aging.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: customer_aging) else (echo   FAIL: customer_aging)
type C:\aws\temp_customer_aging.json >> %TEST_LOG%
echo. >> %TEST_LOG%

echo Testing vendor_aging...
aws lambda invoke --function-name vendor_aging --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"LIST\",\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_vendor_aging.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: vendor_aging) else (echo   FAIL: vendor_aging)
type C:\aws\temp_vendor_aging.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 9. CYCLE COUNT FUNCTIONS
REM ============================================
echo.
echo [9/15] Testing Cycle Count Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo CYCLE COUNT FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing cycle_count_report...
aws lambda invoke --function-name cycle_count_report --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"LIST\",\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_cycle_report.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: cycle_count_report) else (echo   FAIL: cycle_count_report)
type C:\aws\temp_cycle_report.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 10. ASSET FUNCTIONS
REM ============================================
echo.
echo [10/15] Testing Asset Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo ASSET FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing asset_list...
aws lambda invoke --function-name asset_list --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"LIST\",\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_asset_list.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: asset_list) else (echo   FAIL: asset_list)
type C:\aws\temp_asset_list.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 11. MULTICURRENCY FUNCTIONS
REM ============================================
echo.
echo [11/15] Testing Multicurrency Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo MULTICURRENCY FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing currency_manage...
aws lambda invoke --function-name currency_manage --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"list\",\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_currency.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: currency_manage) else (echo   FAIL: currency_manage)
type C:\aws\temp_currency.json >> %TEST_LOG%
echo. >> %TEST_LOG%

echo Testing exchange_rate_manage...
aws lambda invoke --function-name exchange_rate_manage --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"list\",\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_exchange.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: exchange_rate_manage) else (echo   FAIL: exchange_rate_manage)
type C:\aws\temp_exchange.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 12. GOODS MOVEMENT FUNCTIONS
REM ============================================
echo.
echo [12/15] Testing Goods Movement Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo GOODS MOVEMENT FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing goods_issue_create (read-only test)...
aws lambda invoke --function-name goods_issue_create --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_goods_issue.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: goods_issue_create) else (echo   FAIL: goods_issue_create)
type C:\aws\temp_goods_issue.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 13. POSTING QUEUE FUNCTIONS
REM ============================================
echo.
echo [13/15] Testing Posting Queue Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo POSTING QUEUE FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing posting_queue_manage...
aws lambda invoke --function-name posting_queue_manage --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"operation\":\"list_pending\",\"organization_id\":\"%ORG_ID%\"}" C:\aws\temp_posting.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: posting_queue_manage) else (echo   FAIL: posting_queue_manage)
type C:\aws\temp_posting.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 14. VALIDATION FUNCTIONS
REM ============================================
echo.
echo [14/15] Testing Validation Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo VALIDATION FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing erp-validate-industry-templates...
aws lambda invoke --function-name erp-validate-industry-templates --region %REGION% --cli-binary-format raw-in-base64-out --payload "{}" C:\aws\temp_validate.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: erp-validate-industry-templates) else (echo   FAIL: erp-validate-industry-templates)
type C:\aws\temp_validate.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM 15. UTILITY FUNCTIONS
REM ============================================
echo.
echo [15/15] Testing Utility Functions...
echo ---------------------------------------- >> %TEST_LOG%
echo UTILITY FUNCTIONS >> %TEST_LOG%
echo ---------------------------------------- >> %TEST_LOG%

echo Testing get-code...
aws lambda invoke --function-name get-code --region %REGION% --cli-binary-format raw-in-base64-out --payload "{\"organization_id\":\"%ORG_ID%\",\"entity_type\":\"invoice\",\"operation\":\"GET\"}" C:\aws\temp_code.json --output text >> %TEST_LOG% 2>&1
if %ERRORLEVEL% EQU 0 (echo   PASS: get-code) else (echo   FAIL: get-code)
type C:\aws\temp_code.json >> %TEST_LOG%
echo. >> %TEST_LOG%

REM ============================================
REM CLEANUP & SUMMARY
REM ============================================
echo.
echo ============================================
echo Test Completed: %date% %time%
echo ============================================
echo.
echo Test log saved to: %TEST_LOG%
echo.
echo Test Completed: %date% %time% >> %TEST_LOG%

REM Clean up temp files
del C:\aws\temp_*.json 2>nul

echo.
echo Press any key to view the full test log...
pause > nul
type %TEST_LOG%
