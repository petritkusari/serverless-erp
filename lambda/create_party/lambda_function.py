"""
Create Party Lambda - Refactored with Standard Structure
Handles party creation with field registry validation
"""

import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json, os, uuid, datetime, re, time, secrets
from s3_paths import get_idempotency_path, get_sequence_path
from botocore.exceptions import ClientError

# Import standard handler
from standard_handler import (
    StandardHandler,
    extract_data,
    extract_user_context
)

# ---------- ENV ----------
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")

# ---------- S3 & KEYS ----------
s3 = boto3.client("s3", region_name=REGION)
ORG_PREFIX       = "organization-config"
REGISTRY_KEY     = "system/config/field-registry.json"
PARTY_TYPES_KEY  = "system/config/party-types.json"

# Initialize standard handler
handler_instance = StandardHandler("create_party", "party")

# ---------- SYSTEM/DERIVED FIELDS WE NEVER REQUIRE FROM CLIENT ----------
SKIP_REQUIRED_IDS = {
    "party_id","party_code","codes","is_active","active","version",
    "created_at","created_by","updated_at","updated_by",
    "contacts","addresses","bank_accounts",
    "party_types","party_name","organization_id"
}

# ---------- UTILS ----------
def _now(): return datetime.datetime.utcnow()
def _iso(): return _now().isoformat() + "Z"
def _ymd():
    t = _now()
    return t.strftime("%Y"), t.strftime("%m"), t.strftime("%d")

def _normalize_name(name: str) -> str:
    base = re.sub(r"\s+", " ", name.strip().lower())
    base = base.replace(" ", "-")
    return re.sub(r"[^a-z0-9\-]", "", base)

def _get_json(key):
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    return json.loads(obj["Body"].read().decode("utf-8"))

def _put_json(key, data, if_match_etag=None):
    params = {
        "Bucket": BUCKET,
        "Key": key,
        "Body": json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        "ContentType": "application/json",
    }
    if if_match_etag:
        params["IfMatch"] = if_match_etag.strip('"')
    resp = s3.put_object(**params)
    return resp.get("ETag", "").strip('"')

def _safe_head(key):
    try:
        return s3.head_object(Bucket=BUCKET, Key=key)
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise

def _load_party_types_catalog():
    try:
        data = _get_json(PARTY_TYPES_KEY)
    except ClientError:
        return {}
    if isinstance(data, list):
        result = {}
        for it in data:
            if isinstance(it, str):
                result[it] = {"default_code_prefix": None}
            elif isinstance(it, dict):
                t = it.get("id") or it.get("party_type")
                if t:
                    result[str(t)] = {"default_code_prefix": it.get("default_code_prefix")}
        return result
    if isinstance(data, dict) and "party_types" in data:
        items = data["party_types"]
        result = {}
        if isinstance(items, list):
            for it in items:
                if isinstance(it, str):
                    result[it] = {"default_code_prefix": None}
                elif isinstance(it, dict):
                    t = it.get("id") or it.get("party_type")
                    if t:
                        result[str(t)] = {"default_code_prefix": it.get("default_code_prefix")}
        return result
    return {}

def _load_registry_fields_array():
    try:
        reg = _get_json(REGISTRY_KEY)
    except ClientError:
        return []
    if isinstance(reg, list):
        return reg
    if isinstance(reg, dict):
        if "fields" in reg:
            fs = reg["fields"]
            if isinstance(fs, list):
                return fs
            if isinstance(fs, dict):
                return list(fs.values())
    raise Exception("field-registry.json malformed")

def _applicable_for(field_def: dict, party_types, industry_type):
    inds = field_def.get("industries", ["*"])
    pts  = field_def.get("party_types", ["*"])
    ind_ok = ("*" in inds) or (industry_type in inds)
    pt_ok  = ("*" in pts) or any(pt in pts for pt in party_types)
    return ind_ok and pt_ok

def _collect_allowed_and_missing(fields_catalog, party_types, industry_type, payload):
    allowed = set()
    missing = set()

    for f in fields_catalog:
        fid = f.get("id") or f.get("field_id")
        if not fid:
            continue
        if not _applicable_for(f, party_types, industry_type):
            continue

        allowed.add(fid)

        is_required = f.get("required", False)
        is_input = f.get("source") == "input"
        is_read_only = f.get("read_only", False)

        if is_required and is_input and not is_read_only and fid not in SKIP_REQUIRED_IDS:
            parent = f.get("parent")
            if parent:
                parent_val = payload.get(parent)
                if isinstance(parent_val, list) and len(parent_val) > 0:
                    for item in parent_val:
                        if fid not in item or item[fid] in (None, ""):
                            missing.add(f"{parent}.{fid}")
                            break
            else:
                if fid not in payload or payload[fid] in (None, ""):
                    missing.add(fid)

    return allowed, missing

def _next_code(org_id: str, party_type: str, prefix: str) -> str:
    seq_key = get_sequence_path(f"{org_id}/party-{party_type}")
    head = _safe_head(seq_key)
    if not head:
        _put_json(seq_key, {"value": 1})
        return f"{prefix}-000001"

    etag = head.get("ETag", "").strip('"')
    seq = _get_json(seq_key)
    current = seq.get("value", 0)
    new_val = current + 1
    seq["value"] = new_val
    try:
        _put_json(seq_key, seq, if_match_etag=etag)
        return f"{prefix}-{new_val:06d}"
    except ClientError as e:
        if e.response["Error"]["Code"] == "PreconditionFailed":
            time.sleep(secrets.randbelow(100) / 1000.0)
            return _next_code(org_id, party_type, prefix)
        raise

