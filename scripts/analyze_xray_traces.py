#!/usr/bin/env python3
"""
Analyze X-Ray traces from recent Lambda invocations
"""
import boto3
import json
import re
from datetime import datetime, timedelta

logs = boto3.client('logs', region_name='eu-central-1')
xray = boto3.client('xray', region_name='eu-central-1')

# Lambda functions to check
lambda_functions = [
    'warehouse-list',
    'warehouse-statistics',
    'warehouse-get',
    'inventory-expiring'
]

print("=" * 80)
print("ANALYZING X-RAY TRACES FROM RECENT LAMBDA INVOCATIONS")
print("=" * 80)

# Collect trace IDs from CloudWatch Logs
all_trace_ids = []
end_time = datetime.utcnow()
start_time = end_time - timedelta(minutes=15)

print(f"\nSearching logs from {start_time} to {end_time}")
print("-" * 80)

for func_name in lambda_functions:
    log_group = f'/aws/lambda/{func_name}'
    print(f"\nChecking {log_group}...")

    try:
        response = logs.filter_log_events(
            logGroupName=log_group,
            startTime=int(start_time.timestamp() * 1000),
            endTime=int(end_time.timestamp() * 1000),
            filterPattern='XRAY TraceId'
        )

        events = response.get('events', [])
        print(f"  Found {len(events)} log events with XRAY TraceId")

        for event in events:
            message = event['message']
            # Extract trace ID using regex
            match = re.search(r'TraceId: (1-[a-f0-9]{8}-[a-f0-9]{24})', message)
            if match:
                trace_id = match.group(1)
                all_trace_ids.append({
                    'trace_id': trace_id,
                    'function': func_name,
                    'timestamp': event['timestamp']
                })

    except logs.exceptions.ResourceNotFoundException:
        print(f"  Log group not found (function may not have been invoked recently)")
    except Exception as e:
        print(f"  Error: {str(e)}")

print(f"\n\nTotal Trace IDs collected: {len(all_trace_ids)}")

if not all_trace_ids:
    print("\nNo trace IDs found. This could mean:")
    print("  - Lambda functions haven't been invoked in the last 15 minutes")
    print("  - X-Ray tracing is not working properly")
    print("  - Log retention policy deleted the logs")
    exit(1)

# Display trace IDs
print("\nTrace IDs found:")
print("-" * 80)
for i, trace_info in enumerate(all_trace_ids[:10], 1):  # Show first 10
    dt = datetime.fromtimestamp(trace_info['timestamp'] / 1000)
    print(f"{i}. {trace_info['trace_id']}")
    print(f"   Function: {trace_info['function']}")
    print(f"   Time: {dt}")

# Fetch full traces using batch_get_traces
print("\n" + "=" * 80)
print("FETCHING FULL TRACE DETAILS")
print("=" * 80)

trace_ids_to_fetch = [t['trace_id'] for t in all_trace_ids[:5]]  # Fetch first 5

try:
    response = xray.batch_get_traces(
        TraceIds=trace_ids_to_fetch
    )

    traces = response.get('Traces', [])
    print(f"\nRetrieved {len(traces)} full traces")

    if traces:
        for i, trace in enumerate(traces, 1):
            print(f"\n{'-' * 80}")
            print(f"TRACE {i}: {trace['Id']}")
            print(f"{'-' * 80}")
            print(f"Duration: {trace.get('Duration', 0):.3f}s")

            segments = trace.get('Segments', [])
            print(f"Segments: {len(segments)}")

            for seg in segments:
                segment_doc = json.loads(seg['Document'])
                print(f"\n  Segment: {segment_doc.get('name', 'Unknown')}")
                print(f"    ID: {segment_doc.get('id', 'N/A')}")
                print(f"    Start: {segment_doc.get('start_time', 'N/A')}")
                print(f"    End: {segment_doc.get('end_time', 'N/A')}")

                if 'aws' in segment_doc:
                    aws_data = segment_doc['aws']
                    if 'function_arn' in aws_data:
                        print(f"    Function: {aws_data['function_arn']}")
                    if 'request_id' in aws_data:
                        print(f"    Request ID: {aws_data['request_id']}")

                if 'subsegments' in segment_doc:
                    print(f"    Subsegments: {len(segment_doc['subsegments'])}")
                    for subseg in segment_doc['subsegments'][:3]:  # Show first 3
                        print(f"      - {subseg.get('name', 'Unknown')}: {subseg.get('end_time', 0) - subseg.get('start_time', 0):.3f}s")

                if 'error' in segment_doc:
                    print(f"    ERROR: {segment_doc.get('error', True)}")
                if 'fault' in segment_doc:
                    print(f"    FAULT: {segment_doc.get('fault', True)}")

    # Get service graph for the time range
    print("\n" + "=" * 80)
    print("SERVICE GRAPH")
    print("=" * 80)

    response = xray.get_service_graph(
        StartTime=start_time,
        EndTime=end_time
    )

    services = response.get('Services', [])
    print(f"\nServices found: {len(services)}")

    for service in services:
        print(f"\n  Service: {service.get('Name', 'Unknown')}")
        print(f"    Type: {service.get('Type', 'N/A')}")

        summary = service.get('SummaryStatistics', {})
        if summary:
            print(f"    Request Count: {summary.get('TotalCount', 0)}")
            print(f"    Response Time: {summary.get('TotalResponseTime', 0):.3f}s")
            print(f"    OK Count: {summary.get('OkCount', 0)}")

            error_stats = summary.get('ErrorStatistics', {})
            if error_stats.get('TotalCount', 0) > 0:
                print(f"    Errors: {error_stats.get('TotalCount', 0)}")

        # Show edges (connections to other services)
        edges = service.get('Edges', [])
        if edges:
            print(f"    Connections: {len(edges)}")
            for edge in edges[:3]:
                print(f"      -> {edge.get('ReferenceId', 'Unknown')}")

except Exception as e:
    print(f"\nError fetching traces: {str(e)}")

print("\n" + "=" * 80)
print("ANALYSIS COMPLETE")
print("=" * 80)
