"""Admin Dashboard aggregation endpoint."""

from datetime import datetime, time, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import AdminRole, AdminUser, Category, Order, OrderSource, OrderStatus, PaymentStatus, Product
from app.schemas.admin_dashboard import AdminDashboardResponse

router = APIRouter(prefix="/admin/dashboard", tags=["admin-dashboard"])

READ_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN, AdminRole.MANAGER)


@router.get("", response_model=AdminDashboardResponse, summary="Admin Dashboard Metrics")
def get_admin_dashboard(
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> AdminDashboardResponse:
    """Return real order counts and collected (paid-only) sales from PostgreSQL."""
    ist = ZoneInfo("Asia/Kolkata")
    now_ist = datetime.now(ist)
    today_start_utc = datetime.combine(now_ist.date(), time.min, tzinfo=ist).astimezone(timezone.utc)

    row = db.execute(
        select(
            func.count(Order.id).label("total_orders"),
            func.coalesce(func.sum(case((Order.created_at >= today_start_utc, 1), else_=0)), 0).label("today_orders"),
            func.coalesce(func.sum(case((Order.status == OrderStatus.PENDING.value, 1), else_=0)), 0).label("pending_orders"),
            func.coalesce(func.sum(case((Order.status == OrderStatus.CONFIRMED.value, 1), else_=0)), 0).label("confirmed_orders"),
            func.coalesce(func.sum(case((Order.status == OrderStatus.PREPARING.value, 1), else_=0)), 0).label("preparing_orders"),
            func.coalesce(func.sum(case((Order.status == OrderStatus.READY.value, 1), else_=0)), 0).label("ready_orders"),
            func.coalesce(func.sum(case((Order.status == OrderStatus.OUT_FOR_DELIVERY.value, 1), else_=0)), 0).label("out_for_delivery_orders"),
            func.coalesce(func.sum(case((Order.status == OrderStatus.DELIVERED.value, 1), else_=0)), 0).label("delivered_orders"),
            func.coalesce(func.sum(case((Order.status == OrderStatus.CANCELLED.value, 1), else_=0)), 0).label("cancelled_orders"),
            func.coalesce(func.sum(case((Order.source == OrderSource.WEBSITE.value, 1), else_=0)), 0).label("website_orders"),
            func.coalesce(func.sum(case((Order.source == OrderSource.WHATSAPP.value, 1), else_=0)), 0).label("whatsapp_orders"),
            func.coalesce(
                func.sum(case((Order.payment_status == PaymentStatus.PAID.value, Order.total_amount), else_=Decimal("0.00"))),
                Decimal("0.00"),
            ).label("collected_sales_inr"),
        )
    ).one()

    cat_row = db.execute(
        select(
            func.count(Category.id).label("total_categories"),
            func.coalesce(func.sum(case((Category.is_active.is_(True), 1), else_=0)), 0).label("active_categories"),
        )
    ).one()

    prod_row = db.execute(
        select(
            func.count(Product.id).label("total_products"),
            func.coalesce(func.sum(case((Product.is_active.is_(True), 1), else_=0)), 0).label("active_products"),
        )
    ).one()

    return AdminDashboardResponse(
        total_orders=int(row.total_orders),
        today_orders=int(row.today_orders),
        pending_orders=int(row.pending_orders),
        confirmed_orders=int(row.confirmed_orders),
        preparing_orders=int(row.preparing_orders),
        ready_orders=int(row.ready_orders),
        out_for_delivery_orders=int(row.out_for_delivery_orders),
        delivered_orders=int(row.delivered_orders),
        cancelled_orders=int(row.cancelled_orders),
        website_orders=int(row.website_orders),
        whatsapp_orders=int(row.whatsapp_orders),
        collected_sales_inr=Decimal(row.collected_sales_inr).quantize(Decimal("0.01")),
        total_products=int(prod_row.total_products),
        active_products=int(prod_row.active_products),
        total_categories=int(cat_row.total_categories),
        active_categories=int(cat_row.active_categories),
    )
