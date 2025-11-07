"""
Input validation utilities
Common validation functions for request data
"""

from .exceptions import ValidationError


def validate_required(data, fields):
    """
    Validate that required fields are present and not None

    Args:
        data: Dict to validate
        fields: List of required field names

    Raises:
        ValidationError: If any required fields are missing
    """
    missing = [field for field in fields if field not in data or data[field] is None]
    if missing:
        raise ValidationError(f"Missing required fields: {', '.join(missing)}")


def validate_type(value, expected_type, field_name):
    """
    Validate that a value is of the expected type

    Args:
        value: Value to validate
        expected_type: Expected Python type (e.g., str, int, dict)
        field_name: Name of the field (for error messages)

    Raises:
        ValidationError: If type doesn't match
    """
    if not isinstance(value, expected_type):
        raise ValidationError(
            f"Field '{field_name}' must be of type {expected_type.__name__}, got {type(value).__name__}",
            field=field_name
        )


def validate_id_format(value, field_name, prefix=None):
    """
    Validate ID format (string with optional prefix)

    Args:
        value: ID value to validate
        field_name: Name of the field (for error messages)
        prefix: Optional required prefix (e.g., 'loc-', 'prd-')

    Raises:
        ValidationError: If ID format is invalid
    """
    validate_type(value, str, field_name)

    if prefix and not value.startswith(prefix):
        raise ValidationError(
            f"Field '{field_name}' must start with '{prefix}'",
            field=field_name
        )

    if len(value) < 3:
        raise ValidationError(
            f"Field '{field_name}' is too short",
            field=field_name
        )


def validate_choice(value, choices, field_name):
    """
    Validate that value is one of the allowed choices

    Args:
        value: Value to validate
        choices: List or set of allowed values
        field_name: Name of the field (for error messages)

    Raises:
        ValidationError: If value is not in choices
    """
    if value not in choices:
        raise ValidationError(
            f"Field '{field_name}' must be one of {choices}, got '{value}'",
            field=field_name
        )


def validate_positive_number(value, field_name):
    """
    Validate that a number is positive

    Args:
        value: Number to validate
        field_name: Name of the field (for error messages)

    Raises:
        ValidationError: If number is not positive
    """
    if not isinstance(value, (int, float)) or value <= 0:
        raise ValidationError(
            f"Field '{field_name}' must be a positive number, got {value}",
            field=field_name
        )


def validate_positive(value, field_name):
    """Alias for validate_positive_number for backward compatibility"""
    return validate_positive_number(value, field_name)


def validate_non_negative(value, field_name):
    """
    Validate that a number is non-negative (>= 0)

    Args:
        value: Number to validate
        field_name: Name of the field (for error messages)

    Raises:
        ValidationError: If number is negative
    """
    if not isinstance(value, (int, float)) or value < 0:
        raise ValidationError(
            f"Field '{field_name}' must be a non-negative number, got {value}",
            field=field_name
        )


def validate_date_format(value, field_name):
    """
    Validate date format (YYYY-MM-DD or ISO datetime)

    Args:
        value: Date string to validate
        field_name: Name of the field (for error messages)

    Raises:
        ValidationError: If date format is invalid
    """
    from datetime import datetime

    validate_type(value, str, field_name)

    # Try parsing as date or datetime
    try:
        if 'T' in value:
            datetime.fromisoformat(value.replace('Z', '+00:00'))
        else:
            datetime.strptime(value, '%Y-%m-%d')
    except ValueError:
        raise ValidationError(
            f"Field '{field_name}' must be in YYYY-MM-DD or ISO datetime format",
            field=field_name
        )
