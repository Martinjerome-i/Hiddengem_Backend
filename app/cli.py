"""Idempotent menu seed and secure super-admin bootstrap CLI."""

import argparse
import os
import re
import sys
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import hash_password
from app.db.session import SessionLocal
from app.models import (
    AdminRole,
    AdminUser,
    BusinessSettings,
    Category,
    DeliverySettings,
    Product,
)


def slugify(text: str) -> str:
    """Convert display name to URL-safe lowercase slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned


# Verified verbatim from MENU_CONTENT_AUDIT.md (11 categories, 46 items)
VERIFIED_MENU: list[dict] = [
    {
        "name": "Snacks",
        "slug": "snacks",
        "display_order": 1,
        "image_url": "/wp-content/themes/emg-topas/assets/img/menu/menu-snacks.png",
        "items": [
            ("French Fries", Decimal("60.00")),
            ("Peri Peri French Fries", Decimal("70.00")),
            ("Veg Nuggets", Decimal("70.00")),
            ("Chicken Popcorn", Decimal("80.00")),
        ],
    },
    {
        "name": "Pasta",
        "slug": "pasta",
        "display_order": 2,
        "image_url": None,
        "items": [
            ("Cheese Macaroon", Decimal("100.00")),
            ("Cheese Tomato", Decimal("100.00")),
            ("Extra Cheese", Decimal("20.00")),
        ],
    },
    {
        "name": "Buns",
        "slug": "buns",
        "display_order": 3,
        "image_url": "/wp-content/themes/emg-topas/assets/img/menu/menu-buns.png",
        "items": [
            ("Butter Bun", Decimal("50.00")),
            ("Jam Bun", Decimal("50.00")),
            ("Paal Kova Bun", Decimal("60.00")),
            ("Nutella Bun", Decimal("60.00")),
        ],
    },
    {
        "name": "Sandwich",
        "slug": "sandwich",
        "display_order": 4,
        "image_url": "/wp-content/themes/emg-topas/assets/img/menu/menu-sandwich.png",
        "items": [
            ("Veg Sandwich", Decimal("100.00")),
            ("Cheesy Veg Sandwich", Decimal("120.00")),
            ("Chicken Sandwich", Decimal("150.00")),
            ("Cheesy Chicken Sandwich", Decimal("170.00")),
            ("Chilli Cheese Sandwich", Decimal("100.00")),
            ("Choco Banana Sandwich", Decimal("110.00")),
        ],
    },
    {
        "name": "Milkshakes",
        "slug": "milkshakes",
        "display_order": 5,
        "image_url": "/wp-content/themes/emg-topas/assets/img/menu/menu-milkshake.png",
        "items": [
            ("Rosemilk", Decimal("60.00")),
            ("Vanilla", Decimal("70.00")),
            ("Chocolate", Decimal("100.00")),
            ("Oreo", Decimal("90.00")),
            ("Cold Coffee", Decimal("90.00")),
            ("Milo", Decimal("100.00")),
            ("Boost", Decimal("100.00")),
            ("Brownie", Decimal("130.00")),
            ("Strawberry Fruitshake", Decimal("150.00")),
            ("Biscoff Milkshake", Decimal("130.00")),
        ],
    },
    {
        "name": "Momos (Steam / Fried)",
        "slug": "momos",
        "display_order": 6,
        "image_url": "/wp-content/themes/emg-topas/assets/img/menu/menu-momos.png",
        "items": [
            ("Veg", Decimal("110.00")),
            ("Paneer", Decimal("110.00")),
            ("Chicken", Decimal("110.00")),
            ("Mushroom", Decimal("110.00")),
        ],
    },
    {
        "name": "Soda",
        "slug": "soda",
        "display_order": 7,
        "image_url": "/wp-content/themes/emg-topas/assets/img/menu/menu-soda.png",
        "items": [
            ("Lemon Soda (Sweet/Salt)", Decimal("50.00")),
            ("Masala Soda", Decimal("60.00")),
            ("Pineapple Mojito", Decimal("60.00")),
            ("Blueberry Mojito", Decimal("70.00")),
            ("Mint Mojito", Decimal("70.00")),
            ("Coca Cola", Decimal("10.00")),
        ],
    },
    {
        "name": "Loaded Fries",
        "slug": "loaded-fries",
        "display_order": 8,
        "image_url": "/wp-content/themes/emg-topas/assets/img/menu/menu-loaded-fries.png",
        "items": [
            ("Veg", Decimal("120.00")),
            ("Chicken", Decimal("150.00")),
        ],
    },
    {
        "name": "Brownie",
        "slug": "brownie",
        "display_order": 9,
        "image_url": "/wp-content/themes/emg-topas/assets/img/menu/menu-brownie.png",
        "items": [
            ("Plain Brownie", Decimal("70.00")),
            ("Brownie with Icecream", Decimal("130.00")),
            ("Sizzling Brownie", Decimal("200.00")),
        ],
    },
    {
        "name": "Hot Beverages",
        "slug": "hot-beverages",
        "display_order": 10,
        "image_url": "/wp-content/themes/emg-topas/assets/img/menu/menu-hot-beverages.png",
        "items": [
            ("Hot Chocolate", Decimal("100.00")),
            ("Hot Badam Milk", Decimal("40.00")),
        ],
    },
    {
        "name": "Bun Pizza",
        "slug": "bun-pizza",
        "display_order": 11,
        "image_url": "/wp-content/themes/emg-topas/assets/img/menu/menu-bun-pizza.png",
        "items": [
            ("Veg", Decimal("100.00")),
            ("Non-Veg (Chicken)", Decimal("120.00")),
        ],
    },
]


def seed_database(db: Session) -> dict[str, int]:
    """Idempotently seed categories, products, and default settings.

    Existing records are preserved without overwriting admin-edited prices or availability.
    """
    categories_created = 0
    products_created = 0

    if db.scalar(select(BusinessSettings.id).limit(1)) is None:
        db.add(
            BusinessSettings(
                shop_name="Hidden Gem Cafe",
                opening_time="11:00",
                closing_time="22:00",
                timezone="Asia/Kolkata",
                currency="INR",
                is_active=True,
            )
        )

    if db.scalar(select(DeliverySettings.id).limit(1)) is None:
        db.add(
            DeliverySettings(
                max_delivery_radius_km=Decimal("3.00"),
                delivery_fee=Decimal("0.00"),
                is_delivery_enabled=True,
                distance_calculation_method="straight_line",
                currency="INR",
            )
        )

    for cat_data in VERIFIED_MENU:
        category = db.scalar(select(Category).where(Category.slug == cat_data["slug"]))
        if category is None:
            category = Category(
                name=cat_data["name"],
                slug=cat_data["slug"],
                image_url=cat_data["image_url"],
                display_order=cat_data["display_order"],
                is_active=True,
            )
            db.add(category)
            db.flush()
            categories_created += 1

        for idx, (item_name, price) in enumerate(cat_data["items"], start=1):
            base_slug = slugify(item_name)
            # Disambiguate items whose names repeat across categories (e.g., Veg, Chicken)
            product_slug = f"{cat_data['slug']}-{base_slug}"
            existing_product = db.scalar(select(Product).where(Product.slug == product_slug))
            if existing_product is None:
                db.add(
                    Product(
                        category_id=category.id,
                        subcategory_id=None,
                        name=item_name,
                        slug=product_slug,
                        price=price,
                        is_available=True,
                        is_active=True,
                        display_order=idx,
                    )
                )
                products_created += 1

    db.commit()
    return {
        "categories_created": categories_created,
        "products_created": products_created,
    }


def create_super_admin(db: Session, name: str, email: str, password: str) -> AdminUser:
    """Create a super_admin user if the email does not already exist."""
    existing = db.scalar(select(AdminUser).where(AdminUser.email == email.lower()))
    if existing is not None:
        raise ValueError(f"Admin user with email '{email}' already exists.")

    user = AdminUser(
        name=name,
        email=email.lower(),
        password_hash=hash_password(password),
        role=AdminRole.SUPER_ADMIN.value,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hidden Gem Cafe Backend CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("seed-menu", help="Idempotently seed 11 categories, 46 products, and settings")

    admin_parser = subparsers.add_parser("create-super-admin", help="Bootstrap initial super_admin user")
    admin_parser.add_argument("--name", required=True)
    admin_parser.add_argument("--email", required=True)
    admin_parser.add_argument("--password", default=os.getenv("ADMIN_BOOTSTRAP_PASSWORD"))

    args = parser.parse_args(argv)
    with SessionLocal() as db:
        if args.command == "seed-menu":
            counts = seed_database(db)
            print(f"Seed complete: {counts}")
            return 0
        if args.command == "create-super-admin":
            if not args.password:
                print("Error: --password or ADMIN_BOOTSTRAP_PASSWORD is required.", file=sys.stderr)
                return 1
            user = create_super_admin(db, args.name, args.email, args.password)
            print(f"Created super_admin id={user.id} email={user.email}")
            return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
