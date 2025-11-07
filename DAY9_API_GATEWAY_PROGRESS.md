# DAY 9: API GATEWAY DESIGN & IMPLEMENTATION - IN PROGRESS

**Date**: November 2, 2025
**Duration**: ~1 hour so far
**Status**: IN PROGRESS 🚧

---

## 📋 OBJECTIVE

Design and implement RESTful API Gateway to provide standard HTTP access to the ERP system Lambda functions.

**Why Now?** Before splitting into microservices (Days 11-15), establish the API structure and authentication patterns.

---

## ✅ COMPLETED SO FAR

### 1. API Design Documentation

**File**: `api-gateway-design.md`

**Content**:
- RESTful API standards and principles
- Complete endpoint specifications for all operations
- Authentication strategy (3 phases: API Keys → JWT → IAM)
- Rate limiting and usage plans
- CORS configuration
- Request/response format standards
- HTTP status code mapping
- Testing plan

---

### 2. API Gateway Created

**API ID**: `ndwhbcs8s4`
**API Name**: ERP-API-Gateway
**Description**: Enterprise WMS REST API
**Endpoint Type**: Regional
**Region**: eu-central-1

**Base URL**:
```
https://ndwhbcs8s4.execute-api.eu-central-1.amazonaws.com/prod/api/v1
```

---

### 3. Resource Structure Created

**Root Resource**: `/` (ID: 4g3ms6lez4)
├── **/api** (ID: achmp4)
│   └── **/api/v1** (ID: ywd4v3)
│       └── **/api/v1/health** (ID: rt4jsp)

**Versioning**: `/api/v1` prefix allows future backward-compatible versions

---

### 4. Health Check Endpoint Deployed ✅

**Endpoint**: `GET /api/v1/health`
**Integration Type**: MOCK (no Lambda needed)
**Stage**: prod
**Deployment ID**: jsqaj9

**Response**:
```json
{
  "status": "healthy",
  "service": "ERP-API",
  "version": "1.0.0",
  "timestamp": "02/Nov/2025:10:37:21 +0000"
}
```

**Test Result**: ✅ SUCCESS
```bash
curl -X GET "https://ndwhbcs8s4.execute-api.eu-central-1.amazonaws.com/prod/api/v1/health"
```

---

## 🚧 NEXT STEPS (Remaining Day 9 Tasks)

### 5. Add Lambda Integration Permissions

Give API Gateway permission to invoke Lambda functions:

```bash
# Inventory Lambda
aws lambda add-permission \
  --function-name inventory_manage \
  --statement-id apigateway-invoke-inventory \
  --action lambda:InvokeFunction \
  --principal apigateway.amazonaws.com \
  --source-arn "arn:aws:execute-api:eu-central-1:838559287915:ndwhbcs8s4/*/*/*" \
  --region eu-central-1

# Warehouse Lambda
aws lambda add-permission \
  --function-name warehouse-manage \
  --statement-id apigateway-invoke-warehouse \
  --action lambda:InvokeFunction \
  --principal apigateway.amazonaws.com \
  --source-arn "arn:aws:execute-api:eu-central-1:838559287915:ndwhbcs8s4/*/*/*" \
  --region eu-central-1
```

---

### 6. Create Inventory Resources & Methods

**Endpoints to Create**:

1. `POST /api/v1/inventory/{location_id}/receipt`
   - Integration: inventory_manage Lambda
   - Request validation: Required body fields

2. `POST /api/v1/inventory/{location_id}/issue`
   - Integration: inventory_manage Lambda

3. `GET /api/v1/inventory/{location_id}/{product_id}/balance`
   - Integration: inventory_manage Lambda

4. `POST /api/v1/inventory/{location_id}/adjustment`
5. `POST /api/v1/inventory/transfer`
6. `POST /api/v1/inventory/{location_id}/reserve`
7. `POST /api/v1/inventory/{location_id}/release-reservation`
8. `GET /api/v1/inventory/expiring`

---

