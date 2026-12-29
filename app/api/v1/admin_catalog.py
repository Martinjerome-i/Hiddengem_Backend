"""Admin CRUD endpoints for categories, products, and dual-provider product image uploads."""

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import AdminRole, AdminUser, BusinessSettings, Category, Product, ProductImageAsset
from app.schemas.admin import (
    CategoryAdminResponse,
    CategoryCreate,
    CategoryUpdate,
    ProductAdminResponse,
    ProductCreate,
    ProductImageStatusSummary,
    ProductUpdate,
)
from app.schemas.pagination import (
    DEFAULT_PAGE_SIZE,
    PaginatedResponse,
    compute_total_pages,
    validate_page_size,
)
from app.services.image_backup import (
    attach_asset_to_product,
    get_warning_level,
    refresh_cloudinary_status,
    upload_product_image_dual,
)
from app.services.storage import MAX_IMAGE_SIZE_BYTES, StorageNotConfiguredError, get_storage_provider

router = APIRouter(prefix="/admin", tags=["admin-catalog"])

READ_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN, AdminRole.MANAGER)
WRITE_ROLES = require_roles(AdminRole.SUPER_ADMIN, AdminRole.ADMIN)


def _validate_image_if_present(image_url: str | None) -> str | None:
    if image_url is None:
        return None
    try:
        return get_storage_provider().validate_url(image_url)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


def _attach_image_assets_to_responses(
    db: Session, products: list[Product]
) -> list[ProductAdminResponse]:
    if not products:
        return []
    ids = [p.id for p in products]
    assets = db.scalars(
        select(ProductImageAsset).where(
            ProductImageAsset.product_id.in_(ids),
            ProductImageAsset.is_current.is_(True),
        )
    ).all()
    asset_map = {a.product_id: a for a in assets if a.product_id is not None}

    result: list[ProductAdminResponse] = []
    for prod in products:
        resp = ProductAdminResponse.model_validate(prod)
        asset = asset_map.get(prod.id)
        if asset is not None:
            resp.image_asset = ProductImageStatusSummary.model_validate(asset)
        result.append(resp)
    return result


# --- Categories ---

