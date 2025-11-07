# WEEK 2: LAMBDA SPLITTING & ENTERPRISE FEATURES - ROADMAP

**Project**: Enterprise WMS - Pure S3 Serverless ERP
**Timeline**: Days 8-20 (Week 2 & Week 3)
**Objective**: Split monolithic Lambdas into microservices + Add enterprise features

---

## 📋 EXECUTIVE SUMMARY

### Current State (Day 7):
- **2 Monolithic Lambdas**: `inventory_manage` (8 operations) + `warehouse-manage` (8 operations)
- **Problem**: Single Lambda per module violates microservices principles
- **Impact**: Harder to scale, deploy, monitor, and maintain individual operations

### Target State (Week 2-3):
- **16+ Microservice Lambdas**: One Lambda per operation
- **API Gateway**: RESTful API layer
- **Additional Features**: Enterprise-scale capabilities
- **Total**: 30-40 Lambdas (including new features)

### Timeline:
- **Days 8-10** (Week 1 completion): Monitoring & planning
- **Days 11-15** (Week 2): Lambda splitting + API Gateway
- **Days 16-20** (Week 3): Enterprise features

---

## 🏗️ CURRENT ARCHITECTURE ANALYSIS

### inventory_manage Lambda (Monolith)
**Current Size**: 2,173 lines, 15.7 MB deployed package
**Operations**: 8

| Operation | Lines of Code | Purpose | Complexity |
|-----------|---------------|---------|------------|
| `receipt` | ~110 | Receive inventory | Medium |
| `issue` | ~260 | Issue inventory (FIFO/LIFO) | High |
| `adjustment` | ~90 | Adjust inventory | Low |
| `transfer` | ~110 | Transfer between locations | Medium |
| `get_balance` | ~15 | Get current balance | Low |
| `reserve` | ~60 | Reserve inventory | Medium |
| `release_reservation` | ~50 | Release reservation | Low |
| `get_expiring` | ~75 | Get expiring items | Medium |

**Shared Code**: ~1,400 lines (helper functions, validation, etc.)

---

### warehouse-manage Lambda (Monolith)
**Current Size**: 829 lines, 15.7 MB deployed package
**Operations**: 8

| Operation | Lines of Code | Purpose | Complexity |
|-----------|---------------|---------|------------|
| `create` | ~185 | Create warehouse/location | Medium |
| `get` | ~20 | Get location by ID | Low |
| `get_by_code` | ~20 | Get location by code | Low |
| `list` | ~70 | List locations (paginated) | Medium |
| `search` | ~30 | Search locations | Low |
| `update` | ~160 | Update location | High |
| `delete` | ~30 | Soft delete location | Low |
| `statistics` | ~35 | Get statistics | Low |

**Shared Code**: ~250 lines (validation, pagination, etc.)

---

## 🎯 TARGET ARCHITECTURE: MICROSERVICES

### Phase 1: Core Inventory Operations (8 Lambdas)

1. **`inventory-receipt`**
   - POST /api/v1/inventory/{location_id}/receipt
   - Receives inventory (purchases, production, returns)
   - Dependencies: S3, EventBridge, Step Functions (GL posting)

2. **`inventory-issue`**
   - POST /api/v1/inventory/{location_id}/issue
   - Issues inventory (sales, consumption, transfers out)
   - Dependencies: S3, EventBridge, Step Functions (GL posting)
   - Complex: FIFO/LIFO/Weighted Average logic

3. **`inventory-adjustment`**
   - POST /api/v1/inventory/{location_id}/adjustment
   - Manual adjustments (cycle counts, corrections)
   - Dependencies: S3, EventBridge, Step Functions (GL posting)

4. **`inventory-transfer`**
   - POST /api/v1/inventory/transfer
   - Transfers between locations
   - Dependencies: S3, EventBridge, Step Functions (GL posting)

5. **`inventory-get-balance`**
   - GET /api/v1/inventory/{location_id}/{product_id}/balance
   - Read-only, fast response
   - Dependencies: S3 only

6. **`inventory-reserve`**
   - POST /api/v1/inventory/{location_id}/reserve
   - Reserve inventory for orders
   - Dependencies: S3, EventBridge

7. **`inventory-release-reservation`**
   - POST /api/v1/inventory/{location_id}/release-reservation
   - Release reservations
   - Dependencies: S3, EventBridge

8. **`inventory-get-expiring`**
   - GET /api/v1/inventory/expiring?days=30
   - Get expiring items (paginated)
   - Dependencies: S3 only

---

### Phase 2: Warehouse/Location Operations (8 Lambdas)

