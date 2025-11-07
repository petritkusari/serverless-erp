import boto3
# from aws_xray_sdk.core import xray_recorder
# from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
# patch_all()

import json, os, uuid, datetime, re, boto3, time
from s3_paths import get_idempotency_path
from botocore.exceptions import ClientError

BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")
s3 = boto3.client("s3", region_name=REGION)

INDUSTRY_KEYS = {
    "pharmacy": "industry-templates/pharmacy.json",
    "retail": "industry-templates/retail.json",
    "restaurant": "industry-templates/restaurant.json",
    "pharma-distribution": "industry-templates/pharma-distribution.json",
    "pharma_distribution": "industry-templates/pharma-distribution.json",
}

# ============= HELPER FUNCTIONS =============

def _now():
    return datetime.datetime.utcnow()

def _iso(ts=None):
    return (ts or _now()).isoformat() + "Z"

def _ymd(ts=None):
    t = ts or _now()
    return t.strftime("%Y"), t.strftime("%m"), t.strftime("%d")

def _normalize_name(name: str) -> str:
    """Normalize organization name for indexing"""
    base = re.sub(r"\s+", " ", name.strip().lower())
    base = base.replace(" ", "-")
    return re.sub(r"[^a-z0-9\-]", "", base)

def _get_json(key: str) -> dict:
    """Read JSON from S3"""
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    return json.loads(obj["Body"].read().decode("utf-8"))

def _put_json(key: str, data: dict, expected_etag: str = None):
    """
    Write JSON to S3 with optional optimistic locking.
    Returns the new ETag.
    """
    params = {
        'Bucket': BUCKET,
        'Key': key,
        'Body': json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        'ContentType': 'application/json'
    }
    
    # Optimistic locking: require ETag match for updates
    if expected_etag:
        params['IfMatch'] = expected_etag.strip('"')
    
    try:
        response = s3.put_object(**params)
        return response.get('ETag', '').strip('"')
    except ClientError as e:
        error_code = e.response['Error']['Code']
        if error_code == 'PreconditionFailed':
            raise Exception("ConcurrentModificationError: Organization was modified by another process")
        raise

def _check_idempotency(idempotency_key: str) -> dict:
    """
    Check if request was already processed.
    Returns cached result if found, None otherwise.
    """
    if not idempotency_key:
        return None
    
    idempotency_path = f"idempotency/{idempotency_key}.json"
    try:
        response = s3.get_object(Bucket=BUCKET, Key=idempotency_path)
        cached = json.loads(response['Body'].read())
        return cached.get('response')
    except ClientError as e:
        if e.response['Error']['Code'] == 'NoSuchKey':
            return None
        raise

def _cache_idempotency(idempotency_key: str, response: dict):
    """Cache response for idempotency (24-hour TTL via lifecycle policy)"""
    if not idempotency_key:
        return
    
    idempotency_path = f"idempotency/{idempotency_key}.json"
    cache_data = {
        'idempotency_key': idempotency_key,
        'response': response,
        'cached_at': _iso()
    }
    _put_json(idempotency_path, cache_data)

def _write_audit_log(event_type: str, org_id: str, details: dict, result: str = "SUCCESS"):
    """Write comprehensive audit log"""
    y, m, d = _ymd()
    audit = {
        "log_id": f"audit-{uuid.uuid4().hex}",
        "event": event_type,
        "timestamp": _iso(),
        "organization_id": org_id,
        "action": "CREATE" if "Created" in event_type else "READ",
        "entity_type": "organization",
        "result": result,
        "user_id": details.get("principal", "system"),
        "user_role": details.get("principal_role", "admin"),
        "ip_address": details.get("ip_address"),
        "before_snapshot": None,  # For creates, no previous state
        "after_snapshot_s3": details.get("after_snapshot_s3"),
        "details": details
    }
    
    audit_key = f"audit-logs/{y}/{m}/{d}/{event_type}/{org_id}/{uuid.uuid4().hex}.json"
    _put_json(audit_key, audit)

# ============= MAIN HANDLER =============

