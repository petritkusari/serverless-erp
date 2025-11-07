import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json, os, uuid, datetime, re, time, secrets, boto3
from s3_paths import get_idempotency_path, get_sequence_path
from botocore.exceptions import ClientError

# ---------- ENV ----------
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")

# ---------- S3 & KEYS ----------
s3 = boto3.client("s3", region_name=REGION)
ORG_PREFIX       = "organization-config"
REGISTRY_KEY     = "system/config/field-registry.json"
PARTY_TYPES_KEY  = "system/config/party-types.json"

# ---------- SYSTEM/DERIVED FIELDS WE NEVER REQUIRE FROM CLIENT ----------
SKIP_REQUIRED_IDS = {
    "party_id","party_code","codes","is_active","active","version",
    "created_at","created_by","updated_at","updated_by",
    # arrays are optional — required children only enforced if array present
    "contacts","addresses","bank_accounts",
    # these are already validated separately as inputs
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

# ---------- SHAPE-TOLERANT LOADERS ----------
def _load_party_types_catalog():
    try:
        data = _get_json(PARTY_TYPES_KEY)
    except ClientError:
        return {}
    # list?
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
    # object with party_types?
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
    data = _get_json(REGISTRY_KEY)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        fields = data.get("fields", data)
        if isinstance(fields, list):
            return fields
        if isinstance(fields, dict):
            return list(fields.values())
    raise Exception("field-registry.json malformed: expected list or {fields:[...] or fields:{...}}")

# ---------- FIELD APPLICABILITY ----------
def _applicable_for(field_def: dict, party_types, industry_type):
    inds = field_def.get("industries", ["*"])
    pts  = field_def.get("party_types", ["*"])
    ind_ok = ("*" in inds) or (industry_type in inds)
    pt_ok  = ("*" in pts) or any(pt in pts for pt in party_types)
    return ind_ok and pt_ok

def _collect_allowed_and_missing(fields_catalog, party_types, industry_type, payload):
    """
    Only enforce 'required' for *input* fields (skip system-generated/read_only/skip-list).
    For nested arrays, enforce required children only if the array is supplied with items.
    """
    allowed = set()
    missing = []

    arrays_present = {
        "contacts": isinstance(payload.get("contacts"), list) and len(payload["contacts"]) > 0,
        "addresses": isinstance(payload.get("addresses"), list) and len(payload["addresses"]) > 0,
        "bank_accounts": isinstance(payload.get("bank_accounts"), list) and len(payload["bank_accounts"]) > 0,
    }

    for f in fields_catalog:
        if not isinstance(f, dict):
            continue
        fid = f.get("id") or f.get("field_id")
        if not fid:
            continue
        if not _applicable_for(f, party_types, industry_type):
            continue

        allowed.add(fid)

        # enforce only for real input fields
        if fid in SKIP_REQUIRED_IDS or f.get("system_generated") is True or f.get("read_only") is True:
            continue

        if f.get("required") is True:
            parent = f.get("parent_object")
            if parent:
                if arrays_present.get(parent, False):
                    # we could validate per-item here later if needed
                    pass
            else:
                if fid not in payload:
                    missing.append(fid)

    return allowed, missing

# ---------- SEQUENCES ----------
def _gen_random_code(prefix: str) -> str:
    rnd = secrets.randbelow(900000) + 100000
    return f"{prefix}-{rnd}"

def _next_code(org_id: str, party_type: str, prefix: str, retries=5):
    key = f"system/sequences/{org_id}/party-numbers/{party_type}/current.json"
    for attempt in range(retries):
        try:
            obj = s3.get_object(Bucket=BUCKET, Key=key)
            etag = obj["ETag"].strip('"')
            seq  = json.loads(obj["Body"].read().decode("utf-8"))
            curr = int(seq.get("current_value", 0)) + 1
            seq["current_value"] = curr
            seq["last_updated"] = _iso()
            seq["version"] = int(seq.get("version", 0)) + 1
            s3.put_object(Bucket=BUCKET, Key=key,
                          Body=json.dumps(seq).encode("utf-8"),
                          ContentType="application/json",
                          IfMatch=etag)
            return f"{prefix}-{curr:06d}"
        except ClientError as e:
            code = e.response["Error"]["Code"]
            if code in ("404", "NoSuchKey"):
                init = {"sequence_name": f"{party_type}_numbers", "prefix": prefix,
                        "current_value": 1, "last_updated": _iso(), "version": 1}
                try:
                    s3.put_object(Bucket=BUCKET, Key=key,
                                  Body=json.dumps(init).encode("utf-8"),
                                  ContentType="application/json")
                    return f"{prefix}-{1:06d}"
                except ClientError:
                    time.sleep(0.05); continue
            if code == "PreconditionFailed":
                time.sleep(0.05 * (2 ** attempt)); continue
            raise
    return _gen_random_code(prefix)

# ---------- IDEMPOTENCY & AUDIT ----------
def _check_idempotency(key: str):
    if not key: return None
    p = f"idempotency/{key}.json"
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=p)
        return json.loads(obj["Body"].read().decode("utf-8")).get("response")
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404","NoSuchKey"):
            return None
        raise

def _cache_idempotency(key: str, response: dict):
    if not key: return
    p = f"idempotency/{key}.json"
    _put_json(p, {"idempotency_key": key, "response": response, "cached_at": _iso()})

def _audit(event_type: str, org_id: str, party_id: str, details: dict, result="SUCCESS"):
    y, m, d = _ymd()
    entry = {
        "log_id": f"audit-{uuid.uuid4().hex}",
        "event": event_type,
        "timestamp": _iso(),
        "organization_id": org_id,
        "entity_type": "party",
        "entity_id": party_id,
        "action": "CREATE",
        "result": result,
        "details": details,
    }
    k = f"audit-logs/{y}/{m}/{d}/{event_type}/{org_id}/{party_id}/{uuid.uuid4().hex}.json"
    _put_json(k, entry)

