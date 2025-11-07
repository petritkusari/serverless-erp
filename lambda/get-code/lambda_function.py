"""
Lambda: get-code (Standard Format)
Look up a Party or Product by code with optional fuzzy matching and org-agnostic search.

Standard Request Format:
{
    "operation": "LOOKUP",
    "organization_id": "org-c3ba6548",  # optional with search_all_orgs=true
    "data": {
        "code": "CUST-000001",
        "entity_type": "party|product|auto",  # optional, default: auto
        "code_type": "sku|barcode|alt|any",  # optional for products, default: any
        "search_all_orgs": false,  # optional, default: false
        "fuzzy": true  # optional, default: true
    },
    "user_context": {
        "user_id": "usr-123",
        "principal": "admin@example.com"
    }
}

Standard Response Format:
{
    "statusCode": 200,
    "body": {
        "ok": true,
        "data": {
            "entity_type": "party|product",
            "organization_id": "org-xxx",
            "entity": { ... },  # full party or product record
            "code_used": "CUST-000001",
            "match_type": "exact|fuzzy-variant|fuzzy-zero-pad",
            "fuzzy_applied": false,
            "index_key": "indexes/parties-by-code/org-xxx/CUST-000001.json",
            "data_key": "master-data/parties/org-xxx/pty-xxx.json"
        },
        "metadata": {
            "timestamp": "2025-11-04T10:00:00Z",
            "debug": {
                "tried": ["list of index keys attempted"]
            }
        }
    }
}
"""

import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json
import os
import re
from datetime import datetime
from botocore.exceptions import ClientError

# Import standard handler
from standard_handler import StandardHandler

# ---------- ENV ----------
BUCKET = os.environ.get("ERP_BUCKET", "erp-serv-acc-dev-europe-frankfurt")
REGION = os.environ.get("AWS_REGION", "eu-central-1")
s3 = boto3.client("s3", region_name=REGION)

# Initialize standard handler
handler_instance = StandardHandler("get-code", "code")


# ---------- UTILITY FUNCTIONS ----------

def iso():
    """Return current timestamp in ISO format"""
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


# ---------- S3 Helpers ----------
def _get_json(key: str):
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
        return json.loads(obj["Body"].read().decode("utf-8"))
    except ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise


def _list_common_prefixes(prefix: str):
    """Return child prefixes (the 'folders') under the given prefix."""
    resp = s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix, Delimiter="/")
    return [p["Prefix"] for p in resp.get("CommonPrefixes", [])]


def _list_objects(prefix: str, max_keys: int = 1000):
    """List objects (keys) under a prefix (paginated)."""
    keys = []
    token = None
    while True:
        kwargs = {"Bucket": BUCKET, "Prefix": prefix, "MaxKeys": max_keys}
        if token:
            kwargs["ContinuationToken"] = token
        resp = s3.list_objects_v2(**kwargs)
        for it in resp.get("Contents", []):
            keys.append(it["Key"])
        if resp.get("IsTruncated"):
            token = resp.get("NextContinuationToken")
        else:
            break
    return keys


# ---------- Normalization / Fuzzy Helpers ----------
_ALNUM = re.compile(r"[^A-Za-z0-9]")


def _normalize_code(s: str) -> str:
    """Remove all non-alphanumerics and upper-case. E.g. 'cust-000001' -> 'CUST000001'"""
    return _ALNUM.sub("", s or "").upper()


_SPLIT = re.compile(r"^([A-Za-z]+)[-_ ]?(\d+)$")


def _decompose_code(code: str):
    """
    Split 'CUST-123' or 'CUST123' -> ('CUST', '123'). Return (None,None) if not decomposable.
    """
    m = _SPLIT.match(code.strip())
    if not m:
        # try after normalization: remove hyphens/spaces
        norm = _normalize_code(code)
        m = _SPLIT.match(norm)
    if m:
        return m.group(1).upper(), m.group(2)
    return None, None


