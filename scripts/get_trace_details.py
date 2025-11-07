#!/usr/bin/env python3
"""
Get detailed X-Ray trace information
"""
import boto3
import json
from datetime import datetime, timedelta

xray = boto3.client('xray', region_name='eu-central-1')

# Recent trace IDs from CloudWatch Logs
trace_ids = [
    '1-69088773-1c941a5707534ac16d9ffa37',
    '1-69088776-01a6a71d6bf71f402de1c203',
    '1-69088778-2e2413b911b80f6427b6f8ad',
    '1-6908877a-6fbec5174ecaf0f1687e9209',
    '1-6908877c-4ed77de677051f427999193a'
]

print("=" * 80)
print("X-RAY TRACE ANALYSIS")
print("=" * 80)
print(f"\nAnalyzing {len(trace_ids)} traces...")

try:
    response = xray.batch_get_traces(TraceIds=trace_ids)

    traces = response.get('Traces', [])
    unprocessed = response.get('UnprocessedTraceIds', [])

    print(f"\nSuccessfully retrieved: {len(traces)} traces")
    if unprocessed:
        print(f"Unprocessed: {len(unprocessed)} traces")

    if not traces:
        print("\nNo trace data available yet. Traces may still be processing.")
        print("X-Ray can take 30-120 seconds to fully index traces.")
        exit(0)

    # Analyze each trace
    total_duration = 0
    s3_operations = []
    lambda_calls = []

    for i, trace in enumerate(traces, 1):
        print(f"\n{'=' * 80}")
        print(f"TRACE {i}: {trace['Id']}")
        print(f"{'=' * 80}")

        duration = trace.get('Duration', 0)
        total_duration += duration
        print(f"Duration: {duration:.3f}s ({duration * 1000:.0f}ms)")

        segments = trace.get('Segments', [])
        print(f"Segments: {len(segments)}\n")

        for seg in segments:
            segment_doc = json.loads(seg['Document'])

            seg_name = segment_doc.get('name', 'Unknown')
            seg_start = segment_doc.get('start_time', 0)
            seg_end = segment_doc.get('end_time', 0)
            seg_duration = seg_end - seg_start

            print(f"  [{seg_name}]")
            print(f"    Duration: {seg_duration:.3f}s ({seg_duration * 1000:.0f}ms)")

            # AWS metadata
            if 'aws' in segment_doc:
                aws_data = segment_doc['aws']
                if 'function_arn' in aws_data:
                    arn = aws_data['function_arn']
                    func_name = arn.split(':')[-1] if ':' in arn else arn
                    print(f"    Function: {func_name}")
                    lambda_calls.append({'name': func_name, 'duration': seg_duration})

                if 'request_id' in aws_data:
                    print(f"    Request ID: {aws_data['request_id']}")

            # Subsegments (S3, DynamoDB, etc.)
            if 'subsegments' in segment_doc:
                subsegments = segment_doc['subsegments']
                print(f"    Subsegments: {len(subsegments)}")

                for subseg in subsegments:
                    subseg_name = subseg.get('name', 'Unknown')
                    subseg_start = subseg.get('start_time', 0)
                    subseg_end = subseg.get('end_time', 0)
                    subseg_duration = subseg_end - subseg_start

                    print(f"      - {subseg_name}: {subseg_duration:.3f}s ({subseg_duration * 1000:.0f}ms)")

                    # Track S3 operations
                    if subseg_name.startswith('s3') or 'S3' in subseg_name:
                        s3_op = subseg.get('aws', {}).get('operation', 'Unknown')
                        s3_operations.append({
                            'operation': s3_op,
                            'duration': subseg_duration,
                            'name': subseg_name
                        })

                    # Check for errors
                    if subseg.get('error') or subseg.get('fault'):
                        print(f"        [ERROR/FAULT detected]")

            # HTTP info
            if 'http' in segment_doc:
                http_data = segment_doc['http']
                if 'response' in http_data:
                    status = http_data['response'].get('status', 'N/A')
                    print(f"    HTTP Status: {status}")

            # Errors/Faults
            if segment_doc.get('error'):
                print(f"    [ERROR]")
            if segment_doc.get('fault'):
                print(f"    [FAULT]")

    # Performance Summary
    print(f"\n{'=' * 80}")
    print("PERFORMANCE SUMMARY")
    print(f"{'=' * 80}")

    avg_duration = total_duration / len(traces) if traces else 0
    print(f"\nAverage trace duration: {avg_duration:.3f}s ({avg_duration * 1000:.0f}ms)")

    if lambda_calls:
        print(f"\nLambda Executions: {len(lambda_calls)}")
        lambda_avg = sum(l['duration'] for l in lambda_calls) / len(lambda_calls)
        print(f"  Average duration: {lambda_avg:.3f}s ({lambda_avg * 1000:.0f}ms)")

        # Group by function
        func_stats = {}
        for call in lambda_calls:
            name = call['name']
            if name not in func_stats:
                func_stats[name] = []
            func_stats[name].append(call['duration'])

        print("\n  By function:")
        for func_name, durations in func_stats.items():
            avg = sum(durations) / len(durations)
            print(f"    {func_name}: {avg:.3f}s ({avg * 1000:.0f}ms) - {len(durations)} calls")

    if s3_operations:
        print(f"\nS3 Operations: {len(s3_operations)}")
        s3_avg = sum(op['duration'] for op in s3_operations) / len(s3_operations)
        print(f"  Average duration: {s3_avg:.3f}s ({s3_avg * 1000:.0f}ms)")

        # Group by operation
        op_stats = {}
        for op in s3_operations:
            op_name = op['operation']
            if op_name not in op_stats:
                op_stats[op_name] = []
            op_stats[op_name].append(op['duration'])

        print("\n  By operation:")
        for op_name, durations in op_stats.items():
            avg = sum(durations) / len(durations)
            print(f"    {op_name}: {avg:.3f}s ({avg * 1000:.0f}ms) - {len(durations)} calls")

    # Get service graph
    print(f"\n{'=' * 80}")
    print("SERVICE GRAPH")
    print(f"{'=' * 80}")

    end_time = datetime.utcnow()
    start_time = end_time - timedelta(minutes=20)

    response = xray.get_service_graph(
        StartTime=start_time,
        EndTime=end_time
    )

    services = response.get('Services', [])
    print(f"\nServices detected: {len(services)}")

    for service in services:
        name = service.get('Name', 'Unknown')
        svc_type = service.get('Type', 'N/A')
        print(f"\n  {name} ({svc_type})")

        summary = service.get('SummaryStatistics', {})
        if summary:
            count = summary.get('TotalCount', 0)
            resp_time = summary.get('TotalResponseTime', 0)
            ok_count = summary.get('OkCount', 0)

            print(f"    Requests: {count}")
            if count > 0:
                avg_resp = resp_time / count
                print(f"    Avg Response: {avg_resp:.3f}s ({avg_resp * 1000:.0f}ms)")
                print(f"    Success Rate: {ok_count}/{count} ({ok_count/count*100:.1f}%)")

            error_stats = summary.get('ErrorStatistics', {})
            if error_stats.get('TotalCount', 0) > 0:
                print(f"    Errors: {error_stats.get('TotalCount', 0)}")

        # Edges (connections)
        edges = service.get('Edges', [])
        if edges:
            print(f"    Connected to: {len(edges)} services")

    print(f"\n{'=' * 80}")
    print("ANALYSIS COMPLETE")
    print(f"{'=' * 80}")

except Exception as e:
    print(f"\nError: {str(e)}")
    import traceback
    traceback.print_exc()
