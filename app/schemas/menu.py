"""Pydantic v2 schemas for public menu, categories, subcategories, and products."""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class PublicSubcategorySchema(BaseModel):
    """Public subcategory representation."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    description: str | None = None
    image_url: str | None = None
    display_order: int


class PublicCategoryBriefSchema(BaseModel):
    """Minimal category info nested on public product responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str


class PublicProductSchema(BaseModel):
    """Public product representation distinguishing availability from visibility."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    description: str | None = None
    price: Decimal
    currency: str = "INR"
    image_url: str | None = None
    is_available: bool
    display_order: int
    category: PublicCategoryBriefSchema
    subcategory: PublicSubcategorySchema | None = None


class PublicCategorySchema(BaseModel):
    """Public category summary."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    description: str | None = None
    image_url: str | None = None
    display_order: int


class PublicCategoryDetailSchema(PublicCategorySchema):
    """Public category with nested active subcategories and active products."""

    subcategories: list[PublicSubcategorySchema] = []
    products: list[PublicProductSchema] = []


class PublicMenuResponse(BaseModel):
    """Complete public menu payload."""

    currency: str = "INR"
    categories: list[PublicCategoryDetailSchema]


class PaginatedProductsResponse(BaseModel):
    """Paginated public products response."""

    total: int
    limit: int
    offset: int
    items: list[PublicProductSchema]
