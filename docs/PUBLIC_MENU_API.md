# Public Menu API — Hidden Gem Cafe

All public menu endpoints are unauthenticated and return **active** categories, subcategories, and products ordered by `display_order, id`.

---

## Endpoints

### 1. `GET /api/v1/menu`
Returns the full active menu tree (categories -> subcategories & products).

**Example Response (`200 OK`):**
```json
{
  "currency": "INR",
  "categories": [
    {
      "id": 1,
      "name": "Snacks",
      "slug": "snacks",
      "description": null,
      "image_url": "/wp-content/themes/emg-topas/assets/img/menu/menu-snacks.png",
      "display_order": 1,
      "subcategories": [],
      "products": [
        {
          "id": 1,
          "name": "French Fries",
          "slug": "snacks-french-fries",
          "description": null,
          "price": "60.00",
          "currency": "INR",
          "image_url": null,
          "is_available": true,
          "display_order": 1,
          "category": { "id": 1, "name": "Snacks", "slug": "snacks" },
          "subcategory": null
        }
      ]
    }
  ]
}
```

### 2. `GET /api/v1/categories`
Lists all active categories ordered by `display_order`.

### 3. `GET /api/v1/categories/{slug}`
Returns a single active category with its active subcategories and active products (`404` if inactive or missing).

### 4. `GET /api/v1/categories/{slug}/products`
Paginated active products for a category. Query params: `available_only` (bool), `limit` (1–200), `offset` (>=0).

### 5. `GET /api/v1/products`
Paginated active products across all active categories. Query params: `category_slug`, `subcategory_slug`, `available_only`, `limit`, `offset`.

### 6. `GET /api/v1/products/{slug}`
Returns a single active product (`404` if inactive or in an inactive category). Unavailable products (`is_available: false`) remain visible so the UI can show "Out of Stock".
