# Admin CRUD & Settings API — Hidden Gem Cafe

All `/api/v1/admin/*` endpoints require a valid Bearer JWT (`Authorization: Bearer <token>`).
- **Read access:** `super_admin`, `admin`, `manager`
- **Write / Soft-delete access:** `super_admin`, `admin`

---

## Catalog Endpoints

| Resource | Endpoints | Notes |
| :--- | :--- | :--- |
| **Categories** | `GET /api/v1/admin/categories`, `POST`, `PATCH /{id}`, `DELETE /{id}` | `DELETE` soft-deletes (`is_active = false`) |
| **Subcategories** | `GET /api/v1/admin/subcategories`, `POST`, `PATCH /{id}`, `DELETE /{id}` | Scoped to `category_id`; unique `(category_id, slug)` |
| **Products** | `GET /api/v1/admin/products`, `POST`, `PATCH /{id}`, `DELETE /{id}` | Validates `price >= 0` (`Decimal`) and `image_url` |

**Example: Create Product (`POST /api/v1/admin/products`)**
```json
{
  "category_id": 1,
  "name": "Peri Peri French Fries",
  "slug": "snacks-peri-peri-french-fries",
  "price": "70.00",
  "is_available": true,
  "is_active": true,
  "display_order": 2
}
```

---

## Settings Endpoints

- `GET /api/v1/admin/settings/business`
- `PATCH /api/v1/admin/settings/business`
- `GET /api/v1/admin/settings/delivery`
- `PATCH /api/v1/admin/settings/delivery`

**Example: Update Delivery Radius (`PATCH /api/v1/admin/settings/delivery`)**
```json
{
  "max_delivery_radius_km": "5.00",
  "delivery_fee": "25.00",
  "is_delivery_enabled": true
}
```

---

## Image Storage Strategy

Images are **never** stored as binaries in PostgreSQL or Render's ephemeral disk. `app/services/storage.py` defines `ImageStorageProvider` (`ExternalUrlStorageProvider` in Phase 3) validating URLs, MIME types (`image/jpeg`, `image/png`, `image/webp`), and max size (5 MB), ready to swap in S3 / Cloudflare R2 / Cloudinary later.
