# AWS X-Ray Monitoring Guide

**Quick Reference for Daily X-Ray Monitoring**
**Last Updated**: November 3, 2025

---

## Quick Links

### AWS Console Links (eu-central-1)

**X-Ray Service Map** (Visual overview):
```
https://console.aws.amazon.com/xray/home?region=eu-central-1#/service-map
```

**X-Ray Traces** (Detailed trace view):
```
https://console.aws.amazon.com/xray/home?region=eu-central-1#/traces
```

**CloudWatch Dashboard** (ERP metrics):
```
https://console.aws.amazon.com/cloudwatch/home?region=eu-central-1#dashboards/dashboard/ERP-Microservices-Dashboard
```

---

## Daily Monitoring (5 Minutes)

### 1. Check X-Ray Service Map (2 minutes)

**What to look for**:
- ✅ All services should appear (77 Lambda functions + S3)
- ❌ Red nodes = errors (investigate immediately)
- ⚠️ Yellow/orange nodes = high latency (review if persistent)
- ✅ Green nodes = healthy services

**Normal Appearance**:
- Multiple Lambda function nodes
- S3 service node(s)
- Arrows showing request flows between services
- Response times in green (< 1 second)

**Action if issues found**:
- Click on red node → View traces → Identify error cause
- Click on slow node → Analyze response time distribution
- Check CloudWatch Logs for error details

### 2. Review Recent Traces (3 minutes)

**How to access**:
1. Go to X-Ray Traces link above
2. Set time range to "Last 1 hour"
3. Apply filters (see below)

**Useful Filters**:

**Find slow requests**:
```
Filter: Response time > 2s
```
→ Identifies performance bottlenecks

**Find errors**:
```
Filter: Error
```
→ Shows all failed requests

**Find specific function**:
```
Filter: service("warehouse-list")
```
→ Traces for specific Lambda function

**Find by URL pattern**:
```
Filter: http.url CONTAINS "/api/v1/inventory"
```
→ Traces for specific API endpoint

**Sample trace analysis**:
1. Click any trace to view timeline
2. Check total duration (should be < 1s for most requests)
3. Expand segments to see subsegments (S3, SDK calls)
4. Look for:
   - Long S3 operations (> 500ms)
   - Errors or faults (red markers)
   - Throttled requests

---

## Weekly Monitoring (30 Minutes)

### 1. Performance Trends (15 minutes)

**Check average response times**:
```
X-Ray Console → Service Map → Click each Lambda → View analytics
```

**Baseline metrics** (from testing):
- warehouse-list: ~571ms
- warehouse-statistics: ~450ms
- warehouse-get: ~550ms
- inventory-expiring: ~452ms

**Alert thresholds**:
- Warning: > 1.5x baseline (e.g., >850ms for warehouse-list)
- Critical: > 2x baseline (e.g., >1140ms for warehouse-list)

### 2. Error Analysis (10 minutes)

**Review error patterns**:
```
X-Ray Console → Traces → Filter by "Error" → Last 7 days
```

**Questions to answer**:
- Which Lambda functions have errors?
- What types of errors (4xx client vs 5xx server)?
- Are errors increasing or decreasing?
- Are errors correlated with deployments?

**Common error causes**:
- Missing S3 objects (404 errors)
- Permission issues (403 errors)
- Timeout errors (Lambda timeout or S3 timeout)
- Memory exhaustion (Lambda OOM)

### 3. S3 Performance (5 minutes)

**Check S3 operation durations**:
```
X-Ray Console → Traces → Click on traces → Expand subsegments
```

**Look for**:
- GetObject operations > 500ms (slow reads)
- PutObject operations > 1000ms (slow writes)
- ListObjects operations > 2000ms (slow scans)

**Actions**:
- If slow reads: Check S3 object size, consider caching
- If slow writes: Check object size, consider async processing
- If slow scans: Review prefix structure, add pagination

---

## CloudWatch Logs - Quick X-Ray Check

**Get trace IDs from logs** (immediate verification):

```bash
# Check if X-Ray is generating traces
MSYS_NO_PATHCONV=1 aws logs tail /aws/lambda/warehouse-list \
  --region eu-central-1 --since 30m --format short | grep "XRAY"
```

**Expected output**:
```
XRAY TraceId: 1-69088773-1c941a5707534ac16d9ffa37  SegmentId: 8ec78198544a3fbf  Sampled: true
```

**If no output**: X-Ray may not be generating traces or Lambda hasn't been invoked

---

## X-Ray CLI Commands

### Get trace summaries (last hour)

