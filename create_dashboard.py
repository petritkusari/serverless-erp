import json

functions = [
    "inventory-receipt", "inventory-issue", "inventory-adjustment", "inventory-transfer",
    "inventory-balance", "inventory-reserve", "inventory-release", "inventory-expiring",
    "warehouse-create", "warehouse-get", "warehouse-get-by-code", "warehouse-list",
    "warehouse-search", "warehouse-update", "warehouse-delete", "warehouse-statistics"
]

# Generate invocation metrics
invocation_metrics = []
for func in functions:
    invocation_metrics.append(["AWS/Lambda", "Invocations", "FunctionName", func, {"stat": "Sum"}])

# Generate error metrics
error_metrics = []
for func in functions:
    error_metrics.append(["AWS/Lambda", "Errors", "FunctionName", func, {"stat": "Sum", "color": "#d62728"}])

# Generate duration metrics
duration_metrics = []
for func in functions:
    duration_metrics.append(["AWS/Lambda", "Duration", "FunctionName", func, {"stat": "Average"}])

# Generate throttle metrics
throttle_metrics = []
for func in functions:
    throttle_metrics.append(["AWS/Lambda", "Throttles", "FunctionName", func, {"stat": "Sum", "color": "#ff7f0e"}])

# Generate concurrent execution metrics
concurrent_metrics = []
for func in functions:
    concurrent_metrics.append(["AWS/Lambda", "ConcurrentExecutions", "FunctionName", func, {"stat": "Maximum"}])

dashboard = {
    "widgets": [
        {
            "type": "metric",
            "properties": {
                "metrics": invocation_metrics,
                "view": "timeSeries",
                "stacked": False,
                "region": "eu-central-1",
                "title": "Invocations - All Microservices",
                "period": 300,
                "yAxis": {"left": {"min": 0}}
            },
            "width": 12,
            "height": 6,
            "x": 0,
            "y": 0
        },
        {
            "type": "metric",
            "properties": {
                "metrics": error_metrics,
                "view": "timeSeries",
                "stacked": False,
                "region": "eu-central-1",
                "title": "Errors - All Microservices",
                "period": 300,
                "yAxis": {"left": {"min": 0}}
            },
            "width": 12,
            "height": 6,
            "x": 12,
            "y": 0
        },
        {
            "type": "metric",
            "properties": {
                "metrics": duration_metrics,
                "view": "timeSeries",
                "stacked": False,
                "region": "eu-central-1",
                "title": "Average Duration (ms) - All Microservices",
                "period": 300,
                "yAxis": {"left": {"min": 0}}
            },
            "width": 12,
            "height": 6,
            "x": 0,
            "y": 6
        },
        {
            "type": "metric",
            "properties": {
                "metrics": throttle_metrics,
                "view": "timeSeries",
                "stacked": False,
                "region": "eu-central-1",
                "title": "Throttles - All Microservices",
                "period": 300,
                "yAxis": {"left": {"min": 0}}
            },
            "width": 12,
            "height": 6,
            "x": 12,
            "y": 6
        },
        {
            "type": "metric",
            "properties": {
                "metrics": concurrent_metrics,
                "view": "timeSeries",
                "stacked": False,
                "region": "eu-central-1",
                "title": "Concurrent Executions - All Microservices",
                "period": 300,
                "yAxis": {"left": {"min": 0}}
            },
            "width": 12,
            "height": 6,
            "x": 0,
            "y": 12
        }
    ]
}

print(json.dumps(dashboard, indent=2))
