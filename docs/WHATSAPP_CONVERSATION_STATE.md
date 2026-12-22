# WhatsApp Conversation State — Hidden Gem Cafe

**Model:** `WhatsAppSession` (`whatsapp_sessions`)  
**Alembic Migration:** `ed468bc5abce_phase_05_whatsapp_sessions`

---

## 1. State Machine

```mermaid
stateDiagram-v2
    [*] --> welcome
    welcome --> category_selection: "HI / MENU"
    category_selection --> product_selection: "Category #"
    product_selection --> quantity_selection: "Product #"
    quantity_selection --> cart_review: "Qty 1..50"
    cart_review --> category_selection: "1 (Add more)"
    cart_review --> customer_details: "2 (Checkout)"
    customer_details --> location_request: "Name & Address"
    location_request --> order_confirmation: "Valid GPS inside radius"
    order_confirmation --> order_completed: "CONFIRM -> Order (source=whatsapp)"
    order_completed --> category_selection: "HI"
```

---

## 2. Persistence & Expiry Rules

- All state, cart items (`cart_json`), customer details, and option maps (`context_json`) are persisted in PostgreSQL (`whatsapp_sessions`), never in application memory.
- Sessions expire after `WHATSAPP_SESSION_TTL_MINUTES` (default `60` minutes); expired sessions automatically reset to `welcome` so stale carts cannot create unintended orders.
- Concurrent messages for the same `phone_number` are serialized using `SELECT ... FOR UPDATE`.
