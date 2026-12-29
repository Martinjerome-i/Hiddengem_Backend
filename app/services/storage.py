"""Configurable image storage abstraction.

Images are never stored as binaries in PostgreSQL or Render's ephemeral local disk.
Supports:
1. Git-hosted repository assets under /wp-content/themes/emg-topas/assets/img/
2. Persistent cloud object storage (Cloudinary via signed HTTPS API upload) when configured.
"""

from dataclasses import dataclass
import hashlib
import time
from typing import Protocol

import httpx

from app.core.config import get_settings

ALLOWED_IMAGE_MIME_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})
ALLOWED_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


class StorageNotConfiguredError(RuntimeError):
    """Raised when manual image upload is attempted without object storage credentials."""


@dataclass(frozen=True)
class ImageMetadata:
    """Validated image metadata."""

    url: str
    content_type: str | None = None
    size_bytes: int | None = None


def detect_image_signature(data: bytes) -> str | None:
    """Verify magic bytes for JPEG, PNG, or WebP."""
    if len(data) < 12:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class ImageStorageProvider(Protocol):
    """Protocol for pluggable persistent image storage providers."""

    def validate_url(self, url: str) -> str:
        """Validate an image URL or relative asset path."""
        ...

    def validate_upload_metadata(self, filename: str, content_type: str, size_bytes: int) -> None:
        """Validate image MIME type, extension, and byte size."""
        ...

    def upload_image(self, filename: str, content_type: str, data: bytes) -> ImageMetadata:
        """Upload validated image bytes to persistent storage and return metadata."""
        ...


class ExternalUrlStorageProvider:
    """Git-hosted asset path & optional Cloudinary CDN URL validator + signed uploader."""

    ALLOWED_REPO_PREFIX = "/wp-content/themes/emg-topas/assets/img/"

    def __init__(
        self,
        cloud_name: str = "",
        api_key: str = "",
        api_secret: str = "",
        upload_folder: str = "hiddengem/products",
    ) -> None:
        self.cloud_name = cloud_name.strip()
        self.api_key = api_key.strip()
        self.api_secret = api_secret.strip()
        self.upload_folder = upload_folder.strip() or "hiddengem/products"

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

        raise ValueError(
            f"Image path must reference a repository asset under {self.ALLOWED_REPO_PREFIX}"
            + (f" or https://res.cloudinary.com/{self.cloud_name}/" if self.cloud_name else "")
        )

    def validate_upload_metadata(self, filename: str, content_type: str, size_bytes: int) -> None:
        if content_type.lower() not in ALLOWED_IMAGE_MIME_TYPES:
            raise ValueError(f"Unsupported image MIME type: {content_type}")
        lower_name = filename.lower()
        if not any(lower_name.endswith(ext) for ext in ALLOWED_IMAGE_EXTENSIONS):
            raise ValueError("Unsupported image file extension. Allowed: jpg, jpeg, png, webp.")
        if size_bytes <= 0 or size_bytes > MAX_IMAGE_SIZE_BYTES:
            raise ValueError(f"Image size must be between 1 byte and {MAX_IMAGE_SIZE_BYTES} bytes.")

    def upload_image(self, filename: str, content_type: str, data: bytes) -> ImageMetadata:
        self.validate_upload_metadata(filename, content_type, len(data))
        detected = detect_image_signature(data)
        if detected is None:
            raise ValueError("File contents do not match a valid JPG, PNG, or WebP image.")

        if not self.is_upload_configured:
            raise StorageNotConfiguredError(
                "Persistent image object storage is not configured. "
                "Set CLOUDINARY_CLOUD_NAME, CLOUDINARY_API_KEY, and CLOUDINARY_API_SECRET, "
                "or select a repository gallery image."
            )

        timestamp = str(int(time.time()))
        params_to_sign = f"folder={self.upload_folder}&timestamp={timestamp}{self.api_secret}"
        signature = hashlib.sha1(params_to_sign.encode("utf-8")).hexdigest()
        upload_url = f"https://api.cloudinary.com/v1_1/{self.cloud_name}/image/upload"

        with httpx.Client(timeout=20.0) as client:
            resp = client.post(
                upload_url,
                data={
                    "api_key": self.api_key,
                    "timestamp": timestamp,
                    "folder": self.upload_folder,
                    "signature": signature,
                },
                files={"file": (filename, data, detected)},
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"Image upload provider returned HTTP {resp.status_code}.")
        payload = resp.json()
        secure_url = payload.get("secure_url")
        if not isinstance(secure_url, str) or not secure_url.startswith("https://"):
            raise RuntimeError("Image upload provider did not return a valid secure URL.")

        return ImageMetadata(url=secure_url, content_type=detected, size_bytes=len(data))


def get_storage_provider() -> ImageStorageProvider:
    """Return configured image storage provider."""
    settings = get_settings()
    return ExternalUrlStorageProvider(
        cloud_name=settings.CLOUDINARY_CLOUD_NAME,
        api_key=settings.CLOUDINARY_API_KEY,
        api_secret=settings.CLOUDINARY_API_SECRET,
        upload_folder=settings.CLOUDINARY_UPLOAD_FOLDER,
    )
