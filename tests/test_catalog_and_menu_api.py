"""Tests for Admin CRUD and Public Menu APIs."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.cli import seed_database


def test_category_subcategory_product_crud_and_soft_delete(
    client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    # Create category
    c_resp = client.post(
        "/api/v1/admin/categories",
        headers=admin_headers,
        json={"name": "Specials", "slug": "specials", "display_order": 1, "is_active": True},
    )
    assert c_resp.status_code == 201
    cat_id = c_resp.json()["id"]

    # Create subcategory
    s_resp = client.post(
        "/api/v1/admin/subcategories",
        headers=admin_headers,
        json={"category_id": cat_id, "name": "Seasonal", "slug": "seasonal", "display_order": 1},
    )
    assert s_resp.status_code == 201
    sub_id = s_resp.json()["id"]

    # Negative price rejected by Pydantic validation
    bad_p = client.post(
        "/api/v1/admin/products",
        headers=admin_headers,
        json={
            "category_id": cat_id,
            "subcategory_id": sub_id,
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
            "subcategory_id": sub_id,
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

    # Public menu includes both active products and distinguishes availability
    menu = client.get("/api/v1/menu").json()
    assert len(menu["categories"]) == 1
    prods = menu["categories"][0]["products"]
    assert len(prods) == 2
    assert {p["slug"]: p["is_available"] for p in prods} == {
        "mango-scoop": True,
        "sold-out-scoop": False,
    }

    # Soft delete sold-out product -> hidden from public menu
    del_p = client.delete(f"/api/v1/admin/products/{p2.json()['id']}", headers=admin_headers)
    assert del_p.status_code == 200
    assert del_p.json()["is_active"] is False
    assert client.get("/api/v1/products/sold-out-scoop").status_code == 404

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
