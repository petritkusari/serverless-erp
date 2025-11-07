import boto3
from aws_xray_sdk.core import xray_recorder
from aws_xray_sdk.core import patch_all

# Patch AWS SDK calls for X-Ray tracing
patch_all()

import json, boto3, uuid, datetime
from botocore.exceptions import ClientError

BUCKET = "erp-serv-acc-dev-europe-frankfurt"
REGION = "eu-central-1"
REGISTRY_KEY = "system/config/field-registry.json"
TEMPLATE_KEYS = [
    "industry-templates/pharmacy.json",
    "industry-templates/retail.json",
    "industry-templates/restaurant.json",
    "industry-templates/pharma-distribution.json",
]

s3 = boto3.client("s3", region_name=REGION)
eventbridge = boto3.client("events", region_name=REGION)

# Valid account types per ERP specification (Section 5)
VALID_ACCOUNT_TYPES = ["Asset", "Liability", "Equity", "Revenue", "Expense"]

# Valid account subtypes
VALID_ACCOUNT_SUBTYPES = [
    "CurrentAsset", "FixedAsset", "IntangibleAsset", "OtherAsset",
    "CurrentLiability", "LongTermLiability", "OtherLiability",
    "CommonStock", "RetainedEarnings", "Dividends", "OtherEquity",
    "OperatingRevenue", "NonOperatingRevenue", "OtherIncome",
    "COGS", "OperatingExpense", "NonOperatingExpense", "Tax"
]

# ============= HELPER FUNCTIONS =============

def _now():
    return datetime.datetime.utcnow()

def _iso():
    return _now().isoformat() + "Z"

def _ymd():
    t = _now()
    return t.strftime("%Y"), t.strftime("%m"), t.strftime("%d")

def _get_json(key):
    """Read JSON from S3"""
    obj = s3.get_object(Bucket=BUCKET, Key=key)
    body = obj["Body"].read().decode("utf-8")
    return json.loads(body)

def _put_json(key, data):
    """Write JSON to S3"""
    s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"),
        ContentType="application/json"
    )

def _write_audit_log(result: str, details: dict):
    """Write validation audit log"""
    y, m, d = _ymd()
    audit = {
        "event": "TemplateValidationRun",
        "timestamp": _iso(),
        "result": result,
        "details": details
    }
    
    audit_key = f"audit-logs/{y}/{m}/{d}/TemplateValidation/{uuid.uuid4().hex}.json"
    _put_json(audit_key, audit)

def _send_alert(report: dict):
    """Send EventBridge event if validation fails"""
    try:
        eventbridge.put_events(
            Entries=[{
                'Source': 'erp.validation',
                'DetailType': 'TemplateValidationFailed',
                'Detail': json.dumps({
                    'bucket': BUCKET,
                    'failed_checks': [c for c in report["checks"] if not c.get("ok")],
                    'timestamp': _iso()
                })
            }]
        )
    except Exception as e:
        print(f"WARNING: Failed to send EventBridge alert: {e}")

# ============= VALIDATION FUNCTIONS =============

def validate_party_types(party_types: list, template_key: str) -> list:
    """Validate party types structure"""
    checks = []
    
    if not isinstance(party_types, list):
        checks.append({
            "check": "party_types_is_list",
            "ok": False,
            "msg": "available_party_types must be a list"
        })
        return checks
    
    invalid_entries = []
    missing_prefix_warnings = []
    
    for i, pt in enumerate(party_types):
        if not isinstance(pt, dict):
            invalid_entries.append(f"Index {i}: not a dict")
        elif "party_type" not in pt:
            invalid_entries.append(f"Index {i}: missing 'party_type'")
        elif "default_code_prefix" not in pt:
            missing_prefix_warnings.append(f"Party type '{pt.get('party_type')}' missing 'default_code_prefix'")
    
    if invalid_entries:
        checks.append({
            "check": "party_types_structure",
            "ok": False,
            "errors": invalid_entries
        })
    else:
        checks.append({
            "check": "party_types_structure",
            "ok": True,
            "count": len(party_types),
            "warnings": missing_prefix_warnings
        })
    
    return checks