```python
python << 'EOF'
import boto3
from datetime import datetime, timedelta

xray = boto3.client('xray', region_name='eu-central-1')
end_time = datetime.utcnow()
start_time = end_time - timedelta(hours=1)

response = xray.get_trace_summaries(
    StartTime=start_time,
    EndTime=end_time
)

traces = response.get('TraceSummaries', [])
print(f"Traces in last hour: {len(traces)}")

for trace in traces[:5]:
    print(f"  {trace['Id']}: {trace['Duration']:.3f}s")
EOF
```

### Get service graph

```python
python << 'EOF'
import boto3
from datetime import datetime, timedelta

xray = boto3.client('xray', region_name='eu-central-1')
end_time = datetime.utcnow()
start_time = end_time - timedelta(hours=1)

response = xray.get_service_graph(
    StartTime=start_time,
    EndTime=end_time
)

services = response.get('Services', [])
print(f"Services: {len(services)}")

for svc in services:
    name = svc.get('Name', 'Unknown')
    stats = svc.get('SummaryStatistics', {})
    count = stats.get('TotalCount', 0)
    print(f"  {name}: {count} requests")
EOF
```

---

## Performance Baseline

### Current Performance (November 3, 2025)

| Function | Cold Start | Warm Exec | Memory | S3 Operations |
|----------|-----------|-----------|--------|---------------|
| warehouse-list | 622ms | 571ms | 96 MB | ~560ms |
| warehouse-statistics | 615ms | 450ms | 94 MB | ~400ms |
| warehouse-get | 636ms | 550ms | 95 MB | ~500ms |
| inventory-expiring | 625ms | 452ms | 94 MB | ~400ms |

### Expected Performance Ranges

**Normal** (Green):
- Total execution: < 1 second
- S3 operations: < 500ms
- Memory usage: < 150 MB

**Warning** (Yellow):
- Total execution: 1-2 seconds
- S3 operations: 500-1000ms
- Memory usage: 150-200 MB

**Critical** (Red):
- Total execution: > 2 seconds
- S3 operations: > 1000ms
- Memory usage: > 200 MB

---

## Troubleshooting Scenarios

### Scenario 1: Traces not appearing in X-Ray console

**Symptoms**:
- X-Ray console shows no traces
- Service map is empty

**Diagnosis**:
1. Check CloudWatch Logs for XRAY TraceId entries
   ```bash
   MSYS_NO_PATHCONV=1 aws logs tail /aws/lambda/warehouse-list --region eu-central-1 --since 30m | grep XRAY
   ```

2. If trace IDs present:
   - X-Ray API indexing delay (wait 2-5 minutes)
   - Traces ARE being generated, just not indexed yet

3. If no trace IDs:
   - Check Lambda X-Ray configuration
   ```bash
   aws lambda get-function-configuration --function-name warehouse-list --region eu-central-1 --query 'TracingConfig'
   ```
   - Should return: `{"Mode": "Active"}`

**Solution**:
- If indexing delay: Wait 2-5 minutes, refresh console
- If X-Ray not active: Re-enable tracing (see scripts)

### Scenario 2: High response times in X-Ray

**Symptoms**:
- Response times > 2 seconds
- Yellow/orange nodes in service map

**Diagnosis**:
1. Click on slow node in service map
2. View response time distribution
3. Check subsegments for bottlenecks

**Common causes**:
- Slow S3 operations (> 500ms)
- Lambda cold starts (> 600ms initialization)
- External API calls timing out
- Large object processing

**Solution**:
- S3 slow: Implement caching (ElastiCache)
- Cold starts: Increase provisioned concurrency
- External APIs: Add timeouts, implement circuit breakers
- Large objects: Process asynchronously via SQS

### Scenario 3: Errors showing in X-Ray

**Symptoms**:
- Red nodes in service map
- Error filter shows traces

**Diagnosis**:
1. Filter traces by "Error"
2. Click on error trace
3. View exception details in segment

**Common error types**:
- **NoSuchKey (S3)**: Object doesn't exist → Check file paths
- **AccessDenied (IAM)**: Permission issue → Review IAM policies
- **Timeout**: Lambda or S3 timeout → Increase timeout or optimize
- **ValidationError**: Invalid input → Check API Gateway validation

**Solution**:
- Review CloudWatch Logs for full error stack trace
- Fix underlying issue (missing file, permission, etc.)
- Add error handling in Lambda code
- Implement retry logic for transient errors

### Scenario 4: No subsegments (S3 calls not traced)

**Symptoms**:
- Trace shows Lambda segment only
- No S3 subsegments visible

**Diagnosis**:
- X-Ray SDK not patching AWS SDK

