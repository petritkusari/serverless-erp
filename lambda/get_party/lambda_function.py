import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json, os, uuid, datetime, re, time, secrets, boto3
from botocore.exceptions import ClientError
from s3_paths import get_idempotency_path, get_sequence_path

# ---------- ENV ----------
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")

# ---------- S3 CLIENT ----------
s3 = boto3.client("s3", region_name=REGION)

# ---------- CONSTANTS ----------
ORG_PREFIX = "organization-config"
REGISTRY_KEY = "system/config/field-registry.json"
PARTY_TYPES_KEY = "system/config/party-types.json"

SKIP_REQUIRED_IDS = {
    "party_id", "party_code", "codes", "is_active", "active", "version",
    "created_at", "created_by", "updated_at", "updated_by",
    "contacts", "addresses", "bank_accounts",
    "party_types", "party_name", "organization_id"
}

# ---------- UTILS ----------
def _now():
    return datetime.datetime.utcnow()

def _iso():
    return _now().isoformat() + "Z"

def _ymd():
    t = _now()
    return t.strftime("%Y"), t.strftime("%m"), t.strftime("%d")

def _normalize_name(name: str) -> str:
    base = re.sub(r"\s+", " ", name.strip().lower())
    base = base.replace(" ", "-")
    return re.sub(r"[^a-z0-9\-]", "", base)

def _get_json(key):
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
        return json.loads(obj["Body"].read().decode("utf-8"))
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise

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

def _list_objects(prefix, max_keys=1000):
    """List S3 objects with pagination"""
    results = []
    paginator = s3.get_paginator('list_objects_v2')
    pages = paginator.paginate(Bucket=BUCKET, Prefix=prefix, MaxKeys=max_keys)
    
    for page in pages:
        if 'Contents' in page:
            results.extend(page['Contents'])
        if len(results) >= max_keys:
            break
    
    return results[:max_keys]

# ---------- SHAPE-TOLERANT LOADERS ----------
def _load_party_types_catalog():
    data = _get_json(PARTY_TYPES_KEY)
    if not data:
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
    data = _get_json(REGISTRY_KEY)
    if not data:
        return []
    
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        fields = data.get("fields", data)
        if isinstance(fields, list):
            return fields
        if isinstance(fields, dict):
            return list(fields.values())
    
    return []

# ---------- FIELD APPLICABILITY ----------
def _applicable_for(field_def: dict, party_types, industry_type):
    inds = field_def.get("industries", ["*"])
    pts = field_def.get("party_types", ["*"])
    ind_ok = ("*" in inds) or (industry_type in inds)
    pt_ok = ("*" in pts) or any(pt in pts for pt in party_types)
    return ind_ok and pt_ok

def _collect_allowed_and_missing(fields_catalog, party_types, industry_type, payload):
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
        
        if fid in SKIP_REQUIRED_IDS or f.get("system_generated") is True or f.get("read_only") is True:
            continue
        
        if f.get("required") is True:
            parent = f.get("parent_object")
            if parent:
                if arrays_present.get(parent, False):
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
            seq = json.loads(obj["Body"].read().decode("utf-8"))
            curr = int(seq.get("current_value", 0)) + 1
            seq["current_value"] = curr
            seq["last_updated"] = _iso()
            seq["version"] = int(seq.get("version", 0)) + 1
            s3.put_object(
                Bucket=BUCKET, Key=key,
                Body=json.dumps(seq).encode("utf-8"),
                ContentType="application/json",
                IfMatch=etag
            )
            return f"{prefix}-{curr:06d}"
        except ClientError as e:
            code = e.response["Error"]["Code"]
            if code in ("404", "NoSuchKey"):
                init = {
                    "sequence_name": f"{party_type}_numbers",
                    "prefix": prefix,
                    "current_value": 1,
                    "last_updated": _iso(),
                    "version": 1
                }
                try:
                    s3.put_object(
                        Bucket=BUCKET, Key=key,
                        Body=json.dumps(init).encode("utf-8"),
                        ContentType="application/json"
                    )
                    return f"{prefix}-{1:06d}"
                except ClientError:
                    time.sleep(0.05)
                    continue
            if code == "PreconditionFailed":
                time.sleep(0.05 * (2 ** attempt))
                continue
            raise
    return _gen_random_code(prefix)