@router.get("/categories", response_model=list[CategoryAdminResponse] | PaginatedResponse[CategoryAdminResponse])
def admin_list_categories(
    paginated: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE),
    search: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    sort: Literal["display_order", "name_asc", "newest"] = Query(default="display_order"),
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> list[CategoryAdminResponse] | PaginatedResponse[CategoryAdminResponse]:
    filters = []
    if is_active is not None:
        filters.append(Category.is_active.is_(is_active))
    if search and search.strip():
        q = f"%{search.strip()}%"
        filters.append(or_(Category.name.ilike(q), Category.slug.ilike(q)))

    order_clauses = {
        "display_order": (Category.display_order.asc(), Category.id.asc()),
        "name_asc": (Category.name.asc(), Category.id.asc()),
        "newest": (Category.created_at.desc(), Category.id.desc()),
    }[sort]

    stmt = select(Category).where(*filters).order_by(*order_clauses)
    if not paginated:
        rows = db.scalars(stmt).all()
        return [CategoryAdminResponse.model_validate(r) for r in rows]

    valid_size = validate_page_size(page_size)
    total = int(db.scalar(select(func.count(Category.id)).where(*filters)) or 0)
    rows = db.scalars(stmt.offset((page - 1) * valid_size).limit(valid_size)).all()
    return PaginatedResponse[CategoryAdminResponse](
        items=[CategoryAdminResponse.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=valid_size,
        total_pages=compute_total_pages(total, valid_size),
    )


@router.post("/categories", response_model=CategoryAdminResponse, status_code=status.HTTP_201_CREATED)
def admin_create_category(
    payload: CategoryCreate,
    _: AdminUser = Depends(WRITE_ROLES),
    db: Session = Depends(get_db),
) -> CategoryAdminResponse:
    data = payload.model_dump()
    data["image_url"] = _validate_image_if_present(data.get("image_url"))
    cat = Category(**data)
    db.add(cat)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Category slug already exists.") from exc
    db.refresh(cat)
    return CategoryAdminResponse.model_validate(cat)


@router.patch("/categories/{category_id}", response_model=CategoryAdminResponse)
def admin_update_category(
    category_id: int,
    payload: CategoryUpdate,
    _: AdminUser = Depends(WRITE_ROLES),
    db: Session = Depends(get_db),
) -> CategoryAdminResponse:
    cat = db.get(Category, category_id)
    if cat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")
    updates = payload.model_dump(exclude_unset=True)
    if "image_url" in updates:
        updates["image_url"] = _validate_image_if_present(updates["image_url"])
    for key, val in updates.items():
        setattr(cat, key, val)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Category slug already exists.") from exc
    db.refresh(cat)
    return CategoryAdminResponse.model_validate(cat)


@router.delete("/categories/{category_id}", response_model=CategoryAdminResponse)
def admin_soft_delete_category(
    category_id: int,
    _: AdminUser = Depends(WRITE_ROLES),
    db: Session = Depends(get_db),
) -> CategoryAdminResponse:
    """Soft-delete a category by marking it inactive."""
    cat = db.get(Category, category_id)
    if cat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")
    cat.is_active = False
    db.commit()
    db.refresh(cat)
    return CategoryAdminResponse.model_validate(cat)


# --- Products ---

@router.get("/products", response_model=list[ProductAdminResponse] | PaginatedResponse[ProductAdminResponse])
def admin_list_products(
    paginated: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE),
    category_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    is_available: bool | None = Query(default=None),
    sort: Literal["display_order", "price_asc", "price_desc", "name_asc", "newest"] = Query(
        default="display_order"
    ),
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> list[ProductAdminResponse] | PaginatedResponse[ProductAdminResponse]:
    filters = []
    if category_id is not None:
        filters.append(Product.category_id == category_id)
    if is_active is not None:
        filters.append(Product.is_active.is_(is_active))
    if is_available is not None:
        filters.append(Product.is_available.is_(is_available))
    if search and search.strip():
        q = f"%{search.strip()}%"
        filters.append(or_(Product.name.ilike(q), Product.slug.ilike(q)))

    order_clauses = {
        "display_order": (Product.category_id.asc(), Product.display_order.asc(), Product.id.asc()),
        "price_asc": (Product.price.asc(), Product.id.asc()),
        "price_desc": (Product.price.desc(), Product.id.asc()),
        "name_asc": (Product.name.asc(), Product.id.asc()),
        "newest": (Product.created_at.desc(), Product.id.desc()),
    }[sort]

    stmt = select(Product).where(*filters).order_by(*order_clauses)
    if not paginated:
        rows = db.scalars(stmt).all()
        return _attach_image_assets_to_responses(db, rows)

    valid_size = validate_page_size(page_size)
    total = int(db.scalar(select(func.count(Product.id)).where(*filters)) or 0)
    rows = db.scalars(stmt.offset((page - 1) * valid_size).limit(valid_size)).all()
    return PaginatedResponse[ProductAdminResponse](
        items=_attach_image_assets_to_responses(db, rows),
        total=total,
        page=page,
        page_size=valid_size,
        total_pages=compute_total_pages(total, valid_size),
    )


def _validate_product_category(db: Session, category_id: int) -> None:
    if db.get(Category, category_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")


@router.post("/products", response_model=ProductAdminResponse, status_code=status.HTTP_201_CREATED)
def admin_create_product(
    payload: ProductCreate,
    _: AdminUser = Depends(WRITE_ROLES),
    db: Session = Depends(get_db),
) -> ProductAdminResponse:
    _validate_product_category(db, payload.category_id)
    data = payload.model_dump()
    data["image_url"] = _validate_image_if_present(data.get("image_url"))
    prod = Product(**data)
    db.add(prod)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Product slug already exists.") from exc
    db.refresh(prod)
    if prod.image_url:
        attach_asset_to_product(
            db, product=prod, new_image_url=prod.image_url, previous_image_url=None
        )
    return _attach_image_assets_to_responses(db, [prod])[0]


@router.patch("/products/{product_id}", response_model=ProductAdminResponse)
def admin_update_product(
    product_id: int,
    payload: ProductUpdate,
    _: AdminUser = Depends(WRITE_ROLES),
    db: Session = Depends(get_db),
) -> ProductAdminResponse:
    prod = db.get(Product, product_id)
    if prod is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    previous_image_url = prod.image_url
    updates = payload.model_dump(exclude_unset=True)
    if "category_id" in updates:
        _validate_product_category(db, updates["category_id"])
    if "image_url" in updates:
        updates["image_url"] = _validate_image_if_present(updates["image_url"])
    for key, val in updates.items():
        setattr(prod, key, val)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Product slug already exists.") from exc
    db.refresh(prod)
    if "image_url" in updates:
        attach_asset_to_product(
            db,
            product=prod,
            new_image_url=prod.image_url,
            previous_image_url=previous_image_url,
        )
    return _attach_image_assets_to_responses(db, [prod])[0]


@router.delete("/products/{product_id}", response_model=ProductAdminResponse)
def admin_soft_delete_product(
    product_id: int,
    _: AdminUser = Depends(WRITE_ROLES),
    db: Session = Depends(get_db),
) -> ProductAdminResponse:
    """Soft-delete a product by marking it inactive."""
    prod = db.get(Product, product_id)
    if prod is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    prod.is_active = False
    db.commit()
    db.refresh(prod)
    return _attach_image_assets_to_responses(db, [prod])[0]


# --- Dual-Provider Product Image Upload & Status ---

@router.get("/uploads/config")
def admin_get_upload_config(
    _: AdminUser = Depends(READ_ROLES),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    biz = db.scalar(select(BusinessSettings).order_by(BusinessSettings.id.asc()).limit(1))
    enabled = bool(biz.product_image_upload_enabled) if biz is not None else True
    cloud_row, warn_level = refresh_cloudinary_status(db)
    return {
        "product_image_upload_enabled": enabled,
        "cloudinary_healthy": cloud_row.is_healthy,
        "cloudinary_usage_percent": cloud_row.usage_percent,
        "warning_level": get_warning_level(cloud_row.usage_percent, cloud_row.is_healthy),
    }


@router.post("/uploads/product-image", status_code=status.HTTP_201_CREATED)
async def admin_upload_product_image(
    file: UploadFile = File(...),
    product_id: int | None = Form(default=None),
    _: AdminUser = Depends(WRITE_ROLES),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Validate, convert to WebP, upload to Cloudinary, and queue/verify GitHub LFS backup."""
    biz = db.scalar(select(BusinessSettings).order_by(BusinessSettings.id.asc()).limit(1))
    if biz is not None and not biz.product_image_upload_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Product image upload is currently disabled by Super Admin.",
        )

    data = await file.read(MAX_IMAGE_SIZE_BYTES + 1)
    if len(data) > MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Image size must not exceed {MAX_IMAGE_SIZE_BYTES // (1024 * 1024)} MB.",
        )

    try:
        asset = upload_product_image_dual(
            db,
            filename=file.filename or "upload.jpg",
            content_type=file.content_type or "",
            raw_bytes=data,
            product_id=product_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except StorageNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    from app.services.image_backup import get_effective_image_url

    active_url = get_effective_image_url(
        asset, cloudinary_healthy=(asset.cloudinary_status == "ACTIVE")
    )
    return {
        "image_url": active_url,
        "image_uuid": asset.image_uuid,
        "image_checksum": asset.image_checksum,
        "active_image_provider": asset.active_image_provider,
        "cloudinary_status": asset.cloudinary_status,
        "backup_status": asset.backup_status,
        "cloudinary_url": asset.cloudinary_url,
        "github_backup_url": asset.github_backup_url,
    }
