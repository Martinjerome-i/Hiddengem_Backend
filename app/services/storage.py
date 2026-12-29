"""Configurable dual-provider image storage (Cloudinary Primary + GitHub LFS Backup).

Images are never stored as binaries in PostgreSQL or Render's ephemeral local disk.
Supports:
1. Git-hosted repository assets under /wp-content/themes/emg-topas/assets/img/
2. Cloudinary Free Plan primary CDN storage + usage monitoring
3. Dedicated GitHub Assets repository (Hiddengem_Assets) via Git LFS Batch + Contents API
"""

import base64
from dataclasses import dataclass
import hashlib
import io
import time
from typing import Any, Protocol

import httpx
from PIL import Image, ImageOps

from app.core.config import get_settings

ALLOWED_IMAGE_MIME_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})
ALLOWED_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_IMAGE_DIMENSION = 1600


class StorageNotConfiguredError(RuntimeError):
    """Raised when manual image upload is attempted without object storage credentials."""


@dataclass(frozen=True)
class ImageMetadata:
    """Validated image metadata."""

    url: str
    content_type: str | None = None
    size_bytes: int | None = None
    public_id: str | None = None


@dataclass(frozen=True)
class CloudinaryUsageSnapshot:
    """Parsed Cloudinary Free Plan usage metrics."""

    usage_percent: float
    storage_used_bytes: int
    bandwidth_used_bytes: int
    transformations_count: int
    credits_used: float
    credits_limit: float