### 7. Create Warehouse Resources & Methods

**Endpoints to Create**:

1. `POST /api/v1/warehouses`
   - Integration: warehouse-manage Lambda
   - Request validation: Required fields

2. `GET /api/v1/warehouses`
   - Integration: warehouse-manage Lambda
   - Query params: page_size, page_token, location_type, is_active

3. `GET /api/v1/warehouses/{location_id}`
4. `GET /api/v1/warehouses/code/{location_code}`
5. `PUT /api/v1/warehouses/{location_id}`
6. `DELETE /api/v1/warehouses/{location_id}`
7. `GET /api/v1/warehouses/search`
8. `GET /api/v1/warehouses/statistics`

---

### 8. Configure CORS

Enable cross-origin requests for web applications:

```json
{
  "AllowOrigins": ["https://app.yourcompany.com", "http://localhost:3000"],
  "AllowMethods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
  "AllowHeaders": ["Content-Type", "X-API-Key", "Authorization", "X-Amz-Date"],
  "ExposeHeaders": ["X-Request-Id"],
  "MaxAge": 3600
}
```

---

### 9. Create API Keys & Usage Plan

**Phase 1 Authentication**: API Keys (simple, fast)

**Steps**:
1. Create Usage Plan (rate limiting)
   - Rate: 100 requests/second
   - Burst: 200 requests
   - Quota: 100,000 requests/month

2. Create API Key
   - Name: erp-dev-api-key
   - Generate random key

3. Associate API Key with Usage Plan

4. Require API Key on all endpoints (except health check)
   - Header: `X-API-Key: {key}`

---

### 10. Test All Endpoints

**Test Cases**:
1. ✅ Health check (no auth required)
2. Inventory receipt (with API key)
3. Get inventory balance (with API key)
4. Create warehouse (with API key)
5. List warehouses (with API key)
6. Invalid API key (expect 403)
7. Missing API key (expect 401)
8. Rate limit test (expect 429)

---

### 11. Complete Documentation

**Files to Create**:
- Day 9 completion report
- Postman collection for testing
- API usage guide for developers

---

## 📊 API GATEWAY ARCHITECTURE

### Current (Day 9):
```
API Gateway (REST)
├── /api/v1/health (MOCK)
├── /api/v1/inventory/* → inventory_manage Lambda
└── /api/v1/warehouses/* → warehouse-manage Lambda
```

### Future (After Days 11-15):
```
API Gateway (REST)
├── /api/v1/health (MOCK)
├── /api/v1/inventory/receipt → inventory-receipt Lambda
├── /api/v1/inventory/issue → inventory-issue Lambda
├── /api/v1/inventory/balance → inventory-balance Lambda
├── ... (16+ dedicated Lambda functions)
```

---

## 🎯 SUCCESS CRITERIA

**Day 9 Complete When**:
- [x] API Gateway REST API created
- [x] Resource structure created (/api/v1)
- [x] Health check endpoint working
- [ ] Lambda integration permissions added
- [ ] Inventory endpoints created and tested
- [ ] Warehouse endpoints created and tested
- [ ] CORS configured
- [ ] API keys created and working
- [ ] Rate limiting configured
- [ ] Complete documentation

---

## 📚 RESOURCES

**API Gateway Console**:
https://eu-central-1.console.aws.amazon.com/apigateway/main/apis/ndwhbcs8s4/resources?api=ndwhbcs8s4&region=eu-central-1

**Health Endpoint**:
https://ndwhbcs8s4.execute-api.eu-central-1.amazonaws.com/prod/api/v1/health

**Design Document**:
C:\aws\api-gateway-design.md

**OpenAPI Spec**:
C:\aws\api-gateway-swagger.json

---

**Status**: 30% Complete
**Next**: Add Lambda integration permissions
**Estimated Time Remaining**: 3 hours

---

**Project**: Enterprise WMS - Pure S3 Serverless ERP
**Organization**: org-c3ba6548
**Region**: eu-central-1
**Last Updated**: November 2, 2025
