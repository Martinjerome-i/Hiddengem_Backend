# Order Data Model — Hidden Gem Cafe

**Alembic Migration:** `a0dc19b82a9c_phase_04a_customer_orders`

---

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    CUSTOMERS {
        int id PK
        string name
        string phone UK
        datetime created_at
        datetime updated_at
    }

    ORDERS {
        int id PK
        string order_number UK
        int customer_id FK
        string source
        string status
        string payment_method
        string payment_status
        numeric subtotal
        numeric delivery_fee
        numeric total_amount
        text delivery_address
        numeric latitude
        numeric longitude
        numeric delivery_distance_km
        text customer_notes
        string idempotency_key UK
        string lookup_token_hash
        datetime created_at
        datetime updated_at
    }

    ORDER_ITEMS {
        int id PK
        int order_id FK
        int product_id FK
        string product_name_snapshot
        numeric unit_price_snapshot
        int quantity
        numeric line_total
    }

    CUSTOMERS ||--o{ ORDERS : "places"
    ORDERS ||--o{ ORDER_ITEMS : "contains"
    PRODUCTS ||--o{ ORDER_ITEMS : "referenced_by"
```

---

## 2. Integrity & Historical Preservation

- **Concurrency-Safe Order Numbers:** Uses PostgreSQL sequence `order_number_seq` (`HGC-YYYYMMDD-XXXXXX`).
- **Historical Snapshots:** `order_items.product_name_snapshot` and `unit_price_snapshot` (`NUMERIC(10, 2)`) freeze the name and price at purchase time; `product_id` uses `ON DELETE SET NULL`.
- **Enum Check Constraints:**
  - `source`: `website`, `whatsapp`
  - `status`: `pending`, `confirmed`, `preparing`, `ready`, `out_for_delivery`, `delivered`, `cancelled`
  - `payment_method`: `cod`
  - `payment_status`: `pending`, `paid`, `failed`, `refunded`
- **Security:** `orders.lookup_token_hash` stores only the SHA-256 hash of the one-time `lookup_token`.