9. **`warehouse-create`**
   - POST /api/v1/warehouses
   - Create warehouse/location
   - Dependencies: S3, EventBridge

10. **`warehouse-get`**
    - GET /api/v1/warehouses/{location_id}
    - Get location by ID
    - Dependencies: S3 only

11. **`warehouse-get-by-code`**
    - GET /api/v1/warehouses/code/{location_code}
    - Get location by code
    - Dependencies: S3 only

12. **`warehouse-list`**
    - GET /api/v1/warehouses?page_size=100
    - List locations (paginated)
    - Dependencies: S3 only

13. **`warehouse-search`**
    - GET /api/v1/warehouses/search?q=keyword
    - Search locations
    - Dependencies: S3 only

14. **`warehouse-update`**
    - PUT /api/v1/warehouses/{location_id}
    - Update location (with optimistic locking)
    - Dependencies: S3, EventBridge

15. **`warehouse-delete`**
    - DELETE /api/v1/warehouses/{location_id}
    - Soft delete location
    - Dependencies: S3, EventBridge

16. **`warehouse-statistics`**
    - GET /api/v1/warehouses/statistics
    - Get warehouse statistics
    - Dependencies: S3 only

---

### Phase 3: Shared Services Layer (New - 6 Lambdas)

17. **`common-validation`** (Lambda Layer)
    - Shared validation logic
    - Input validation, business rules
    - Used by all Lambdas

18. **`common-s3-helper`** (Lambda Layer)
    - S3 read/write utilities
    - Optimistic locking implementation
    - Used by all Lambdas

19. **`common-logging`** (Lambda Layer)
    - Structured logging
    - CloudWatch Insights integration
    - Used by all Lambdas

20. **`auth-authorizer`**
    - API Gateway custom authorizer
    - JWT/OAuth validation
    - Organization-level access control

21. **`rate-limiter`**
    - API Gateway usage plan enforcer
    - Per-organization rate limits
    - Prevents abuse

22. **`audit-logger`**
    - Centralized audit logging
    - Triggered by EventBridge events
    - Writes to dedicated S3 audit bucket

---

## 🚀 ENTERPRISE FEATURES ROADMAP

### Week 3: Essential Enterprise Features (Days 16-20)

#### 1. Product Master Data Management (3 Lambdas)

23. **`product-create`**
    - POST /api/v1/products
    - Create products with full attributes
    - Fields: SKU, name, description, UOM, category, supplier, cost, price
    - Validations: Unique SKU, valid UOM, category constraints

24. **`product-get`**
    - GET /api/v1/products/{product_id}
    - Get product details

25. **`product-list`**
    - GET /api/v1/products?category=pharma&page_size=100
    - List products (paginated, filterable)

**Additional Operations Needed**:
- `product-update` (with version control)
- `product-delete` (soft delete)
- `product-search` (full-text search)
- `product-import` (bulk import from CSV/Excel)
- `product-export` (bulk export)

---

#### 2. Batch & Serial Number Tracking (4 Lambdas)

26. **`batch-create`**
    - POST /api/v1/batches
    - Create batch records
    - Fields: Batch number, manufacturing date, expiry date, supplier batch

27. **`batch-get`**
    - GET /api/v1/batches/{batch_id}
    - Get batch details

28. **`serial-track`**
    - POST /api/v1/serials/track
    - Track individual serial numbers
    - For high-value items (equipment, devices)

29. **`serial-verify`**
    - GET /api/v1/serials/{serial_number}/verify
    - Verify serial number authenticity
    - Prevent counterfeits

**Features**:
- ✅ Expiry date tracking (already implemented)
- ✅ Batch-level inventory (already implemented)
- ⏳ Serial number tracking (new)
- ⏳ Batch genealogy (parent-child relationships)
- ⏳ Recall management

---

#### 3. Multi-Organization & Tenancy (2 Lambdas)

30. **`organization-create`**
    - POST /api/v1/organizations
    - Create new organization/tenant
    - Setup default chart of accounts, locations

31. **`organization-switch`**
    - POST /api/v1/users/switch-organization
    - Switch user context between organizations

**Features**:
- ✅ Organization-level isolation (already implemented via org_id)
- ⏳ Multi-tenant IAM policies
- ⏳ Organization-specific configurations
- ⏳ Cross-organization transfers (for enterprises with multiple entities)

---

#### 4. Advanced Inventory Features (6 Lambdas)

32. **`inventory-cycle-count`**
    - POST /api/v1/inventory/cycle-count
    - Cycle counting workflow
    - Generate count sheets, record counts, create adjustments

33. **`inventory-physical-count`**
    - POST /api/v1/inventory/physical-count
    - Annual physical inventory
    - Freeze inventory, count, reconcile