def _audit(event_type, org_id, party_id, details):
    yyyy, mm, dd = _ymd()
    entry = {
        "event_type": event_type,
        "timestamp": _iso(),
        "organization_id": org_id,
        "party_id": party_id,
        "details": details,
        "event_id": str(uuid.uuid4())[:8]
    }
    k = f"audit-logs/{yyyy}/{mm}/{dd}/{event_type}/{org_id}/{entry['event_id']}.json"
    _put_json(k, entry)

def _check_idempotency(idem_key: str):
    try:
        idem_path = get_idempotency_path(idem_key)
        data = _get_json(idem_path)
        return data.get("response")
    except:
        return None

def _save_idempotency(idem_key: str, response):
    idem_path = get_idempotency_path(idem_key)
    _put_json(idem_path, {"response": response, "processed_at": _iso()})


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_create")
def handle_create(event):
    """Handle CREATE operation for party"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Idempotency
    idem_key = event.get("idempotency_key")
    if idem_key:
        cached = _check_idempotency(idem_key)
        if cached:
            cached["from_cache"] = True
            return cached

    # Validate required fields
    party_types = data.get("party_types")
    party_name = data.get("party_name")

    if not isinstance(party_types, list) or not party_types:
        raise ValueError("Required: party_types (non-empty list)")
    if not party_name or not isinstance(party_name, str) or len(party_name.strip()) < 2:
        raise ValueError("Required: party_name (string, min 2 chars)")

    # ARCHITECTURAL FIX: One org per account (RULE #2)
    # Use environment variables instead of loading from S3
    industry_type = os.environ.get("INDUSTRY_TYPE", "*")  # Default to all industries
    enabled_types_str = os.environ.get("ENABLED_PARTY_TYPES", "*")

    # Parse enabled types (comma-separated or "*" for all)
    if enabled_types_str == "*":
        enabled_types = ["*"]
    else:
        enabled_types = [t.strip() for t in enabled_types_str.split(",")]

    allow_all = "*" in enabled_types

    # Validate party types (allow all by default)
    for pt in party_types:
        if not (allow_all or pt in enabled_types):
            raise ValueError(f"Party type '{pt}' not enabled for organization")

    # Load catalogs
    party_types_catalog = _load_party_types_catalog()
    fields_catalog      = _load_registry_fields_array()

    # Build merged payload
    merged_payload = {}
    for k, v in data.items():
        if isinstance(v, (str, int, float, bool)):
            merged_payload[k] = v
    for arr in ("contacts","addresses","bank_accounts"):
        if isinstance(data.get(arr), list):
            merged_payload[arr] = data[arr]

    # Validate fields
    allowed_fields, missing = _collect_allowed_and_missing(fields_catalog, party_types, industry_type, merged_payload)
    if missing:
        raise ValueError(f"Missing required fields: {sorted(missing)}")

    # Filter attributes
    attrs = {k: v for k, v in merged_payload.items() if k in allowed_fields}

    # Generate IDs and codes
    party_id   = f"pty-{uuid.uuid4().hex[:12]}"
    created_at = _iso()

    def _prefix_for(pt: str) -> str:
        rec = party_types_catalog.get(pt, {})
        pref = rec.get("default_code_prefix")
        return pref if pref else pt[:4].upper()

    codes = { f"{pt}_number": _next_code(organization_id, pt, _prefix_for(pt)) for pt in party_types }

    # Build record
    record = {
        "party_id": party_id,
        "organization_id": organization_id,
        "party_name": party_name,
        "party_types": party_types,
        "codes": codes,
        "attributes": attrs,
        "active": True,
        "created_at": created_at,
        "created_by": user_context["user_id"],
        "version": 1
    }

    # Save to S3
    party_key = f"master-data/parties/{organization_id}/{party_id}.json"
    etag = _put_json(party_key, record)

    # Create indexes
    pointer = {
        "party_id": party_id,
        "party_name": party_name,
        "party_types": party_types,
        "organization_id": organization_id,
        "key": party_key,
        "created_at": created_at,
        "active": True
    }

    try:
        for pt in party_types:
            _put_json(f"indexes/parties-by-type/{organization_id}/{pt}/{party_id}.json", pointer)
        for c in codes.values():
            _put_json(f"indexes/parties-by-code/{organization_id}/{c}.json", pointer)
    except:
        pass

    # Audit
    try:
        _audit("PartyCreated", organization_id, party_id, {
            "party_name": party_name,
            "party_types": party_types,
            "codes": codes,
            "after_snapshot_s3": f"{party_key}?versionId={etag}",
            "principal": user_context["principal"]
        })
    except:
        pass

    # Build response
    response = {
        "statusCode": 201,
        "body": json.dumps({
            "ok": True,
            "data": {
                "party_id": party_id,
                "party_name": party_name,
                "party_types": party_types,
                "codes": codes,
                "created_at": created_at
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": party_key
            }
        })
    }

    # Save idempotency
    if idem_key:
        _save_idempotency(idem_key, response)

    return response


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler using standard structure

    Standard Request Format:
    {
        "operation": "CREATE",
        "organization_id": "org-c3ba6548",
        "data": {
            "party_types": ["customer", "vendor"],
            "party_name": "Acme Corporation"
        },
        "user_context": {
            "user_id": "usr-123",
            "principal": "admin@example.com"
        },
        "idempotency_key": "optional-key"
    }
    """

    handlers = {
        "CREATE": handle_create
    }

    return handler_instance.handle(event, handlers)