**Solution**:
1. Check Lambda code has `patch_all()`:
   ```python
   from aws_xray_sdk.core import xray_recorder, patch_all
   patch_all()  # MUST be before boto3 import
   import boto3
   ```

2. Redeploy Lambda function with fix

---

## Cost Management

### Current X-Ray Costs

**Pricing**:
- First 100,000 traces/month: FREE
- Additional traces: $5 per 1 million traces

**Current Usage** (estimated):
- 100% sampling rate
- ~500 traces/day
- ~15,000 traces/month
- **Cost: $0/month** (within free tier)

### Production Cost Optimization

**Scenario 1: Low volume (< 100K traces/month)**
- Keep 100% sampling
- Cost: $0/month
- Benefit: Complete visibility

**Scenario 2: Medium volume (100K-1M traces/month)**
- Reduce to 10% sampling
- Cost: ~$0-$5/month
- Benefit: Representative sample

**Scenario 3: High volume (> 1M traces/month)**
- Reduce to 1-5% sampling
- Sample all errors at 100%
- Cost: ~$5-$10/month
- Benefit: Cost-effective monitoring

### Update Sampling Rule

**To change from 100% to 10% sampling**:

```bash
aws xray update-sampling-rule --cli-input-json '{
  "SamplingRule": {
    "RuleName": "ERPLambda100Percent",
    "FixedRate": 0.1,
    "ReservoirSize": 10,
    "Priority": 100,
    "ServiceName": "*",
    "ServiceType": "AWS::Lambda::Function",
    "HTTPMethod": "*",
    "Version": 1
  }
}'
```

---

## Best Practices

### 1. Always Sample Errors
```json
{
  "RuleName": "SampleAllErrors",
  "Priority": 1,
  "FixedRate": 1.0,
  "ReservoirSize": 100,
  "ServiceName": "*",
  "ServiceType": "*",
  "HTTPMethod": "*",
  "Attributes": {
    "http.status_code": "5*"
  }
}
```

### 2. Add Custom Annotations

**In Lambda code**:
```python
from aws_xray_sdk.core import xray_recorder

# Add annotation for filtering
xray_recorder.put_annotation('organization_id', org_id)
xray_recorder.put_annotation('user_id', user_id)
xray_recorder.put_annotation('operation', 'list_warehouses')

# Add metadata for debugging
xray_recorder.put_metadata('request_params', {'location_id': 'LOC-001'})
```

**Benefits**:
- Filter traces by organization_id
- Track user activity
- Debug with full context

### 3. Monitor Cold Starts

**Track cold start frequency**:
- Review traces with long init duration (> 600ms)
- If > 20% of requests are cold starts, consider provisioned concurrency

### 4. Set Up CloudWatch Alarms

**Alert on high error rate**:
```bash
aws cloudwatch put-metric-alarm \
  --alarm-name xray-high-error-rate \
  --comparison-operator GreaterThanThreshold \
  --evaluation-periods 2 \
  --metric-name ErrorRate \
  --namespace AWS/XRay \
  --period 300 \
  --statistic Average \
  --threshold 1.0 \
  --alarm-description "Alert when X-Ray error rate > 1%"
```

---

## Resources

### Documentation
- AWS X-Ray Developer Guide: https://docs.aws.amazon.com/xray/
- X-Ray SDK for Python: https://docs.aws.amazon.com/xray-sdk-for-python/

### Internal Documentation
- `X_RAY_TESTING_RESULTS.md` - Complete test results and findings
- `STEP_FUNCTIONS_STATUS.md` - Step Functions integration status
- `START_HERE.md` - Overall project status

### Scripts
- `scripts/query_xray_traces.py` - Query X-Ray for traces
- `scripts/create_xray_sampling_rule.py` - Create sampling rules
- `scripts/analyze_xray_traces.py` - Analyze traces from logs
- `scripts/get_trace_details.py` - Get detailed trace information

---

## Quick Reference Card

### Daily Tasks (5 min)
1. Check service map for red nodes
2. Review last hour's traces for errors
3. Verify all services appear in map

### Weekly Tasks (30 min)
1. Analyze performance trends
2. Review error patterns
3. Check S3 operation latency
4. Update baseline metrics

### Monthly Tasks (1 hour)
1. Review and optimize sampling rate
2. Analyze cost trends
3. Identify optimization opportunities
4. Update alarm thresholds

---

**Remember**: X-Ray is your window into system performance. Regular monitoring helps catch issues early and optimize proactively!

---

**Guide Created**: November 3, 2025
**Author**: Claude Code
**Status**: Production-Ready ✅