# ---------- IDEMPOTENCY & AUDIT ----------
def _check_idempotency(key: str):
    if not key:
        return None
    p = f"idempotency/{key}.json"
    data = _get_json(p)
    return data.get("response") if data else None

def _cache_idempotency(key: str, response: dict):
    if not key:
        return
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
        "action": event_type.upper(),
        "result": result,
        "details": details,
    }
    k = f"audit-logs/{y}/{m}/{d}/{event_type}/{org_id}/{party_id}/{uuid.uuid4().hex}.json"
    try:
        _put_json(k, entry)
    except Exception as e:
        print(f"WARNING: audit failed: {e}")

# ========== OPERATION: CREATE ==========
def op_create(event):
    """Create a new party"""
    
    # Idempotency check
    idem_key = event.get("idempotency_key")
    if idem_key:
        cached = _check_idempotency(idem_key)
        if cached:
            cached["from_cache"] = True
            return cached
    
    # Required inputs
    org_id = event.get("organization_id")
    party_types = event.get("party_types")
    party_name = event.get("party_name")
    
    if not org_id or not isinstance(org_id, str):
        return {"ok": False, "error": "Required: organization_id (string)"}
    if not isinstance(party_types, list) or not party_types:
        return {"ok": False, "error": "Required: party_types (non-empty list)"}
    if not party_name or not isinstance(party_name, str) or len(party_name.strip()) < 2:
        return {"ok": False, "error": "Required: party_name (string, min 2 chars)"}
    
    # Load organization
    org = _get_json(f"{ORG_PREFIX}/{org_id}/organization.json")
    if not org:
        return {"ok": False, "error": f"Organization '{org_id}' not found"}
    
    industry_type = org.get("industry_type")
    enabled_types = org.get("enabled_party_types", [])
    allow_all = "*" in enabled_types
    
    for pt in party_types:
        if not (allow_all or pt in enabled_types):
            return {"ok": False, "error": f"Party type '{pt}' not enabled for organization"}
    
    # Load catalogs
    party_types_catalog = _load_party_types_catalog()
    fields_catalog = _load_registry_fields_array()
    
    # Build merged payload
    merged_payload = {}
    for k, v in event.items():
        if isinstance(v, (str, int, float, bool)) and k not in ("organization_id", "party_types", "idempotency_key", "operation"):
            merged_payload[k] = v
    for arr in ("contacts", "addresses", "bank_accounts"):
        if isinstance(event.get(arr), list):
            merged_payload[arr] = event[arr]
    
    # Validation
    allowed_fields, missing = _collect_allowed_and_missing(fields_catalog, party_types, industry_type, merged_payload)
    if missing:
        return {"ok": False, "error": "Missing required fields", "missing": sorted(missing)}
    
    # Process attributes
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
        return {"ok": False, "error": f"Party '{party_name}' already exists", "normalized_name": norm_name}
    
    # Generate IDs and codes
    party_id = f"pty-{uuid.uuid4().hex[:12]}"
    created_at = _iso()
    
    def _prefix_for(pt: str) -> str:
        rec = party_types_catalog.get(pt, {})
        pref = rec.get("default_code_prefix")
        return pref if pref else pt[:4].upper()
    
    codes = {f"{pt}_number": _next_code(org_id, pt, _prefix_for(pt)) for pt in party_types}
    
    # Build record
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
    
    for arr in ("contacts", "addresses", "bank_accounts"):
        if isinstance(event.get(arr), list):
            record[arr] = event[arr]
    
    # Write to S3
    party_key = f"master-data/parties/{org_id}/{party_id}.json"
    try:
        etag = _put_json(party_key, record)
    except Exception as e:
        return {"ok": False, "error": f"Failed to write party: {e}"}
    
    # Create indexes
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
    _audit("PartyCreated", org_id, party_id, {
        "party_name": party_name,
        "party_types": party_types,
        "codes": codes,
        "principal": event.get("principal", "system")
    })
    
    # Response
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

