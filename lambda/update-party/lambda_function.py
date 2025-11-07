import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json, os, re, uuid, datetime, time, secrets, boto3
from s3_paths import get_sequence_path
from botocore.exceptions import ClientError

# ====== CONFIG ======
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")

ORG_PREFIX = "organization-config"
REGISTRY_KEY = "system/config/field-registry.json"
PARTY_TYPES_KEY = "system/config/party-types.json"

s3 = boto3.client("s3", region_name=REGION)

# ====== SMALL UTILS ======
def _now():
    return datetime.datetime.utcnow()

def _iso():
    return _now().isoformat() + "Z"

def _ymd():
    t = _now()
    return t.strftime("%Y"), t.strftime("%m"), t.strftime("%d")

def _normalize_name(name: str) -> str:
    base = re.sub(r"\s+", " ", (name or "").strip().lower())
    base = base.replace(" ", "-")
    return re.sub(r"[^a-z0-9\-]", "", base)

def _get_json(key: str):
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    return json.loads(obj["Body"].read().decode("utf-8"))

def _head(key: str):
    try:
        return s3.head_object(Bucket=BUCKET, Key=key)
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise

def _put_json(key: str, data, if_match_etag: str | None = None) -> str:
    params = {
        "Bucket": BUCKET,
        "Key": key,
        "Body": json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        "ContentType": "application/json",
    }
    if if_match_etag:
        params["IfMatch"] = if_match_etag.strip('"')
    resp = s3.put_object(**params)
    return (resp.get("ETag") or "").strip('"')

def _delete_key(key: str):
    try:
        s3.delete_object(Bucket=BUCKET, Key=key)
    except ClientError as e:
        if e.response["Error"]["Code"] not in ("404", "NoSuchKey"):
            raise

# ====== LOADERS ======
def _load_party_types() -> dict:
    """
    Returns a dict: {"customer":{"default_code_prefix":None}, ...}
    Accepts:
      - ["customer","vendor",...]
      - [{"id":"customer","default_code_prefix":"CUST"}, ...]
      - {"party_types":[...]}  (either of the above)
      - ["*"] (wildcard: any type allowed)
    """
    data = _get_json(PARTY_TYPES_KEY)

    # Plain list
    if isinstance(data, list):
        if len(data) == 1 and data[0] == "*":
            return {"*": {"default_code_prefix": None}}
        return {str(t): {"default_code_prefix": None} for t in data}

    # Object wrapper
    if isinstance(data, dict) and "party_types" in data and isinstance(data["party_types"], list):
        out = {}
        for it in data["party_types"]:
            if isinstance(it, str):
                out[it] = {"default_code_prefix": None}
            elif isinstance(it, dict) and "id" in it:
                out[str(it["id"])] = {"default_code_prefix": it.get("default_code_prefix")}
        if out:
            return out

    raise Exception("party-types.json malformed")

def _load_registry_fields() -> set:
    """
    Returns a set of allowed attribute IDs.
    Accepts:
      - [ { "id": "...", ... }, ... ]
      - { "fields": [ { "id": "..." }, ... ] }
    """
    data = _get_json(REGISTRY_KEY)
    if isinstance(data, dict) and isinstance(data.get("fields"), list):
        arr = data["fields"]
    elif isinstance(data, list):
        arr = data
    else:
        raise Exception("field-registry.json malformed: expected list or {fields:[...]}")

    ids = set()
    for f in arr:
        if isinstance(f, dict) and "id" in f:
            ids.add(str(f["id"]))
    return ids

# ====== SEQUENCES ======
def _gen_random_code(prefix: str) -> str:
    num = secrets.randbelow(900000) + 100000
    return f"{prefix}-{num}"