# ---------- MAIN ----------
@xray_recorder.capture("lambda_handler")
def lambda_handler(event, context):
    # Idempotency
    idem_key = event.get("idempotency_key")
    if idem_key:
        cached = _check_idempotency(idem_key)
        if cached:
            cached["from_cache"] = True
            return cached

    # Inputs we really need
    org_id      = event.get("organization_id")
    party_types = event.get("party_types")
    party_name  = event.get("party_name")
    if not org_id or not isinstance(org_id, str):
        return {"ok": False, "error": "Required: organization_id (string)"}
    if not isinstance(party_types, list) or not party_types:
        return {"ok": False, "error": "Required: party_types (non-empty list)"}
    if not party_name or not isinstance(party_name, str) or len(party_name.strip()) < 2:
        return {"ok": False, "error": "Required: party_name (string, min 2 chars)"}

    # Organization (industry & allowed party types)
    try:
        org = _get_json(f"{ORG_PREFIX}/{org_id}/organization.json")
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404","NoSuchKey"):
            return {"ok": False, "error": f"Organization '{org_id}' not found"}
        return {"ok": False, "error": f"Failed to load organization: {e}"}
    industry_type = org.get("industry_type")
    enabled_types = org.get("enabled_party_types", [])
    allow_all     = "*" in enabled_types
    for pt in party_types:
        if not (allow_all or pt in enabled_types):
            return {"ok": False, "error": f"Party type '{pt}' not enabled for organization"}

    # Catalogs
    party_types_catalog = _load_party_types_catalog()
    fields_catalog      = _load_registry_fields_array()

    # Build merged payload of simple values + arrays (for conditional checks)
    merged_payload = {}
    for k, v in event.items():
        if isinstance(v, (str, int, float, bool)) and k not in ("organization_id", "party_types", "idempotency_key"):
            merged_payload[k] = v
    for arr in ("contacts","addresses","bank_accounts"):
        if isinstance(event.get(arr), list):
            merged_payload[arr] = event[arr]

    # Allowed + Missing (with the new skip logic)
    allowed_fields, missing = _collect_allowed_and_missing(fields_catalog, party_types, industry_type, merged_payload)
    if missing:
        return {"ok": False, "error": "Missing required fields", "missing": sorted(missing)}

    # Attributes (keep allowed; extra stored under _extra_unvalidated)
    attrs = {}
    if isinstance(event.get("attributes"), dict):
        for k, v in event["attributes"].items():
            if k in allowed_fields:
                attrs[k] = v
        extras = {k: v for k, v in event["attributes"].items() if k not in allowed_fields}
        if extras:
            attrs["_extra_unvalidated"] = extras

    # Duplicate name check
    norm_name = _normalize_name(party_name)
    name_index_key = f"indexes/parties-by-name/{org_id}/{norm_name}.json"
    if _safe_head(name_index_key):
        return {"ok": False, "error": f"Party '{party_name}' already exists in organization", "normalized_name": norm_name}

    # IDs & codes
    party_id   = f"pty-{uuid.uuid4().hex[:12]}"
    created_at = _iso()
    def _prefix_for(pt: str) -> str:
        rec = party_types_catalog.get(pt, {})
        pref = rec.get("default_code_prefix")
        return pref if pref else pt[:4].upper()
    codes = { f"{pt}_number": _next_code(org_id, pt, _prefix_for(pt)) for pt in party_types }

    # Record
    record = {
        "party_id": party_id,
        "organization_id": org_id,
        "party_name": party_name,
        "party_types": party_types,
        "codes": codes,
        "attributes": attrs,
        "active": True,
        "version": 1,
        "created_at": created_at,
        "created_by": event.get("principal", "system"),
        "updated_at": created_at,
        "updated_by": event.get("principal", "system"),
    }
    for arr in ("contacts","addresses","bank_accounts"):
        if isinstance(event.get(arr), list):
            record[arr] = event[arr]

    # Write
    party_key = f"master-data/parties/{org_id}/{party_id}.json"
    try:
        etag = _put_json(party_key, record)
    except Exception as e:
        return {"ok": False, "error": f"Failed to write party: {e}"}

    # Indexes
    pointer = {
        "party_id": party_id,
        "party_name": party_name,
        "party_types": party_types,
        "organization_id": org_id,
        "key": party_key,
        "created_at": created_at,
        "active": True
    }
    try:
        for pt in party_types:
            _put_json(f"indexes/parties-by-type/{org_id}/{pt}/{party_id}.json", pointer)
        for c in codes.values():
            _put_json(f"indexes/parties-by-code/{org_id}/{c}.json", pointer)
        _put_json(name_index_key, pointer)
    except Exception as e:
        print(f"WARNING: failed to create indexes: {e}")

    # Audit
    try:
        _audit("PartyCreated", org_id, party_id, {
            "party_name": party_name,
            "party_types": party_types,
            "codes": codes,
            "after_snapshot_s3": f"{party_key}?versionId={etag}",
            "principal": event.get("principal", "system")
        })
    except Exception as e:
        print(f"WARNING: audit failed: {e}")

    # Response (+cache)
    resp = {
        "ok": True,
        "party_id": party_id,
        "party_key": party_key,
        "party_name": party_name,
        "party_types": party_types,
        "codes": codes,
        "created_at": created_at
    }
    _cache_idempotency(idem_key, resp)
    return resp