# ========== OPERATION: GET ==========
def op_get(event):
    """Get party by ID"""
    
    party_id = event.get("party_id")
    org_id = event.get("organization_id")
    
    if not party_id:
        return {"ok": False, "error": "Required: party_id"}
    if not org_id:
        return {"ok": False, "error": "Required: organization_id"}
    
    party_key = f"master-data/parties/{org_id}/{party_id}.json"
    party = _get_json(party_key)
    
    if not party:
        return {"ok": False, "error": f"Party '{party_id}' not found"}
    
    return {"ok": True, "party": party}

# ========== OPERATION: GET BY CODE ==========
def op_get_by_code(event):
    """Get party by any code (CUST-000001, VEND-000002, etc.)"""
    
    code = event.get("code")
    org_id = event.get("organization_id")
    
    if not code:
        return {"ok": False, "error": "Required: code"}
    
    # If org_id provided, direct lookup
    if org_id:
        index_key = f"indexes/parties-by-code/{org_id}/{code}.json"
        pointer = _get_json(index_key)
        
        if not pointer:
            return {"ok": False, "error": f"Code '{code}' not found in organization '{org_id}'"}
        
        party_key = pointer.get("key")
        party = _get_json(party_key)
        
        if not party:
            return {"ok": False, "error": f"Party data not found (index exists but record missing)"}
        
        return {"ok": True, "party": party, "lookup_method": "direct"}
    
    # No org_id: scan all organizations (slower)
    try:
        objects = _list_objects(f"indexes/parties-by-code/")
        
        for obj in objects:
            if code in obj['Key']:
                pointer = _get_json(obj['Key'])
                if pointer and pointer.get("key"):
                    party = _get_json(pointer["key"])
                    if party:
                        return {
                            "ok": True,
                            "party": party,
                            "lookup_method": "scan",
                            "warning": "Scan without organization_id is slow. Provide organization_id for faster lookup."
                        }
        
        return {"ok": False, "error": f"Code '{code}' not found"}
    except Exception as e:
        return {"ok": False, "error": f"Search failed: {e}"}

# ========== OPERATION: LIST ==========
def op_list(event):
    """List parties with optional filters"""
    
    org_id = event.get("organization_id")
    if not org_id:
        return {"ok": False, "error": "Required: organization_id"}
    
    filters = event.get("filters", {})
    party_type_filter = filters.get("party_type")
    active_only = filters.get("active_only", True)
    
    # Pagination
    page = event.get("page", 1)
    page_size = event.get("page_size", 50)
    page_size = min(page_size, 100)  # Max 100 per page
    
    # Determine prefix to scan
    if party_type_filter:
        prefix = f"indexes/parties-by-type/{org_id}/{party_type_filter}/"
    else:
        prefix = f"master-data/parties/{org_id}/"
    
    # List objects
    try:
        objects = _list_objects(prefix, max_keys=1000)
        
        parties = []
        for obj in objects:
            if party_type_filter:
                # Index pointer
                pointer = _get_json(obj['Key'])
                if pointer and pointer.get("key"):
                    party = _get_json(pointer["key"])
                    if party:
                        parties.append(party)
            else:
                # Direct party file
                party = _get_json(obj['Key'])
                if party:
                    parties.append(party)
        
        # Filter by active status
        if active_only:
            parties = [p for p in parties if p.get("active", True)]
        
        # Sort by created_at
        parties.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        # Pagination
        total = len(parties)
        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        page_parties = parties[start_idx:end_idx]
        
        return {
            "ok": True,
            "parties": page_parties,
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total_count": total,
                "total_pages": (total + page_size - 1) // page_size,
                "has_next": end_idx < total,
                "has_prev": page > 1
            },
            "filters_applied": filters
        }
    
    except Exception as e:
        return {"ok": False, "error": f"List failed: {e}"}

