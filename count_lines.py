#!/usr/bin/env python3
import os
import json
from pathlib import Path

def count_lines(file_path):
    """Count total, code, comment, and blank lines"""
    try:
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
        
        total = len(lines)
        blank = sum(1 for line in lines if line.strip() == '')
        comments = sum(1 for line in lines if line.strip().startswith('#'))
        code = total - blank - comments
        
        return {
            'total': total,
            'code': code,
            'comments': comments,
            'blank': blank
        }
    except Exception as e:
        return {'total': 0, 'code': 0, 'comments': 0, 'blank': 0, 'error': str(e)}

def main():
    lambda_dir = Path('lambda')
    results = {}
    
    # Find all lambda_function.py files (exclude duplicates in lambda/lambda/)
    for py_file in lambda_dir.rglob('lambda_function.py'):
        # Skip lambda/lambda/* duplicates
        if 'lambda/lambda/' in str(py_file):
            continue
        
        module_name = py_file.parent.name
        counts = count_lines(py_file)
        results[module_name] = {
            'path': str(py_file),
            'counts': counts
        }
    
    # Sort by module name
    sorted_results = dict(sorted(results.items()))
    
    # Calculate totals
    total_lines = sum(r['counts']['total'] for r in sorted_results.values())
    total_code = sum(r['counts']['code'] for r in sorted_results.values())
    total_comments = sum(r['counts']['comments'] for r in sorted_results.values())
    total_blank = sum(r['counts']['blank'] for r in sorted_results.values())
    
    # Print results
    print("=" * 80)
    print("LAMBDA FUNCTION LINE COUNT REPORT")
    print("=" * 80)
    print(f"{'Module Name':<35} {'Total':>8} {'Code':>8} {'Comments':>8} {'Blank':>8}")
    print("-" * 80)
    
    for module, data in sorted_results.items():
        counts = data['counts']
        print(f"{module:<35} {counts['total']:>8} {counts['code']:>8} {counts['comments']:>8} {counts['blank']:>8}")
    
    print("=" * 80)
    print(f"{'TOTAL':<35} {total_lines:>8} {total_code:>8} {total_comments:>8} {total_blank:>8}")
    print("=" * 80)
    print(f"\nTotal Lambda Functions: {len(sorted_results)}")
    print(f"Total Lines of Code: {total_code:,}")
    print(f"Total Lines (including comments/blank): {total_lines:,}")
    
    # Breakdown by category
    print("\n" + "=" * 80)
    print("BREAKDOWN BY MODULE CATEGORY")
    print("=" * 80)
    
    categories = {
        'Chart of Accounts': ['account_create', 'account_list', 'account_update'],
        'Inventory Management': ['inventory_manage', 'goods_receipt_create', 'goods_issue_create', 
                                 'goods_return_create', 'inventory_adjustment_create', 'purchase_order_create'],
        'Sales Order to Cash': ['sales_order_create', 'sales_invoice_create', 'invoice_create', 
                               'invoice_list', 'cash_receipt_create', 'payment_receive'],
        'Purchase to Pay': ['bill_create', 'bill_list', 'payment_make', 'vendor_create', 'vendor_aging'],
        'Customers & Vendors': ['customer_create', 'customer_list', 'customer_aging'],
        'Journal Entries': ['journal_entry_create', 'journal_entry_list', 'journal_entry_reverse'],
        'Master Data': ['create_organization', 'get_organization', 'create_party', 'get_party',
                       'create_product', 'products_get', 'update_product', 'update-party',
                       'warehouse-manage', 'get_fields_for_party_type', 'get-code',
                       'erp-validate-industry-templates']
    }
    
    for category, modules in categories.items():
        cat_code = sum(sorted_results[m]['counts']['code'] for m in modules if m in sorted_results)
        cat_total = sum(sorted_results[m]['counts']['total'] for m in modules if m in sorted_results)
        print(f"{category:<35} {cat_total:>8} lines ({cat_code:>6} code)")
    
    print("=" * 80)

if __name__ == '__main__':
    main()
