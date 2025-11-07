"""
Script to add UPDATE operation handlers to update_product, account_update, and asset_update functions
"""

# UPDATE handler template for update_product
update_product_handler = '''
@xray_recorder.capture("handle_update")
def handle_update(event):
    """Handle UPDATE operation for product"""

    organization_id = event["organization_id"]
    data = extract_data(event)
    user_context = extract_user_context(event)

    # Validate required field
    if "product_code" not in data:
        raise ValueError("Missing required field: product_code")

    product_code = data["product_code"]

    # Load existing product
    product_key = f"master-data/products/{organization_id}/{product_code}.json"
    existing_product = _get_json(product_key)

    if not existing_product:
        return {
            "statusCode": 404,
            "body": json.dumps({
                "ok": False,
                "error": {
                    "code": "NOT_FOUND",
                    "message": f"Product {product_code} not found"
                },
                "metadata": {
                    "timestamp": _iso()
                }
            })
        }

    # Track changes
    changes = {}
    old_status = existing_product.get("status")

    # Update fields
    updateable_fields = [
        "product_name", "product_type", "email", "phone", "website",
        "billing_address", "shipping_address", "payment_terms", "payment_days",
        "discount_percent", "discount_days", "credit_limit", "currency_code",
        "ar_account_code", "ar_account_name", "status", "tax_id", "tax_exempt",
        "custom_fields"
    ]

    for field in updateable_fields:
        if field in data:
            old_value = existing_product.get(field)
            new_value = data[field]
            if old_value != new_value:
                changes[field] = {"old": old_value, "new": new_value}

                # Update nested structures
                if field == "email" or field == "phone" or field == "website":
                    existing_product["contact_info"][field] = new_value
                elif field == "billing_address":
                    existing_product["addresses"]["billing"] = new_value
                elif field == "shipping_address":
                    existing_product["addresses"]["shipping"] = new_value
                elif field in ["payment_terms", "payment_days", "discount_percent", "discount_days"]:
                    if field == "payment_terms":
                        existing_product["payment_terms"]["term_type"] = new_value
                    elif field == "payment_days":
                        existing_product["payment_terms"]["days"] = new_value
                    elif field == "discount_percent":
                        existing_product["payment_terms"]["discount_percent"] = new_value
                    elif field == "discount_days":
                        existing_product["payment_terms"]["discount_days"] = new_value
                elif field == "ar_account_code":
                    existing_product["ar_account"]["account_code"] = new_value
                elif field == "ar_account_name":
                    existing_product["ar_account"]["account_name"] = new_value
                elif field in ["tax_id", "tax_exempt"]:
                    existing_product["tax_info"][field] = new_value
                else:
                    existing_product[field] = new_value

    if not changes:
        return {
            "statusCode": 200,
            "body": json.dumps({
                "ok": True,
                "message": "No changes detected",
                "data": {
                    "product_id": existing_product["product_id"],
                    "product_code": product_code
                },
                "metadata": {
                    "timestamp": _iso()
                }
            })
        }

    # Update metadata
    existing_product["metadata"]["updated_at"] = _iso()
    existing_product["metadata"]["updated_by"] = user_context["user_id"]
    existing_product["metadata"]["version"] = existing_product["metadata"].get("version", 1) + 1

    # Save updated product
    _put_json(product_key, existing_product)

    # Update indexes if status changed
    new_status = existing_product.get("status")
    if old_status != new_status:
        # Remove old status index
        old_index_key = f"indexes/products-by-status/{organization_id}/{old_status}/{product_code}.json"
        try:
            s3.delete_object(Bucket=BUCKET, Key=old_index_key)
        except:
            pass

        # Create new status index
        create_indexes(organization_id, existing_product["product_id"], product_code, new_status)

    # Create update audit log
    yyyy, mm, dd = _iso()[:10].split('-')
    audit_data = {
        "event_type": "ProductUpdated",
        "timestamp": _iso(),
        "organization_id": organization_id,
        "product_id": existing_product["product_id"],
        "product_code": product_code,
        "product_name": existing_product["product_name"],
        "user_id": user_context["user_id"],
        "changes": changes,
        "event_id": str(uuid.uuid4())[:8]
    }
    audit_key = f"audit-logs/{yyyy}/{mm}/{dd}/ProductUpdated/{organization_id}/{audit_data['event_id']}.json"
    _put_json(audit_key, audit_data)

    return {
        "statusCode": 200,
        "body": json.dumps({
            "ok": True,
            "data": {
                "product_id": existing_product["product_id"],
                "product_code": product_code,
                "product_name": existing_product["product_name"],
                "status": existing_product["status"],
                "updated_at": existing_product["metadata"]["updated_at"],
                "changes_count": len(changes)
            },
            "metadata": {
                "timestamp": _iso(),
                "s3_key": product_key
            }
        })
    }

'''

print("UPDATE handler templates created")
print("\nTo add UPDATE support:")
print("1. Add the handle_update function before the lambda_handler")
print("2. Update handlers dict to: handlers = {'CREATE': handle_create, 'UPDATE': handle_update}")
print("3. Update handler_instance to use appropriate name (product_update, account_update, asset_update)")
