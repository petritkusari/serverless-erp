# API GATEWAY DESIGN - ERP SYSTEM

**Version**: 1.0
**Date**: November 2, 2025
**Status**: Design Phase

---

## 📋 API DESIGN PRINCIPLES

### RESTful Standards:
- ✅ Resource-based URLs (nouns, not verbs)
- ✅ HTTP methods: GET (read), POST (create), PUT (update), DELETE (delete)
- ✅ Proper status codes: 200 (OK), 201 (Created), 400 (Bad Request), 404 (Not Found), 500 (Error)
- ✅ JSON request/response format
- ✅ Pagination for list operations
- ✅ Filtering and sorting support

### Versioning:
- **API Version**: `/api/v1` prefix
- Future versions: `/api/v2`, etc.
- Allows backward compatibility

### Authentication:
- **Phase 1**: API Keys (simple, fast to implement)
- **Phase 2**: JWT/OAuth (enterprise-ready)
- **Phase 3**: AWS IAM (AWS-native services)

---

## 🌐 API STRUCTURE

### Base URL:
```
https://{api-gateway-id}.execute-api.eu-central-1.amazonaws.com/prod/api/v1
```

Later with custom domain:
```
https://api.yourcompany.com/api/v1
```

---

## 📝 API ENDPOINTS

### 1. INVENTORY MODULE

#### 1.1 Receipt (Receive Inventory)
```http
POST /api/v1/inventory/{location_id}/receipt
Content-Type: application/json
X-API-Key: {api_key}

{
  "product_id": "prd-123",
  "quantity": 100,
  "batch_info": {
    "batch_number": "BATCH-001",
    "expiry_date": "2026-12-31T23:59:59Z",
    "cost_per_unit": 10.50
  },
  "user_context": {
    "user_id": "user-123"
  },
  "idempotency_key": "receipt-20251102-001"
}
```

**Response** (201 Created):
```json
{
  "ok": true,
  "transaction_id": "txn-abc123",
  "balance": {
    "location_id": "loc-123",
    "product_id": "prd-123",
    "quantity_on_hand": 100,
    "quantity_available": 100
  }
}
```

---

#### 1.2 Issue (Issue Inventory)
```http
POST /api/v1/inventory/{location_id}/issue
Content-Type: application/json
X-API-Key: {api_key}

{
  "product_id": "prd-123",
  "quantity": 50,
  "issue_type": "SALE",
  "user_context": {
    "user_id": "user-123"
  },
  "idempotency_key": "issue-20251102-001"
}
```

**Response** (200 OK):
```json
{
  "ok": true,
  "transaction_id": "txn-def456",
  "balance": {
    "quantity_on_hand": 50,
    "quantity_available": 50
  }
}
```

---

#### 1.3 Adjustment
```http
POST /api/v1/inventory/{location_id}/adjustment
```

#### 1.4 Transfer
```http
POST /api/v1/inventory/transfer
```

#### 1.5 Get Balance
```http
GET /api/v1/inventory/{location_id}/{product_id}/balance
X-API-Key: {api_key}
```

**Response** (200 OK):
```json
{
  "balance": {
    "location_id": "loc-123",
    "product_id": "prd-123",
    "quantity_on_hand": 100,
    "quantity_reserved": 0,
    "quantity_available": 100,
    "batches": [...]
  }
}
```

---

#### 1.6 Reserve
```http
POST /api/v1/inventory/{location_id}/reserve
```

#### 1.7 Release Reservation
```http
POST /api/v1/inventory/{location_id}/release-reservation
```

#### 1.8 Get Expiring Items
```http
GET /api/v1/inventory/expiring?days=30&page_size=100&page_token=xyz
X-API-Key: {api_key}
```

**Response** (200 OK):
```json
{
  "items": [...],
  "total_count": 150,
  "page_size": 100,
  "has_more": true,
  "next_page_token": "abc123"
}
```

---

### 2. WAREHOUSE MODULE

