# Standard Lambda Function Structure
## ERP System - API Standardization

**Version**: 1.0
**Date**: November 3, 2025
**Status**: Design Phase

---

## Overview

All Lambda functions in the ERP system will use a consistent request/response structure to improve:
- Developer experience
- Maintainability
- Testing
- Documentation
- Future feature additions

---

## Standard Request Structure

```json
{
  "operation": "CREATE|GET|UPDATE|DELETE|LIST|SEARCH",
  "organization_id": "org-xxx",
  "entity_id": "optional-entity-id",
  "data": {
    // All entity-specific fields here
  },
  "filters": {
    // Optional filtering criteria for LIST/SEARCH operations
  },
  "pagination": {
    "page": 1,
    "page_size": 50,
    "cursor": "optional-cursor-for-large-datasets"
  },
  "user_context": {
    "user_id": "usr-xxx",
    "principal": "user@example.com",
    "roles": ["admin", "user"]
  },
  "idempotency_key": "optional-idempotency-key",
  "options": {
    // Optional operation-specific flags
    "include_inactive": false,
    "validate_only": false
  }
}
```

### Request Field Descriptions

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `operation` | string | Yes | UPPERCASE operation name (CREATE, GET, UPDATE, DELETE, LIST, SEARCH) |
| `organization_id` | string | Yes | Organization identifier (org-xxx) |
| `entity_id` | string | Conditional | Required for GET, UPDATE, DELETE operations |
| `data` | object | Conditional | Required for CREATE, UPDATE operations |
| `filters` | object | Optional | Used in LIST, SEARCH operations |
| `pagination` | object | Optional | Page, page_size for LIST operations |
| `user_context` | object | Optional | User information for auditing |
| `idempotency_key` | string | Optional | For idempotent operations |
| `options` | object | Optional | Operation-specific flags |

---

## Standard Response Structure

### Success Response (200/201)

```json
{
  "statusCode": 200,
  "body": {
    "ok": true,
    "data": {
      // Entity data or list of entities
    },
    "metadata": {
      "timestamp": "2025-11-03T14:30:00.000Z",
      "version": 1,
      "execution_time_ms": 125
    },
    "pagination": {
      "page": 1,
      "page_size": 50,
      "total_count": 150,
      "has_more": true,
      "next_cursor": "xxx"
    }
  }
}
```

### Error Response (400/404/500)

```json
{
  "statusCode": 400,
  "body": {
    "ok": false,
    "error": {
      "code": "VALIDATION_ERROR",
      "message": "Missing required fields",
      "details": {
        "missing_fields": ["customer_code", "customer_name"]
      }
    },
    "metadata": {
      "timestamp": "2025-11-03T14:30:00.000Z",
      "request_id": "xxx"
    }
  }
}
```

### Response Field Descriptions

| Field | Type | Description |
|-------|------|-------------|
| `statusCode` | number | HTTP status code (200, 201, 400, 404, 500) |
| `body.ok` | boolean | Success indicator |
| `body.data` | object/array | Response data |
| `body.error` | object | Error information (only on failure) |
| `body.metadata` | object | Response metadata |
| `body.pagination` | object | Pagination info (only for LIST operations) |

---

## Standard Error Codes

| Code | Status | Description |
|------|--------|-------------|
| `VALIDATION_ERROR` | 400 | Missing or invalid input fields |
| `INVALID_OPERATION` | 400 | Unknown operation requested |
| `NOT_FOUND` | 404 | Entity not found |
| `ALREADY_EXISTS` | 409 | Entity already exists (duplicate) |
| `CONFLICT` | 409 | Version conflict (optimistic locking) |
| `UNAUTHORIZED` | 403 | User not authorized |
| `INTERNAL_ERROR` | 500 | Unexpected server error |

---

## Operation-Specific Examples

### CREATE Operation

