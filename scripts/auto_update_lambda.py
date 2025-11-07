"""
Automated Lambda Updater - Add s3_paths.py imports
"""
import re
import sys
from pathlib import Path

def update_lambda_file(lambda_path):
    """Update a single Lambda function to use s3_paths.py"""
    py_file = Path(lambda_path) / "lambda_function.py"

    if not py_file.exists():
        return False, "No lambda_function.py found"

    try:
        with open(py_file, 'r', encoding='utf-8') as f:
            content = f.read()

        # Check if already updated
        if 'from s3_paths import' in content or 'import s3_paths' in content:
            return False, "Already has s3_paths import"

        # Find the import section (after docstring, before AWS clients)
        lines = content.split('\n')

        # Find where to insert the import
        insert_index = None
        for i, line in enumerate(lines):
            # Look for existing imports or AWS clients section
            if 'import boto3' in line:
                insert_index = i
                break
            if line.strip().startswith('import ') and not line.strip().startswith('"""'):
                insert_index = i + 1

        if insert_index is None:
            # If no imports found, insert after docstring
            for i, line in enumerate(lines):
                if i > 0 and not line.strip().startswith('"""') and not line.strip().startswith('#'):
                    insert_index = i
                    break

        if insert_index is None:
            return False, "Could not find insertion point"

        # Analyze which s3_paths functions are needed
        needed_imports = set()

        if re.search(r'sequences?/', content):
            needed_imports.add('get_sequence_path')
        if re.search(r'idempotency', content):
            needed_imports.add('get_idempotency_path')
        if re.search(r'posting-queue', content):
            needed_imports.add('get_posting_queue_path')
        if re.search(r'currencies/', content):
            needed_imports.add('get_currency_path')
        if re.search(r'exchange-rates?/', content):
            needed_imports.add('get_exchange_rate_path')
        if re.search(r'accounts/', content):
            needed_imports.add('get_account_path')
        if re.search(r'master-data/products', content):
            needed_imports.add('get_product_path')
        if re.search(r'inventory/balances', content):
            needed_imports.add('get_inventory_balance_path')
        if re.search(r'journal-entries', content) or re.search(r'transactions/journal', content):
            needed_imports.add('get_journal_entry_path')
        if re.search(r'invoices/', content):
            needed_imports.add('get_invoice_path')
        if re.search(r'bills/', content):
            needed_imports.add('get_bill_path')
        if re.search(r'payments/', content):
            needed_imports.add('get_payment_path')

        if not needed_imports:
            return False, "No S3 paths detected"

        # Create import statement
        if len(needed_imports) <= 3:
            import_line = f"from s3_paths import {', '.join(sorted(needed_imports))}"
        else:
            import_parts = ',\n    '.join(sorted(needed_imports))
            import_line = f"from s3_paths import (\n    {import_parts}\n)"

        # Insert the import
        lines.insert(insert_index, import_line)

        # Write back
        new_content = '\n'.join(lines)

        # Create backup
        backup_file = py_file.with_suffix('.py.backup')
        with open(backup_file, 'w', encoding='utf-8') as f:
            f.write(content)

        # Write updated content
        with open(py_file, 'w', encoding='utf-8') as f:
            f.write(new_content)

        return True, f"Updated with imports: {', '.join(sorted(needed_imports))}"

    except Exception as e:
        return False, f"Error: {str(e)}"

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python auto_update_lambda.py <lambda_folder>")
        sys.exit(1)

    lambda_folder = sys.argv[1]
    success, message = update_lambda_file(lambda_folder)

    if success:
        print(f"SUCCESS: {message}")
    else:
        print(f"SKIPPED: {message}")
