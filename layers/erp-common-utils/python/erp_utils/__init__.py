"""
ERP Common Utilities
Shared utilities for all ERP Lambda functions
"""

__version__ = "1.0.0"

# Import commonly used functions for convenience
from .exceptions import (
    ValidationError,
    InventoryError,
    LocationNotFoundError,
    InsufficientStockError,
    ExpiredProductError,
    BatchNotFoundError,
    ConcurrentModificationError
)

from .responses import success_response, error_response

__all__ = [
    'ValidationError',
    'InventoryError',
    'LocationNotFoundError',
    'InsufficientStockError',
    'ExpiredProductError',
    'BatchNotFoundError',
    'ConcurrentModificationError',
    'success_response',
    'error_response',
]
