"""Pydantic v2 schema for Admin Dashboard metrics."""

from decimal import Decimal

from pydantic import BaseModel


class AdminDashboardResponse(BaseModel):
    """Real-time order and collected-sales metrics from PostgreSQL."""

    total_orders: int
    today_orders: int
    pending_orders: int
    confirmed_orders: int
    preparing_orders: int
    ready_orders: int
    out_for_delivery_orders: int
    delivered_orders: int
    cancelled_orders: int
    website_orders: int
    whatsapp_orders: int
    collected_sales_inr: Decimal
    total_products: int = 0
    active_products: int = 0
    total_categories: int = 0
    active_categories: int = 0
    currency: str = "INR"