34. **`inventory-reorder-point`**
    - GET /api/v1/inventory/reorder-alerts
    - Calculate reorder points
    - Alert when stock below threshold

35. **`inventory-abc-analysis`**
    - GET /api/v1/inventory/abc-analysis
    - ABC classification (value-based)
    - Identify high-value items for focus

36. **`inventory-aging-report`**
    - GET /api/v1/inventory/aging?days=90
    - Identify slow-moving/dead stock
    - Support inventory optimization

37. **`inventory-valuation`**
    - GET /api/v1/inventory/valuation?date=2025-11-30
    - Point-in-time inventory valuation
    - For financial reporting

---

#### 5. Warehouse Operations (4 Lambdas)

38. **`warehouse-zone-management`**
    - POST /api/v1/warehouses/{location_id}/zones
    - Manage warehouse zones (receiving, storage, picking, shipping)

39. **`warehouse-bin-management`**
    - POST /api/v1/warehouses/{location_id}/bins
    - Manage bin locations (aisle-rack-shelf)

40. **`warehouse-put-away`**
    - POST /api/v1/warehouses/put-away
    - Put-away strategy (directed, random, fixed)

41. **`warehouse-pick-wave`**
    - POST /api/v1/warehouses/pick-wave
    - Wave picking optimization
    - Batch multiple orders for efficiency

---

#### 6. Quality Management (3 Lambdas)

42. **`quality-inspection-create`**
    - POST /api/v1/quality/inspections
    - Create inspection record
    - For incoming goods, production, returns

43. **`quality-quarantine`**
    - POST /api/v1/inventory/quarantine
    - Quarantine inventory (pending QC)
    - Prevent usage until approved

44. **`quality-release`**
    - POST /api/v1/inventory/quality-release
    - Release from quarantine
    - After QC approval

**Features**:
- Quality checkpoints at receipt
- Quarantine location management
- Certificate of Analysis (CoA) storage
- Non-conformance reporting

---

#### 7. Compliance & Traceability (3 Lambdas)

45. **`trace-forward`**
    - GET /api/v1/trace/forward/{batch_number}
    - Forward traceability (where did this batch go?)
    - For recalls

46. **`trace-backward`**
    - GET /api/v1/trace/backward/{batch_number}
    - Backward traceability (where did this batch come from?)
    - For source verification

47. **`compliance-report`**
    - GET /api/v1/compliance/reports?type=FDA
    - Generate compliance reports
    - FDA, EU GMP, WHO PQ, etc.

**Features**:
- Full chain of custody
- Temperature monitoring integration
- GDP (Good Distribution Practice) compliance
- Audit trail (already implemented)

---

#### 8. Integration & APIs (4 Lambdas)

48. **`integration-webhook`**
    - POST /api/v1/integrations/webhooks
    - Send events to external systems
    - EventBridge → Webhook forwarder

49. **`integration-import`**
    - POST /api/v1/integrations/import
    - Import from external systems
    - Support CSV, Excel, JSON formats

50. **`integration-export`**
    - POST /api/v1/integrations/export
    - Export to external systems
    - Scheduled or on-demand

51. **`integration-edi`**
    - POST /api/v1/integrations/edi
    - EDI (Electronic Data Interchange) support
    - 850 (PO), 856 (ASN), 810 (Invoice)

---

## 📅 IMPLEMENTATION TIMELINE

### Week 1: Days 1-7 (COMPLETE ✅)
- ✅ Optimistic Locking
- ✅ Idempotency
- ✅ Pagination
- ✅ Structured Logging
- ✅ Input Validation
- ✅ AWS X-Ray Tracing
- ✅ Step Functions Migration

**Total**: 7 days, 17 hours

---

### Week 2: Days 8-15 (Lambda Splitting)

#### Days 8-10: Monitoring & Planning
**Focus**: Complete Week 1 + Plan Week 2

- [ ] **Day 8**: CloudWatch Dashboards & Alarms
  - Create dashboard for inventory_manage metrics
  - Create dashboard for warehouse-manage metrics
  - Set up alarms for DLQ, errors, latency
  - **Time**: 3 hours

- [ ] **Day 9**: API Gateway Design
  - Design RESTful API structure
  - Create API Gateway (REST API)
  - Set up custom domain (if needed)
  - Plan authentication strategy
  - **Time**: 4 hours

- [ ] **Day 10**: Shared Lambda Layers
  - Extract common code to Lambda Layers
  - Create `common-validation` layer
  - Create `common-s3-helper` layer
  - Create `common-logging` layer
  - **Time**: 4 hours

