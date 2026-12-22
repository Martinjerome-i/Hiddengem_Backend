# Delivery Distance Service — Hidden Gem Cafe

**Module:** `backend/app/services/delivery.py`

---

## 1. Haversine Formula

Straight-line distance between shop coordinates $(\phi_1, \lambda_1)$ and customer coordinates $(\phi_2, \lambda_2)$ is computed using Earth radius $R = 6371.0\text{ km}$:

$$d = 2R \arcsin\left(\sqrt{\sin^2\left(\frac{\Delta\phi}{2}\right) + \cos(\phi_1)\cos(\phi_2)\sin^2\left(\frac{\Delta\lambda}{2}\right)}\right)$$

- Coordinates are validated (`-90 <= lat <= 90`, `-180 <= lon <= 180`).
- Result is quantized to `Decimal("0.01")` km.

---

## 2. Database-Driven Radius Eligibility

- `check_delivery_eligibility(db, customer_lat, customer_lon)` reads `shop_latitude`, `shop_longitude`, `max_delivery_radius_km` (initial default `3.00` km), `delivery_fee`, and `is_delivery_enabled` directly from PostgreSQL `delivery_settings`.
- Nothing is hardcoded in the frontend or business logic; admins can update the shop coordinates and delivery radius anytime via `PATCH /api/v1/admin/settings/delivery`.
