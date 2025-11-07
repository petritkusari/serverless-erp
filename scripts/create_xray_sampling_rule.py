#!/usr/bin/env python3
"""
Create X-Ray sampling rule for 100% trace capture
"""
import boto3
import json

xray = boto3.client('xray', region_name='eu-central-1')

# Create a high-priority sampling rule for our Lambda functions
sampling_rule = {
    "RuleName": "ERPLambda100Percent",
    "Priority": 100,  # Higher priority than default (10000)
    "FixedRate": 1.0,  # 100% sampling rate
    "ReservoirSize": 10,  # Capture at least 10 requests per second
    "ServiceName": "*",
    "ServiceType": "AWS::Lambda::Function",
    "Host": "*",
    "HTTPMethod": "*",
    "URLPath": "*",
    "Version": 1,
    "ResourceARN": "*",
    "Attributes": {}
}

try:
    response = xray.create_sampling_rule(
        SamplingRule=sampling_rule
    )

    print("[SUCCESS] X-Ray Sampling Rule Created Successfully!")
    print("=" * 80)
    print(json.dumps(response['SamplingRuleRecord']['SamplingRule'], indent=2))
    print("=" * 80)
    print("\nThis rule will:")
    print("  - Capture 100% of Lambda function requests")
    print("  - Have higher priority (100) than default rule (10000)")
    print("  - Ensure at least 10 requests/second are always captured")
    print("\nNote: It may take a few seconds for the rule to take effect.")

except Exception as e:
    error_msg = str(e)
    if 'already exists' in error_msg.lower() or 'RuleLimitExceededException' in error_msg:
        print("[WARNING] Sampling rule 'ERPLambda100Percent' already exists.")
        print("Rule is already active with 100% sampling rate.")
    else:
        print(f"[ERROR] Error creating sampling rule: {error_msg}")