def _candidate_variants(code: str):
    """
    Generate common fixed variants for fuzzy tries:
      - original
      - upper
      - replace spaces/underscores with hyphen
      - collapse multiple hyphens
      - insert hyphen between letters & digits if missing
    """
    c = code.strip()
    variants = []
    variants.append(c)
    variants.append(c.upper())
    # replace underscores/spaces with hyphen
    v = re.sub(r"[ _]+", "-", c)
    v = re.sub(r"-{2,}", "-", v)
    variants.append(v.upper())
    # insert hyphen if letters+digits without hyphen
    letters, digits = _decompose_code(c)
    if letters and digits and "-" not in c:
        variants.append(f"{letters}-{digits.zfill(len(digits))}")
    # unique preserve order
    out, seen = [], set()
    for x in variants:
        if x not in seen:
            out.append(x)
            seen.add(x)
    return out


def _zero_pad_rescues(org_id: str, base_prefix: str, letters: str, digits: str):
    """
    Try to recover zero-padding width by listing existing codes with same alphabetic prefix.
    base_prefix is the index folder, e.g. "indexes/parties-by-code/{org}/"
    Returns list of padded alternatives (most common widths first).
    """
    prefix_to_list = f"{base_prefix}{letters}-"
    keys = _list_objects(prefix_to_list)
    # collect existing widths for that letters prefix
    widths = set()
    for k in keys:
        # filename is like .../{LETTERS-000001}.json
        name = k.split("/")[-1].split(".json")[0]
        m = _SPLIT.match(name)
        if m and m.group(1).upper() == letters:
            widths.add(len(m.group(2)))
    # return candidates padded to any seen width
    out = []
    for w in sorted(widths):
        out.append(f"{letters}-{digits.zfill(w)}")
    return out


# ---------- Core Index Try ----------
def _try_index_once(index_key: str):
    """
    Try an index pointer, then dereference to full object.
    Return (entity, data_key) | (None, None)
    """
    idx = _get_json(index_key)
    if not idx:
        return None, None
    data_key = idx.get("key")
    if not data_key:
        return None, None
    ent = _get_json(data_key)
    if not ent:
        return None, None
    return ent, data_key


# ---------- Party Lookup ----------
def _search_party(code: str, org_id: str | None, search_all_orgs: bool, fuzzy: bool, tried: list):
    """
    Search party code using: indexes/parties-by-code/{org}/{CODE}.json
    With fuzzy matching if enabled.
    """
    index_root = "indexes/parties-by-code"

    # which orgs to scan
    org_ids = []
    if org_id and not search_all_orgs:
        org_ids = [org_id]
    else:
        # scan all orgs (sub-prefixes)
        org_ids = [p.rstrip("/").split("/")[-1] for p in _list_common_prefixes(f"{index_root}/")]

    # exact and fuzzy candidates
    variants = [code] + (_candidate_variants(code) if fuzzy else [])
    letters, digits = _decompose_code(code)

    for oid in org_ids:
        # 1) direct try variants
        for v in variants:
            index_key = f"{index_root}/{oid}/{v}.json"
            ent, data_key = _try_index_once(index_key)
            tried.append(index_key)
            if ent:
                return {
                    "entity_type": "party",
                    "organization_id": oid,
                    "entity": ent,
                    "code_used": v,
                    "match_type": "exact" if v == code else "fuzzy-variant",
                    "fuzzy_applied": v != code,
                    "index_key": index_key,
                    "data_key": data_key,
                }

        # 2) zero-padding rescue (if decomposable and still not found)
        if fuzzy and letters and digits:
            base_prefix = f"{index_root}/{oid}/"
            padded = _zero_pad_rescues(oid, base_prefix, letters, digits)
            for v in padded:
                index_key = f"{base_prefix}{v}.json"
                ent, data_key = _try_index_once(index_key)
                tried.append(index_key)
                if ent:
                    return {
                        "entity_type": "party",
                        "organization_id": oid,
                        "entity": ent,
                        "code_used": v,
                        "match_type": "fuzzy-zero-pad",
                        "fuzzy_applied": True,
                        "index_key": index_key,
                        "data_key": data_key,
                    }

    return None


