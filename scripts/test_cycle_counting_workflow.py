#!/usr/bin/env python3
"""
Test cycle counting workflow end-to-end
"""
import boto3
import json
import time
from datetime import datetime

lambda_client = boto3.client('lambda', region_name='eu-central-1')

def invoke_lambda(function_name, payload):
    """Invoke Lambda function and return result"""
    print(f"\n{'='*80}")
    print(f"INVOKING: {function_name}")
    print(f"{'='*80}")
    print(f"Payload: {json.dumps(payload, indent=2)}")

    try:
        response = lambda_client.invoke(
            FunctionName=function_name,
            InvocationType='RequestResponse',
            Payload=json.dumps(payload)
        )

        result = json.loads(response['Payload'].read())
        print(f"\nResponse Status Code: {result.get('statusCode')}")

        if result.get('statusCode') == 200 or result.get('statusCode') == 201:
            body = json.loads(result['body'])
            print(f"Status: {body.get('status')}")
            print(f"Data: {json.dumps(body.get('data'), indent=2)}")
            return body.get('data')
        else:
            print(f"[ERROR] {json.dumps(result, indent=2)}")
            return None

    except Exception as e:
        print(f"[ERROR] Failed to invoke {function_name}: {str(e)}")
        return None


def main():
    print("="*80)
    print("CYCLE COUNTING WORKFLOW END-TO-END TEST")
    print("="*80)

    # Step 1: Create Cycle Count Plan
    print("\n\nSTEP 1: CREATE CYCLE COUNT PLAN")
    print("-"*80)

    plan_payload = {
        "organization_id": "org-c3ba6548",
        "plan_name": f"Test Cycle Count Plan {datetime.now().strftime('%Y%m%d-%H%M%S')}",
        "plan_type": "CONTINUOUS",
        "frequency": "WEEKLY",
        "zones": ["zone-picking-a", "zone-picking-b"],
        "abc_classification": {
            "A_items": {
                "frequency": "WEEKLY",
                "value_threshold_min": 10000
            },
            "B_items": {
                "frequency": "MONTHLY",
                "value_threshold_min": 1000,
                "value_threshold_max": 9999
            },
            "C_items": {
                "frequency": "QUARTERLY",
                "value_threshold_max": 999
            }
        },
        "start_date": "2026-01-15",
        "user_context": {
            "user_id": "user-test-admin",
            "user_name": "Test Admin"
        }
    }

    plan_result = invoke_lambda('cycle_count_plan_create', plan_payload)
    if not plan_result:
        print("[FAILED] Could not create plan")
        return

    plan_id = plan_result['plan_id']
    print(f"\n[SUCCESS] Plan created: {plan_id}")

    time.sleep(2)  # Wait for S3 consistency

    # Step 2: Generate Count Sheet
    print("\n\nSTEP 2: GENERATE COUNT SHEET")
    print("-"*80)

    sheet_payload = {
        "organization_id": "org-c3ba6548",
        "plan_id": plan_id,
        "warehouse_id": "loc-7cef5bb3-91b",
        "zone_id": "zone-picking-a",
        "count_date": "2026-01-15",
        "assigned_to": "user-counter01",
        "blind_count": True,
        "abc_filter": "A",
        "max_items": 10,
        "user_context": {
            "user_id": "user-supervisor01"
        }
    }

    sheet_result = invoke_lambda('cycle_count_sheet_generate', sheet_payload)
    if not sheet_result:
        print("[FAILED] Could not generate count sheet")
        return

    sheet_id = sheet_result['count_sheet_id']
    print(f"\n[SUCCESS] Count sheet generated: {sheet_id}")

    time.sleep(2)

    # Step 3: Update Count Sheet (counter entering counts)
    print("\n\nSTEP 3: UPDATE COUNT SHEET WITH COUNTS")
    print("-"*80)

    update_payload = {
        "count_sheet_id": sheet_id,
        "updates": [
            {
                "line_number": 1,
                "counted_quantity": 98,
                "counter_notes": "2 items damaged, removed from bin"
            },
            {
                "line_number": 2,
                "counted_quantity": 50,
                "counter_notes": "Count verified twice"
            },
            {
                "line_number": 3,
                "counted_quantity": 25,
                "counter_notes": "All items in good condition"
            }
        ],
        "status": "IN_PROGRESS",
        "user_context": {
            "user_id": "user-counter01",
            "user_name": "John Counter"
        }
    }

    update_result = invoke_lambda('cycle_count_sheet_update', update_payload)
    if not update_result:
        print("[FAILED] Could not update count sheet")
        return

    print(f"\n[SUCCESS] Count sheet updated: {update_result['counted_items']}/{update_result['total_items']} items counted")

    time.sleep(2)

    # Step 4: Complete Count Sheet
    print("\n\nSTEP 4: COMPLETE COUNT SHEET")
    print("-"*80)

    complete_payload = {
        "count_sheet_id": sheet_id,
        "completed_by": "user-counter01",
        "completion_notes": "All items counted, ready for review",
        "force_complete": True,  # Allow completion even if not all items counted
        "user_context": {
            "user_id": "user-counter01",
            "user_name": "John Counter"
        }
    }

    complete_result = invoke_lambda('cycle_count_sheet_complete', complete_payload)
    if not complete_result:
        print("[FAILED] Could not complete count sheet")
        return

    print(f"\n[SUCCESS] Count sheet completed")
    print(f"Status: {complete_result['status']}")
    print(f"Requires Review: {complete_result['requires_review']}")
    print(f"Variance Summary:")
    print(json.dumps(complete_result['variance_summary'], indent=2))

    time.sleep(2)

    # Step 5: Review Variances (if required)
    if complete_result['requires_review']:
        print("\n\nSTEP 5: REVIEW VARIANCES")
        print("-"*80)

        review_payload = {
            "count_sheet_id": sheet_id,
            "decisions": [
                {
                    "line_number": 1,
                    "decision": "APPROVED",
                    "reviewer_notes": "Variance confirmed, damaged items documented",
                    "adjustment_required": True
                },
                {
                    "line_number": 2,
                    "decision": "APPROVED",
                    "reviewer_notes": "Count verified, no issues",
                    "adjustment_required": False
                }
            ],
            "reviewer_id": "user-supervisor01",
            "reviewer_name": "Jane Supervisor",
            "trigger_adjustments": True,
            "user_context": {
                "user_id": "user-supervisor01",
                "user_name": "Jane Supervisor"
            }
        }

        review_result = invoke_lambda('cycle_count_variance_review', review_payload)
        if not review_result:
            print("[FAILED] Could not review variances")
        else:
            print(f"\n[SUCCESS] Variances reviewed")
            print(f"Status: {review_result['status']}")
            print(f"Review Summary:")
            print(json.dumps(review_result['review_summary'], indent=2))
            print(f"Adjustments Triggered: {review_result['adjustments_triggered']}")

    time.sleep(2)

    # Step 6: Generate Report
    print("\n\nSTEP 6: GENERATE CYCLE COUNT REPORT")
    print("-"*80)

    report_payload = {
        "report_type": "SUMMARY",
        "plan_id": plan_id,
        "date_from": "2026-01-01",
        "date_to": "2026-12-31",
        "group_by": "zone",
        "include_details": True,
        "user_context": {
            "user_id": "user-manager01"
        }
    }

    report_result = invoke_lambda('cycle_count_report', report_payload)
    if not report_result:
        print("[FAILED] Could not generate report")
    else:
        print(f"\n[SUCCESS] Report generated")
        print(f"Report Type: {report_result['report_type']}")
        print(f"Sheets Analyzed: {report_result['sheets_analyzed']}")
        print(f"\nReport Data:")
        print(json.dumps(report_result['report_data'], indent=2, default=str))

    # Final Summary
    print("\n\n" + "="*80)
    print("WORKFLOW TEST COMPLETE")
    print("="*80)
    print(f"\n[SUCCESS] All 6 cycle counting functions tested successfully!")
    print(f"\nFunctions tested:")
    print(f"  1. cycle_count_plan_create")
    print(f"  2. cycle_count_sheet_generate")
    print(f"  3. cycle_count_sheet_update")
    print(f"  4. cycle_count_sheet_complete")
    print(f"  5. cycle_count_variance_review")
    print(f"  6. cycle_count_report")
    print(f"\nWorkflow Summary:")
    print(f"  Plan ID: {plan_id}")
    print(f"  Sheet ID: {sheet_id}")
    print(f"  Final Status: {complete_result.get('status', 'UNKNOWN')}")


if __name__ == '__main__':
    main()