def detect_image_signature(data: bytes) -> str | None:
    """Verify magic bytes for JPEG, PNG, or WebP (never accepts LFS pointer text)."""
    if len(data) < 12:
        return None
    if data.startswith(b"version https://git-lfs.github.com"):
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def normalize_image_to_webp(data: bytes) -> tuple[bytes, str]:
    """Strip EXIF, bound dimensions, encode as WebP, and return (webp_bytes, sha256_hex)."""
    if detect_image_signature(data) is None:
        raise ValueError("File contents do not match a valid JPG, PNG, or WebP image.")

    try:
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
            img.thumbnail((MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            img.save(out, format="WEBP", quality=85, method=4)
            webp_bytes = out.getvalue()
    except Exception as exc:
        raise ValueError("Corrupted or unreadable image file.") from exc

    checksum = hashlib.sha256(webp_bytes).hexdigest()
    return webp_bytes, checksum


class ImageStorageProvider(Protocol):
    """Protocol for pluggable persistent image storage providers."""

    def validate_url(self, url: str) -> str:
        """Validate an image URL or relative asset path."""
        ...

    def validate_upload_metadata(self, filename: str, content_type: str, size_bytes: int) -> None:
        """Validate image MIME type, extension, and byte size."""
        ...


class ExternalUrlStorageProvider:
    """Validates repository gallery URLs, Cloudinary URLs, and verified GitHub LFS URLs."""

    ALLOWED_REPO_PREFIX = "/wp-content/themes/emg-topas/assets/img/"

    def __init__(
        self,
        cloud_name: str = "",
        api_key: str = "",
        api_secret: str = "",
        upload_folder: str = "hiddengem/products",
        github_owner: str = "",
        github_repo: str = "Hiddengem_Assets",
        github_branch: str = "main",
        assets_public_base_url: str = "",
    ) -> None:
        self.cloud_name = cloud_name.strip()
        self.api_key = api_key.strip()
        self.api_secret = api_secret.strip()
        self.upload_folder = upload_folder.strip() or "hiddengem/products"
        self.github_owner = github_owner.strip()
        self.github_repo = github_repo.strip() or "Hiddengem_Assets"
        self.github_branch = github_branch.strip() or "main"
        self.assets_public_base_url = assets_public_base_url.strip().rstrip("/")

    @property
    def is_upload_configured(self) -> bool:
        return bool(self.cloud_name and self.api_key and self.api_secret)

    def validate_url(self, url: str) -> str:
        cleaned = url.strip()
        if not cleaned:
            raise ValueError("Image URL cannot be empty.")
        if "\\" in cleaned or ".." in cleaned or "\x00" in cleaned:
            raise ValueError("Invalid image path.")

        if cleaned.startswith(self.ALLOWED_REPO_PREFIX):
            lower_path = cleaned.lower()
            if not any(lower_path.endswith(ext) for ext in ALLOWED_IMAGE_EXTENSIONS):
                raise ValueError("Unsupported image file extension. Allowed: jpg, jpeg, png, webp.")
            return cleaned

        if self.cloud_name and cleaned.startswith(f"https://res.cloudinary.com/{self.cloud_name}/"):
            return cleaned

        if self.github_owner and cleaned.startswith(
            f"https://media.githubusercontent.com/media/{self.github_owner}/{self.github_repo}/"
        ):
            return cleaned

        if self.assets_public_base_url and cleaned.startswith(f"{self.assets_public_base_url}/"):
            return cleaned

        if cleaned.startswith("/api/v1/assets/products/") and cleaned.endswith(".webp"):
            return cleaned

        raise ValueError(
            f"Image path must reference a repository asset under {self.ALLOWED_REPO_PREFIX}"
            " or a verified Cloudinary / GitHub Assets URL."
        )

    def validate_upload_metadata(self, filename: str, content_type: str, size_bytes: int) -> None:
        if content_type.lower() not in ALLOWED_IMAGE_MIME_TYPES:
            raise ValueError(f"Unsupported image MIME type: {content_type}")
        lower_name = filename.lower()
        if not any(lower_name.endswith(ext) for ext in ALLOWED_IMAGE_EXTENSIONS):
            raise ValueError("Unsupported image file extension. Allowed: jpg, jpeg, png, webp.")
        if size_bytes <= 0 or size_bytes > MAX_IMAGE_SIZE_BYTES:
            raise ValueError(f"Image size must be between 1 byte and {MAX_IMAGE_SIZE_BYTES} bytes.")


class CloudinaryClient:
    """Signed Cloudinary HTTPS upload, usage inspection, and verification client."""

    def __init__(
        self,
        cloud_name: str,
        api_key: str,
        api_secret: str,
        upload_folder: str = "hiddengem/products",
    ) -> None:
        self.cloud_name = cloud_name.strip()
        self.api_key = api_key.strip()
        self.api_secret = api_secret.strip()
        self.upload_folder = upload_folder.strip() or "hiddengem/products"

    @property
    def is_configured(self) -> bool:
        return bool(self.cloud_name and self.api_key and self.api_secret)

    def upload_webp(self, webp_bytes: bytes, image_uuid: str) -> ImageMetadata:
        if not self.is_configured:
            raise StorageNotConfiguredError("Cloudinary credentials are not configured.")

        timestamp = str(int(time.time()))
        public_id = image_uuid
        params_to_sign = (
            f"folder={self.upload_folder}&public_id={public_id}&timestamp={timestamp}{self.api_secret}"
        )
        signature = hashlib.sha1(params_to_sign.encode("utf-8")).hexdigest()
        upload_url = f"https://api.cloudinary.com/v1_1/{self.cloud_name}/image/upload"

        with httpx.Client(timeout=20.0) as client:
            resp = client.post(
                upload_url,
                data={
                    "api_key": self.api_key,
                    "timestamp": timestamp,
                    "folder": self.upload_folder,
                    "public_id": public_id,
                    "signature": signature,
                },
                files={"file": (f"{image_uuid}.webp", webp_bytes, "image/webp")},
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"Cloudinary upload returned HTTP {resp.status_code}.")
        payload = resp.json()
        secure_url = payload.get("secure_url")
        returned_public_id = payload.get("public_id") or f"{self.upload_folder}/{public_id}"
        if not isinstance(secure_url, str) or not secure_url.startswith("https://"):
            raise RuntimeError("Cloudinary did not return a valid secure URL.")

        self.verify_delivery_url(secure_url)
        return ImageMetadata(
            url=secure_url,
            content_type="image/webp",
            size_bytes=len(webp_bytes),
            public_id=str(returned_public_id),
        )

    def verify_delivery_url(self, url: str) -> None:
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(url)
        if resp.status_code != 200:
            raise RuntimeError(f"Cloudinary URL verification failed (HTTP {resp.status_code}).")
        if detect_image_signature(resp.content) is None:
            raise RuntimeError("Cloudinary URL did not return valid image bytes.")

    def fetch_usage(self) -> CloudinaryUsageSnapshot:
        if not self.is_configured:
            raise StorageNotConfiguredError("Cloudinary credentials are not configured.")

        url = f"https://api.cloudinary.com/v1_1/{self.cloud_name}/usage"
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(url, auth=(self.api_key, self.api_secret))
        if resp.status_code >= 400:
            raise RuntimeError(f"Cloudinary usage API returned HTTP {resp.status_code}.")
        data: dict[str, Any] = resp.json()

        credits = data.get("credits") or {}
        storage = data.get("storage") or {}
        bandwidth = data.get("bandwidth") or {}
        transformations = data.get("transformations") or {}

        credits_used = float(credits.get("usage") or 0.0)
        credits_limit = float(credits.get("limit") or 25.0) or 25.0
        credits_pct = float(credits.get("used_percent") or (credits_used / credits_limit * 100.0))

        storage_pct = float(storage.get("used_percent") or 0.0)
        bandwidth_pct = float(bandwidth.get("used_percent") or 0.0)
        trans_pct = float(transformations.get("used_percent") or 0.0)
        max_pct = max(credits_pct, storage_pct, bandwidth_pct, trans_pct)

        return CloudinaryUsageSnapshot(
            usage_percent=round(max_pct, 2),
            storage_used_bytes=int(storage.get("usage") or 0),
            bandwidth_used_bytes=int(bandwidth.get("usage") or 0),
            transformations_count=int(transformations.get("usage") or 0),
            credits_used=credits_used,
            credits_limit=credits_limit,
        )

    def delete_asset(self, public_id: str) -> None:
        if not self.is_configured or not public_id:
            return
        timestamp = str(int(time.time()))
        params_to_sign = f"public_id={public_id}&timestamp={timestamp}{self.api_secret}"
        signature = hashlib.sha1(params_to_sign.encode("utf-8")).hexdigest()
        destroy_url = f"https://api.cloudinary.com/v1_1/{self.cloud_name}/image/destroy"
        with httpx.Client(timeout=15.0) as client:
            client.post(
                destroy_url,
                data={
                    "public_id": public_id,
                    "api_key": self.api_key,
                    "timestamp": timestamp,
                    "signature": signature,
                },
            )


class GitHubLfsClient:
    """Dedicated GitHub Assets repository uploader using Git LFS Batch API + Contents API."""

    def __init__(
        self,
        token: str,
        owner: str,
        repo: str = "Hiddengem_Assets",
        branch: str = "main",
        public_base_url: str = "",
    ) -> None:
        self.token = token.strip()
        self.owner = owner.strip()
        self.repo = repo.strip() or "Hiddengem_Assets"
        self.branch = branch.strip() or "main"
        self.public_base_url = public_base_url.strip().rstrip("/")

    @property
    def is_configured(self) -> bool:
        return bool(self.token and self.owner and self.repo)

    def build_public_url(self, asset_path: str) -> str:
        clean_path = asset_path.lstrip("/")
        if self.public_base_url:
            return f"{self.public_base_url}/{clean_path}"
        return f"https://media.githubusercontent.com/media/{self.owner}/{self.repo}/{self.branch}/{clean_path}"

    @staticmethod
    def format_lfs_pointer(oid_sha256: str, size_bytes: int) -> bytes:
        pointer = (
            "version https://git-lfs.github.com/spec/v1\n"
            f"oid sha256:{oid_sha256}\n"
            f"size {size_bytes}\n"
        )
        return pointer.encode("utf-8")

    def upload_and_commit_webp(
        self, webp_bytes: bytes, asset_path: str, oid_sha256: str
    ) -> str:
        if not self.is_configured:
            raise StorageNotConfiguredError("GitHub Assets repository credentials are not configured.")

        clean_path = asset_path.lstrip("/")
        size_bytes = len(webp_bytes)

        # 1. Request Git LFS Batch upload URL
        batch_url = f"https://github.com/{self.owner}/{self.repo}.git/info/lfs/objects/batch"
        with httpx.Client(timeout=30.0) as client:
            batch_resp = client.post(
                batch_url,
                auth=("x-access-token", self.token),
                headers={
                    "Accept": "application/vnd.git-lfs+json",
                    "Content-Type": "application/vnd.git-lfs+json",
                },
                json={
                    "operation": "upload",
                    "transfers": ["basic"],
                    "objects": [{"oid": oid_sha256, "size": size_bytes}],
                    "hash_algo": "sha256",
                },
            )
            if batch_resp.status_code >= 400:
                raise RuntimeError(f"GitHub LFS batch API returned HTTP {batch_resp.status_code}.")
            batch_data = batch_resp.json()
            objects = batch_data.get("objects") or []
            if not objects:
                raise RuntimeError("GitHub LFS batch API returned no objects.")
            obj = objects[0]
            if obj.get("error"):
                raise RuntimeError(f"GitHub LFS object error: {obj['error']}")

            actions = obj.get("actions") or {}
            upload_action = actions.get("upload")
            if upload_action:
                up_headers = dict(upload_action.get("header") or {})
                up_resp = client.put(
                    upload_action["href"],
                    headers=up_headers,
                    content=webp_bytes,
                )
                if up_resp.status_code >= 400:
                    raise RuntimeError(f"GitHub LFS object PUT returned HTTP {up_resp.status_code}.")

            verify_action = actions.get("verify")
            if verify_action:
                ver_headers = dict(verify_action.get("header") or {})
                ver_headers.setdefault("Accept", "application/vnd.git-lfs+json")
                ver_headers.setdefault("Content-Type", "application/vnd.git-lfs+json")
                ver_resp = client.post(
                    verify_action["href"],
                    headers=ver_headers,
                    json={"oid": oid_sha256, "size": size_bytes},
                )
                if ver_resp.status_code >= 400:
                    raise RuntimeError(f"GitHub LFS verify returned HTTP {ver_resp.status_code}.")

            # 2. Commit LFS pointer idempotently via GitHub Contents API
            pointer_bytes = self.format_lfs_pointer(oid_sha256, size_bytes)
            contents_url = f"https://api.github.com/repos/{self.owner}/{self.repo}/contents/{clean_path}"
            gh_headers = {
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }

            existing_sha: str | None = None
            check_resp = client.get(
                contents_url,
                headers=gh_headers,
                params={"ref": self.branch},
            )
            if check_resp.status_code == 200:
                existing_data = check_resp.json()
                existing_sha = existing_data.get("sha")
                existing_b64 = (existing_data.get("content") or "").replace("\n", "")
                if existing_b64:
                    try:
                        if base64.b64decode(existing_b64) == pointer_bytes:
                            # Already committed identically — avoid duplicate commit on retry
                            return self.build_public_url(clean_path)
                    except Exception:
                        pass

            put_body: dict[str, Any] = {
                "message": f"chore(assets): backup {clean_path}",
                "content": base64.b64encode(pointer_bytes).decode("ascii"),
                "branch": self.branch,
            }
            if existing_sha:
                put_body["sha"] = existing_sha

            put_resp = client.put(contents_url, headers=gh_headers, json=put_body)
            if put_resp.status_code >= 400:
                raise RuntimeError(f"GitHub Contents API returned HTTP {put_resp.status_code}.")

        public_url = self.build_public_url(clean_path)
        if self.public_base_url:
            self.verify_public_url(public_url)
        else:
            self.download_and_verify_webp(clean_path, oid_sha256)
        return public_url

    def download_and_verify_webp(self, asset_path: str, expected_sha256: str) -> bytes:
        """Download actual WebP binary from private GitHub LFS and verify SHA-256 + magic bytes."""
        if not self.is_configured:
            raise StorageNotConfiguredError("GitHub Assets repository credentials are not configured.")

        clean_path = asset_path.lstrip("/")
        contents_url = f"https://api.github.com/repos/{self.owner}/{self.repo}/contents/{clean_path}"
        gh_headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        with httpx.Client(timeout=20.0) as client:
            c_resp = client.get(contents_url, headers=gh_headers, params={"ref": self.branch})
            if c_resp.status_code != 200:
                raise RuntimeError(f"GitHub Contents API returned HTTP {c_resp.status_code}.")
            c_data = c_resp.json()
            raw_b64 = (c_data.get("content") or "").replace("\n", "")
            pointer_text = base64.b64decode(raw_b64).decode("utf-8", "ignore")

            oid = ""
            size_bytes = 0
            for line in pointer_text.splitlines():
                if line.startswith("oid sha256:"):
                    oid = line.split("oid sha256:", 1)[1].strip()
                elif line.startswith("size "):
                    size_bytes = int(line.split("size ", 1)[1].strip())
            if not oid or oid != expected_sha256 or size_bytes <= 0:
                raise RuntimeError("GitHub LFS pointer metadata mismatch.")

            batch_url = f"https://github.com/{self.owner}/{self.repo}.git/info/lfs/objects/batch"
            b_resp = client.post(
                batch_url,
                auth=("x-access-token", self.token),
                headers={
                    "Accept": "application/vnd.git-lfs+json",
                    "Content-Type": "application/vnd.git-lfs+json",
                },
                json={
                    "operation": "download",
                    "transfers": ["basic"],
                    "objects": [{"oid": oid, "size": size_bytes}],
                    "hash_algo": "sha256",
                },
            )
            if b_resp.status_code >= 400:
                raise RuntimeError(f"GitHub LFS download batch returned HTTP {b_resp.status_code}.")
            objects = b_resp.json().get("objects") or []
            if not objects or objects[0].get("error"):
                raise RuntimeError("GitHub LFS download object error.")
            dl_action = (objects[0].get("actions") or {}).get("download")
            if not dl_action or not dl_action.get("href"):
                raise RuntimeError("GitHub LFS download URL missing.")

            dl_headers = dict(dl_action.get("header") or {})
            img_resp = client.get(dl_action["href"], headers=dl_headers, follow_redirects=True)
            if img_resp.status_code != 200:
                raise RuntimeError(f"GitHub LFS binary download returned HTTP {img_resp.status_code}.")
            data = img_resp.content

        if data.startswith(b"version https://git-lfs.github.com"):
            raise RuntimeError("GitHub LFS download returned pointer text instead of binary.")
        if hashlib.sha256(data).hexdigest() != expected_sha256:
            raise RuntimeError("Downloaded GitHub LFS binary failed SHA-256 verification.")
        if detect_image_signature(data) != "image/webp":
            raise RuntimeError("Downloaded GitHub LFS binary is not a valid WebP image.")
        return data

    def verify_public_url(self, public_url: str) -> None:
        """Verify actual image binary delivery (never accepts 130-byte LFS pointers)."""
        with httpx.Client(timeout=20.0, follow_redirects=True) as client:
            resp = client.get(public_url)
        if resp.status_code != 200:
            raise RuntimeError(f"GitHub backup URL returned HTTP {resp.status_code}.")
        if resp.content.startswith(b"version https://git-lfs.github.com"):
            raise RuntimeError("GitHub backup URL returned an LFS pointer instead of image binary.")
        if detect_image_signature(resp.content) is None:
            raise RuntimeError("GitHub backup URL did not return valid image magic bytes.")


def get_storage_provider() -> ExternalUrlStorageProvider:
    """Return configured image URL validator."""
    settings = get_settings()
    return ExternalUrlStorageProvider(
        cloud_name=settings.CLOUDINARY_CLOUD_NAME,
        api_key=settings.CLOUDINARY_API_KEY,
        api_secret=settings.CLOUDINARY_API_SECRET,
        upload_folder=settings.CLOUDINARY_UPLOAD_FOLDER,
        github_owner=settings.GITHUB_ASSETS_OWNER,
        github_repo=settings.GITHUB_ASSETS_REPO,
        github_branch=settings.GITHUB_ASSETS_BRANCH,
        assets_public_base_url=settings.ASSETS_PUBLIC_BASE_URL,
    )


def get_cloudinary_client() -> CloudinaryClient:
    settings = get_settings()
    return CloudinaryClient(
        cloud_name=settings.CLOUDINARY_CLOUD_NAME,
        api_key=settings.CLOUDINARY_API_KEY,
        api_secret=settings.CLOUDINARY_API_SECRET,
        upload_folder=settings.CLOUDINARY_UPLOAD_FOLDER,
    )


def get_github_lfs_client() -> GitHubLfsClient:
    settings = get_settings()
    return GitHubLfsClient(
        token=settings.GITHUB_ASSETS_TOKEN,
        owner=settings.GITHUB_ASSETS_OWNER,
        repo=settings.GITHUB_ASSETS_REPO,
        branch=settings.GITHUB_ASSETS_BRANCH,
        public_base_url=settings.ASSETS_PUBLIC_BASE_URL,
    )
