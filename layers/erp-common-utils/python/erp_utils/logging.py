"""
Structured logging for CloudWatch Insights
Provides JSON-formatted logging for easy querying and analysis
"""

import json
from datetime import datetime, timezone


class StructuredLogger:
    """
    Structured JSON logger for CloudWatch Insights

    Outputs JSON logs that can be easily queried with CloudWatch Insights

    Usage:
        logger = StructuredLogger('my-service', context)
        logger.info('Something happened', user_id='user-123')
        logger.operation_start('create_order', order_id='order-456')
        logger.operation_end('create_order', duration_ms=234, success=True)
    """

    def __init__(self, service_name, context=None):
        """
        Initialize logger

        Args:
            service_name: Name of the service/Lambda function
            context: Lambda context object (optional)
        """
        self.service_name = service_name
        self.context = context or {}
        self.request_id = context.aws_request_id if hasattr(context, 'aws_request_id') else None

    def _log(self, level, message, **kwargs):
        """
        Internal log method that outputs structured JSON

        Args:
            level: Log level (INFO, WARNING, ERROR, DEBUG)
            message: Log message
            **kwargs: Additional fields to include in log entry
        """
        log_entry = {
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'level': level,
            'service': self.service_name,
            'message': message,
            'request_id': self.request_id
        }

        # Add any additional fields
        log_entry.update(kwargs)

        # Remove None values
        log_entry = {k: v for k, v in log_entry.items() if v is not None}

        print(json.dumps(log_entry, default=str))

    def info(self, message, **kwargs):
        """Log info level message"""
        self._log('INFO', message, **kwargs)

    def warning(self, message, **kwargs):
        """Log warning level message"""
        self._log('WARNING', message, **kwargs)

    def error(self, message, **kwargs):
        """Log error level message"""
        self._log('ERROR', message, **kwargs)

    def debug(self, message, **kwargs):
        """Log debug level message"""
        self._log('DEBUG', message, **kwargs)

    def operation_start(self, operation, **kwargs):
        """
        Log operation start

        Args:
            operation: Name of the operation
            **kwargs: Additional context (user_id, organization_id, etc.)
        """
        self._log('INFO', f'Operation started: {operation}',
                 operation=operation,
                 event_type='operation_start',
                 **kwargs)

    def operation_end(self, operation, duration_ms, success=True, **kwargs):
        """
        Log operation end

        Args:
            operation: Name of the operation
            duration_ms: Duration in milliseconds
            success: Whether operation succeeded
            **kwargs: Additional context (error_type, error_message, etc.)
        """
        self._log('INFO', f'Operation {"completed" if success else "failed"}: {operation}',
                 operation=operation,
                 event_type='operation_end',
                 duration_ms=duration_ms,
                 success=success,
                 **kwargs)

    def transaction_created(self, transaction_id, transaction_type, **kwargs):
        """
        Log transaction creation

        Args:
            transaction_id: Transaction UUID
            transaction_type: Type of transaction (receipt, issue, etc.)
            **kwargs: Additional transaction details
        """
        self._log('INFO', f'Transaction created: {transaction_id}',
                 event_type='transaction_created',
                 transaction_id=transaction_id,
                 transaction_type=transaction_type,
                 **kwargs)

    def conflict_detected(self, attempt, max_retries, error_code, **kwargs):
        """
        Log optimistic locking conflict

        Args:
            attempt: Current retry attempt number
            max_retries: Maximum retry attempts
            error_code: Error code
            **kwargs: Additional context
        """
        self._log('WARNING', f'Concurrent modification detected (attempt {attempt}/{max_retries})',
                 event_type='conflict_detected',
                 attempt=attempt,
                 max_retries=max_retries,
                 error_code=error_code,
                 **kwargs)

    def cache_hit(self, cache_type, key, **kwargs):
        """
        Log cache hit

        Args:
            cache_type: Type of cache (idempotency, location, etc.)
            key: Cache key
            **kwargs: Additional context
        """
        self._log('DEBUG', f'Cache hit: {cache_type}',
                 event_type='cache_hit',
                 cache_type=cache_type,
                 cache_key=key,
                 **kwargs)

    def cache_miss(self, cache_type, key, **kwargs):
        """
        Log cache miss

        Args:
            cache_type: Type of cache
            key: Cache key
            **kwargs: Additional context
        """
        self._log('DEBUG', f'Cache miss: {cache_type}',
                 event_type='cache_miss',
                 cache_type=cache_type,
                 cache_key=key,
                 **kwargs)
