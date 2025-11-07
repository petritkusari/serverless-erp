"""
HTTP response formatting for API Gateway
Standard response format for success and error cases
"""

import json
from decimal import Decimal


def decimal_default(obj):
    """JSON serializer for Decimal objects"""
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def success_response(data, status_code=200):
    """
    Standard success response for API Gateway

    Args:
        data: Response data (dict or any JSON-serializable object)
        status_code: HTTP status code (default: 200)

    Returns:
        API Gateway response dict with statusCode, body, headers
    """
    return {
        'statusCode': status_code,
        'body': json.dumps(data, default=decimal_default),
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        }
    }


def error_response(error_code, message, status_code=400):
    """
    Standard error response for API Gateway

    Args:
        error_code: Error code string (e.g., 'ValidationError', 'NotFound')
        message: Human-readable error message
        status_code: HTTP status code (default: 400)

    Returns:
        API Gateway response dict with statusCode, body, headers
    """
    print(f"❌ ERROR {status_code}: {error_code} - {message}")
    return {
        'statusCode': status_code,
        'body': json.dumps({
            'error': error_code,
            'message': message
        }),
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        }
    }
