"""
Custom exceptions for ERP system
All domain-specific exceptions that can occur during operations
"""


class ValidationError(Exception):
    """Input validation error - raised when request data is invalid"""
    def __init__(self, message, field=None):
        self.message = message
        self.field = field
        super().__init__(self.message)


class InventoryError(Exception):
    """General inventory operation error"""
    pass


class LocationNotFoundError(Exception):
    """Location does not exist or is inactive"""
    pass


class InsufficientStockError(Exception):
    """Not enough stock available for the requested operation"""
    pass


class ExpiredProductError(Exception):
    """Product has expired or is past expiry date"""
    pass


class BatchNotFoundError(Exception):
    """Requested batch does not exist"""
    pass


class ConcurrentModificationError(Exception):
    """Entity was modified by another user (optimistic locking failure)"""
    pass
