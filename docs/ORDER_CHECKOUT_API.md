# Order Checkout & Lookup API — Hidden Gem Cafe

**Phase:** 4A — Customer COD Ordering API  
**Rate Limiting:** Per-IP sliding window (`30 req/min`) via `app/core/rate_limit.py` (designed to be fronted/backed by Redis or edge rules in multi-worker production).

---

## 1. Create COD Order — `POST /api/v1/orders`

Creates a website Cash on Delivery order inside a single PostgreSQL transaction.

- **Optional Header:** `Idempotency-Key: <unique-client-key>` (prevents duplicate orders on accidental retries).
- **Server-Side Guarantees:**
  - Extra fields (such as `price`, `subtotal`, or `total_amount`) are rejected (`422`).
  - Unit prices and delivery fees are read exclusively from PostgreSQL.
  - Inactive/unavailable products and quantities outside `1..50` are rejected (`422`).
  - Business active status (`business_settings.is_active`) and delivery enabled status (`delivery_settings.is_delivery_enabled`) are enforced.
  - Haversine straight-line distance is checked against `delivery_settings.max_delivery_radius_km` (inclusive of exact boundary, e.g. `3.00 km`).
  - Returns a one-time `lookup_token` (only its SHA-256 hash is stored in PostgreSQL).

**Example Request:**
```json
{
  "customer_name": "Arun Kumar",
  "customer_phone": "+919876543210",
  "delivery_address": "12 Market Road, Pollachi",
  "latitude": "10.670000",
  "longitude": "77.008200",
  "items": [
    { "product_id": 1, "quantity": 2 }
  ],
  "customer_notes": "Less spicy please"
}
```

**Example Response (`201 Created`):**
```json
{
  "order_number": "HGC-20261222-000001",
  "status": "pending",
  "source": "website",
  "payment_method": "cod",
  "payment_status": "pending",
  "currency": "INR",
  "subtotal": "120.00",
  "delivery_fee": "0.00",
  "total_amount": "120.00",
  "delivery_distance_km": "1.23",
  "items": [
    {
      "id": 1,
      "product_id": 1,
      "product_name_snapshot": "French Fries",
      "unit_price_snapshot": "60.00",
      "quantity": 2,
      "line_total": "120.00"
    }
  ],
  "lookup_token": "<one-time-token>",
  "idempotent_replay": false,
  "created_at": "2026-12-22T09:30:00Z"
}
```

---

## 2. Secure Order Lookup — `GET /api/v1/orders/{order_number}`

Requires `X-Order-Token: <lookup_token>` header (or `?token=` query parameter).
- Missing token returns `401 Unauthorized`.
- Unknown order number or invalid token both return `404 Not Found` (preventing order enumeration).
- Returns order status, historical item snapshots, totals, `customer_name`, and masked phone (`*********3210`). Raw address and token hashes are never exposed.
