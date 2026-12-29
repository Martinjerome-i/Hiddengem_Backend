"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.admin_auth import router as admin_auth_router
from app.api.v1.admin_catalog import router as admin_catalog_router
from app.api.v1.admin_customers import router as admin_customers_router
from app.api.v1.admin_dashboard import router as admin_dashboard_router
from app.api.v1.admin_orders import router as admin_orders_router
from app.api.v1.admin_settings import router as admin_settings_router
from app.api.v1.admin_users import router as admin_users_router
from app.api.v1.assets import router as assets_router
from app.api.v1.health import router as health_router
from app.api.v1.menu import router as menu_router
from app.api.v1.orders import router as orders_router
from app.api.v1.whatsapp import router as whatsapp_router

v1_router = APIRouter()
v1_router.include_router(health_router, tags=["system"])
v1_router.include_router(assets_router)
v1_router.include_router(menu_router)
v1_router.include_router(orders_router)
v1_router.include_router(whatsapp_router)
v1_router.include_router(admin_auth_router)
v1_router.include_router(admin_dashboard_router)
v1_router.include_router(admin_catalog_router)
v1_router.include_router(admin_customers_router)
v1_router.include_router(admin_orders_router)
v1_router.include_router(admin_settings_router)
v1_router.include_router(admin_users_router)