# ---------- Product Lookup ----------
_PRODUCT_INDEX_FOLDERS = [
    # (folder, match_label)
    ("indexes/products-by-sku", "sku"),
    ("indexes/products-by-barcode", "barcode"),
    ("indexes/products-by-alt", "alt"),
    ("indexes/products-by-altcode", "alt"),
    ("indexes/products-by-code", "code"),
]


def _search_product(code: str, org_id: str | None, search_all_orgs: bool, fuzzy: bool, code_type: str, tried: list):
    """
    Search product using multiple index families:
      - products-by-sku
      - products-by-barcode
      - products-by-alt / -altcode
      - products-by-code (generic)
    """
    # Which index families to try based on hint
    families = []
    if code_type in (None, "", "any"):
        families = _PRODUCT_INDEX_FOLDERS
    elif code_type == "sku":
        families = _PRODUCT_INDEX_FOLDERS[:1]
    elif code_type == "barcode":
        families = [x for x in _PRODUCT_INDEX_FOLDERS if "barcode" in x[0]]
    elif code_type == "alt":
        families = [x for x in _PRODUCT_INDEX_FOLDERS if "alt" in x[0]]
    else:
        families = _PRODUCT_INDEX_FOLDERS  # fallback

    # orgs to search
    def _orgs(index_root: str):
        if org_id and not search_all_orgs:
            return [org_id]
        return [p.rstrip("/").split("/")[-1] for p in _list_common_prefixes(f"{index_root}/")]

    # fuzzy variants
    variants = [code] + (_candidate_variants(code) if fuzzy else [])
    letters, digits = _decompose_code(code)

    for index_root, match_label in families:
        for oid in _orgs(index_root):
            # 1) try direct variants
            for v in variants:
                index_key = f"{index_root}/{oid}/{v}.json"
                ent, data_key = _try_index_once(index_key)
                tried.append(index_key)
                if ent:
                    return {
                        "entity_type": "product",
                        "organization_id": oid,
                        "entity": ent,
                        "code_used": v,
                        "match_type": f"exact-{match_label}" if v == code else f"fuzzy-variant-{match_label}",
                        "fuzzy_applied": v != code,
                        "index_key": index_key,
                        "data_key": data_key,
                    }

            # 2) zero-padding rescue for SKU-like codes
            if fuzzy and letters and digits:
                base_prefix = f"{index_root}/{oid}/"
                padded = _zero_pad_rescues(oid, base_prefix, letters, digits)
                for v in padded:
                    index_key = f"{base_prefix}{v}.json"
                    ent, data_key = _try_index_once(index_key)
                    tried.append(index_key)
                    if ent:
                        return {
                            "entity_type": "product",
                            "organization_id": oid,
                            "entity": ent,
                            "code_used": v,
                            "match_type": f"fuzzy-zero-pad-{match_label}",
                            "fuzzy_applied": True,
                            "index_key": index_key,
                            "data_key": data_key,
                        }

    return None


# ==================== OPERATION HANDLER ====================

