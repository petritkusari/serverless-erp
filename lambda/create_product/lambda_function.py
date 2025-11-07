import boto3
# from aws_xray_sdk.core import xray_recorder
# from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
# patch_all()

import json, os, re, time, uuid, datetime, boto3
from s3_paths import get_idempotency_path, get_product_path
from botocore.exceptions import ClientError

# ========= ENV / CLIENTS =========
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")
s3 = boto3.client("s3", region_name=REGION)

# ========= HELPERS =========
def _now(): return datetime.datetime.utcnow()
def _iso(): return _now().isoformat() + "Z"

def _get_json(key):
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    return json.loads(obj["Body"].read().decode("utf-8"))

def _try_get_json(key):
    try:
        return _get_json(key)
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise

def _put_json(key, data, if_match=None):
    params = {
        "Bucket": BUCKET, "Key": key,
        "Body": json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        "ContentType": "application/json"
    }
    if if_match: params["IfMatch"] = if_match
    res = s3.put_object(**params)
    return res.get("ETag", "").strip('"')

def _head(key):
    try:
        return s3.head_object(Bucket=BUCKET, Key=key)
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"): return None
        raise

def _normalize_name(s: str) -> str:
    return re.sub(r"[^a-z0-9\-]", "", re.sub(r"\s+", "-", s.strip().lower()))

def _normalize_sku(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._\-]", "", s.strip())

def _resp(code, body): return {"statusCode": code, "body": json.dumps(body)}

# ========= PATH BUILDERS =========
def _product_key(org_id, pid): return f"master-data/products/{org_id}/{pid}.json"
def _idx_by_sku(org_id, sku): return f"indexes/products-by-sku/{org_id}/{sku}.json"
def _idx_by_name(org_id, name_norm): return f"indexes/products-by-name/{org_id}/{name_norm}.json"
def _idx_by_barcode(org_id, code): return f"indexes/products-by-barcode/{org_id}/{code}.json"
def _idx_by_type(org_id, ptype, pid): return f"indexes/products-by-type/{org_id}/{ptype}/{pid}.json"
def _idx_attr(org_id, attr, val, pid): return f"indexes/products-by-attribute/{org_id}/{attr}/{val}/{pid}.json"

# ========= IDMP/AUDIT =========
def _idem_get(key):
    try:
        return json.loads(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()).get("response")
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"): return None
        raise

def _idem_put(key, resp):
    _put_json(key, {"cached_at": _iso(), "response": resp})

def _audit(org_id, event, details):
    y=_now().strftime("%Y"); m=_now().strftime("%m"); d=_now().strftime("%d")
    k=f"audit-logs/{y}/{m}/{d}/{event}/{org_id}/{uuid.uuid4().hex}.json"
    _put_json(k, {"event": event, "timestamp": _iso(), "organization_id": org_id, "details": details})

# ========= VALIDATION / SHAPING =========
PRODUCT_TYPES = {
    "STANDARD","VARIANT_PARENT","VARIANT_CHILD","SERVICE","SUBSCRIPTION",
    "BUNDLE","DIGITAL","FEE","FINANCIAL_PRODUCT","POLICY","MENU_ITEM","ENGAGEMENT"
}

def _ensure_custom_fields(cf: dict | None) -> dict:
    cf = cf or {}
    def fill(group, total, prefix):
        g = cf.get(group) or {}
        for i in range(1, total+1):
            g.setdefault(f"{prefix}{i}", None)
        cf[group] = g
    fill("str", 20, "custom_str")
    fill("int", 10, "custom_int")
    fill("num", 10, "custom_num")
    fill("bool",10, "custom_bool")
    fill("date",10, "custom_date")
    return cf

def _index_barcodes(org_id, product, pointer):
    b = product.get("barcodes") or {}
    prim = b.get("primary")
    if prim: _put_json(_idx_by_barcode(org_id, prim), pointer)
    for alt in (b.get("others") or []):
        if isinstance(alt, str) and alt:
            _put_json(_idx_by_barcode(org_id, alt), pointer)

def _validate_variant_attrs(parent: dict, attrs: dict):
    defs = parent.get("attributes_def") or []
    req = {d["name"] for d in defs if d.get("required")}
    missing = [n for n in sorted(req) if n not in attrs]
    if missing:
        raise ValueError(f"Missing required variant attributes: {missing}")
    issues=[]
    for d in defs:
        n=d["name"]; allowed=d.get("allowed")
        if n in attrs and allowed and attrs[n] not in allowed:
            issues.append(f"{n}='{attrs[n]}' not in {allowed}")
    if issues:
        raise ValueError(f"Invalid variant attributes: {issues}")