def _get_next_code(org_id: str, party_type: str, prefix: str, retries: int = 5) -> str:
    key = f"system/sequences/{org_id}/party-numbers/{party_type}/current.json"
    for attempt in range(retries):
        try:
            obj = s3.get_object(Bucket=BUCKET, Key=key)
            etag = obj["ETag"].strip('"')
            seq = json.loads(obj["Body"].read().decode("utf-8"))
            seq["current_value"] = int(seq.get("current_value", 0)) + 1
            seq["last_updated"] = _iso()
            seq["version"] = int(seq.get("version", 0)) + 1

            s3.put_object(
                Bucket=BUCKET,
                Key=key,
                Body=json.dumps(seq).encode("utf-8"),
                ContentType="application/json",
                IfMatch=etag,
            )
            return f"{prefix}-{seq['current_value']:06d}"
        except ClientError as e:
            code = e.response["Error"]["Code"]
            if code in ("NoSuchKey", "404"):
                init = {
                    "sequence_name": f"{party_type}_numbers",
                    "prefix": prefix,
                    "current_value": 1,
                    "last_updated": _iso(),
                    "version": 1,
                }
                try:
                    s3.put_object(
                        Bucket=BUCKET,
                        Key=key,
                        Body=json.dumps(init).encode("utf-8"),
                        ContentType="application/json",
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

# ====== AUDIT ======
def _write_audit(org_id, party_id, action, details, result="SUCCESS"):
    y, m, d = _ymd()
    entry = {
        "log_id": f"audit-{uuid.uuid4().hex}",
        "event": f"Party{action}",
        "timestamp": _iso(),
        "organization_id": org_id,
        "entity_type": "party",
        "entity_id": party_id,
        "action": action.upper(),
        "result": result,
        "details": details,
    }
    k = f"audit-logs/{y}/{m}/{d}/Party{action}/{org_id}/{party_id}/{uuid.uuid4().hex}.json"
    _put_json(k, entry)

# ====== MAIN HANDLER ======
@xray_recorder.capture("lambda_handler")
def lambda_handler(event, context):
    """
    Update an existing party.

    Required:
      organization_id (str)
      party_id (str)

    Optional:
      party_name (str)
      party_types (list[str])         # validates against system/config/party-types.json
      attributes (dict)               # keys validated by system/config/field-registry.json
      contacts (list)
      addresses (list)
      active (bool)
      principal / updated_by (str)    # for audit
    """
    org_id = event.get("organization_id")
    party_id = event.get("party_id")
    if not org_id or not party_id:
        return {"ok": False, "error": "organization_id and party_id are required"}

    party_key = f"master-data/parties/{org_id}/{party_id}.json"

    head = _head(party_key)
    if not head:
        return {"ok": False, "error": f"Party {party_id} not found"}
    current_etag = head["ETag"].strip('"')
    current = _get_json(party_key)

    allowed_attr_ids = _load_registry_fields()
    pt_catalog = _load_party_types()          # dict
    wildcard = ("*" in pt_catalog)

    # Build next state
    next_doc = dict(current)
    name_changed = False

    # party_name
    if isinstance(event.get("party_name"), str) and event["party_name"].strip():
        new_name = event["party_name"].strip()
        if new_name != current.get("party_name"):
            next_doc["party_name"] = new_name
            name_changed = True

    # attributes
    if isinstance(event.get("attributes"), dict):
        new_attrs = dict(next_doc.get("attributes", {}))
        for k, v in event["attributes"].items():
            if k in allowed_attr_ids:
                new_attrs[k] = v
            else:
                extra = dict(next_doc.get("_extra_unvalidated", {}))
                extra[k] = v
                next_doc["_extra_unvalidated"] = extra
        next_doc["attributes"] = new_attrs

    # contacts / addresses
    if isinstance(event.get("contacts"), list):
        next_doc["contacts"] = event["contacts"]
    if isinstance(event.get("addresses"), list):
        next_doc["addresses"] = event["addresses"]

    # active
    if isinstance(event.get("active"), bool):
        next_doc["active"] = event["active"]

    # party_types: add/remove + issue codes for newly added
    added_types, removed_types = [], []
    if isinstance(event.get("party_types"), list):
        new_types = [str(t) for t in event["party_types"]]

        if not wildcard:
            unknown = [t for t in new_types if t not in pt_catalog]
            if unknown:
                return {"ok": False, "error": f"Unknown party_types: {unknown}"}

        cur_types = list(current.get("party_types", []))
        added_types = [t for t in new_types if t not in cur_types]
        removed_types = [t for t in cur_types if t not in new_types]
        next_doc["party_types"] = new_types

        # codes
        codes = dict(next_doc.get("codes", {}))
        for t in added_types:
            key = f"{t}_number"
            if key not in codes:
                prefix = None if wildcard else pt_catalog.get(t, {}).get("default_code_prefix")
                if not prefix:
                    prefix = t[:4].upper()
                codes[key] = _get_next_code(org_id, t, prefix)
        next_doc["codes"] = codes

    # timestamps / user
    next_doc["updated_at"] = _iso()
    if "updated_by" in event:
        next_doc["updated_by"] = str(event["updated_by"])
    elif "principal" in event:
        next_doc["updated_by"] = str(event["principal"])

    # Write with optimistic lock
    try:
        new_etag = _put_json(party_key, next_doc, if_match_etag=current_etag)
    except ClientError as e:
        if e.response["Error"]["Code"] == "PreconditionFailed":
            return {"ok": False, "error": "Concurrent modification detected. Retry."}
        raise

    # ----- Index maintenance -----
    pointer = {
        "party_id": party_id,
        "party_name": next_doc.get("party_name"),
        "party_types": next_doc.get("party_types", []),
        "organization_id": org_id,
        "key": party_key,
        "updated_at": next_doc["updated_at"],
        "active": next_doc.get("active", True),
    }

    # by-name index
    if name_changed:
        old_norm = _normalize_name(current.get("party_name", ""))
        if old_norm:
            _delete_key(f"indexes/parties-by-name/{org_id}/{old_norm}.json")
        new_norm = _normalize_name(next_doc["party_name"])
        _put_json(f"indexes/parties-by-name/{org_id}/{new_norm}.json", pointer)

    # by-type indexes
    for t in added_types:
        _put_json(f"indexes/parties-by-type/{org_id}/{t}/{party_id}.json", pointer)
    for t in removed_types:
        _delete_key(f"indexes/parties-by-type/{org_id}/{t}/{party_id}.json")

    # by-code index (only for newly added codes)
    for t in added_types:
        code = next_doc.get("codes", {}).get(f"{t}_number")
        if code:
            _put_json(f"indexes/parties-by-code/{org_id}/{code}.json", pointer)

    # audit
    try:
        _write_audit(
            org_id,
            party_id,
            action="Updated",
            details={
                "before_name": current.get("party_name"),
                "after_name": next_doc.get("party_name"),
                "added_types": added_types,
                "removed_types": removed_types,
                "updated_fields": [k for k in event.keys() if k not in ("organization_id","party_id")],
                "after_snapshot_s3": f"{party_key}?versionId={new_etag}",
            },
        )
    except Exception as e:
        print(f"WARNING: audit failed: {e}")

    return {
        "ok": True,
        "party_id": party_id,
        "party_key": party_key,
        "updated_at": next_doc["updated_at"],
        "added_types": added_types,
        "removed_types": removed_types,
    }
