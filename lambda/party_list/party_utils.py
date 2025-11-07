"""
Shared utility functions for Party Management Microservices
Contains common functions used across all party operations
"""

import boto3
import json
import os
import uuid
import datetime
import re
import time
import secrets
from botocore.exceptions import ClientError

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


# ---------- DATE/TIME UTILS ----------
def now():
    return datetime.datetime.utcnow()

def iso():
    return now().isoformat() + "Z"

def ymd():
    t = now()
    return t.strftime("%Y"), t.strftime("%m"), t.strftime("%d")


# ---------- STRING UTILS ----------
def normalize_name(name: str) -> str:
    """Normalize party name for indexing"""
    base = re.sub(r"\s+", " ", name.strip().lower())
    base = base.replace(" ", "-")
    return re.sub(r"[^a-z0-9\-]", "", base)


# ---------- S3 OPERATIONS ----------
def get_json(key):
    """Read and parse JSON from S3"""
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
        return json.loads(obj["Body"].read().decode("utf-8"))
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise

def put_json(key, data, if_match_etag=None):
    """Write JSON to S3 with optional conditional write"""
    params = {
        "Bucket": BUCKET,
        "Key": key,
        "Body": json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8"),
        "ContentType": "application/json",
    }
    if if_match_etag:
        params["IfMatch"] = if_match_etag.strip('"')
    resp = s3.put_object(**params)
    return resp.get("ETag", "").strip('"')

def safe_head(key):
    """Check if S3 object exists"""
    try:
        return s3.head_object(Bucket=BUCKET, Key=key)
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise

def list_objects(prefix, max_keys=1000):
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


# ---------- CATALOG LOADERS ----------
def load_party_types_catalog():
    """Load party types configuration"""
    data = get_json(PARTY_TYPES_KEY)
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

def load_registry_fields_array():
    """Load field registry configuration"""
    data = get_json(REGISTRY_KEY)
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


# ---------- FIELD VALIDATION ----------
def applicable_for(field_def: dict, party_types, industry_type):
    """Check if field is applicable for given party types and industry"""
    inds = field_def.get("industries", ["*"])
    pts = field_def.get("party_types", ["*"])
    ind_ok = ("*" in inds) or (industry_type in inds)
    pt_ok = ("*" in pts) or any(pt in pts for pt in party_types)
    return ind_ok and pt_ok

def collect_allowed_and_missing(fields_catalog, party_types, industry_type, payload):
    """Collect allowed fields and check for missing required fields"""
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
        if not applicable_for(f, party_types, industry_type):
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


# ---------- SEQUENCE GENERATION ----------
def gen_random_code(prefix: str) -> str:
    """Generate random code with prefix"""
    rnd = secrets.randbelow(900000) + 100000
    return f"{prefix}-{rnd}"

def next_code(org_id: str, party_type: str, prefix: str, retries=5):
    """Get next sequential code for party type"""
    key = f"system/sequences/{org_id}/party-numbers/{party_type}/current.json"
    for attempt in range(retries):
        try:
            obj = s3.get_object(Bucket=BUCKET, Key=key)
            etag = obj["ETag"].strip('"')
            seq = json.loads(obj["Body"].read().decode("utf-8"))
            curr = int(seq.get("current_value", 0)) + 1
            seq["current_value"] = curr
            seq["last_updated"] = iso()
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
                    "last_updated": iso(),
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
    return gen_random_code(prefix)


# ---------- IDEMPOTENCY ----------
def check_idempotency(key: str):
    """Check if idempotency key exists and return cached response"""
    if not key:
        return None
    p = f"idempotency/{key}.json"
    data = get_json(p)
    return data.get("response") if data else None

def cache_idempotency(key: str, response: dict):
    """Cache response for idempotency key"""
    if not key:
        return
    p = f"idempotency/{key}.json"
    put_json(p, {"idempotency_key": key, "response": response, "cached_at": iso()})


# ---------- AUDIT LOGGING ----------
def audit_party_event(event_type: str, org_id: str, party_id: str, details: dict, result="SUCCESS"):
    """Create audit log entry for party event"""
    y, m, d = ymd()
    entry = {
        "log_id": f"audit-{uuid.uuid4().hex}",
        "event": event_type,
        "timestamp": iso(),
        "organization_id": org_id,
        "entity_type": "party",
        "entity_id": party_id,
        "action": event_type.upper(),
        "result": result,
        "details": details,
    }
    k = f"audit-logs/{y}/{m}/{d}/{event_type}/{org_id}/{party_id}/{uuid.uuid4().hex}.json"
    try:
        put_json(k, entry)
    except Exception as e:
        print(f"WARNING: audit failed: {e}")


# ---------- INDEX MANAGEMENT ----------
def create_party_indexes(org_id, party_id, party_name, party_types, codes, party_key, created_at, active=True):
    """Create all indexes for a party"""
    pointer = {
        "party_id": party_id,
        "party_name": party_name,
        "party_types": party_types,
        "organization_id": org_id,
        "key": party_key,
        "created_at": created_at,
        "active": active
    }

    try:
        # Index by type
        for pt in party_types:
            put_json(f"indexes/parties-by-type/{org_id}/{pt}/{party_id}.json", pointer)

        # Index by code
        for c in codes.values():
            put_json(f"indexes/parties-by-code/{org_id}/{c}.json", pointer)

        # Index by name
        norm_name = normalize_name(party_name)
        put_json(f"indexes/parties-by-name/{org_id}/{norm_name}.json", pointer)
    except Exception as e:
        print(f"WARNING: failed to create indexes: {e}")

def update_party_indexes(org_id, party_id, party_name, party_types, party_key, created_at, active=True):
    """Update indexes for a party (used after update)"""
    pointer = {
        "party_id": party_id,
        "party_name": party_name,
        "party_types": party_types,
        "organization_id": org_id,
        "key": party_key,
        "created_at": created_at,
        "active": active
    }

    try:
        # Update name index
        norm_name = normalize_name(party_name)
        put_json(f"indexes/parties-by-name/{org_id}/{norm_name}.json", pointer)

        # Update type indexes
        for pt in party_types:
            put_json(f"indexes/parties-by-type/{org_id}/{pt}/{party_id}.json", pointer)
    except Exception as e:
        print(f"WARNING: failed to update indexes: {e}")