# @xray_recorder.capture("lambda_handler")
def lambda_handler(event, context):
    """
    Create a new organization with industry template.
    
    Required input:
    - organization_name: str
    - industry_type: str (pharmacy, retail, restaurant, pharma-distribution)
    - country: str (ISO country code)
    - currency: str (ISO currency code)
    
    Optional input:
    - idempotency_key: str (UUID to prevent duplicates)
    - principal: str (user ID)
    - principal_role: str (user role)
    - ip_address: str (client IP)
    """
    
    # === STEP 1: Check Idempotency ===
    idempotency_key = event.get("idempotency_key")
    if idempotency_key:
        cached_response = _check_idempotency(idempotency_key)
        if cached_response:
            cached_response['from_cache'] = True
            return cached_response
    
    # === STEP 2: Validate Inputs ===
    try:
        organization_name = event["organization_name"].strip()
        industry_type = event["industry_type"].strip()
        country = event["country"].strip()
        currency = event["currency"].strip()
        
        if not organization_name or len(organization_name) < 2:
            return {"ok": False, "error": "organization_name must be at least 2 characters"}
        if not country or len(country) != 2:
            return {"ok": False, "error": "country must be 2-letter ISO code (e.g., 'US', 'GB')"}
        if not currency or len(currency) != 3:
            return {"ok": False, "error": "currency must be 3-letter ISO code (e.g., 'USD', 'EUR')"}
            
    except KeyError as e:
        return {"ok": False, "error": f"Missing required input: {e}"}
    except Exception as e:
        return {"ok": False, "error": f"Invalid input: {e}"}
    
    if industry_type not in INDUSTRY_KEYS:
        return {
            "ok": False, 
            "error": f"Unsupported industry_type '{industry_type}'",
            "supported_types": list(INDUSTRY_KEYS.keys())
        }
    
    # === STEP 3: Check for Duplicate Organization Name ===
    normalized_name = _normalize_name(organization_name)
    name_index_key = f"indexes/organizations/by-name/{normalized_name}.json"
    
    try:
        s3.head_object(Bucket=BUCKET, Key=name_index_key)
        return {
            "ok": False, 
            "error": f"Organization '{organization_name}' already exists",
            "normalized_name": normalized_name
        }
    except ClientError as e:
        if e.response['Error']['Code'] != '404':
            raise  # Unexpected error
        # Name is available, continue
    
    # === STEP 4: Load Industry Template ===
    tpl_key = INDUSTRY_KEYS[industry_type]
    try:
        template = _get_json(tpl_key)
    except ClientError as e:
        return {
            "ok": False,
            "error": f"Failed to load template '{tpl_key}': {e}"
        }
    
    # === STEP 5: Generate Organization Documents ===
    org_id = f"org-{uuid.uuid4().hex[:8]}"
    created_at = _iso()
    y, m, d = _ymd()
    
    # Extract enabled party types from template
    enabled_party_types = [
        p.get("party_type")
        for p in template.get("available_party_types", [])
        if isinstance(p, dict) and p.get("party_type")
    ]
    
    # Organization configuration
    org_cfg = {
        "organization_id": org_id,
        "organization_name": organization_name,
        "industry_type": template.get("industry_id", industry_type),
        "country": country,
        "currency": currency,
        "enabled_party_types": enabled_party_types,
        "industry_settings": template.get("industry_settings", {}),
        "version": 1,
        "created_at": created_at,
        "created_by": event.get("principal", "system"),
        "updated_at": created_at,
        "updated_by": event.get("principal", "system")
    }
    
    # Chart of Accounts seeded from template
    coa_doc = {
        "organization_id": org_id,
        "source_template": tpl_key,
        "chart_of_accounts": template.get("chart_of_accounts", []),
        "seeded_at": created_at,
        "version": 1
    }
    
    # === STEP 6: Write Main Documents ===
    base = f"organization-config/{org_id}"
    org_key = f"{base}/organization.json"
    coa_key = f"{base}/chart-of-accounts.json"
    
    try:
        org_etag = _put_json(org_key, org_cfg)
        coa_etag = _put_json(coa_key, coa_doc)
    except Exception as e:
        return {"ok": False, "error": f"Failed to create organization: {e}"}
    
    # === STEP 7: Create Indexes ===
    pointer = {
        "organization_id": org_id,
        "organization_name": organization_name,
        "key": org_key,
        "country": country,
        "currency": currency,
        "industry_type": org_cfg["industry_type"],
        "created_at": created_at
    }
    
    try:
        _put_json(f"indexes/organizations/by-id/{org_id}.json", pointer)
        _put_json(f"indexes/organizations/by-name/{normalized_name}.json", pointer)
        _put_json(f"indexes/organizations/by-country/{country}/{org_id}.json", pointer)
        _put_json(f"indexes/organizations/by-created/{y}/{m}/{d}/{org_id}.json", pointer)
    except Exception as e:
        # Indexes failed but org was created - log warning but don't fail
        print(f"WARNING: Failed to create indexes for {org_id}: {e}")
    
    # === STEP 8: Audit Log ===
    try:
        _write_audit_log(
            event_type="OrganizationCreated",
            org_id=org_id,
            details={
                "principal": event.get("principal", "system"),
                "principal_role": event.get("principal_role", "admin"),
                "ip_address": event.get("ip_address"),
                "template_used": tpl_key,
                "industry_type": industry_type,
                "country": country,
                "currency": currency,
                "enabled_party_types": enabled_party_types,
                "after_snapshot_s3": f"{org_key}?versionId={org_etag}"
            },
            result="SUCCESS"
        )
    except Exception as e:
        print(f"WARNING: Failed to write audit log: {e}")
    
    # === STEP 9: Prepare Response ===
    response = {
        "ok": True,
        "organization_id": org_id,
        "organization_name": organization_name,
        "organization_config_key": org_key,
        "chart_of_accounts_key": coa_key,
        "template_used": tpl_key,
        "enabled_party_types": enabled_party_types,
        "created_at": created_at
    }
    
    # === STEP 10: Cache for Idempotency ===
    if idempotency_key:
        _cache_idempotency(idempotency_key, response)
    
    return response