#### 2.1 Create Warehouse/Location
```http
POST /api/v1/warehouses
Content-Type: application/json
X-API-Key: {api_key}

{
  "location_code": "WH-001",
  "location_name": "Main Warehouse",
  "location_type": "Warehouse",
  "address": {
    "city": "Frankfurt",
    "country": "Germany"
  },
  "user_context": {
    "user_id": "user-123"
  }
}
```

**Response** (201 Created):
```json
{
  "location_id": "loc-abc123",
  "location_code": "WH-001",
  "location_name": "Main Warehouse",
  "version": 1
}
```

---

#### 2.2 Get Warehouse by ID
```http
GET /api/v1/warehouses/{location_id}
X-API-Key: {api_key}
```

#### 2.3 Get Warehouse by Code
```http
GET /api/v1/warehouses/code/{location_code}
X-API-Key: {api_key}
```

#### 2.4 List Warehouses
```http
GET /api/v1/warehouses?page_size=100&location_type=Warehouse&is_active=true
X-API-Key: {api_key}
```

#### 2.5 Search Warehouses
```http
GET /api/v1/warehouses/search?q=frankfurt
X-API-Key: {api_key}
```

#### 2.6 Update Warehouse
```http
PUT /api/v1/warehouses/{location_id}
Content-Type: application/json
X-API-Key: {api_key}

{
  "location_name": "Updated Name",
  "expected_version": 1,
  "user_context": {
    "user_id": "user-123"
  }
}
```

#### 2.7 Delete Warehouse (Soft Delete)
```http
DELETE /api/v1/warehouses/{location_id}
X-API-Key: {api_key}

{
  "expected_version": 1,
  "user_context": {
    "user_id": "user-123"
  }
}
```

#### 2.8 Get Statistics
```http
GET /api/v1/warehouses/statistics
X-API-Key: {api_key}
```

---

## 🔐 AUTHENTICATION

### Phase 1: API Keys (Implementing Now)

**How it works**:
1. Create API key via AWS Console or CLI
2. Create usage plan with rate limits
3. Associate API key with usage plan
4. Client sends `X-API-Key: {key}` header

**Advantages**:
- ✅ Simple to implement
- ✅ Fast to get started
- ✅ Good for internal apps

**Limitations**:
- ❌ No user-level permissions
- ❌ All requests use same key
- ❌ Hard to rotate keys

**Recommended for**: Internal apps, testing, MVP

---

### Phase 2: JWT/OAuth (Future)

**How it works**:
1. User authenticates with identity provider
2. Receives JWT token
3. Sends `Authorization: Bearer {token}` header
4. API Gateway validates token

**Advantages**:
- ✅ User-level authentication
- ✅ Fine-grained permissions
- ✅ Token expiration
- ✅ Industry standard

**Recommended for**: Production, multi-tenant, external APIs

---

### Phase 3: AWS IAM (Future)

**How it works**:
1. Client signs request with AWS credentials
2. API Gateway validates signature
3. IAM policies control access

**Advantages**:
- ✅ AWS-native
- ✅ No API keys to manage
- ✅ IAM role-based access

**Recommended for**: AWS service-to-service communication

---

## 🚦 RATE LIMITING

### Usage Plan (Phase 1):

**Tier 1: Development**
- Rate: 100 requests/second
- Burst: 200 requests
- Quota: 100,000 requests/month
- Price: Free

**Tier 2: Production**
- Rate: 1,000 requests/second
- Burst: 2,000 requests
- Quota: 10,000,000 requests/month
- Price: $0.01 per 1,000 requests

**Tier 3: Enterprise**
- Rate: 10,000 requests/second
- Burst: 20,000 requests
- Quota: Unlimited
- Price: Custom

---

## 🌍 CORS CONFIGURATION

```json
{
  "AllowOrigins": ["https://app.yourcompany.com", "http://localhost:3000"],
  "AllowMethods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
  "AllowHeaders": ["Content-Type", "X-API-Key", "Authorization", "X-Amz-Date"],
  "ExposeHeaders": ["X-Request-Id"],
  "MaxAge": 3600
}
```

**Why?** Allows web apps to call API from browser

---

## 📊 REQUEST/RESPONSE FORMAT