@xray_recorder.capture("handle_lookup")
def handle_lookup(event):
    """Handle LOOKUP operation for party/product codes"""

    # Extract parameters from standard format
    data = event.get("data", {})
    code = (data.get("code") or "").strip()

    if not code:
        raise ValueError("Required field in data: code")

    # Optional organization_id (can search all orgs if not provided or search_all_orgs=true)
    org_id = event.get("organization_id")

    entity_type = (data.get("entity_type") or "auto").lower()
    code_type = (data.get("code_type") or "any").lower()
    search_all_orgs = bool(data.get("search_all_orgs", False))
    fuzzy = bool(data.get("fuzzy", True))

    tried = []

    # Auto-infer entity type if not provided
    if entity_type == "auto":
        u = code.upper()
        if any(u.startswith(p) for p in ["CUST-", "VEND-", "EMP-", "PAT-", "PHARM-", "PHAR-", "DRUG-", "REG-", "LOGI", "LOG-"]):
            entity_type = "party"
        elif any(u.startswith(p) for p in ["PROD-", "SKU-", "ITEM-"]):
            entity_type = "product"
        else:
            # unknown — try both
            entity_type = "both"

    # PARTY
    if entity_type in ("party", "both"):
        resp = _search_party(code, org_id, search_all_orgs, fuzzy, tried)
        if resp:
            return {
                "statusCode": 200,
                "body": json.dumps({
                    "ok": True,
                    "data": resp,
                    "metadata": {
                        "timestamp": iso(),
                        "debug": {
                            "tried": tried,
                            "searched_types": entity_type
                        }
                    }
                })
            }

    # PRODUCT
    if entity_type in ("product", "both"):
        resp = _search_product(code, org_id, search_all_orgs, fuzzy, code_type, tried)
        if resp:
            return {
                "statusCode": 200,
                "body": json.dumps({
                    "ok": True,
                    "data": resp,
                    "metadata": {
                        "timestamp": iso(),
                        "debug": {
                            "tried": tried,
                            "searched_types": entity_type
                        }
                    }
                })
            }

    # Not found
    raise FileNotFoundError(
        f"No entity found with code '{code}' "
        f"(searched: {entity_type}, tried {len(tried)} index keys)"
    )


# ==================== LAMBDA HANDLER ====================

def lambda_handler(event, context):
    """
    Main Lambda handler with standard request/response format

    Standard Request:
    {
        "operation": "LOOKUP",
        "organization_id": "org-xxx",  # optional with search_all_orgs
        "data": {
            "code": "CUST-000001",
            "entity_type": "party|product|auto",
            "code_type": "sku|barcode|alt|any",
            "search_all_orgs": false,
            "fuzzy": true
        },
        "user_context": {...}
    }

    Standard Response:
    {
        "statusCode": 200|404|400|500,
        "body": {
            "ok": true|false,
            "data": {...},
            "error": {...},
            "metadata": {...}
        }
    }
    """

    # Allow organization_id to be optional for get-code (unique case)
    # Override standard handler's organization_id validation
    try:
        # Manual validation for get-code
        if "operation" not in event:
            return {
                "statusCode": 400,
                "body": json.dumps({
                    "ok": False,
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Missing required field: operation"
                    },
                    "metadata": {"timestamp": iso()}
                })
            }

        data = event.get("data", {})
        if not data.get("code"):
            return {
                "statusCode": 400,
                "body": json.dumps({
                    "ok": False,
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Missing required field in data: code"
                    },
                    "metadata": {"timestamp": iso()}
                })
            }

        # Call handler directly
        handlers = {"LOOKUP": handle_lookup}
        operation = event.get("operation", "").upper()

        if operation not in handlers:
            return {
                "statusCode": 400,
                "body": json.dumps({
                    "ok": False,
                    "error": {
                        "code": "INVALID_OPERATION",
                        "message": f"Unknown operation: {operation}",
                        "valid_operations": list(handlers.keys())
                    },
                    "metadata": {"timestamp": iso()}
                })
            }

        return handlers[operation](event)

    except ValueError as e:
        return {
            "statusCode": 400,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": str(e)
                },
                "metadata": {"timestamp": iso()}
            })
        }
    except FileNotFoundError as e:
        return {
            "statusCode": 404,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": "NOT_FOUND",
                    "message": str(e)
                },
                "metadata": {"timestamp": iso()}
            })
        }
    except Exception as e:
        print(f"ERROR in get-code: {e}")
        import traceback
        traceback.print_exc()
        return {
            "statusCode": 500,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": f"Unexpected error: {str(e)}"
                },
                "metadata": {"timestamp": iso()}
            })
        }
