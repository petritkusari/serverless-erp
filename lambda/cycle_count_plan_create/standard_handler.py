"""
Standard Lambda Handler for ERP System
Provides consistent request/response handling across all Lambda functions
"""

import json
import time
import traceback
from datetime import datetime
from typing import Dict, Any, Callable, Optional, List


class StandardHandler:
    """Base handler for all Lambda functions with standard request/response format"""

    def __init__(self, function_name: str, entity_type: str):
        """
        Initialize standard handler

        Args:
            function_name: Name of the Lambda function
            entity_type: Type of entity (e.g., 'customer', 'product', 'invoice')
        """
        self.function_name = function_name
        self.entity_type = entity_type
        self.start_time = None

    def handle(self, event: Dict[str, Any], handlers: Dict[str, Callable]) -> Dict[str, Any]:
        """
        Main entry point for Lambda function

        Args:
            event: Lambda event (standard structure)
            handlers: Dict mapping operation names to handler functions
                     e.g., {'CREATE': create_handler, 'GET': get_handler}

        Returns:
            Standard response dict with statusCode and body
        """
        self.start_time = time.time()

        try:
            # Validate request structure
            validation_error = self._validate_request(event)
            if validation_error:
                return self._error_response(400, "VALIDATION_ERROR", validation_error)

            # Extract operation
            operation = event.get("operation", "").upper()

            # Check if operation is supported
            if operation not in handlers:
                return self._error_response(
                    400,
                    "INVALID_OPERATION",
                    f"Unknown operation: {operation}",
                    {"valid_operations": list(handlers.keys())}
                )

            # Execute handler
            handler = handlers[operation]
            result = handler(event)

            # If handler returns standard response, pass through
            if isinstance(result, dict) and "statusCode" in result:
                return result

            # Otherwise, wrap in standard response
            return self._success_response(result, status_code=200)

        except ValueError as e:
            return self._error_response(400, "VALIDATION_ERROR", str(e))
        except KeyError as e:
            return self._error_response(400, "MISSING_FIELD", f"Missing required field: {str(e)}")
        except PermissionError as e:
            return self._error_response(403, "UNAUTHORIZED", str(e))
        except FileNotFoundError as e:
            return self._error_response(404, "NOT_FOUND", str(e))
        except Exception as e:
            print(f"ERROR in {self.function_name}: {e}")
            traceback.print_exc()
            return self._error_response(500, "INTERNAL_ERROR", f"Unexpected error: {str(e)}")

    def _validate_request(self, event: Dict[str, Any]) -> Optional[str]:
        """
        Validate standard request structure

        Returns:
            Error message if validation fails, None if valid
        """
        # Check required fields
        if "operation" not in event:
            return "Missing required field: operation"

        if "organization_id" not in event:
            return "Missing required field: organization_id"

        operation = event.get("operation", "").upper()

        # Validate operation-specific requirements
        if operation in ["GET", "UPDATE", "DELETE"]:
            if "entity_id" not in event:
                return f"Missing required field for {operation}: entity_id"

        if operation in ["CREATE", "UPDATE"]:
            if "data" not in event:
                return f"Missing required field for {operation}: data"
            if not isinstance(event["data"], dict):
                return "Field 'data' must be an object"

        return None

    def _success_response(
        self,
        data: Any,
        status_code: int = 200,
        pagination: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Build standard success response

        Args:
            data: Response data (entity or list of entities)
            status_code: HTTP status code (200 or 201)
            pagination: Optional pagination metadata

        Returns:
            Standard response dict
        """
        execution_time = int((time.time() - self.start_time) * 1000) if self.start_time else 0

        body = {
            "ok": True,
            "data": data,
            "metadata": {
                "timestamp": datetime.utcnow().isoformat() + "Z",
                "execution_time_ms": execution_time
            }
        }

        if pagination:
            body["pagination"] = pagination

        return {
            "statusCode": status_code,
            "body": json.dumps(body) if isinstance(body, dict) else body
        }

    def _error_response(
        self,
        status_code: int,
        error_code: str,
        message: str,
        details: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Build standard error response

        Args:
            status_code: HTTP status code (400, 404, 500, etc)
            error_code: Error code constant
            message: Human-readable error message
            details: Optional additional error details

        Returns:
            Standard error response dict
        """
        body = {
            "ok": False,
            "error": {
                "code": error_code,
                "message": message
            },
            "metadata": {
                "timestamp": datetime.utcnow().isoformat() + "Z"
            }
        }

        if details:
            body["error"]["details"] = details

        return {
            "statusCode": status_code,
            "body": json.dumps(body) if isinstance(body, dict) else body
        }


def extract_entity_id(event: Dict[str, Any], entity_type: str) -> str:
    """
    Extract entity ID from event, supporting both new and legacy formats

    Args:
        event: Lambda event
        entity_type: Entity type (e.g., 'customer', 'product')

    Returns:
        Entity ID string

    Raises:
        KeyError if entity ID not found
    """
    # Try new standard format first
    if "entity_id" in event:
        return event["entity_id"]

    # Try legacy format
    legacy_key = f"{entity_type}_id"
    if legacy_key in event:
        return event[legacy_key]

    raise KeyError(f"entity_id or {legacy_key}")


def extract_data(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extract data payload from event

    Args:
        event: Lambda event

    Returns:
        Data dict

    Raises:
        KeyError if data not found
    """
    if "data" not in event:
        raise KeyError("data")

    return event["data"]


def extract_filters(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extract filters from event for LIST/SEARCH operations

    Args:
        event: Lambda event

    Returns:
        Filters dict (empty dict if no filters)
    """
    return event.get("filters", {})


def extract_pagination(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extract pagination parameters from event

    Args:
        event: Lambda event

    Returns:
        Pagination dict with page, page_size, cursor
    """
    pagination = event.get("pagination", {})

    return {
        "page": pagination.get("page", 1),
        "page_size": min(pagination.get("page_size", 50), 1000),  # Max 1000
        "cursor": pagination.get("cursor")
    }


def extract_user_context(event: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extract user context for auditing

    Args:
        event: Lambda event

    Returns:
        User context dict
    """
    user_context = event.get("user_context", {})

    return {
        "user_id": user_context.get("user_id", "system"),
        "principal": user_context.get("principal", "system"),
        "roles": user_context.get("roles", [])
    }


def build_pagination_response(
    items: List[Any],
    page: int,
    page_size: int,
    total_count: Optional[int] = None
) -> Dict[str, Any]:
    """
    Build pagination metadata for response

    Args:
        items: List of items in current page
        page: Current page number
        page_size: Items per page
        total_count: Total count (if known)

    Returns:
        Pagination metadata dict
    """
    pagination = {
        "page": page,
        "page_size": page_size,
        "count": len(items)
    }

    if total_count is not None:
        pagination["total_count"] = total_count
        pagination["total_pages"] = (total_count + page_size - 1) // page_size
        pagination["has_more"] = page < pagination["total_pages"]
    else:
        # If we don't know total, check if we got more than requested
        pagination["has_more"] = len(items) > page_size
        if pagination["has_more"]:
            # Remove the extra item we fetched
            items.pop()

    return pagination


# Error code constants
ERROR_VALIDATION = "VALIDATION_ERROR"
ERROR_INVALID_OPERATION = "INVALID_OPERATION"
ERROR_NOT_FOUND = "NOT_FOUND"
ERROR_ALREADY_EXISTS = "ALREADY_EXISTS"
ERROR_CONFLICT = "CONFLICT"
ERROR_UNAUTHORIZED = "UNAUTHORIZED"
ERROR_INTERNAL = "INTERNAL_ERROR"