**Subtotal**: 11 hours

---

#### Days 11-13: Split Inventory Module (8 Lambdas)

- [ ] **Day 11**: Create Lambdas 1-4
  - `inventory-receipt`
  - `inventory-issue`
  - `inventory-adjustment`
  - `inventory-transfer`
  - Wire to API Gateway
  - Deploy and test
  - **Time**: 6 hours

- [ ] **Day 12**: Create Lambdas 5-8
  - `inventory-get-balance`
  - `inventory-reserve`
  - `inventory-release-reservation`
  - `inventory-get-expiring`
  - Wire to API Gateway
  - Deploy and test
  - **Time**: 5 hours

- [ ] **Day 13**: Integration Testing
  - End-to-end tests via API Gateway
  - Load testing (100 concurrent requests)
  - X-Ray trace verification
  - Update documentation
  - **Time**: 4 hours

**Subtotal**: 15 hours

---

#### Days 14-15: Split Warehouse Module (8 Lambdas)

- [ ] **Day 14**: Create Lambdas 9-12
  - `warehouse-create`
  - `warehouse-get`
  - `warehouse-get-by-code`
  - `warehouse-list`
  - Wire to API Gateway
  - Deploy and test
  - **Time**: 4 hours

- [ ] **Day 15**: Create Lambdas 13-16
  - `warehouse-search`
  - `warehouse-update`
  - `warehouse-delete`
  - `warehouse-statistics`
  - Wire to API Gateway
  - Deploy and test
  - Integration testing
  - **Time**: 4 hours

**Subtotal**: 8 hours

**Week 2 Total**: 34 hours (Days 8-15)

---

### Week 3: Days 16-20 (Enterprise Features)

#### Day 16: Product Master Data (3 Lambdas)
- [ ] `product-create`, `product-get`, `product-list`
- [ ] S3 structure: `master-data/products/{org_id}/{product_id}.json`
- [ ] Index by SKU
- [ ] API Gateway integration
- **Time**: 5 hours

#### Day 17: Batch & Serial Tracking (4 Lambdas)
- [ ] `batch-create`, `batch-get`, `serial-track`, `serial-verify`
- [ ] Integrate with inventory operations
- [ ] Barcode/QR code generation
- **Time**: 6 hours

#### Day 18: Advanced Inventory Features (6 Lambdas)
- [ ] Cycle count, reorder point, ABC analysis
- [ ] Aging report, valuation, physical count
- [ ] S3 structure for count sheets
- **Time**: 7 hours

#### Day 19: Warehouse Operations (4 Lambdas)
- [ ] Zone management, bin management
- [ ] Put-away, pick-wave
- [ ] Warehouse layout configuration
- **Time**: 6 hours

#### Day 20: Quality & Compliance (6 Lambdas)
- [ ] Quality inspection, quarantine, release
- [ ] Trace forward, trace backward
- [ ] Compliance reports
- **Time**: 7 hours

**Week 3 Total**: 31 hours (Days 16-20)

---

## 📊 FINAL ARCHITECTURE

### Total Lambda Functions: 51+

**Inventory Module**: 14 Lambdas
- Core operations: 8
- Advanced features: 6

**Warehouse Module**: 12 Lambdas
- Core operations: 8
- Advanced operations: 4

**Product Module**: 8 Lambdas
- CRUD: 5
- Import/Export: 2
- Search: 1

**Quality Module**: 3 Lambdas

**Compliance Module**: 3 Lambdas

**Integration Module**: 4 Lambdas

**Shared Services**: 7 Lambdas + 3 Lambda Layers

---

## 🔧 TECHNICAL ARCHITECTURE

### API Gateway Structure

