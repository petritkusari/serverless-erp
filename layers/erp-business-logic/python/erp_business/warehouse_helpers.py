"""
Warehouse-specific helper functions
Business logic for warehouse validation and calculations
"""

from decimal import Decimal


def validate_location_code(location_code):
    """
    Validate location code format

    Args:
        location_code: Location code string

    Returns:
        bool: True if valid

    Raises:
        ValidationError: If location code is invalid
    """
    from erp_utils.exceptions import ValidationError

    if not location_code or len(location_code) < 3:
        raise ValidationError("Location code must be at least 3 characters")

    if not location_code.replace('-', '').replace('_', '').isalnum():
        raise ValidationError("Location code can only contain letters, numbers, hyphens, and underscores")

    return True


def calculate_utilization(current_usage, max_capacity):
    """
    Calculate warehouse utilization percentage

    Args:
        current_usage: Current usage amount (pallets, weight, volume, etc.)
        max_capacity: Maximum capacity

    Returns:
        float: Utilization percentage (0-100)
        Returns 0 if max_capacity is 0 or None
    """
    if not max_capacity or max_capacity == 0:
        return 0.0

    current_usage = current_usage or 0
    utilization = (float(current_usage) / float(max_capacity)) * 100

    # Round to 2 decimal places
    return round(utilization, 2)


def check_location_capacity(location, additional_usage, unit_type='pallets'):
    """
    Check if location has capacity for additional usage

    Args:
        location: Location entity dict
        additional_usage: Additional usage to add
        unit_type: Type of capacity ('pallets', 'weight_kg', 'volume_m3')

    Returns:
        dict: {'can_accommodate': bool, 'remaining_capacity': float, 'utilization_after': float}
    """
    capacity = location.get('capacity', {})

    # Determine max capacity based on unit type
    if unit_type == 'pallets':
        max_cap = capacity.get('max_pallets', 0)
        current_usage = capacity.get('current_pallets', 0)
    elif unit_type == 'weight_kg':
        max_cap = capacity.get('max_weight_kg', 0)
        current_usage = capacity.get('current_weight_kg', 0)
    elif unit_type == 'volume_m3':
        max_cap = capacity.get('max_volume_m3', 0)
        current_usage = capacity.get('current_volume_m3', 0)
    else:
        # Unknown unit type - assume no capacity limit
        return {
            'can_accommodate': True,
            'remaining_capacity': 999999,
            'utilization_after': 0.0
        }

    # If no max capacity defined, assume unlimited
    if not max_cap or max_cap == 0:
        return {
            'can_accommodate': True,
            'remaining_capacity': 999999,
            'utilization_after': 0.0
        }

    current_usage = current_usage or 0
    usage_after = current_usage + additional_usage
    remaining_capacity = max_cap - usage_after
    utilization_after = calculate_utilization(usage_after, max_cap)

    return {
        'can_accommodate': remaining_capacity >= 0,
        'remaining_capacity': remaining_capacity,
        'utilization_after': utilization_after,
        'current_usage': current_usage,
        'max_capacity': max_cap
    }


def validate_operating_hours(operating_hours):
    """
    Validate operating hours structure

    Args:
        operating_hours: Dict with days of week as keys

    Returns:
        bool: True if valid

    Raises:
        ValidationError: If operating hours structure is invalid
    """
    from erp_utils.exceptions import ValidationError

    required_days = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']

    if not operating_hours or not isinstance(operating_hours, dict):
        raise ValidationError("Operating hours must be a dictionary")

    for day in required_days:
        if day not in operating_hours:
            raise ValidationError(f"Operating hours missing for {day}")

        day_hours = operating_hours[day]
        if not isinstance(day_hours, dict):
            raise ValidationError(f"Operating hours for {day} must be a dictionary")

        if 'open' not in day_hours or 'close' not in day_hours:
            raise ValidationError(f"Operating hours for {day} must have 'open' and 'close' keys")

    return True