# ========== OPERATION: SEARCH ==========
def op_search(event):
    """Search parties by name, email, or other fields"""
    
    org_id = event.get("organization_id")
    search_term = event.get("search_term", "").lower()
    search_fields = event.get("search_fields", ["party_name", "attributes.primary_email"])
    
    if not org_id:
        return {"ok": False, "error": "Required: organization_id"}
    if not search_term or len(search_term) < 2:
        return {"ok": False, "error": "search_term must be at least 2 characters"}
    
    # Load all parties (we could optimize this later with better indexing)
    prefix = f"master-data/parties/{org_id}/"
    
    try:
        objects = _list_objects(prefix, max_keys=1000)
        matches = []
        
        for obj in objects:
            party = _get_json(obj['Key'])
            if not party:
                continue
            
            # Search in specified fields
            found = False
            
            for field in search_fields:
                if "." in field:
                    # Nested field like "attributes.primary_email"
                    parts = field.split(".")
                    value = party
                    for part in parts:
                        if isinstance(value, dict):
                            value = value.get(part, "")
                        else:
                            value = ""
                            break
                else:
                    value = party.get(field, "")
                
                if isinstance(value, str) and search_term in value.lower():
                    found = True
                    break
            
            if found:
                matches.append(party)
        
        # Sort by relevance (name matches first)
        def relevance_score(p):
            score = 0
            if search_term in p.get("party_name", "").lower():
                score += 10
            return score
        
        matches.sort(key=relevance_score, reverse=True)
        
        return {
            "ok": True,
            "matches": matches,
            "match_count": len(matches),
            "search_term": search_term,
            "fields_searched": search_fields
        }
    
    except Exception as e:
        return {"ok": False, "error": f"Search failed: {e}"}

# ========== OPERATION: UPDATE ==========
def op_update(event):
    """Update an existing party with optimistic locking"""
    
    party_id = event.get("party_id")
    org_id = event.get("organization_id")
    expected_version = event.get("expected_version")
    changes = event.get("changes", {})
    
    if not party_id:
        return {"ok": False, "error": "Required: party_id"}
    if not org_id:
        return {"ok": False, "error": "Required: organization_id"}
    if expected_version is None:
        return {"ok": False, "error": "Required: expected_version (for optimistic locking)"}
    if not changes:
        return {"ok": False, "error": "Required: changes (dict of fields to update)"}
    
    party_key = f"master-data/parties/{org_id}/{party_id}.json"
    
    # Read current party
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=party_key)
        current_etag = obj['ETag'].strip('"')
        party = json.loads(obj['Body'].read().decode('utf-8'))
    except ClientError as e:
        if e.response['Error']['Code'] in ('404', 'NoSuchKey'):
            return {"ok": False, "error": f"Party '{party_id}' not found"}
        return {"ok": False, "error": f"Failed to read party: {e}"}
    
    # Version check (optimistic locking)
    current_version = party.get("version", 1)
    if current_version != expected_version:
        return {
            "ok": False,
            "error": "ConcurrentModificationError",
            "message": f"Version mismatch. Expected {expected_version}, found {current_version}",
            "current_version": current_version,
            "expected_version": expected_version
        }
    
    # Apply changes
    old_snapshot = json.dumps(party, ensure_ascii=False)
    
    for key, value in changes.items():
        if key == "attributes" and isinstance(value, dict):
            # Merge attributes
            if "attributes" not in party:
                party["attributes"] = {}
            party["attributes"].update(value)
        elif key in ("contacts", "addresses", "bank_accounts"):
            # Replace arrays entirely
            party[key] = value
        else:
            party[key] = value
    
    # Update metadata
    party["version"] = current_version + 1
    party["updated_at"] = _iso()
    party["updated_by"] = event.get("principal", "system")
    
    # Write with conditional If-Match
    try:
        new_etag = _put_json(party_key, party, if_match_etag=current_etag)
    except ClientError as e:
        if e.response['Error']['Code'] == 'PreconditionFailed':
            return {
                "ok": False,
                "error": "ConcurrentModificationError",
                "message": "Party was modified by another process. Please retry."
            }
        return {"ok": False, "error": f"Failed to write party: {e}"}
    
    # Update indexes if party_name or party_types changed
    if "party_name" in changes or "party_types" in changes:
        pointer = {
            "party_id": party_id,
            "party_name": party.get("party_name"),
            "party_types": party.get("party_types"),
            "organization_id": org_id,
            "key": party_key,
            "created_at": party.get("created_at"),
            "active": party.get("active", True)
        }
        
        try:
            # Update name index
            if "party_name" in changes:
                norm_name = _normalize_name(party["party_name"])
                _put_json(f"indexes/parties-by-name/{org_id}/{norm_name}.json", pointer)
            
            # Update type indexes
            if "party_types" in changes:
                for pt in party["party_types"]:
                    _put_json(f"indexes/parties-by-type/{org_id}/{pt}/{party_id}.json", pointer)
        except Exception as e:
            print(f"WARNING: failed to update indexes: {e}")
    
    # Audit
    _audit("PartyUpdated", org_id, party_id, {
        "changes": changes,
        "previous_version": current_version,
        "new_version": party["version"],
        "principal": event.get("principal", "system")
    })
    
    return {
        "ok": True,
        "party_id": party_id,
        "version": party["version"],
        "updated_at": party["updated_at"],
        "message": "Party updated successfully"
    }

