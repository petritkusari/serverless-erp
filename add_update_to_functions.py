#!/usr/bin/env python3
"""
Script to add UPDATE handlers to update_product, account_update, and asset_update functions
"""

import os
import re

UPDATE_HANDLER_TEMPLATE = '''

@xray_recorder.capture("handle_update")
def handle_update(event):
    """Handle UPDATE operation for {entity}"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required field
    if "{code_field}" not in data:
        raise ValueError("Missing required field: {code_field}")

    {entity}_code = data["{code_field}"]

    # Load existing {entity}
    {entity}_key = f"{s3_path}/{{organization_id}}/{{{{entity}}_code}}.json"
    existing_{entity} = _get_json({entity}_key)

    if not existing_{entity}:
        return {{
            "statusCode": 404,
            "body": json.dumps({{
                "ok": False,
                "error": {{
                    "code": "NOT_FOUND",
                    "message": f"{entity_display} {{{{{entity}_code}}}} not found"
                }},
                "metadata": {{
                    "timestamp": _iso()
                }}
            }})
        }}

    # Track changes
    changes = {{}}

    # Update all non-metadata fields
    for field, value in data.items():
        if field == "{code_field}":
            continue  # Skip the identifier field

        # Get current value (handling nested structures)
        current_value = existing_{entity}.get(field)

        if current_value != value:
            changes[field] = {{"old": current_value, "new": value}}
            existing_{entity}[field] = value

    if not changes:
        return {{
            "statusCode": 200,
            "body": json.dumps({{
                "ok": True,
                "message": "No changes detected",
                "data": {{
                    "{entity}_id": existing_{entity}["{entity}_id"],
                    "{code_field}": {entity}_code
                }},
                "metadata": {{
                    "timestamp": _iso()
                }}
            }})
        }}

    # Update metadata
    existing_{entity}["metadata"]["updated_at"] = _iso()
    existing_{entity}["metadata"]["updated_by"] = user_context["user_id"]
    existing_{entity}["metadata"]["version"] = existing_{entity}["metadata"].get("version", 1) + 1

    # Save updated {entity}
    _put_json({entity}_key, existing_{entity})

    # Create update audit log
    yyyy, mm, dd = _iso()[:10].split('-')
    audit_data = {{
        "event_type": "{entity_display}Updated",
        "timestamp": _iso(),
        "organization_id": organization_id,
        "{entity}_id": existing_{entity}["{entity}_id"],
        "{code_field}": {entity}_code,
        "user_id": user_context["user_id"],
        "changes": changes,
        "event_id": str(uuid.uuid4())[:8]
    }}
    audit_key = f"audit-logs/{{yyyy}}/{{mm}}/{{dd}}/{entity_display}Updated/{{organization_id}}/{{audit_data['event_id']}}.json"
    _put_json(audit_key, audit_data)

    return {{
        "statusCode": 200,
        "body": json.dumps({{
            "ok": True,
            "data": {{
                "{entity}_id": existing_{entity}["{entity}_id"],
                "{code_field}": {entity}_code,
                "updated_at": existing_{entity}["metadata"]["updated_at"],
                "changes_count": len(changes)
            }},
            "metadata": {{
                "timestamp": _iso(),
                "s3_key": {entity}_key
            }}
        }})
    }}
'''

def add_update_handler(file_path, entity, code_field, s3_path, entity_display, handler_name):
    """Add UPDATE handler to a Lambda function"""

    print(f"\nProcessing {file_path}...")

    # Read the file
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()

    # Check if UPDATE handler already exists
    if 'def handle_update' in content:
        print(f"  UPDATE handler already exists in {file_path}")
        return False

    # Generate the UPDATE handler
    update_handler = UPDATE_HANDLER_TEMPLATE.format(
        entity=entity,
        code_field=code_field,
        s3_path=s3_path,
        entity_display=entity_display
    )

    # Find the position to insert (before lambda_handler)
    lambda_handler_match = re.search(r'# ==================== LAMBDA HANDLER ====================', content)
    if not lambda_handler_match:
        print(f"  ERROR: Could not find LAMBDA HANDLER section in {file_path}")
        return False

    insert_pos = lambda_handler_match.start()

    # Insert the UPDATE handler
    new_content = content[:insert_pos] + update_handler + "\n\n" + content[insert_pos:]

    # Update the handler_instance line
    new_content = re.sub(
        r'handler_instance = StandardHandler\(".*?", ".*?"\)',
        f'handler_instance = StandardHandler("{handler_name}", "{entity}")',
        new_content
    )

    # Update the handlers dictionary to include UPDATE
    new_content = re.sub(
        r'handlers = \{\s*"CREATE": handle_create\s*\}',
        'handlers = {\n        "CREATE": handle_create,\n        "UPDATE": handle_update\n    }',
        new_content
    )

    # Update the docstring to mention UPDATE
    new_content = new_content.replace(
        '"operation": "CREATE",',
        '"operation": "CREATE" | "UPDATE",'
    )

    # Write the updated content
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(new_content)

    print(f"  [OK] Added UPDATE handler to {file_path}")
    return True

# Configuration for each function
functions = [
    {
        "file_path": "C:/aws/lambda/update_product/lambda_function.py",
        "entity": "product",
        "code_field": "product_code",
        "s3_path": "master-data/products",
        "entity_display": "Product",
        "handler_name": "product_update"
    },
    {
        "file_path": "C:/aws/lambda/account_update/lambda_function.py",
        "entity": "account",
        "code_field": "account_code",
        "s3_path": "master-data/accounts",
        "entity_display": "Account",
        "handler_name": "account_update"
    },
    {
        "file_path": "C:/aws/lambda/asset_update/lambda_function.py",
        "entity": "asset",
        "code_field": "asset_code",
        "s3_path": "master-data/assets",
        "entity_display": "Asset",
        "handler_name": "asset_update"
    }
]

print("=" * 70)
print("Adding UPDATE handlers to functions...")
print("=" * 70)

success_count = 0
for func in functions:
    if add_update_handler(**func):
        success_count += 1

print("\n" + "=" * 70)
print(f"Summary: Added UPDATE handler to {success_count}/{len(functions)} functions")
print("=" * 70)
