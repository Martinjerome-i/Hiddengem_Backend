"""Tests for Phase 2A server-side pagination, filtering, sorting, and backward compatibility."""

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.cli import seed_database
from app.core.auth import hash_password
from app.models import AdminRole, AdminUser, Category, Product, Subcategory


def test_catalog_endpoints_preserve_list_by_default_and_paginate_when_requested(
    client: TestClient,
    db_session: Session,
    super_admin_headers: dict[str, str],
) -> None:
    seed_database(db_session)

    # Backward compatibility: default responses remain plain JSON lists
    cats_raw = client.get("/api/v1/admin/categories", headers=super_admin_headers)
    assert cats_raw.status_code == 200
    assert isinstance(cats_raw.json(), list)
    assert len(cats_raw.json()) == 11

    prods_raw = client.get("/api/v1/admin/products", headers=super_admin_headers)
    assert prods_raw.status_code == 200
    assert isinstance(prods_raw.json(), list)
    assert len(prods_raw.json()) == 46

    users_raw = client.get("/api/v1/admin/users", headers=super_admin_headers)
    assert users_raw.status_code == 200
    assert isinstance(users_raw.json(), list)

    # Products paginated=true: default page_size=20 across 46 seeded items -> 3 pages
    p1 = client.get("/api/v1/admin/products?paginated=true", headers=super_admin_headers)
    assert p1.status_code == 200
    b1 = p1.json()
    assert b1["total"] == 46
    assert b1["page"] == 1
    assert b1["page_size"] == 20
    assert b1["total_pages"] == 3
    assert len(b1["items"]) == 20

    p3 = client.get("/api/v1/admin/products?paginated=true&page=3&page_size=20", headers=super_admin_headers)
    assert p3.status_code == 200
    assert len(p3.json()["items"]) == 6

    # Out-of-range page returns empty items with accurate totals
    p4 = client.get("/api/v1/admin/products?paginated=true&page=4&page_size=20", headers=super_admin_headers)
    assert p4.status_code == 200
    assert p4.json()["items"] == []
    assert p4.json()["total"] == 46

    # Invalid page_size rejected with 422
    bad_size = client.get("/api/v1/admin/products?paginated=true&page_size=15", headers=super_admin_headers)
    assert bad_size.status_code == 422

    # Search, filter, and price_desc sort
    filtered = client.get(
        "/api/v1/admin/products?paginated=true&page_size=10&search=fries&sort=price_desc",
        headers=super_admin_headers,
    )
    assert filtered.status_code == 200
    f_items = filtered.json()["items"]
    assert len(f_items) >= 2
    prices = [Decimal(i["price"]) for i in f_items]
    assert prices == sorted(prices, reverse=True)

    # Empty search returns total=0, total_pages=0
    empty = client.get(
        "/api/v1/admin/products?paginated=true&search=nonexistent-item-xyz",
        headers=super_admin_headers,
    )
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "total": 0, "page": 1, "page_size": 20, "total_pages": 0}


def test_categories_subcategories_and_users_pagination(
    client: TestClient,
    db_session: Session,
    super_admin_headers: dict[str, str],
) -> None:
    seed_database(db_session)

    # Categories paginated (11 total -> 2 pages at page_size=10)
    c1 = client.get("/api/v1/admin/categories?paginated=true&page=1&page_size=10", headers=super_admin_headers)
    c2 = client.get("/api/v1/admin/categories?paginated=true&page=2&page_size=10", headers=super_admin_headers)
    assert c1.status_code == 200 and c2.status_code == 200
    assert c1.json()["total"] == 11
    assert c1.json()["total_pages"] == 2
    assert len(c1.json()["items"]) == 10
    assert len(c2.json()["items"]) == 1

    # Subcategories paginated + category filter
    cat = db_session.query(Category).first()
    assert cat is not None
    db_session.add_all(
        [
            Subcategory(category_id=cat.id, name="Sub A", slug="sub-a", display_order=1, is_active=True),
            Subcategory(category_id=cat.id, name="Sub B", slug="sub-b", display_order=2, is_active=False),
        ]
    )
    db_session.commit()

    sub_raw = client.get("/api/v1/admin/subcategories", headers=super_admin_headers)
    assert sub_raw.status_code == 200 and isinstance(sub_raw.json(), list)

    sub_pag = client.get(
        f"/api/v1/admin/subcategories?paginated=true&category_id={cat.id}&is_active=true",
        headers=super_admin_headers,
    )
    assert sub_pag.status_code == 200
    assert sub_pag.json()["total"] == 1
    assert sub_pag.json()["items"][0]["slug"] == "sub-a"

    # Admin Users paginated + role filter
    db_session.add(
        AdminUser(
            name="Paginated Manager",
            email="pagmgr@hiddengem.test",
            password_hash=hash_password("ManagerPass123!"),
            role=AdminRole.MANAGER.value,
            is_active=True,
        )
    )
    db_session.commit()

    u_pag = client.get(
        "/api/v1/admin/users?paginated=true&page_size=10&role=manager&search=Paginated",
        headers=super_admin_headers,
    )
    assert u_pag.status_code == 200
    assert u_pag.json()["total"] == 1
    assert u_pag.json()["total_pages"] == 1
    assert u_pag.json()["items"][0]["email"] == "pagmgr@hiddengem.test"


def test_customers_and_audit_logs_pagination_filters_and_sorting(
    client: TestClient,
    db_session: Session,
    super_admin_headers: dict[str, str],
) -> None:
    seed_database(db_session)
    fries = db_session.query(Product).filter(Product.slug == "snacks-french-fries").one()

    for idx, (name, phone, qty) in enumerate(
        [("Zara", "+919800000001", 1), ("Arjun", "+919800000002", 3)], start=1
    ):
        r = client.post(
            "/api/v1/orders",
            json={
                "customer_name": name,
                "customer_phone": phone,
                "delivery_address": f"{idx} Main Rd, Pollachi",
                "latitude": "10.665000",
                "longitude": "77.008200",
                "items": [{"product_id": fries.id, "quantity": qty}],
            },
        )
        assert r.status_code == 201
        order_num = r.json()["order_number"]
        if idx == 2:
            assert (
                client.patch(
                    f"/api/v1/admin/orders/{order_num}/status",
                    headers=super_admin_headers,
                    json={"status": "confirmed", "reason": "Confirmed priority"},
                ).status_code
                == 200
            )

    # Customers: total_pages, highest_spent sort, invalid page_size
    cust = client.get(
        "/api/v1/admin/customers?page=1&page_size=10&sort=highest_spent",
        headers=super_admin_headers,
    )
    assert cust.status_code == 200
    cb = cust.json()
    assert cb["total"] == 2
    assert cb["total_pages"] == 1
    assert cb["items"][0]["name"] == "Arjun"
    assert client.get("/api/v1/admin/customers?page_size=25", headers=super_admin_headers).status_code == 422

    # Audit logs: total_pages, new_status filter, search, invalid page_size
    logs = client.get(
        "/api/v1/admin/audit-logs?page=1&page_size=10&new_status=confirmed&search=priority",
        headers=super_admin_headers,
    )
    assert logs.status_code == 200
    lb = logs.json()
    assert lb["total"] == 1
    assert lb["total_pages"] == 1
    assert lb["items"][0]["new_status"] == "confirmed"
    assert client.get("/api/v1/admin/audit-logs?page_size=25", headers=super_admin_headers).status_code == 422
