"""
Inventory-specific helper functions
Business logic for inventory validation and calculations
"""

from datetime import datetime, timezone
from decimal import Decimal

from erp_utils.s3_helpers import get_entity
from erp_utils.exceptions import (
    LocationNotFoundError,
    InventoryError,
    ExpiredProductError
)


# Configuration
DAYS_BEFORE_EXPIRY_WARNING = 30  # Warn when product has < 30 days until expiry


def validate_location(location_id):
    """
    Validate that location exists and is active
    CRITICAL: Cannot add inventory without valid location

    Args:
        location_id: Location UUID

    Returns:
        Location entity dict

    Raises:
        LocationNotFoundError: If location doesn't exist or is inactive
    """
    location, _ = get_entity('locations', location_id)

    if not location:
        raise LocationNotFoundError(f"Location {location_id} not found")

    if not location.get('is_active', False):
        raise LocationNotFoundError(f"Location {location_id} is inactive")

    return location


def validate_product(product_id):
    """
    Validate that product exists and is active

    Args:
        product_id: Product UUID

    Returns:
        Product entity dict

    Raises:
        InventoryError: If product doesn't exist or is inactive
    """
    product, _ = get_entity('products', product_id)

    if not product:
        raise InventoryError(f"Product {product_id} not found")

    if not product.get('is_active', True):
        raise InventoryError(f"Product {product_id} is inactive")

    return product


def check_expiry(expiry_date_str, operation="receipt"):
    """
    Check if product is expired or near expiry

    Args:
        expiry_date_str: Expiry date as ISO string (YYYY-MM-DD or full datetime)
        operation: Operation type (receipt, issue, transfer)

    Returns:
        "OK": Product is not expiring soon
        "EXPIRING_SOON (N days)": Product expiring within warning period
        "EXPIRED": Product has expired
        None: No expiry date provided

    Raises:
        ExpiredProductError: For issue/transfer operations on expired products
    """
    if not expiry_date_str:
        return None  # No expiry date

    # Parse the expiry date - handle both formats
    try:
        # Check if it's just a date (YYYY-MM-DD)
        if 'T' not in expiry_date_str:
            # Date only - assume end of day UTC
            expiry_date = datetime.strptime(expiry_date_str, '%Y-%m-%d')
            expiry_date = expiry_date.replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
        else:
            # Full datetime - parse and ensure timezone
            expiry_date = datetime.fromisoformat(expiry_date_str.replace('Z', '+00:00'))
            if expiry_date.tzinfo is None:
                expiry_date = expiry_date.replace(tzinfo=timezone.utc)
    except ValueError as e:
        print(f"Warning: Could not parse expiry date '{expiry_date_str}': {e}")
        return None

    # Double-check timezone awareness
    if expiry_date.tzinfo is None:
        expiry_date = expiry_date.replace(tzinfo=timezone.utc)

    now = datetime.now(timezone.utc)

    if expiry_date < now:
        if operation in ["issue", "transfer"]:
            raise ExpiredProductError(f"Product expired on {expiry_date.date()}")
        return "EXPIRED"

    days_until_expiry = (expiry_date - now).days

    if days_until_expiry <= DAYS_BEFORE_EXPIRY_WARNING:
        return f"EXPIRING_SOON ({days_until_expiry} days)"

    return "OK"


def calculate_weighted_average_cost(batches):
    """
    Calculate weighted average cost from all available batches

    Formula: Total Value / Total Quantity

    Args:
        batches: List of batch dictionaries with 'quantity' and 'cost_per_unit'

    Returns:
        Decimal: Weighted average cost per unit
        Returns 0 if no batches or total quantity is 0
    """
    if not batches:
        return Decimal('0.00')

    total_quantity = Decimal('0')
    total_value = Decimal('0')

    for batch in batches:
        qty = Decimal(str(batch.get('quantity', 0)))
        cost = Decimal(str(batch.get('cost_per_unit', 0)))

        if qty > 0:  # Only include batches with positive quantity
            total_quantity += qty
            total_value += (qty * cost)

    if total_quantity == 0:
        return Decimal('0.00')

    # Calculate weighted average, rounded to 2 decimal places
    weighted_avg = (total_value / total_quantity).quantize(Decimal('0.01'))

    return weighted_avg


