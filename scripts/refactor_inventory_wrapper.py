#!/usr/bin/env python3
"""
Script to add standard format wrapper to inventory transaction functions
This preserves all existing business logic while adding standard request/response format
"""

import re

def add_standard_wrapper(filepath, operation="CREATE", entity_type="transaction"):
    """
    Add standard format wrapper to existing Lambda function
    Preserves all business logic, just wraps the handler
    """

    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    # Check if already refactored
    if 'from standard_handler import StandardHandler' in content:
        print(f"  ✓ {filepath} already has standard handler")
        return False

    # Find the imports section (after patch_all())
    import_marker = "patch_all()"
    if import_marker not in content:
        print(f"  ✗ Could not find patch_all() in {filepath}")
        return False

    # Add standard handler import after existing imports
    insert_pos = content.find(import_marker) + len(import_marker)

    # Find where actual imports end (before BUCKET_NAME or first def/class)
    imports_section = content[:insert_pos]
    rest_of_file = content[insert_pos:]

    # Add new imports
    new_imports = '''

# Import standard handler for request/response formatting
from standard_handler import StandardHandler

# Initialize standard handler
handler_instance = StandardHandler("''' + filepath.split('/')[-2] + '''", "''' + entity_type + '''")
'''

    # Add iso() helper function if not exists
    if 'def iso():' not in content:
        new_imports += '''

def iso():
    """Return current UTC timestamp in ISO format"""
    from datetime import datetime
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
'''

    modified_content = imports_section + new_imports + rest_of_file

    # Now wrap the lambda_handler
    # Find the existing lambda_handler function
    handler_pattern = r'(def lambda_handler\(event, context\):.*?)(\n(?=def |class |$))'

    match = re.search(handler_pattern, modified_content, re.DOTALL)
    if not match:
        print(f"  ✗ Could not find lambda_handler in {filepath}")
        return False

    old_handler = match.group(0)

    # Rename old handler to handle_create_internal
    new_internal_handler = old_handler.replace(
        'def lambda_handler(event, context):',
        'def handle_create_internal(event, context):'
    )

    # Create new wrapper lambda_handler
    new_wrapper = '''

def lambda_handler(event, context):
    """
    Main Lambda handler with standard request/response format

    Standard Request:
    {
        "operation": "''' + operation + '''",
        "organization_id": "org-xxx",
        "data": { ... },
        "user_context": { ... }
    }

    Standard Response:
    {
        "statusCode": 200|201|400|404|500,
        "body": {
            "ok": true|false,
            "data": {...},
            "error": {...},
            "metadata": {...}
        }
    }
    """
    try:
        # Check if already in standard format
        if "operation" in event and "data" in event:
            # Extract data from standard format
            organization_id = event.get('organization_id')
            data = event.get('data', {})
            user_context = event.get('user_context', {})

            # Reconstruct event for internal handler (preserves old format)
            internal_event = {
                'organization_id': organization_id,
                **data,  # Spread data fields to top level
                'user_context': user_context
            }
        else:
            # Old format - pass through
            internal_event = event

        # Call internal handler with original logic
        result = handle_create_internal(internal_event, context)

        # Check if result is already in standard format
        if isinstance(result, dict) and 'statusCode' in result and 'body' in result:
            body = result.get('body')

            # If body is string, parse it
            if isinstance(body, str):
                import json
                body = json.loads(body)

            # Check if already in standard format with ok field
            if isinstance(body, dict) and 'ok' in body:
                return result

            # Old format - wrap in standard format
            if isinstance(body, dict):
                return {
                    "statusCode": result.get('statusCode', 200),
                    "body": json.dumps({
                        "ok": result.get('statusCode', 200) < 400,
                        "data": body,
                        "metadata": {
                            "timestamp": iso()
                        }
                    }, default=str)
                }

        return result

    except Exception as e:
        print(f"ERROR in lambda_handler wrapper: {e}")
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
                "metadata": {
                    "timestamp": iso()
                }
            })
        }
'''

    # Replace old handler with both new ones
    modified_content = modified_content.replace(old_handler, new_internal_handler + new_wrapper)

    # Write back
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(modified_content)

    print(f"  ✓ Refactored {filepath}")
    return True


if __name__ == '__main__':
    import sys

    functions = [
        ('C:/aws/lambda/goods_receipt_create/lambda_function.py', 'CREATE', 'goods_receipt'),
        ('C:/aws/lambda/goods_return_create/lambda_function.py', 'CREATE', 'goods_return'),
        ('C:/aws/lambda/inventory_adjustment_create/lambda_function.py', 'CREATE', 'inventory_adjustment'),
    ]

    print("Refactoring inventory transaction functions...\n")

    for filepath, operation, entity_type in functions:
        print(f"Processing {filepath.split('/')[-2]}...")
        add_standard_wrapper(filepath, operation, entity_type)
        print()

    print("Done!")
