import json, os, uuid, datetime, boto3, time
from botocore.exceptions import ClientError

BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")
s3 = boto3.client("s3", region_name=REGION)

# ============= MODULE-LEVEL CACHE =============
_org_cache = {}
CACHE_TTL = 300  # 5 minutes

# ============= HELPER FUNCTIONS =============

def _now():
    return datetime.datetime.utcnow()

def _iso(ts=None):
    return (ts or _now()).isoformat() + "Z"

def _ymd(ts=None):
    t = ts or _now()
    return t.strftime("%Y"), t.strftime("%m"), t.strftime("%d")

def _put_json(key: str, data: dict):
    """Write JSON to S3"""
    s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        ContentType="application/json"
    )

def _write_audit_log_if_requested(org_id: str, viewer: str, key: str):
    """
    Write audit log for organization view (optional).
    Only logs if explicitly requested to avoid excessive audit logs.
    """
    y, m, d = _ymd()
    audit = {
        "event": "OrganizationViewed",
        "organization_id": org_id,
        "timestamp": _iso(),
        "entity_type": "organization",
        "action": "READ",
        "result": "SUCCESS",
        "details": {
            "viewer": viewer,
            "key": key
        }
    }
    
    audit_key = f"audit-logs/{y}/{m}/{d}/OrganizationViewed/{org_id}/{uuid.uuid4().hex}.json"
    _put_json(audit_key, audit)

# ============= MAIN HANDLER =============

def lambda_handler(event, context):
    """
    Retrieve organization configuration.
    
    Required input:
    - organization_id: str
    
    Optional input:
    - audit_read: bool (default: False) - whether to log this read operation
    - use_cache: bool (default: True) - whether to use in-memory cache
    - principal: str - user ID for audit log
    """
    
    # === STEP 1: Validate Input ===
    org_id = event.get("organization_id")
    
    if not org_id or not isinstance(org_id, str):
        return {"ok": False, "error": "Required: organization_id (string)"}
    
    # === STEP 2: Check Cache First ===
    use_cache = event.get("use_cache", True)
    
    if use_cache and org_id in _org_cache:
        cached = _org_cache[org_id]
        cache_age = time.time() - cached['timestamp']
        
        if cache_age < CACHE_TTL:
            return {
                "ok": True,
                "organization": cached['data'],
                "key": cached['key'],
                "from_cache": True,
                "cache_age_seconds": int(cache_age)
            }
        else:
            # Cache expired, remove it
            del _org_cache[org_id]
    
    # === STEP 3: Fetch from S3 ===
    key = f"organization-config/{org_id}/organization.json"
    
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
        data = json.loads(obj["Body"].read().decode("utf-8"))
        
    except ClientError as e:
        error_code = e.response['Error']['Code']
        
        if error_code == 'NoSuchKey':
            return {
                "ok": False,
                "error": f"Organization '{org_id}' not found",
                "key": key
            }
        else:
            return {
                "ok": False,
                "error": f"Failed to retrieve organization: {e}",
                "error_code": error_code
            }
    
    except Exception as e:
        return {
            "ok": False,
            "error": f"Unexpected error: {str(e)}"
        }
    
    # === STEP 4: Store in Cache ===
    if use_cache:
        _org_cache[org_id] = {
            'data': data,
            'key': key,
            'timestamp': time.time()
        }
    
    # === STEP 5: Optional Audit Logging ===
    audit_read = event.get("audit_read", False)
    
    if audit_read:
        viewer = event.get("principal") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "system")
        try:
            _write_audit_log_if_requested(org_id, viewer, key)
        except Exception as e:
            # Don't fail the request if audit logging fails
            print(f"WARNING: Failed to write audit log: {e}")
    
    # === STEP 6: Return Response ===
    return {
        "ok": True,
        "organization": data,
        "key": key,
        "from_cache": False
    }