def sort_batches_by_strategy(batches, strategy='FEFO'):
    """
    Sort batches according to picking strategy

    Supported strategies:
    - FEFO: First Expired, First Out (for perishables, pharmaceuticals)
    - FIFO: First In, First Out (standard inventory)
    - LIFO: Last In, First Out (accounting/tax optimization)
    - LOWEST_COST: Pick cheapest batches first
    - HIGHEST_COST: Pick most expensive first

    Args:
        batches: List of batch dictionaries
        strategy: Picking strategy name (string)

    Returns:
        Sorted list of batches
    """
    strategy = strategy.upper()

    if strategy == 'FEFO':
        # First Expired, First Out - sort by expiry date (earliest first)
        return sorted(
            batches,
            key=lambda b: (
                b.get('expiry_date', '9999-12-31'),  # Primary: expiry date
                b.get('received_date', '9999-12-31T23:59:59Z')  # Secondary: receipt date
            )
        )

    elif strategy == 'FIFO':
        # First In, First Out - sort by received date (oldest first)
        return sorted(
            batches,
            key=lambda b: (
                b.get('received_date', '0000-00-00T00:00:00Z'),  # Primary: receipt date
                b.get('batch_number', '')  # Secondary: batch number
            )
        )

    elif strategy == 'LIFO':
        # Last In, First Out - sort by received date (newest first)
        return sorted(
            batches,
            key=lambda b: b.get('received_date', '0000-00-00T00:00:00Z'),
            reverse=True  # Newest first
        )

    elif strategy == 'LOWEST_COST':
        # Pick cheapest batches first (minimize COGS)
        return sorted(
            batches,
            key=lambda b: (
                Decimal(str(b.get('cost_per_unit', '999999'))),  # Primary: cost
                b.get('received_date', '9999-12-31T23:59:59Z')  # Secondary: FIFO
            )
        )

    elif strategy == 'HIGHEST_COST':
        # Pick most expensive batches first
        return sorted(
            batches,
            key=lambda b: (
                Decimal(str(b.get('cost_per_unit', '0'))),  # Primary: cost
                b.get('received_date', '0000-00-00T00:00:00Z')  # Secondary: FIFO
            ),
            reverse=True  # Highest cost first
        )

    elif strategy in ['WEIGHTED_AVERAGE', 'MOVING_AVERAGE']:
        # Physical picking: FIFO (oldest batches first)
        # Costing: Weighted average across all batches
        sorted_batches = sorted(
            batches,
            key=lambda b: b.get('received_date', '0000-00-00T00:00:00Z')
        )

        # Calculate and attach weighted average cost
        weighted_avg_cost = calculate_weighted_average_cost(batches)
        for batch in sorted_batches:
            batch['_weighted_avg_cost'] = weighted_avg_cost

        return sorted_batches

    else:
        # Default to FIFO if unknown strategy
        return sorted(
            batches,
            key=lambda b: b.get('received_date', '0000-00-00T00:00:00Z')
        )


def check_sufficient_stock(balance, quantity_needed):
    """
    Check if sufficient stock is available

    Args:
        balance: Balance dict with 'quantity_on_hand' and 'quantity_reserved'
        quantity_needed: Quantity requested

    Returns:
        bool: True if sufficient stock available

    Raises:
        InsufficientStockError: If not enough stock available
    """
    from erp_utils.exceptions import InsufficientStockError

    # Handle both field names (quantity_on_hand and on_hand_quantity)
    qty_on_hand = balance.get('quantity_on_hand', balance.get('on_hand_quantity', 0))
    qty_reserved = balance.get('quantity_reserved', balance.get('reserved_quantity', 0))

    # Convert to Decimal for precise calculations (handles strings, ints, floats)
    qty_on_hand = Decimal(str(qty_on_hand)) if qty_on_hand else Decimal('0')
    qty_reserved = Decimal(str(qty_reserved)) if qty_reserved else Decimal('0')
    quantity_needed = Decimal(str(quantity_needed))

    quantity_available = qty_on_hand - qty_reserved

    if quantity_available < quantity_needed:
        raise InsufficientStockError(
            f"Insufficient stock: Available={float(quantity_available)}, Needed={float(quantity_needed)}"
        )

    return True