**Request:**
```json
{
  "operation": "CREATE",
  "organization_id": "org-c3ba6548",
  "data": {
    "customer_code": "CUST-001",
    "customer_name": "Acme Corporation",
    "email": "contact@acme.com",
    "phone": "+1-555-0100"
  },
  "user_context": {
    "user_id": "usr-123",
    "principal": "admin@example.com"
  },
  "idempotency_key": "create-customer-20251103-001"
}
```

**Response:**
```json
{
  "statusCode": 201,
  "body": {
    "ok": true,
    "data": {
      "customer_id": "cust-abc123def456",
      "customer_code": "CUST-001",
      "customer_name": "Acme Corporation",
      "email": "contact@acme.com",
      "phone": "+1-555-0100",
      "created_at": "2025-11-03T14:30:00.000Z",
      "version": 1
    },
    "metadata": {
      "timestamp": "2025-11-03T14:30:00.000Z",
      "execution_time_ms": 234
    }
  }
}
```

### GET Operation

**Request:**
```json
{
  "operation": "GET",
  "organization_id": "org-c3ba6548",
  "entity_id": "cust-abc123def456"
}
```

**Response:**
```json
{
  "statusCode": 200,
  "body": {
    "ok": true,
    "data": {
      "customer_id": "cust-abc123def456",
      "customer_code": "CUST-001",
      "customer_name": "Acme Corporation",
      "email": "contact@acme.com",
      "phone": "+1-555-0100",
      "created_at": "2025-11-03T14:30:00.000Z",
      "updated_at": "2025-11-03T15:00:00.000Z",
      "version": 2
    },
    "metadata": {
      "timestamp": "2025-11-03T15:30:00.000Z",
      "execution_time_ms": 45
    }
  }
}
```

### LIST Operation

**Request:**
```json
{
  "operation": "LIST",
  "organization_id": "org-c3ba6548",
  "filters": {
    "active": true,
    "customer_type": "CORPORATE"
  },
  "pagination": {
    "page": 1,
    "page_size": 50
  }
}
```

**Response:**
```json
{
  "statusCode": 200,
  "body": {
    "ok": true,
    "data": [
      {
        "customer_id": "cust-abc123def456",
        "customer_code": "CUST-001",
        "customer_name": "Acme Corporation"
      },
      {
        "customer_id": "cust-def456ghi789",
        "customer_code": "CUST-002",
        "customer_name": "Beta Industries"
      }
    ],
    "pagination": {
      "page": 1,
      "page_size": 50,
      "total_count": 150,
      "total_pages": 3,
      "has_more": true
    },
    "metadata": {
      "timestamp": "2025-11-03T15:30:00.000Z",
      "execution_time_ms": 89
    }
  }
}
```

### UPDATE Operation

**Request:**
```json
{
  "operation": "UPDATE",
  "organization_id": "org-c3ba6548",
  "entity_id": "cust-abc123def456",
  "data": {
    "email": "newemail@acme.com",
    "phone": "+1-555-0200"
  },
  "options": {
    "expected_version": 2
  },
  "user_context": {
    "user_id": "usr-123",
    "principal": "admin@example.com"
  }
}
```

**Response:**
```json
{
  "statusCode": 200,
  "body": {
    "ok": true,
    "data": {
      "customer_id": "cust-abc123def456",
      "customer_code": "CUST-001",
      "customer_name": "Acme Corporation",
      "email": "newemail@acme.com",
      "phone": "+1-555-0200",
      "updated_at": "2025-11-03T16:00:00.000Z",
      "version": 3
    },
    "metadata": {
      "timestamp": "2025-11-03T16:00:00.000Z",
      "execution_time_ms": 156
    }
  }
}
```

### DELETE Operation

**Request:**
```json
{
  "operation": "DELETE",
  "organization_id": "org-c3ba6548",
  "entity_id": "cust-abc123def456",
  "options": {
    "soft_delete": true,
    "expected_version": 3
  },
  "user_context": {
    "user_id": "usr-123",
    "principal": "admin@example.com"
  }
}
```