# ========= MAIN OPS =========
def create_product(data):
    """Create STANDARD / SERVICE / VARIANT_PARENT / ... (not variant child)."""
    org_id = data.get("organization_id")
    ptype  = data.get("product_type")
    if not org_id:  return _resp(400, {"ok": False, "error": "organization_id required"})
    if ptype not in PRODUCT_TYPES or ptype == "VARIANT_CHILD":
        return _resp(400, {"ok": False, "error": f"invalid product_type: {ptype}"})

    idem_key = data.get("idempotency_key")
    if idem_key:
        cached = _idem_get(f"idempotency/{idem_key}.json")
        if cached:
            cached["from_cache"] = True
            return _resp(200, cached)

    sku = data.get("sku")
    if ptype != "VARIANT_PARENT":
        if not sku: return _resp(400, {"ok": False, "error": "sku required for this product_type"})
        sku = _normalize_sku(sku)

    # uniqueness by SKU (if provided)
    if sku and _head(_idx_by_sku(org_id, sku)):
        return _resp(400, {"ok": False, "error": f"SKU '{sku}' already exists in org"})

    pid = f"prd-{uuid.uuid4().hex[:12]}"
    now = _iso()

    record = {
        "schema_version": data.get("schema_version","1.1"),
        "organization_id": org_id,
        "product_id": pid,
        "product_type": ptype,
        "parent_product_id": None,
        "sku": sku,
        "title": data.get("title"),
        "subtitle": data.get("subtitle"),
        "description": data.get("description"),
        "descriptions_by_locale": data.get("descriptions_by_locale"),
        "category_path": data.get("category_path"),
        "brand": data.get("brand"),
        "model": data.get("model"),
        "tags": data.get("tags", []),
        "seo": data.get("seo"),
        "web": data.get("web"),
        "uom": data.get("uom", {"base": "EA", "conversions": []}),
        "pricing": data.get("pricing", {}),
        "costing": data.get("costing", {}),
        "accounting_mappings": data.get("accounting_mappings", {}),
        "inventory": data.get("inventory", {}),
        "dimensions": data.get("dimensions", {}),
        "shipping": data.get("shipping", {}),
        "compliance": data.get("compliance", {}),
        "barcodes": data.get("barcodes", {"primary": None, "others": []}),
        "media": data.get("media", {"image_keys": [], "datasheets": [], "documents": []}),
        "attributes_def": data.get("attributes_def") if ptype=="VARIANT_PARENT" else [],
        "attributes": None,          # concrete attrs only on variant child
        "variants": [],              # parent can hold light pointers
        "bundle_components": data.get("bundle_components", []),
        "service": data.get("service"),
        "restaurant": data.get("restaurant"),
        "digital": data.get("digital"),
        "banking_insurance": data.get("banking_insurance"),
        "legal_accounting": data.get("legal_accounting"),
        "marketplace": data.get("marketplace"),
        "localization": data.get("localization", {}),
        "lifecycle": {"active": True, "created_at": now, "updated_at": now},
        "custom_fields": _ensure_custom_fields(data.get("custom_fields"))
    }

    pkey = _product_key(org_id, pid)
    _put_json(pkey, record)

    pointer = {"organization_id": org_id, "product_id": pid, "sku": sku, "key": pkey, "title": record.get("title")}
    if sku: _put_json(_idx_by_sku(org_id, sku), pointer)
    if record.get("title"):
        _put_json(_idx_by_name(org_id, _normalize_name(record["title"])), pointer)
    _index_barcodes(org_id, record, pointer)
    _put_json(_idx_by_type(org_id, ptype, pid), pointer)

    _audit(org_id, "ProductCreated", {"product_id": pid, "sku": sku, "product_type": ptype})

    resp = {"ok": True, "organization_id": org_id, "product_id": pid, "sku": sku, "key": pkey, "product_type": ptype, "created_at": now}
    if idem_key: _idem_put(f"idempotency/{idem_key}.json", resp)
    return _resp(200, resp)

