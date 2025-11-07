#!/bin/bash

# Batch deploy remaining LIST functions from customer_list template
LAYER_ARN="arn:aws:lambda:eu-central-1:838559287915:layer:erp-dependencies:1"
REGION="eu-central-1"

# List functions to deploy
declare -a FUNCTIONS=(
    "cycle_count_report"
    "customer_aging"
    "vendor_aging"
)

for func in "${FUNCTIONS[@]}"; do
    echo "==================================="
    echo "Deploying: $func"
    echo "==================================="

    # Create from template
    cat C:/aws/lambda/customer_list/lambda_function.py | sed "s/customer/${func}/g" | sed "s/Customer/${func^}/g" | sed "s/customer_list/${func}/g" > C:/aws/lambda/${func}/lambda_function.py

    # Add standard handler
    cp C:/aws/lambda/common/standard_handler.py C:/aws/lambda/${func}/standard_handler.py

    # Create zip
    cd C:/aws/lambda/${func}
    python -m zipfile -c C:/aws/${func}.zip .

    # Deploy
    aws lambda update-function-code --function-name ${func} --zip-file fileb://C:/aws/${func}.zip --region ${REGION} --output text | head -1

    # Add layer
    aws lambda update-function-configuration --function-name ${func} --layers ${LAYER_ARN} --region ${REGION} --output text | head -1

    echo ""
    sleep 1
done

echo "BATCH DEPLOYMENT COMPLETE"