# ========== OPERATION: DELETE (SOFT) ==========
def op_delete(event):
    """Soft delete a party (set active=false)"""
    
    party_id = event.get("party_id")
    org_id = event.get("organization_id")
    expected_version = event.get("expected_version")
    
    if not party_id or not org_id:
        return {"ok": False, "error": "Required: party_id, organization_id"}
    if expected_version is None:
        return {"ok": False, "error": "Required: expected_version"}
    
    # Use update operation to set active=false
    return op_update({
        **event,
        "changes": {
            "active": False,
            "attributes": {
                "deactivated_at": _iso(),
                "deactivated_by": event.get("principal", "system")
            }
        }
    })

# ========== OPERATION: GET STATISTICS ==========
def op_statistics(event):
    """Get statistics about parties in organization"""
    
    org_id = event.get("organization_id")
    if not org_id:
        return {"ok": False, "error": "Required: organization_id"}
    
    prefix = f"master-data/parties/{org_id}/"
    
    try:
        objects = _list_objects(prefix, max_keys=1000)
        
        total = 0
        active = 0
        inactive = 0
        by_type = {}
        
        for obj in objects:
            party = _get_json(obj['Key'])
            if not party:
                continue
            
            total += 1
            
            if party.get("active", True):
                active += 1
            else:
                inactive += 1
            
            for pt in party.get("party_types", []):
                by_type[pt] = by_type.get(pt, 0) + 1
        
        return {
            "ok": True,
            "organization_id": org_id,
            "statistics": {
                "total_parties": total,
                "active_parties": active,
                "inactive_parties": inactive,
                "by_type": by_type
            }
        }
    
    except Exception as e:
        return {"ok": False, "error": f"Statistics failed: {e}"}

# ========== MAIN HANDLER ==========
@xray_recorder.capture("lambda_handler")
def lambda_handler(event, context):
    """
    Unified party management function
    
    Operations:
    - create: Create new party
    - get: Get party by ID
    - get_by_code: Get party by code (CUST-000001, etc.)
    - list: List parties with filters
    - search: Search parties by term
    - update: Update party with optimistic locking
    - delete: Soft delete party
    - statistics: Get party statistics
    """
    
    operation = event.get("operation", "").lower()
    
    if not operation:
        return {"ok": False, "error": "Required: operation (create, get, get_by_code, list, search, update, delete, statistics)"}
    
    operations = {
        "create": op_create,
        "get": op_get,
        "get_by_code": op_get_by_code,
        "list": op_list,
        "search": op_search,
        "update": op_update,
        "delete": op_delete,
        "statistics": op_statistics,
    }
    
    handler = operations.get(operation)
    
    if not handler:
        return {
            "ok": False,
            "error": f"Unknown operation: {operation}",
            "available_operations": list(operations.keys())
        }
    
    try:
        return handler(event)
    except Exception as e:
        print(f"ERROR in operation '{operation}': {e}")
        import traceback
        traceback.print_exc()
        return {"ok": False, "error": f"Operation failed: {str(e)}"}














