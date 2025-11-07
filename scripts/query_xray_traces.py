#!/usr/bin/env python3
"""
Query X-Ray traces and service graph
"""
import boto3
import json
from datetime import datetime, timedelta

# Initialize X-Ray client
xray = boto3.client('xray', region_name='eu-central-1')

# Get time range (last 10 minutes)
end_time = datetime.utcnow()
start_time = end_time - timedelta(minutes=10)

print(f"Querying X-Ray traces from {start_time} to {end_time}")
print("=" * 80)

try:
    # Get trace summaries
    print("\n1. TRACE SUMMARIES")
    print("-" * 80)
    response = xray.get_trace_summaries(
        StartTime=start_time,
        EndTime=end_time
    )

    trace_summaries = response.get('TraceSummaries', [])
    print(f"Total traces found: {len(trace_summaries)}")

    if trace_summaries:
        print("\nTrace Details:")
        for i, trace in enumerate(trace_summaries[:10], 1):  # Show first 10
            print(f"\n  Trace #{i}:")
            print(f"    ID: {trace.get('Id', 'N/A')}")
            print(f"    Duration: {trace.get('Duration', 0):.3f}s")
            print(f"    Response Time: {trace.get('ResponseTime', 0):.3f}s")
            print(f"    Has Error: {trace.get('HasError', False)}")
            print(f"    Has Fault: {trace.get('HasFault', False)}")

            if trace.get('Http'):
                http = trace['Http']
                print(f"    HTTP Status: {http.get('HttpStatus', 'N/A')}")
                print(f"    HTTP URL: {http.get('HttpURL', 'N/A')}")
    else:
        print("  No traces found in the last 10 minutes.")
        print("  This might mean:")
        print("    - X-Ray tracing needs more time to process")
        print("    - Lambda functions haven't been invoked recently")
        print("    - X-Ray sampling rate filtered out the traces")

    # Get service graph
    print("\n\n2. SERVICE GRAPH")
    print("-" * 80)
    response = xray.get_service_graph(
        StartTime=start_time,
        EndTime=end_time
    )

    services = response.get('Services', [])
    print(f"Total services found: {len(services)}")

    if services:
        print("\nService Details:")
        for service in services:
            print(f"\n  Service: {service.get('Name', 'N/A')}")
            print(f"    Type: {service.get('Type', 'N/A')}")
            print(f"    State: {service.get('State', 'N/A')}")

            summary = service.get('SummaryStatistics', {})
            if summary:
                print(f"    Total Count: {summary.get('TotalCount', 0)}")
                print(f"    Total Response Time: {summary.get('TotalResponseTime', 0):.3f}s")

                error_stats = summary.get('ErrorStatistics', {})
                if error_stats:
                    print(f"    Errors: {error_stats.get('TotalCount', 0)}")
                    print(f"    Throttles: {error_stats.get('ThrottleCount', 0)}")

                fault_stats = summary.get('FaultStatistics', {})
                if fault_stats:
                    print(f"    Faults: {fault_stats.get('TotalCount', 0)}")
    else:
        print("  No services found in the service graph.")

    # Get sampling rules
    print("\n\n3. SAMPLING RULES")
    print("-" * 80)
    response = xray.get_sampling_rules()

    rules = response.get('SamplingRuleRecords', [])
    print(f"Total sampling rules: {len(rules)}")

    if rules:
        print("\nSampling Rule Details:")
        for rule_record in rules:
            rule = rule_record.get('SamplingRule', {})
            print(f"\n  Rule: {rule.get('RuleName', 'N/A')}")
            print(f"    Priority: {rule.get('Priority', 'N/A')}")
            print(f"    Fixed Rate: {rule.get('FixedRate', 0)}")
            print(f"    Reservoir Size: {rule.get('ReservoirSize', 0)}")
            print(f"    Service Name: {rule.get('ServiceName', '*')}")
            print(f"    Service Type: {rule.get('ServiceType', '*')}")
            print(f"    HTTP Method: {rule.get('HTTPMethod', '*')}")

    print("\n" + "=" * 80)
    print("X-Ray query completed successfully!")

except Exception as e:
    print(f"\nERROR: {str(e)}")
    print("\nThis might indicate:")
    print("  - IAM permissions issue")
    print("  - X-Ray not properly configured")
    print("  - Region mismatch")
