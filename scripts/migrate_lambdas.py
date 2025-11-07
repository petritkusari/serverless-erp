"""
Lambda Migration Script - Full Automation
Systematically updates all Lambda functions to use s3_paths.py helper
"""
import os
import re
from pathlib import Path

LAMBDA_DIR = Path("C:/aws/lambda")

# Path mappings: OLD pattern → NEW s3_paths function
PATH_MAPPINGS = {
    # System paths (CRITICAL - affects all Lambdas)
    r'f"sequences/([^"]+)"': 'get_sequence_path(\\1)',
    r'"sequences/([^"]+)"': 'get_sequence_path("\\1")',
    r'f"idempotency-cache/([^/]+)/([^"]+)"': 'get_idempotency_path("\\1", \\2)',
    r'f"idempotency/([^"]+)"': 'get_idempotency_path("unknown", \\1)',
    r'"idempotency/([^"]+)"': 'get_idempotency_path("unknown", "\\1")',
    r'f"posting-queue/([^/]+)/([^"]+)"': 'get_posting_queue_path("\\1", \\2)',
    r'"posting-queue/([^/]+)/([^"]+)"': 'get_posting_queue_path("\\1", "\\2")',

    # Shared data paths
    r'f"currencies/([^"]+)"': 'get_currency_path(\\1)',
    r'"currencies/([^"]+)"': 'get_currency_path("\\1")',
    r'f"exchange-rates/([^"]+)"': 'get_exchange_rate_path(...)',  # Complex, needs manual

    # Financial paths (org-first → entity-first)
    r'f"accounts/{org_id}/([^"]+)"': 'get_account_path(\\1)',
    r'f"accounts/org-[^/]+/([^"]+)"': 'get_account_path(\\1)',

    # Master data paths
    r'f"master-data/products/([^"]+)"': 'get_product_path(\\1)',
    r'"master-data/products/([^"]+)"': 'get_product_path("\\1")',

    # Inventory paths
    r'f"inventory/balances/{org_id}/([^"]+)"': 'get_inventory_balance_path(\\1)',
    r'f"inventory/balances/org-[^/]+/([^"]+)"': 'get_inventory_balance_path(\\1)',
}

# Import statements to add
IMPORT_TEMPLATE = """from s3_paths import (
    get_sequence_path,
    get_idempotency_path,
    get_posting_queue_path,
    get_currency_path,
    get_account_path,
    get_product_path,
    get_inventory_balance_path,
    get_journal_entry_path,
    # Add more as needed
)
"""

def analyze_lambda(lambda_path):
    """Analyze a Lambda function for S3 path usage"""
    py_file = lambda_path / "lambda_function.py"
    if not py_file.exists():
        return None

    with open(py_file, 'r', encoding='utf-8') as f:
        content = f.read()

    # Find all S3 paths
    paths_found = []

    # Pattern 1: Key=variable patterns
    key_patterns = re.findall(r'Key=(\w+)', content)

    # Pattern 2: Direct string patterns
    string_patterns = re.findall(r'["\']([^"\']*(?:sequences|idempotency|currencies|accounts|posting-queue|inventory)[^"\']*)["\']', content)

    # Pattern 3: f-string patterns
    fstring_patterns = re.findall(r'f"([^"]*(?:sequences|idempotency|currencies|accounts|posting-queue|inventory)[^"]*)"', content)

    return {
        'lambda_name': lambda_path.name,
        'has_s3_paths': bool(string_patterns or fstring_patterns),
        'key_vars': key_patterns,
        'string_paths': string_patterns[:5],  # First 5 samples
        'fstring_paths': fstring_patterns[:5],
        'has_import': 'from s3_paths import' in content,
        'needs_update': bool((string_patterns or fstring_patterns) and 'from s3_paths import' not in content)
    }

def get_lambda_categories():
    """Categorize all Lambdas by function"""
    categories = {
        'system': [],
        'financial': [],
        'inventory': [],
        'currency': [],
        'master_data': [],
        'warehouse': [],
        'other': []
    }

    # System keywords
    system_keywords = ['posting', 'queue', 'sequence', 'config']
    financial_keywords = ['account', 'journal', 'invoice', 'bill', 'payment', 'asset']
    inventory_keywords = ['inventory', 'goods', 'stock', 'balance']
    currency_keywords = ['currency', 'exchange', 'rate', 'revaluation']
    master_keywords = ['product', 'party', 'customer', 'vendor', 'location']
    warehouse_keywords = ['warehouse', 'count', 'cycle', 'zone', 'bin']

    for item in LAMBDA_DIR.iterdir():
        if item.is_dir() and (item / "lambda_function.py").exists():
            name = item.name.lower()

            if any(kw in name for kw in system_keywords):
                categories['system'].append(item.name)
            elif any(kw in name for kw in financial_keywords):
                categories['financial'].append(item.name)
            elif any(kw in name for kw in inventory_keywords):
                categories['inventory'].append(item.name)
            elif any(kw in name for kw in currency_keywords):
                categories['currency'].append(item.name)
            elif any(kw in name for kw in master_keywords):
                categories['master_data'].append(item.name)
            elif any(kw in name for kw in warehouse_keywords):
                categories['warehouse'].append(item.name)
            else:
                categories['other'].append(item.name)

    return categories

if __name__ == "__main__":
    print("="*60)
    print("LAMBDA MIGRATION ANALYSIS")
    print("="*60)

    # Categorize Lambdas
    categories = get_lambda_categories()

    print("\n📊 LAMBDA CATEGORIZATION:\n")
    for category, lambdas in categories.items():
        print(f"{category.upper():15} : {len(lambdas):3} Lambdas")
        for lam in sorted(lambdas)[:3]:
            print(f"                  - {lam}")
        if len(lambdas) > 3:
            print(f"                  ... and {len(lambdas)-3} more")

    # Analyze each Lambda
    print("\n\n📋 DETAILED ANALYSIS:\n")

    total = 0
    needs_update = 0
    already_updated = 0

    for item in sorted(LAMBDA_DIR.iterdir()):
        if item.is_dir() and (item / "lambda_function.py").exists():
            analysis = analyze_lambda(item)
            if analysis:
                total += 1
                if analysis['has_import']:
                    already_updated += 1
                    print(f"✅ {analysis['lambda_name']:40} - Already using s3_paths.py")
                elif analysis['needs_update']:
                    needs_update += 1
                    print(f"🔴 {analysis['lambda_name']:40} - NEEDS UPDATE")
                    if analysis['fstring_paths']:
                        print(f"     Sample paths: {analysis['fstring_paths'][0][:60]}")

    print("\n" + "="*60)
    print(f"SUMMARY:")
    print(f"  Total Lambdas:     {total}")
    print(f"  Already Updated:   {already_updated} ✅")
    print(f"  Need Update:       {needs_update} 🔴")
    print(f"  Percentage Done:   {(already_updated/total*100):.1f}%")
    print("="*60)