def validate_chart_of_accounts(coa: list, template_key: str) -> list:
    """Validate Chart of Accounts structure"""
    checks = []
    
    if not isinstance(coa, list):
        checks.append({
            "check": "coa_is_list",
            "ok": False,
            "msg": "chart_of_accounts must be a list"
        })
        return checks
    
    invalid_accounts = []
    required_account_fields = ["account_code", "account_name", "account_type"]
    account_codes_seen = set()
    
    for i, acc in enumerate(coa):
        if not isinstance(acc, dict):
            invalid_accounts.append(f"Index {i}: not a dict")
            continue
        
        # Check required fields
        missing_fields = [f for f in required_account_fields if f not in acc]
        if missing_fields:
            invalid_accounts.append(f"Index {i} (code '{acc.get('account_code', '?')}'): missing {missing_fields}")
            continue
        
        # Check duplicate account codes
        acc_code = acc.get("account_code")
        if acc_code in account_codes_seen:
            invalid_accounts.append(f"Index {i}: duplicate account_code '{acc_code}'")
        account_codes_seen.add(acc_code)
        
        # Validate account type
        acc_type = acc.get("account_type")
        if acc_type and acc_type not in VALID_ACCOUNT_TYPES:
            invalid_accounts.append(
                f"Account '{acc_code}': invalid account_type '{acc_type}' (must be one of {VALID_ACCOUNT_TYPES})"
            )
        
        # Validate account subtype (if present)
        acc_subtype = acc.get("account_subtype")
        if acc_subtype and acc_subtype not in VALID_ACCOUNT_SUBTYPES:
            invalid_accounts.append(
                f"Account '{acc_code}': invalid account_subtype '{acc_subtype}'"
            )
    
    if invalid_accounts:
        checks.append({
            "check": "coa_structure",
            "ok": False,
            "errors": invalid_accounts[:20],  # Limit to first 20 errors
            "total_errors": len(invalid_accounts)
        })
    else:
        checks.append({
            "check": "coa_structure",
            "ok": True,
            "account_count": len(coa),
            "unique_codes": len(account_codes_seen)
        })
    
    return checks

def validate_field_references(template: dict, field_ids: set, template_key: str) -> list:
    """Validate that required_fields reference valid registry fields"""
    warnings = []
    
    required_fields = template.get("required_fields", [])
    if not isinstance(required_fields, list):
        return []
    
    invalid_refs = [f for f in required_fields if f not in field_ids]
    if invalid_refs:
        warnings.append({
            "template": template_key,
            "msg": f"Required fields not in registry: {invalid_refs}"
        })
    
    return warnings

def validate_industry_settings(industry_settings: dict, template_key: str) -> list:
    """Validate industry_settings structure"""
    warnings = []
    
    if not isinstance(industry_settings, dict):
        warnings.append({
            "template": template_key,
            "msg": "industry_settings should be a dict"
        })
    
    return warnings

def validate_schema_version(template: dict, template_key: str) -> list:
    """Validate schema version compatibility"""
    warnings = []
    supported_versions = ["1.0", "1.1"]
    
    schema_version = template.get("schema_version", "1.0")
    if schema_version not in supported_versions:
        warnings.append({
            "template": template_key,
            "msg": f"Unknown schema_version '{schema_version}', supported: {supported_versions}"
        })
    
    return warnings

# ============= MAIN HANDLER =============

