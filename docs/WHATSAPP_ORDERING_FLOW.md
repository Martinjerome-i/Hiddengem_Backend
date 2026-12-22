# WhatsApp Ordering Flow — Hidden Gem Cafe

Because XoftAPI interactive list/button schemas are unverified, the bot uses a reliable **numbered text-menu** flow over `sendMessage`.

---

## Conversational Steps

1. **Greeting (`Hi` / `Menu` / `Restart`):** Sends welcome message + numbered list of active categories (`1..N`).
2. **Category Selection:** Customer replies with category number -> displays active products with database INR prices (unavailable items marked `[Unavailable]`).
3. **Product Selection:** Customer replies with item number -> validates availability -> asks for quantity (`1..50`).
4. **Quantity & Cart Review:** Adds item to persistent PostgreSQL `cart_json`, shows live DB-priced cart summary, and offers: `1` Add more items, `2` Proceed to checkout, `3` Clear cart.
5. **Customer Details:** Collects Full Name and Delivery Address.
6. **Location Sharing & Radius Check:** Requests WhatsApp live location pin (`location: { latitude, longitude }`). Plain text addresses are rejected for coordinates; Haversine distance is validated against `delivery_settings.max_delivery_radius_km`.
7. **Order Confirmation (`CONFIRM`):** Displays final DB-calculated summary (items, subtotal, delivery fee, total, COD) and creates an `Order` (`source = "whatsapp"`) via the shared `create_website_cod_order` service.