```
/api/v1
├── /inventory
│   ├── /{location_id}/receipt          [POST] → inventory-receipt
│   ├── /{location_id}/issue            [POST] → inventory-issue
│   ├── /{location_id}/adjustment       [POST] → inventory-adjustment
│   ├── /transfer                       [POST] → inventory-transfer
│   ├── /{location_id}/{product_id}/balance [GET] → inventory-get-balance
│   ├── /{location_id}/reserve          [POST] → inventory-reserve
│   ├── /{location_id}/release          [POST] → inventory-release
│   ├── /expiring                       [GET] → inventory-get-expiring
│   ├── /cycle-count                    [POST] → inventory-cycle-count
│   ├── /reorder-alerts                 [GET] → inventory-reorder-point
│   ├── /abc-analysis                   [GET] → inventory-abc-analysis
│   ├── /aging                          [GET] → inventory-aging-report
│   └── /valuation                      [GET] → inventory-valuation
│
├── /warehouses
│   ├── /                               [POST] → warehouse-create
│   ├── /{location_id}                  [GET] → warehouse-get
│   ├── /{location_id}                  [PUT] → warehouse-update
│   ├── /{location_id}                  [DELETE] → warehouse-delete
│   ├── /code/{location_code}           [GET] → warehouse-get-by-code
│   ├── /                               [GET] → warehouse-list
│   ├── /search                         [GET] → warehouse-search
│   ├── /statistics                     [GET] → warehouse-statistics
│   ├── /{location_id}/zones            [POST] → warehouse-zone
│   ├── /{location_id}/bins             [POST] → warehouse-bin
│   ├── /put-away                       [POST] → warehouse-put-away
│   └── /pick-wave                      [POST] → warehouse-pick-wave
│
├── /products
│   ├── /                               [POST] → product-create
│   ├── /{product_id}                   [GET] → product-get
│   ├── /                               [GET] → product-list
│   ├── /{product_id}                   [PUT] → product-update
│   └── /search                         [GET] → product-search
│
├── /batches
│   ├── /                               [POST] → batch-create
│   └── /{batch_id}                     [GET] → batch-get
│
├── /serials
│   ├── /track                          [POST] → serial-track
│   └── /{serial_number}/verify         [GET] → serial-verify
│
├── /quality
│   ├── /inspections                    [POST] → quality-inspection
│   ├── /quarantine                     [POST] → quality-quarantine
│   └── /release                        [POST] → quality-release
│
├── /trace
│   ├── /forward/{batch_number}         [GET] → trace-forward
│   └── /backward/{batch_number}        [GET] → trace-backward
│
└── /integrations
    ├── /webhooks                       [POST] → integration-webhook
    ├── /import                         [POST] → integration-import
    ├── /export                         [POST] → integration-export
    └── /edi                            [POST] → integration-edi
```

---

## 💰 COST ESTIMATION

### Current (2 Lambdas):
- Requests: 10,000/month
- Avg duration: 300ms
- Memory: 512MB
- **Cost**: ~$0.20/month

### After Splitting (51 Lambdas):
- Requests: 10,000/month (distributed)
- Avg duration: 100ms (smaller functions are faster)
- Memory: 256MB (most), 512MB (complex ones)
- **Cost**: ~$0.15/month (cheaper due to shorter execution time!)

### API Gateway:
- REST API calls: 10,000/month
- **Cost**: $35/million requests = $0.35/month

### Total Additional Cost: ~$0.30/month
**ROI**: Better scalability, maintainability, monitoring for $0.30/month - **priceless!**

---

## 🎯 SUCCESS CRITERIA

### Week 2 (Lambda Splitting):
- [ ] 16 microservice Lambdas deployed
- [ ] API Gateway with all endpoints
- [ ] 3 Lambda Layers for shared code
- [ ] Zero downtime migration
- [ ] All existing features work
- [ ] Performance: <200ms p95 latency
- [ ] X-Ray traces show clear service boundaries

### Week 3 (Enterprise Features):
- [ ] Product master data management
- [ ] Batch & serial tracking
- [ ] Quality management
- [ ] Compliance & traceability
- [ ] Advanced inventory features
- [ ] Integration APIs
- [ ] Comprehensive documentation

---

## 📚 NEXT STEPS

**Immediate (Today)**:
1. Review this roadmap
2. Prioritize features (which are most critical for your business?)
3. Decide timeline (aggressive: 2 weeks, moderate: 3-4 weeks)

**Tomorrow (Day 8)**:
1. Start with monitoring setup (CloudWatch dashboards)
2. Design API Gateway structure
3. Begin extracting shared code to Lambda Layers

**This Week (Days 8-10)**:
- Complete planning and shared infrastructure
- Prepare for Lambda splitting on Day 11

---

## ❓ QUESTIONS FOR YOU

1. **Timeline**: Do you want to follow the aggressive 2-week timeline or take 3-4 weeks?

2. **Priority Features**: Which enterprise features are most critical?
   - Product master data?
   - Batch/serial tracking?
   - Quality management?
   - Compliance/traceability?
   - All of the above?

3. **API Gateway**: Do you want a custom domain (e.g., api.yourcompany.com)?

4. **Authentication**: What auth method?
   - API Keys (simple)
   - JWT/OAuth (enterprise)
   - AWS IAM (AWS-native)

5. **Additional Modules**: Do you need:
   - Purchasing/Procurement module?
   - Sales/Order Management module?
   - Manufacturing/Production module?
   - Reporting/Analytics module?

---

**Ready to start Week 2? Let me know your priorities and we'll begin! 🚀**
