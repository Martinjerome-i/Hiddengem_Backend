# Database Schema — Hidden Gem Cafe

**Database:** PostgreSQL 17  
**ORM / Migrations:** SQLAlchemy 2.x + Alembic (`b4f7e3672dd7_phase_03_business_schema`)

---

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    ADMIN_USERS {
        int id PK
        string name
        string email UK
        string password_hash
        string role
        boolean is_active
        datetime last_login_at
        datetime created_at
        datetime updated_at
    }

    CATEGORIES {
        int id PK
        string name
        string slug UK
        text description
        string image_url
        int display_order
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    SUBCATEGORIES {
        int id PK
        int category_id FK
        string name
        string slug
        text description
        string image_url
        int display_order
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    PRODUCTS {
        int id PK
        int category_id FK
        int subcategory_id FK
        string name
        string slug UK
        text description
        numeric price
        string image_url
        boolean is_available
        boolean is_active
        int display_order
        datetime created_at
        datetime updated_at
    }

    BUSINESS_SETTINGS {
        int id PK
        string shop_name
        string contact_number
        string whatsapp_number
        string opening_time
        string closing_time
        string timezone
        numeric shop_latitude
        numeric shop_longitude
        string currency
        boolean is_active
    }

    DELIVERY_SETTINGS {
        int id PK
        numeric shop_latitude
        numeric shop_longitude
        numeric max_delivery_radius_km
        numeric delivery_fee
        boolean is_delivery_enabled
        string distance_calculation_method
        string currency
    }

    CATEGORIES ||--o{ SUBCATEGORIES : "has"
    CATEGORIES ||--o{ PRODUCTS : "contains"
    SUBCATEGORIES ||--o{ PRODUCTS : "optional_grouping"
```

---

## 2. Constraints & Design Rules

- **Exact Currency Precision:** `products.price` and `delivery_settings.delivery_fee` use `NUMERIC(10, 2)` (`Decimal`), never floating-point.
- **Non-Negative Constraints:** `ck_products_non_negative_price` (`price >= 0`), `ck_delivery_settings_non_negative_delivery_fee` (`delivery_fee >= 0`), `ck_delivery_settings_positive_delivery_radius` (`max_delivery_radius_km > 0`).
- **Role Constraint:** `ck_admin_users_valid_admin_role` (`role IN ('super_admin', 'admin', 'manager')`).
- **Visibility vs. Availability:** `products.is_active` controls whether a product is visible in the public catalog; `products.is_available` indicates whether an active product is currently in stock.
- **Soft Deletion:** Admin `DELETE` endpoints set `is_active = false` rather than hard-deleting records, protecting future historical order references.