@xray_recorder.capture("lambda_handler")
def lambda_handler(event, context):
    """
    Validate all industry templates against the field registry.
    
    Checks:
    1. Field registry exists and is valid
    2. All templates have required top-level fields
    3. Party types are properly structured
    4. Chart of Accounts is valid
    5. Field references are valid
    6. Industry settings are valid
    7. Schema version is supported
    8. No duplicate industry_ids
    
    Returns comprehensive validation report with warnings and errors.
    """
    
    report = {
        "bucket": BUCKET,
        "ok": True,
        "checks": [],
        "warnings": [],
        "timestamp": _iso()
    }
    
    # === CHECK 1: Field Registry Exists ===
    try:
        registry = _get_json(REGISTRY_KEY)
        registry_fields = registry.get("fields", registry)
        
        if not isinstance(registry_fields, list):
            report["ok"] = False
            report["checks"].append({
                "name": "registry_exists",
                "key": REGISTRY_KEY,
                "ok": False,
                "error": "Registry 'fields' is not a list"
            })
            return report
        
        field_ids = {
            f["id"] 
            for f in registry_fields 
            if isinstance(f, dict) and "id" in f
        }
        
        report["checks"].append({
            "name": "registry_exists",
            "key": REGISTRY_KEY,
            "ok": True,
            "field_count": len(field_ids)
        })
        
    except ClientError as e:
        report["ok"] = False
        report["checks"].append({
            "name": "registry_exists",
            "key": REGISTRY_KEY,
            "ok": False,
            "error": str(e)
        })
        return report  # Can't proceed without registry
    
    # === CHECK 2-8: Validate Each Template ===
    required_top_fields = ["industry_id", "industry_name", "chart_of_accounts", "available_party_types"]
    industry_ids_seen = []
    
    for tpl_key in TEMPLATE_KEYS:
        try:
            tpl = _get_json(tpl_key)
            template_checks = []
            template_warnings = []
            
            # CHECK 2: Required top-level fields
            missing = [f for f in required_top_fields if f not in tpl]
            if missing:
                report["ok"] = False
                template_checks.append({
                    "check": "required_fields",
                    "ok": False,
                    "missing": missing
                })
            else:
                template_checks.append({
                    "check": "required_fields",
                    "ok": True
                })
            
            # CHECK 3: Party types structure
            party_types = tpl.get("available_party_types", [])
            pt_checks = validate_party_types(party_types, tpl_key)
            template_checks.extend(pt_checks)
            
            # Collect warnings from party type validation
            for check in pt_checks:
                if check.get("warnings"):
                    template_warnings.extend([
                        {"template": tpl_key, "msg": w}
                        for w in check["warnings"]
                    ])
            
            # CHECK 4: Chart of Accounts structure
            coa = tpl.get("chart_of_accounts", [])
            coa_checks = validate_chart_of_accounts(coa, tpl_key)
            template_checks.extend(coa_checks)
            
            # CHECK 5: Field references
            field_warnings = validate_field_references(tpl, field_ids, tpl_key)
            template_warnings.extend(field_warnings)
            
            # CHECK 6: Industry settings
            settings_warnings = validate_industry_settings(
                tpl.get("industry_settings", {}),
                tpl_key
            )
            template_warnings.extend(settings_warnings)
            
            # CHECK 7: Schema version
            version_warnings = validate_schema_version(tpl, tpl_key)
            template_warnings.extend(version_warnings)
            
            # CHECK 8: Track industry_id for duplicate detection
            industry_id = tpl.get("industry_id")
            if industry_id:
                if industry_id in industry_ids_seen:
                    report["ok"] = False
                    template_checks.append({
                        "check": "unique_industry_id",
                        "ok": False,
                        "industry_id": industry_id,
                        "msg": f"Duplicate industry_id '{industry_id}'"
                    })
                else:
                    industry_ids_seen.append(industry_id)
            
            # Aggregate warnings
            report["warnings"].extend(template_warnings)
            
            # Determine if this template passed all checks
            template_ok = all(c.get("ok", False) for c in template_checks if "ok" in c)
            if not template_ok:
                report["ok"] = False
            
            # Add template validation summary
            report["checks"].append({
                "name": "template_validation",
                "key": tpl_key,
                "industry_id": tpl.get("industry_id"),
                "industry_name": tpl.get("industry_name"),
                "checks": template_checks,
                "warnings_count": len(template_warnings),
                "ok": template_ok
            })
            
        except ClientError as e:
            report["ok"] = False
            report["checks"].append({
                "name": "template_read",
                "key": tpl_key,
                "ok": False,
                "error": str(e)
            })
        except json.JSONDecodeError as e:
            report["ok"] = False
            report["checks"].append({
                "name": "template_parse",
                "key": tpl_key,
                "ok": False,
                "error": f"Invalid JSON: {str(e)}"
            })
        except Exception as e:
            report["ok"] = False
            report["checks"].append({
                "name": "template_validation",
                "key": tpl_key,
                "ok": False,
                "error": f"Unexpected error: {str(e)}"
            })
    
    # === Summary Statistics ===
    report["summary"] = {
        "total_templates": len(TEMPLATE_KEYS),
        "templates_passed": sum(1 for c in report["checks"] if c.get("name") == "template_validation" and c.get("ok")),
        "templates_failed": sum(1 for c in report["checks"] if c.get("name") == "template_validation" and not c.get("ok")),
        "total_warnings": len(report["warnings"]),
        "validation_result": "PASSED" if report["ok"] else "FAILED"
    }
    
    # === Write Audit Log ===
    try:
        _write_audit_log(
            result="SUCCESS" if report["ok"] else "FAILED",
            details={
                "templates_checked": len(TEMPLATE_KEYS),
                "checks_passed": report["summary"]["templates_passed"],
                "checks_failed": report["summary"]["templates_failed"],
                "warnings": len(report["warnings"]),
                "invoked_by": event.get("principal", "system")
            }
        )
    except Exception as e:
        print(f"WARNING: Failed to write audit log: {e}")
    
    # === Send Alert if Failed ===
    if not report["ok"]:
        _send_alert(report)
    
    return report