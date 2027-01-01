"""Integration and failure-scenario tests for Phase 6B Dual Image Management & /dnone."""

import io
from PIL import Image
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cli import seed_database
from app.models import BusinessSettings, ImageBackupJob, Product, ProductImageAsset, StorageProviderStatus
from app.services import image_backup as backup_svc
from app.services.storage import CloudinaryUsageSnapshot, ImageMetadata, detect_image_signature


def _make_sample_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=(178, 18, 54)).save(buf, format="PNG")
    return buf.getvalue()


def test_dnone_authorization_and_feature_toggle_preserves_images(
    client: TestClient,
    db_session: Session,
    super_admin_headers: dict[str, str],
    admin_headers: dict[str, str],
    manager_headers: dict[str, str],
) -> None:
    seed_database(db_session)

    # Unauthenticated -> 401
    assert client.get("/api/v1/admin/dnone/settings").status_code == 401

    # Normal admin and manager -> 403
    assert client.get("/api/v1/admin/dnone/settings", headers=admin_headers).status_code == 403
    assert client.get("/api/v1/admin/dnone/settings", headers=manager_headers).status_code == 403
    assert (
        client.patch(
            "/api/v1/admin/dnone/settings",
            headers=admin_headers,
            json={"product_image_upload_enabled": False},
        ).status_code
        == 403
    )

    # Super Admin -> 200, default ON
    r = client.get("/api/v1/admin/dnone/settings", headers=super_admin_headers)
    assert r.status_code == 200
    assert r.json()["product_image_upload_enabled"] is True

    # Attach an existing image URL to a product
    prod = db_session.scalar(select(Product).limit(1))
    assert prod is not None
    prod.image_url = "/wp-content/themes/emg-topas/assets/img/menu/menu-snacks.png"
    db_session.commit()

    # Turn OFF via /dnone
    off = client.patch(
        "/api/v1/admin/dnone/settings",
        headers=super_admin_headers,
        json={"product_image_upload_enabled": False},
    )
    assert off.status_code == 200
    assert off.json()["product_image_upload_enabled"] is False

    # Upload endpoint blocked with 403 when OFF
    up_blocked = client.post(
        "/api/v1/admin/uploads/product-image",
        headers=super_admin_headers,
        files={"file": ("item.png", _make_sample_png_bytes(), "image/png")},
    )
    assert up_blocked.status_code == 403

    # Existing product image in DB is preserved, while public menu omits it
    db_session.refresh(prod)
    assert prod.image_url == "/wp-content/themes/emg-topas/assets/img/menu/menu-snacks.png"
    menu_off = client.get("/api/v1/menu").json()
    assert menu_off["product_image_upload_enabled"] is False
    all_public_imgs = [p["image_url"] for c in menu_off["categories"] for p in c["products"]]
    assert all(img is None for img in all_public_imgs)

    # Turn ON again -> public menu returns product image
    on = client.patch(
        "/api/v1/admin/dnone/settings",
        headers=super_admin_headers,
        json={"product_image_upload_enabled": True},
    )
    assert on.status_code == 200 and on.json()["product_image_upload_enabled"] is True
    menu_on = client.get("/api/v1/menu").json()
    assert menu_on["product_image_upload_enabled"] is True
    assert any(
        p["image_url"] == "/wp-content/themes/emg-topas/assets/img/menu/menu-snacks.png"
        for c in menu_on["categories"]
        for p in c["products"]
    )


