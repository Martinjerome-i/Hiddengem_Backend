# Order Status Workflow — Hidden Gem Cafe

---

## 1. Allowed Transitions

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> confirmed
    pending --> cancelled: reason required
    confirmed --> preparing
    confirmed --> cancelled: reason required
    preparing --> ready
    preparing --> cancelled: reason required
    ready --> out_for_delivery
    ready --> delivered
    ready --> cancelled: reason required
    out_for_delivery --> delivered
    out_for_delivery --> cancelled: reason required
    delivered --> [*]
    cancelled --> [*]
```

---

## 2. Validation & Concurrency Rules

- Invalid transitions return **HTTP 422**.
- `delivered` and `cancelled` are **terminal** states; any modification attempt returns **HTTP 422**.
- Transitioning to `cancelled` without a non-empty `reason` returns **HTTP 422**.
- Concurrent updates are serialized using PostgreSQL `SELECT ... FOR UPDATE`, and optional `expected_status` returns **HTTP 409 Conflict** if the order was already transitioned by another admin.
- COD payment collection remains separate from delivery status (`delivered` does not auto-mark `payment_status = paid`).
