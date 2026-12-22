# Order Status History — Audit Trail

**Model:** `OrderStatusHistory` (`order_status_history`)  
**Alembic Migration:** `b27318176d2c_phase_04b_order_status_history`

---

## 1. Schema

| Column | Type | Notes |
| :--- | :--- | :--- |
| `id` | `Integer` PK | Auto-increment |
| `order_id` | `Integer` FK (`orders.id`, `CASCADE`) | Indexed |
| `previous_status` | `String(32)` (nullable) | Validated against order status constraint |
| `new_status` | `String(32)` | Validated against order status constraint |
| `changed_by_admin_id` | `Integer` FK (`admin_users.id`, `SET NULL`) | Indexed; preserves history if admin is removed |
| `reason` | `Text` (nullable) | Mandatory for `cancelled` transitions |
| `created_at` | `DateTime(timezone=True)` | Server default `now()`; immutable (no `updated_at`) |

---

## 2. Immutability Guarantees

- Every successful `PATCH /api/v1/admin/orders/{order_number}/status` atomically inserts one `OrderStatusHistory` row in the same database transaction.
- No public or admin `PATCH`/`DELETE` endpoints exist for `order_status_history`.
