"""Public unauthenticated menu, category, and product APIs."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db.session import get_db
from app.models import BusinessSettings, Category, Product, ProductImageAsset, StorageProviderStatus
from app.schemas.menu import (
    PaginatedProductsResponse,
    PublicCategoryDetailSchema,
    PublicCategorySchema,
    PublicMenuResponse,
    PublicProductSchema,
)
from app.services.image_backup import get_effective_image_url

router = APIRouter(tags=["public-menu"])


def _get_menu_flags(db: Session) -> tuple[str, bool, bool]:
    biz = db.scalar(select(BusinessSettings).order_by(BusinessSettings.id.asc()).limit(1))
    policy = (
        biz.menu_availability_policy
        if biz and biz.menu_availability_policy in ("all_active", "available_only")
        else "available_only"
    )
    upload_enabled = bool(biz.product_image_upload_enabled) if biz is not None else True
    cloud = db.scalar(
        select(StorageProviderStatus).where(StorageProviderStatus.provider == "cloudinary")
    )
    cloud_healthy = bool(cloud.is_healthy) if cloud is not None else True
    return policy, upload_enabled, cloud_healthy


def _serialize_public_product(
    prod: Product,
    *,
    upload_enabled: bool,
    cloud_healthy: bool,
    asset_map: dict[int, ProductImageAsset],
) -> PublicProductSchema:
    schema = PublicProductSchema.model_validate(prod)
    if not upload_enabled:
        schema.image_url = None
    else:
        asset = asset_map.get(prod.id)
        if asset is not None:
            effective = get_effective_image_url(asset, cloud_healthy)
            if effective:
                schema.image_url = effective
    return schema


def _load_current_assets_map(db: Session, product_ids: list[int]) -> dict[int, ProductImageAsset]:
    if not product_ids:
        return {}
    rows = db.scalars(
        select(ProductImageAsset).where(
            ProductImageAsset.product_id.in_(product_ids),
            ProductImageAsset.is_current.is_(True),
        )
    ).all()
    return {r.product_id: r for r in rows if r.product_id is not None}


def _build_category_detail(
    category: Category,
    policy: str,
    upload_enabled: bool,
    cloud_healthy: bool,
    asset_map: dict[int, ProductImageAsset],
) -> PublicCategoryDetailSchema:
    only_available = policy == "available_only"
    active_products = [
        _serialize_public_product(
            prod,
            upload_enabled=upload_enabled,
            cloud_healthy=cloud_healthy,
            asset_map=asset_map,
        )
        for prod in sorted(category.products, key=lambda p: (p.display_order, p.id))
        if prod.is_active and (not only_available or prod.is_available)
    ]
    return PublicCategoryDetailSchema(
        id=category.id,
        name=category.name,
        slug=category.slug,
        description=category.description,
        image_url=category.image_url,
        display_order=category.display_order,
        products=active_products,
    )


@router.get("/menu", response_model=PublicMenuResponse, summary="Full Public Menu")
def get_full_menu(db: Session = Depends(get_db)) -> PublicMenuResponse:
    """Return active categories and active products according to menu availability policy."""
    policy, upload_enabled, cloud_healthy = _get_menu_flags(db)
    stmt = (
        select(Category)
        .where(Category.is_active.is_(True))
        .options(selectinload(Category.products).joinedload(Product.category))
        .order_by(Category.display_order.asc(), Category.id.asc())
    )
    categories = db.scalars(stmt).all()
    prod_ids = [p.id for c in categories for p in c.products]
    asset_map = _load_current_assets_map(db, prod_ids) if upload_enabled else {}
    return PublicMenuResponse(
        currency="INR",
        menu_availability_policy=policy,
        product_image_upload_enabled=upload_enabled,
        categories=[
            _build_category_detail(cat, policy, upload_enabled, cloud_healthy, asset_map)
            for cat in categories
        ],
    )


@router.get("/categories", response_model=list[PublicCategorySchema], summary="List Active Categories")
def list_categories(db: Session = Depends(get_db)) -> list[PublicCategorySchema]:
    """Return all active categories ordered by display_order."""
    categories = db.scalars(
        select(Category)
        .where(Category.is_active.is_(True))
        .order_by(Category.display_order.asc(), Category.id.asc())
    ).all()
    return [PublicCategorySchema.model_validate(cat) for cat in categories]


@router.get("/categories/{slug}", response_model=PublicCategoryDetailSchema, summary="Get Category Detail")
def get_category(slug: str, db: Session = Depends(get_db)) -> PublicCategoryDetailSchema:
    """Return an active category with its active products according to menu availability policy."""
    policy, upload_enabled, cloud_healthy = _get_menu_flags(db)
    stmt = (
        select(Category)
        .where(Category.slug == slug, Category.is_active.is_(True))
        .options(selectinload(Category.products).joinedload(Product.category))
    )
    category = db.scalar(stmt)
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")
    asset_map = _load_current_assets_map(db, [p.id for p in category.products]) if upload_enabled else {}
    return _build_category_detail(category, policy, upload_enabled, cloud_healthy, asset_map)


@router.get(
    "/categories/{slug}/products",
    response_model=PaginatedProductsResponse,
    summary="List Products in Category",
)
def list_category_products(
    slug: str,
    available_only: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedProductsResponse:
    """Return active products belonging to an active category."""
    category = db.scalar(select(Category).where(Category.slug == slug, Category.is_active.is_(True)))
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")

    policy, upload_enabled, cloud_healthy = _get_menu_flags(db)
    enforce_available = (policy == "available_only") if available_only is None else available_only

    base_filter = [Product.category_id == category.id, Product.is_active.is_(True)]
    if enforce_available:
        base_filter.append(Product.is_available.is_(True))

    total = db.scalar(select(func.count(Product.id)).where(*base_filter)) or 0
    items = db.scalars(
        select(Product)
        .where(*base_filter)
        .options(joinedload(Product.category))
        .order_by(Product.display_order.asc(), Product.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    asset_map = _load_current_assets_map(db, [p.id for p in items]) if upload_enabled else {}
    return PaginatedProductsResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[
            _serialize_public_product(
                item, upload_enabled=upload_enabled, cloud_healthy=cloud_healthy, asset_map=asset_map
            )
            for item in items
        ],
    )


@router.get("/products", response_model=PaginatedProductsResponse, summary="List Active Products")
def list_products(
    category_slug: str | None = Query(default=None),
    available_only: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedProductsResponse:
    """List active products with optional category and availability filters."""
    policy, upload_enabled, cloud_healthy = _get_menu_flags(db)
    enforce_available = (policy == "available_only") if available_only is None else available_only

    stmt = (
        select(Product)
        .join(Category, Product.category_id == Category.id)
        .where(Product.is_active.is_(True), Category.is_active.is_(True))
    )
    if category_slug:
        stmt = stmt.where(Category.slug == category_slug)
    if enforce_available:
        stmt = stmt.where(Product.is_available.is_(True))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.options(joinedload(Product.category))
        .order_by(Category.display_order.asc(), Product.display_order.asc(), Product.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    asset_map = _load_current_assets_map(db, [p.id for p in items]) if upload_enabled else {}
    return PaginatedProductsResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[
            _serialize_public_product(
                item, upload_enabled=upload_enabled, cloud_healthy=cloud_healthy, asset_map=asset_map
            )
            for item in items
        ],
    )


@router.get("/products/{slug}", response_model=PublicProductSchema, summary="Get Product Detail")
def get_product(slug: str, db: Session = Depends(get_db)) -> PublicProductSchema:
    """Return a single active product in an active category."""
    policy, upload_enabled, cloud_healthy = _get_menu_flags(db)
    _ = policy
    product = db.scalar(
        select(Product)
        .join(Category, Product.category_id == Category.id)
        .where(Product.slug == slug, Product.is_active.is_(True), Category.is_active.is_(True))
        .options(joinedload(Product.category))
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    asset_map = _load_current_assets_map(db, [product.id]) if upload_enabled else {}
    return _serialize_public_product(
        product, upload_enabled=upload_enabled, cloud_healthy=cloud_healthy, asset_map=asset_map
    )