**Response:**
```json
{
  "statusCode": 200,
  "body": {
    "ok": true,
    "data": {
      "customer_id": "cust-abc123def456",
      "active": false,
      "deleted_at": "2025-11-03T16:30:00.000Z"
    },
    "metadata": {
      "timestamp": "2025-11-03T16:30:00.000Z",
      "execution_time_ms": 123
    }
  }
}
```

---

## Entity-Specific Field Mapping

### Common Fields (All Entities)

These fields are standardized across all entity types:

| Field | Type | Description |
|-------|------|-------------|
| `{entity}_id` | string | Unique identifier (e.g., customer_id, product_id) |
| `{entity}_code` | string | Human-readable code (e.g., CUST-001, PRD-001) |
| `{entity}_name` | string | Display name |
| `organization_id` | string | Parent organization |
| `active` | boolean | Active/inactive status |
| `created_at` | string (ISO8601) | Creation timestamp |
| `created_by` | string | Creator user ID |
| `updated_at` | string (ISO8601) | Last update timestamp |
| `updated_by` | string | Last updater user ID |
| `version` | number | Version for optimistic locking |

---

## Special Operations

### Custom Operations Beyond CRUD

Some entities have special operations (e.g., POST, APPROVE, CANCEL). These still use the standard structure:

**Example: Invoice Posting**
```json
{
  "operation": "POST",
  "organization_id": "org-c3ba6548",
  "entity_id": "inv-abc123",
  "data": {
    "posting_date": "2025-11-03"
  },
  "user_context": {
    "user_id": "usr-123",
    "principal": "accountant@example.com"
  }
}
```

### Bulk Operations

For bulk operations, use plural entity names:

**Example: Bulk Customer Creation**
```json
{
  "operation": "BULK_CREATE",
  "organization_id": "org-c3ba6548",
  "data": {
    "customers": [
      {"customer_code": "CUST-001", "customer_name": "Customer 1"},
      {"customer_code": "CUST-002", "customer_name": "Customer 2"}
    ]
  }
}
```

---

## Migration Strategy

### Phase 1: Core Library (Week 1)
1. Create shared library with standard handlers
2. Create validation utilities
3. Create response builders
4. Deploy as Lambda layer

### Phase 2: High-Priority Functions (Week 1-2)
Refactor in priority order:
1. Products (create, get, update, delete, list)
2. Parties (create, get, update)
3. Warehouses (create, get, update, list)
4. Customers (create, get, update, list)
5. Vendors (create, get, update, list)

### Phase 3: Financial Functions (Week 2-3)
6. Invoices (create, get, list, post)
7. Bills (create, get, list, post)
8. Payments (make, receive, apply)
9. Journal Entries (create, post, reverse)

### Phase 4: Remaining Functions (Week 3-4)
10. Assets
11. Inventory transactions
12. Cycle counts
13. Depreciation
14. Reconciliation
15. Currency management

### Phase 5: Testing & Documentation (Week 4)
16. Update all test payloads
17. Comprehensive testing
18. API documentation
19. Migration guide

---

## Backward Compatibility

During migration, we'll support both old and new formats:
- New requests use standard structure
- Adapter layer handles legacy requests
- Deprecation warnings for old format
- Complete cutover after 90 days

---

## Implementation Checklist

- [ ] Create standard_handler.py library
- [ ] Create request_validator.py utility
- [ ] Create response_builder.py utility
- [ ] Create error_handler.py utility
- [ ] Deploy shared Lambda layer
- [ ] Refactor products_get (pilot)
- [ ] Test pilot thoroughly
- [ ] Refactor remaining 80 functions
- [ ] Update test suite
- [ ] Create API documentation
- [ ] Performance testing
- [ ] Security review

---

**Next Steps**: Create the shared library and refactor first pilot function (products_get)