### Standard Success Response:
```json
{
  "ok": true,
  "data": {...},
  "request_id": "req-abc123",
  "timestamp": "2025-11-02T10:30:00Z"
}
```

### Standard Error Response:
```json
{
  "ok": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Missing required field: product_id",
    "field": "product_id"
  },
  "request_id": "req-abc123",
  "timestamp": "2025-11-02T10:30:00Z"
}
```

### HTTP Status Codes:

| Code | Meaning | When to Use |
|------|---------|-------------|
| 200 | OK | Successful GET, PUT, DELETE |
| 201 | Created | Successful POST |
| 400 | Bad Request | Validation error, missing fields |
| 401 | Unauthorized | Missing or invalid API key |
| 403 | Forbidden | Valid key but no permission |
| 404 | Not Found | Resource doesn't exist |
| 409 | Conflict | Optimistic locking conflict |
| 429 | Too Many Requests | Rate limit exceeded |
| 500 | Internal Server Error | Server-side error |
| 503 | Service Unavailable | Temporary outage |

---

## 📈 API GATEWAY STAGES

### Stages:

1. **dev** - Development environment
   - URL: https://{api-id}.execute-api.eu-central-1.amazonaws.com/dev/api/v1
   - Logging: ALL (request/response bodies)
   - Caching: Disabled
   - Throttling: 100 req/sec

2. **staging** - Pre-production testing
   - URL: https://{api-id}.execute-api.eu-central-1.amazonaws.com/staging/api/v1
   - Logging: Errors only
   - Caching: Enabled (TTL: 300s)
   - Throttling: 500 req/sec

3. **prod** - Production
   - URL: https://{api-id}.execute-api.eu-central-1.amazonaws.com/prod/api/v1
   - Logging: Errors only
   - Caching: Enabled (TTL: 300s)
   - Throttling: 10,000 req/sec
   - WAF: Enabled

---

## 🔧 API GATEWAY CONFIGURATION

### Settings:

```json
{
  "name": "ERP-API-Gateway",
  "description": "Enterprise WMS API Gateway",
  "endpointType": "REGIONAL",
  "apiKeySource": "HEADER",
  "binaryMediaTypes": ["application/pdf", "image/*"],
  "minimumCompressionSize": 1024
}
```

### Integration Type:
- **Lambda Proxy Integration**: Pass all request details to Lambda

### Request Validation:
- Validate request body against JSON schema
- Validate required parameters
- Validate query string parameters

---

## 📝 LAMBDA INTEGRATION MAPPING

### Current (Monolithic):
```
POST /api/v1/inventory/{location_id}/receipt
  → inventory_manage Lambda
  → {"operation": "receipt", "data": {...}}

POST /api/v1/warehouses
  → warehouse-manage Lambda
  → {"operation": "create", "data": {...}}
```

### Future (Microservices - After Day 11):
```
POST /api/v1/inventory/{location_id}/receipt
  → inventory-receipt Lambda (dedicated)

POST /api/v1/warehouses
  → warehouse-create Lambda (dedicated)
```

---

## 🧪 TESTING PLAN

### Test Tools:
1. **Postman** - Manual testing, collections
2. **curl** - Command-line testing
3. **AWS Console** - API Gateway test feature
4. **Artillery** - Load testing

### Test Scenarios:
1. ✅ Happy path (valid requests)
2. ✅ Validation errors (missing fields)
3. ✅ Authentication (invalid API key)
4. ✅ Rate limiting (exceed quota)
5. ✅ CORS (browser requests)
6. ✅ Performance (latency, throughput)

---

## 📚 NEXT STEPS

### Day 9 Implementation:
1. Create API Gateway
2. Create resources and methods
3. Set up API key authentication
4. Configure CORS
5. Integrate with existing Lambdas
6. Test endpoints
7. Document API

### Day 10:
- Extract common code to Lambda Layers
- Prepare for Lambda splitting

### Days 11-15:
- Split into microservice Lambdas
- Update API Gateway integrations
- Test each microservice independently

---

**Ready to implement! Let's create the API Gateway now.**
