import json, os, re, datetime, boto3
from botocore.exceptions import ClientError

BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")
s3 = boto3.client("s3", region_name=REGION)

# ---- helpers / paths ----
def _normalize_name(s): return re.sub(r"[^a-z0-9\-]", "", re.sub(r"\s+", "-", s.strip().lower()))
def _product_key(org_id, pid): return f"master-data/products/{org_id}/{pid}.json"
def _idx_by_sku(org, sku): return f"indexes/products-by-sku/{org}/{sku}.json"
def _idx_by_name(org, n):  return f"indexes/products-by-name/{org}/{n}.json"
def _idx_by_barcode(org, c): return f"indexes/products-by-barcode/{org}/{c}.json"
def _idx_by_type(org, t, pid): return f"indexes/products-by-type/{org}/{t}/{pid}.json"
def _idx_attr(org, a, v, pid): return f"indexes/products-by-attribute/{org}/{a}/{v}/{pid}.json"

def _get_json_etag(key):
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    return json.loads(obj["Body"].read().decode("utf-8")), obj["ETag"].strip('"')

def _put_json(key, data, if_match=None):
    params = {
        "Bucket": BUCKET, "Key": key,
        "Body": json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        "ContentType": "application/json"
    }
    if if_match: params["IfMatch"] = if_match
    res = s3.put_object(**params)
    return res.get("ETag", "").strip('"')

def _del(key):
    s3.delete_object(Bucket=BUCKET, Key=key)

def _ok(b, c=200): return {"statusCode": c, "body": json.dumps(b)}
def _err(m, c=400): return _ok({"ok": False, "error": m}, c)

# ---- main ----
def lambda_handler(event, context):
    data = event.get("data", {}) or {}
    org = data.get("organization_id")
    pid = data.get("product_id")
    patch = data.get("patch") or {}
    if_match = data.get("if_match_etag")  # optional

    if not org or not pid: return _err("organization_id and product_id required")

    key = _product_key(org, pid)
    try:
        cur, etag = _get_json_etag(key)
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"): return _err("not found", 404)
        raise

    if if_match and if_match != etag:
        return _err(f"ETag mismatch: expected {if_match}, found {etag}", 409)

    # capture old index fields
    old_sku = cur.get("sku")
    old_title_norm = _normalize_name(cur["title"]) if cur.get("title") else None
    old_type = cur.get("product_type")
    old_attrs = (cur.get("attributes") or {}).copy()
    old_barcodes = (cur.get("barcodes") or {})
    old_codes = set(filter(None, [old_barcodes.get("primary")] + list(old_barcodes.get("others") or [])))

    # apply patch (top-level shallow merge)
    for k, v in patch.items():
        cur[k] = v

    # bump version/time
    now = datetime.datetime.utcnow().isoformat() + "Z"
    cur.setdefault("lifecycle", {})
    cur["lifecycle"]["updated_at"] = now
    cur["schema_version"] = cur.get("schema_version", "1.1")

    # write back with optimistic lock
    new_etag = _put_json(key, cur, if_match=etag)

    # pointer for reindex
    pointer = {"organization_id": org, "product_id": pid, "sku": cur.get("sku"), "key": key, "title": cur.get("title")}

    # --- SKU ---
    if cur.get("sku") != old_sku:
        if old_sku: _del(_idx_by_sku(org, old_sku))
        if cur.get("sku"): _put_json(_idx_by_sku(org, cur["sku"]), pointer)

    # --- NAME ---
    new_title_norm = _normalize_name(cur["title"]) if cur.get("title") else None
    if new_title_norm != old_title_norm:
        if old_title_norm: _del(_idx_by_name(org, old_title_norm))
        if new_title_norm: _put_json(_idx_by_name(org, new_title_norm), pointer)

    # --- TYPE ---
    if cur.get("product_type") != old_type:
        if old_type: _del(_idx_by_type(org, old_type, pid))
        if cur.get("product_type"): _put_json(_idx_by_type(org, cur["product_type"], pid), pointer)

    # --- BARCODES (primary + others) ---
    nb = cur.get("barcodes") or {}
    new_codes = set(filter(None, [nb.get("primary")] + list(nb.get("others") or [])))
    # remove stale
    for c in (old_codes - new_codes):
        _del(_idx_by_barcode(org, c))
    # add new
    for c in new_codes:
        _put_json(_idx_by_barcode(org, c), pointer)

    # --- ATTRIBUTE FACETS (for variant children) ---
    if cur.get("product_type") == "VARIANT_CHILD":
        new_attrs = (cur.get("attributes") or {})
        # remove outdated
        for a, v in old_attrs.items():
            if a not in new_attrs or str(new_attrs[a]) != str(v):
                try: _del(_idx_attr(org, str(a), str(v), pid))
                except ClientError: pass
        # add new/updated
        for a, v in new_attrs.items():
            _put_json(_idx_attr(org, str(a), str(v), pid), pointer)

    return _ok({"ok": True, "product_id": pid, "key": key, "etag": new_etag, "updated_at": now})
