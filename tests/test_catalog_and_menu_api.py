"""Tests for Admin CRUD, Menu Availability Policy, Image Upload, and Public Menu APIs."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.v1 import admin_catalog as admin_catalog_mod
from app.cli import seed_database
from app.models import BusinessSettings
from app.services import storage as storage_mod


def test_category_product_crud_menu_policy_and_soft_delete(
    client: TestClient,
    admin_headers: dict[str, str],
    db_session: Session,
) -> None:
    seed_database(db_session)

    # Subcategory endpoints are completely removed
    assert client.get("/api/v1/admin/subcategories", headers=admin_headers).status_code == 404

    # Create category
    c_resp = client.post(
        "/api/v1/admin/categories",
        headers=admin_headers,
        json={"name": "Specials", "slug": "specials", "display_order": 99, "is_active": True},
    )
    assert c_resp.status_code == 201
    cat_id = c_resp.json()["id"]

    # Negative price rejected by Pydantic validation
    bad_p = client.post(
        "/api/v1/admin/products",
        headers=admin_headers,
        json={
            "category_id": cat_id,
            "name": "Bad Price",
            "slug": "bad-price",
            "price": "-10.00",
        },
    )
    assert bad_p.status_code == 422

    # Create available product and unavailable product
    p1 = client.post(
        "/api/v1/admin/products",
        headers=admin_headers,
        json={
            "category_id": cat_id,
            "name": "Mango Scoop",
            "slug": "mango-scoop",
            "price": "95.50",
            "is_available": True,
            "is_active": True,
        },
    )
    assert p1.status_code == 201
    assert p1.json()["price"] == "95.50"

    p2 = client.post(
        "/api/v1/admin/products",
        headers=admin_headers,
        json={
            "category_id": cat_id,
            "name": "Sold Out Scoop",
            "slug": "sold-out-scoop",
            "price": "110.00",
            "is_available": False,
            "is_active": True,
        },
    )
    assert p2.status_code == 201
    p2_id = p2.json()["id"]

    # Default Mode B (available_only): hides active+unavailable product
    menu_b = client.get("/api/v1/menu").json()
    assert menu_b["menu_availability_policy"] == "available_only"
    specials_b = next(c for c in menu_b["categories"] if c["slug"] == "specials")
    assert [p["slug"] for p in specials_b["products"]] == ["mango-scoop"]

    # Switch Business Settings to Mode A (all_active): shows active+unavailable product with is_available=False
    upd_biz = client.patch(
        "/api/v1/admin/settings/business",
        headers=admin_headers,
        json={"menu_availability_policy": "all_active"},
    )
    assert upd_biz.status_code == 200
    assert upd_biz.json()["menu_availability_policy"] == "all_active"

    menu_a = client.get("/api/v1/menu").json()
    assert menu_a["menu_availability_policy"] == "all_active"
    specials_a = next(c for c in menu_a["categories"] if c["slug"] == "specials")
    assert {p["slug"]: p["is_available"] for p in specials_a["products"]} == {
        "mango-scoop": True,
        "sold-out-scoop": False,
    }

    # Inline partial PATCH toggles work independently
    t1 = client.patch(
        f"/api/v1/admin/products/{p2_id}",
        headers=admin_headers,
        json={"is_available": True},
    )
    assert t1.status_code == 200
    assert t1.json()["is_available"] is True
    assert t1.json()["is_active"] is True

    t2 = client.patch(
        f"/api/v1/admin/products/{p2_id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert t2.status_code == 200
    assert t2.json()["is_active"] is False
    assert t2.json()["is_available"] is True

    # Soft delete category -> hidden from public categories
    del_c = client.delete(f"/api/v1/admin/categories/{cat_id}", headers=admin_headers)
    assert del_c.status_code == 200
    assert del_c.json()["is_active"] is False
    assert client.get("/api/v1/categories/specials").status_code == 404


def test_public_menu_with_seeded_data(client: TestClient, db_session: Session) -> None:
    seed_database(db_session)

    menu_resp = client.get("/api/v1/menu")
    assert menu_resp.status_code == 200
    menu = menu_resp.json()
    assert len(menu["categories"]) == 11
    total_items = sum(len(cat["products"]) for cat in menu["categories"])
    assert total_items == 46

    cat_resp = client.get("/api/v1/categories/snacks/products")
    assert cat_resp.status_code == 200
    assert cat_resp.json()["total"] == 4

    prod_resp = client.get("/api/v1/products/snacks-french-fries")
    assert prod_resp.status_code == 200
    assert prod_resp.json()["price"] == "60.00"


def test_product_image_upload_validation_and_provider(
    client: TestClient,
    admin_headers: dict[str, str],
    monkeypatch,
) -> None:
    import io
    from PIL import Image
    from app.services import image_backup as backup_svc

    # 1. Invalid MIME / non-image file rejected with 422
    bad = client.post(
        "/api/v1/admin/uploads/product-image",
        headers=admin_headers,
        files={"file": ("bad.txt", b"not-an-image", "text/plain")},
    )
    assert bad.status_code == 422

    # 2. Valid PNG without object storage configured returns 503 (never writes to ephemeral disk)
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=(178, 18, 54)).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    monkeypatch.setattr(
        backup_svc,
        "get_cloudinary_client",
        lambda: storage_mod.CloudinaryClient("", "", ""),
    )
    monkeypatch.setattr(
        backup_svc,
        "get_github_lfs_client",
        lambda: storage_mod.GitHubLfsClient("", ""),
    )
    unconfigured = client.post(
        "/api/v1/admin/uploads/product-image",
        headers=admin_headers,
        files={"file": ("cake.png", png_bytes, "image/png")},
    )
    assert unconfigured.status_code == 503

    # 3. Configured persistent storage returns 201 and secure CDN URL
    class FakeCloud:
        is_configured = True

        def fetch_usage(self) -> storage_mod.CloudinaryUsageSnapshot:
            return storage_mod.CloudinaryUsageSnapshot(10.0, 100, 100, 1, 1.0, 25.0)

        def upload_webp(self, webp_bytes: bytes, image_uuid: str) -> storage_mod.ImageMetadata:
            return storage_mod.ImageMetadata(
                url=f"https://res.cloudinary.com/demo-cloud/image/upload/v1/hiddengem/products/{image_uuid}.webp",
                content_type="image/webp",
                size_bytes=len(webp_bytes),
                public_id=f"hiddengem/products/{image_uuid}",
            )

    monkeypatch.setattr(backup_svc, "get_cloudinary_client", lambda: FakeCloud())
    ok = client.post(
        "/api/v1/admin/uploads/product-image",
        headers=admin_headers,
        files={"file": ("cake.png", png_bytes, "image/png")},
    )
    assert ok.status_code == 201
    assert ok.json()["image_url"].startswith("https://res.cloudinary.com/demo-cloud/")