def test_dual_upload_fallback_retry_and_quota_thresholds(
    client: TestClient,
    db_session: Session,
    super_admin_headers: dict[str, str],
    monkeypatch,
) -> None:
    seed_database(db_session)
    png_bytes = _make_sample_png_bytes()

    class FakeCloudOk:
        is_configured = True

        def fetch_usage(self) -> CloudinaryUsageSnapshot:
            return CloudinaryUsageSnapshot(15.0, 1024, 2048, 10, 1.5, 25.0)

        def upload_webp(self, webp_bytes: bytes, image_uuid: str) -> ImageMetadata:
            assert detect_image_signature(webp_bytes) == "image/webp"
            return ImageMetadata(
                url=f"https://res.cloudinary.com/demo/image/upload/v1/hiddengem/products/{image_uuid}.webp",
                content_type="image/webp",
                size_bytes=len(webp_bytes),
                public_id=f"hiddengem/products/{image_uuid}",
            )

        def delete_asset(self, public_id: str) -> None:
            pass

    class FakeLfsOk:
        is_configured = True

        def upload_and_commit_webp(self, webp_bytes: bytes, asset_path: str, oid: str) -> str:
            assert detect_image_signature(webp_bytes) == "image/webp"
            return f"https://media.githubusercontent.com/media/owner/Hiddengem_Assets/main/{asset_path}"

    monkeypatch.setattr(backup_svc, "get_cloudinary_client", lambda: FakeCloudOk())
    monkeypatch.setattr(backup_svc, "get_github_lfs_client", lambda: FakeLfsOk())

    # 1. Normal dual upload -> Cloudinary primary + Git LFS BACKED_UP
    res = client.post(
        "/api/v1/admin/uploads/product-image",
        headers=super_admin_headers,
        files={"file": ("bun.png", png_bytes, "image/png")},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["active_image_provider"] == "cloudinary"
    assert body["cloudinary_status"] == "ACTIVE"
    assert body["backup_status"] == "BACKED_UP"
    assert body["github_backup_url"].startswith("https://media.githubusercontent.com/")

    # 2. Cloudinary failure + Git LFS success -> automatic fallback to verified GitHub LFS
    class FakeCloudFail(FakeCloudOk):
        def upload_webp(self, webp_bytes: bytes, image_uuid: str) -> ImageMetadata:
            raise RuntimeError("Cloudinary 503")

    monkeypatch.setattr(backup_svc, "get_cloudinary_client", lambda: FakeCloudFail())
    res_fb = client.post(
        "/api/v1/admin/uploads/product-image",
        headers=super_admin_headers,
        files={"file": ("cake.png", png_bytes, "image/png")},
    )
    assert res_fb.status_code == 201
    fb_body = res_fb.json()
    assert fb_body["active_image_provider"] == "github_lfs"
    assert fb_body["cloudinary_status"] == "FAILED"
    assert fb_body["backup_status"] == "BACKED_UP"
    assert fb_body["image_url"] == f"/api/v1/assets/products/{fb_body['image_uuid']}.webp"

    # 3. Cloudinary success + GitHub LFS failure -> Cloudinary stays active, durable job retries & succeeds
    class FakeLfsFailOnce:
        is_configured = True

        def upload_and_commit_webp(self, webp_bytes: bytes, asset_path: str, oid: str) -> str:
            raise RuntimeError("GitHub LFS transient 502")

    monkeypatch.setattr(backup_svc, "get_cloudinary_client", lambda: FakeCloudOk())
    monkeypatch.setattr(backup_svc, "get_github_lfs_client", lambda: FakeLfsFailOnce())
    # Reset cached status so FakeCloudOk healthy is used
    st = db_session.scalar(select(StorageProviderStatus).where(StorageProviderStatus.provider == "cloudinary"))
    if st:
        st.is_healthy = True
        st.usage_percent = 15.0
        db_session.commit()

    res_pend = client.post(
        "/api/v1/admin/uploads/product-image",
        headers=super_admin_headers,
        files={"file": ("fries.png", png_bytes, "image/png")},
    )
    assert res_pend.status_code == 201
    pend_body = res_pend.json()
    assert pend_body["active_image_provider"] == "cloudinary"
    assert pend_body["backup_status"] == "PENDING"

    # Simulate durable retry succeeding
    job = db_session.scalar(
        select(ImageBackupJob).where(ImageBackupJob.status == "PENDING").order_by(ImageBackupJob.id.desc())
    )
    assert job is not None
    job.next_retry_at = None
    db_session.commit()

    class FakeHttpResp:
        status_code = 200
        content = b""

    buf = io.BytesIO()
    Image.new("RGB", (16, 16), color=(0, 0, 0)).save(buf, format="WEBP")
    FakeHttpResp.content = buf.getvalue()

    monkeypatch.setattr(backup_svc, "get_github_lfs_client", lambda: FakeLfsOk())
    monkeypatch.setattr(backup_svc.httpx, "Client", lambda **kw: type("C", (), {
        "__enter__": lambda s: s,
        "__exit__": lambda s, *a: None,
        "get": lambda s, u: FakeHttpResp(),
    })())

    processed = backup_svc.process_pending_backup_jobs(db_session, limit=5)
    assert processed == 1
    db_session.refresh(job)
    assert job.status == "SUCCEEDED"
    asset = db_session.get(ProductImageAsset, job.asset_id)
    assert asset is not None and asset.backup_status == "BACKED_UP"

    # 4. Cloudinary >= 95% quota -> stops new Cloudinary uploads and routes to Git LFS
    assert backup_svc.get_warning_level(72.0, True) == "warn_70"
    assert backup_svc.get_warning_level(88.0, True) == "high_85"
    assert backup_svc.get_warning_level(96.0, True) == "cutoff_95"
    assert backup_svc.get_warning_level(100.0, True) == "unhealthy"


def test_fallback_proxy_cache_hit_miss_and_menu_provider_switch(
    client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    import hashlib
    import uuid
    from app.api.v1 import assets as assets_mod

    seed_database(db_session)
    assets_mod.clear_asset_proxy_cache()

    buf = io.BytesIO()
    Image.new("RGB", (16, 16), color=(10, 20, 30)).save(buf, format="WEBP")
    webp_bytes = buf.getvalue()
    checksum = hashlib.sha256(webp_bytes).hexdigest()

    prod = db_session.scalar(select(Product).limit(1))
    assert prod is not None
    asset_uuid = str(uuid.uuid4())
    cloud_url = f"https://res.cloudinary.com/demo/image/upload/v1/hiddengem/products/{asset_uuid}.webp"
    prod.image_url = cloud_url

    asset = ProductImageAsset(
        product_id=prod.id,
        image_uuid=asset_uuid,
        image_checksum=checksum,
        active_image_provider="cloudinary",
        cloudinary_status="ACTIVE",
        cloudinary_url=cloud_url,
        backup_status="BACKED_UP",
        github_backup_url=f"https://media.githubusercontent.com/media/owner/Hiddengem_Assets/main/products/{prod.id}/{asset_uuid}.webp",
        github_asset_path=f"products/{prod.id}/{asset_uuid}.webp",
        is_current=True,
    )
    db_session.add(asset)
    status_row = StorageProviderStatus(provider="cloudinary", is_healthy=True, usage_percent=10.0)
    db_session.add(status_row)
    db_session.commit()

    # Invalid UUID -> 404
    assert client.get("/api/v1/assets/products/not-a-uuid.webp").status_code == 404
    # Unknown UUID -> 404
    assert client.get(f"/api/v1/assets/products/{uuid.uuid4()}.webp").status_code == 404

    # Public menu serves Cloudinary URL while healthy
    menu_healthy = client.get("/api/v1/menu").json()
    matched = [p for c in menu_healthy["categories"] for p in c["products"] if p["id"] == prod.id]
    assert matched and matched[0]["image_url"] == cloud_url

    # Cloudinary becomes unhealthy -> public menu switches to proxy URL
    status_row.is_healthy = False
    db_session.commit()
    menu_fallback = client.get("/api/v1/menu").json()
    matched_fb = [p for c in menu_fallback["categories"] for p in c["products"] if p["id"] == prod.id]
    assert matched_fb and matched_fb[0]["image_url"] == f"/api/v1/assets/products/{asset_uuid}.webp"

    # Proxy serves WebP with MISS then HIT (verifying server-side cache)
    calls = {"count": 0}

    class FakeLfsProxy:
        def download_and_verify_webp(self, path: str, expected: str) -> bytes:
            calls["count"] += 1
            assert expected == checksum
            return webp_bytes

    monkeypatch.setattr(assets_mod, "get_github_lfs_client", lambda: FakeLfsProxy())

    r1 = client.get(f"/api/v1/assets/products/{asset_uuid}.webp")
    assert r1.status_code == 200
    assert r1.headers["content-type"] == "image/webp"
    assert r1.headers["x-image-cache"] == "MISS"
    assert r1.content == webp_bytes
    assert calls["count"] == 1

    r2 = client.get(f"/api/v1/assets/products/{asset_uuid}.webp")
    assert r2.status_code == 200
    assert r2.headers["x-image-cache"] == "HIT"
    assert calls["count"] == 1

    # Cloudinary recovers -> public menu restores primary URL
    status_row.is_healthy = True
    db_session.commit()
    menu_rec = client.get("/api/v1/menu").json()
    matched_rec = [p for c in menu_rec["categories"] for p in c["products"] if p["id"] == prod.id]
    assert matched_rec and matched_rec[0]["image_url"] == cloud_url
