# Admin Order Management API — Hidden Gem Cafe

All endpoints under `/api/v1/admin/orders` require a valid admin Bearer JWT.
- **Read access (`GET`):** `super_admin`, `admin`, `manager`
- **Status mutation (`PATCH`):** `super_admin`, `admin`

---

## 1. List Orders — `GET /api/v1/admin/orders`

Supports pagination (`page`, `page_size`), `search` (order number, customer name, phone), filters (`status`, `source` [`website`|`whatsapp`], `payment_method`, `payment_status`, `date_from`, `date_to`), and `sort` (`newest` | `oldest`).
- Excludes full `delivery_address`, coordinates, `lookup_token`, and `lookup_token_hash`; masks phone numbers (`*********0001`).

**Example Response (`200 OK`):**
```json
{
  "total": 2,
  "page": 1,
  "page_size": 20,
  "total_pages": 1,
  "items": [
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
      "delivery_distance_km": "0.68",
      "customer_name": "Priya Dharshini",
      "customer_phone_masked": "*********0001",
      "item_count": 2,
      "created_at": "2026-12-22T09:30:00Z",
      "updated_at": "2026-12-22T09:30:00Z"
    }
  ]
}
```

---

## 2. Order Detail — `GET /api/v1/admin/orders/{order_number}`

Returns full customer contact info, `delivery_address`, coordinates, `delivery_distance_km`, `source`, `payment_method`, `payment_status`, `subtotal`, `delivery_fee`, `total_amount`, immutable `items` snapshots, and `status_history`. Never exposes `lookup_token` or `lookup_token_hash`.

---

## 3. Update Order Status — `PATCH /api/v1/admin/orders/{order_number}/status`

**Example Request:**
```json
{
  "status": "confirmed",
  "expected_status": "pending",
  "reason": "Verified with kitchen"
}
```
- Uses `SELECT ... FOR UPDATE` row-level locking and optional `expected_status` (`409 Conflict` on mismatch).
- `cancelled` requires a non-empty `reason` (`422` otherwise).
- Terminal states (`delivered`, `cancelled`) reject all further transitions (`422`).
- Marking an order `delivered` does **not** automatically mark `payment_status` as `paid`.

---

## 4. Order Status History — `GET /api/v1/admin/orders/{order_number}/history`

Returns the chronological immutable list of `OrderStatusHistory` records for the order.
