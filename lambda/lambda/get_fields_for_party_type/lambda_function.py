import json, os, boto3, time
from botocore.exceptions import ClientError

BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")
s3 = boto3.client("s3", region_name=REGION)

REGISTRY_KEY = "system/config/field-registry.json"

# ============= MODULE-LEVEL CACHE =============
_registry_cache = None
_cache_timestamp = None
CACHE_TTL = 300  # 5 minutes

# ============= HELPER FUNCTIONS =============

def _get_json(key):
    """Read JSON from S3"""
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    return json.loads(obj["Body"].read().decode("utf-8"))

def _get_registry_cached():
    """
    Get field registry with in-memory caching.
    Registry changes infrequently, so cache for 5 minutes.
    """
    global _registry_cache, _cache_timestamp
    
    now = time.time()
    
    # Check if cache is valid
    if _cache_timestamp and (now - _cache_timestamp < CACHE_TTL) and _registry_cache:
        return _registry_cache
    
    # Cache miss or expired - fetch from S3
    registry = _get_json(REGISTRY_KEY)
    _registry_cache = registry
    _cache_timestamp = now
    
    return registry

def _template_key(industry_type: str) -> str:
    """Map industry type to template key"""
    mapping = {
        "pharmacy": "industry-templates/pharmacy.json",
        "retail": "industry-templates/retail.json",
        "restaurant": "industry-templates/restaurant.json",
        "pharma_distribution": "industry-templates/pharma-distribution.json",
        "pharma-distribution": "industry-templates/pharma-distribution.json",
    }
    return mapping.get(industry_type)

# ============= MAIN HANDLER =============

def lambda_handler(event, context):
    """
    Get applicable fields for a party type in an organization's industry.
    
    Required input:
    - organization_id: str
    - party_type: str (e.g., "customer", "patient", "vendor")
    
    Returns:
    - List of field definitions applicable to this party type and industry
    """
    
    # === STEP 1: Validate Inputs ===
    org_id = event.get("organization_id")
    party_type = event.get("party_type")
    
    if not org_id or not isinstance(org_id, str):
        return {"ok": False, "error": "Required: organization_id (string)"}
    if not party_type or not isinstance(party_type, str):
        return {"ok": False, "error": "Required: party_type (string)"}
    
    # === STEP 2: Load Organization → Get Industry Type ===
    org_key = f"organization-config/{org_id}/organization.json"
    
    try:
        org = _get_json(org_key)
    except ClientError as e:
        if e.response['Error']['Code'] == 'NoSuchKey':
            return {"ok": False, "error": f"Organization '{org_id}' not found"}
        return {"ok": False, "error": f"Failed to load organization: {e}"}
    
    industry_type = org.get("industry_type")
    if not industry_type:
        return {
            "ok": False, 
            "error": f"Organization has no industry_type",
            "organization_key": org_key
        }
    
    # === STEP 3: Load Field Registry (Cached) ===
    try:
        registry = _get_registry_cached()
        fields = registry.get("fields", registry)  # Tolerate both shapes
    except Exception as e:
        return {"ok": False, "error": f"Failed to load field registry: {e}"}
    
    if not isinstance(fields, list):
        return {"ok": False, "error": "Field registry has invalid format (expected list)"}
    
    # === STEP 4: Filter Fields by Industry AND Party Type ===
    def matches(f):
        """Check if field applies to this industry and party type"""
        if not isinstance(f, dict) or not f.get("id"):
            return False
        
        inds = f.get("industries", ["*"])
        pts = f.get("party_types", ["*"])
        
        # Check industry match
        ind_ok = ("*" in inds) or (industry_type in inds)
        
        # Check party type match
        pt_ok = ("*" in pts) or (party_type in pts)
        
        return ind_ok and pt_ok
    
    applicable = [f for f in fields if matches(f)]
    
    # === STEP 5: Separate Required vs Optional ===
    required = [f for f in applicable if f.get("required") is True]
    optional = [f for f in applicable if f.get("required") is not True]
    
    # === STEP 6: Return Results ===
    return {
        "ok": True,
        "organization_id": org_id,
        "industry_type": industry_type,
        "party_type": party_type,
        "fields": applicable,
        "field_count": len(applicable),
        "required_count": len(required),
        "optional_count": len(optional),
        "required_field_ids": [f["id"] for f in required],
        "from_cache": _cache_timestamp is not None  # Indicate if cached
    }