def create_variant(data):
    """Create VARIANT_CHILD under a VARIANT_PARENT."""
    org_id = data.get("organization_id")
    parent_id = data.get("parent_product_id")
    attrs = data.get("attributes") or {}
    if not org_id or not parent_id:
        return _resp(400, {"ok": False, "error": "organization_id and parent_product_id required"})

    parent_key = _product_key(org_id, parent_id)
    parent = _try_get_json(parent_key)
    if not parent: return _resp(404, {"ok": False, "error": "parent not found"})
    if parent.get("product_type") != "VARIANT_PARENT":
        return _resp(400, {"ok": False, "error": "parent is not VARIANT_PARENT"})

    _validate_variant_attrs(parent, attrs)

    # SKU: use provided or derive from parent sku + sorted attrs
    sku = data.get("sku")
    if not sku:
        base = parent.get("sku") or f"PRD{parent_id[-6:]}"
        suffix = "-".join(str(attrs[k]) for k in sorted(attrs.keys()))
        sku = f"{base}-{suffix}"
    sku = _normalize_sku(sku)

    # uniqueness by SKU
    if _head(_idx_by_sku(org_id, sku)):
        return _resp(400, {"ok": False, "error": f"SKU '{sku}' already exists in org"})

    pid = f"prd-{uuid.uuid4().hex[:12]}"
    now = _iso()

    record = {
        "schema_version": parent.get("schema_version", "1.1"),
        "organization_id": org_id,
        "product_id": pid,
        "product_type": "VARIANT_CHILD",
        "parent_product_id": parent_id,
        "sku": sku,
        "title": parent.get("title"),
        "subtitle": parent.get("subtitle"),
        "description": parent.get("description"),
        "descriptions_by_locale": parent.get("descriptions_by_locale"),
        "category_path": parent.get("category_path"),
        "brand": parent.get("brand"),
        "model": parent.get("model"),
        "tags": list(set((parent.get("tags") or []) + ["variant"])),

        "uom": parent.get("uom", {"base": "EA", "conversions": []}),
        "pricing": data.get("pricing", parent.get("pricing", {})),
        "costing": data.get("costing", parent.get("costing", {})),
        "accounting_mappings": data.get("accounting_mappings", parent.get("accounting_mappings", {})),
        "inventory": data.get("inventory", parent.get("inventory", {})),
        "dimensions": data.get("dimensions", parent.get("dimensions", {})),
        "shipping": data.get("shipping", parent.get("shipping", {})),
        "compliance": data.get("compliance", parent.get("compliance", {})),
        "barcodes": data.get("barcodes", {"primary": None, "others": []}),
        "media": data.get("media", parent.get("media", {"image_keys": [], "datasheets": [], "documents": []})),

        "attributes_def": parent.get("attributes_def"),
        "attributes": attrs,
        "variants": [],                    # not used on child
        "bundle_components": [],

        "service": data.get("service"),
        "restaurant": data.get("restaurant"),
        "digital": data.get("digital"),
        "banking_insurance": data.get("banking_insurance"),
        "legal_accounting": data.get("legal_accounting"),
        "marketplace": data.get("marketplace"),
        "localization": data.get("localization", {}),
        "lifecycle": {"active": True, "created_at": now, "updated_at": now},
        "custom_fields": _ensure_custom_fields(data.get("custom_fields"))
    }

    pkey = _product_key(org_id, pid)
    _put_json(pkey, record)

    # (optional) append light pointer to parent. No strong locking in MVP.
    parent.setdefault("variants", [])
    parent["variants"].append({"product_id": pid, "sku": sku, "attributes": attrs})
    _put_json(parent_key, parent)

    pointer = {"organization_id": org_id, "product_id": pid, "sku": sku, "key": pkey, "title": record.get("title")}
    _put_json(_idx_by_sku(org_id, sku), pointer)
    if record.get("title"):
        _put_json(_idx_by_name(org_id, _normalize_name(record["title"])), pointer)
    _index_barcodes(org_id, record, pointer)
    _put_json(_idx_by_type(org_id, "VARIANT_CHILD", pid), pointer)
    for a, v in (attrs or {}).items():  # facet indexes
        _put_json(_idx_attr(org_id, str(a), str(v), pid), pointer)

    _audit(org_id, "ProductVariantCreated", {"parent_product_id": parent_id, "product_id": pid, "sku": sku, "attributes": attrs})
    return _resp(200, {"ok": True, "organization_id": org_id, "product_id": pid, "sku": sku, "key": pkey, "product_type": "VARIANT_CHILD", "created_at": now})

# ========= LAMBDA HANDLER =========
# @xray_recorder.capture("lambda_handler")
def lambda_handler(event, context):
    op = (event.get("operation") or "").strip()
    data = event.get("data", {}) or {}
    if op == "create":
        return create_product(data)
    elif op == "create_variant":
        return create_variant(data)
    else:
        return _resp(400, {"ok": False, "error": "Invalid operation"})
