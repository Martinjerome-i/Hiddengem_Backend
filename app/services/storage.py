"""Configurable image storage abstraction.

Images are never stored as binaries in PostgreSQL or Render's ephemeral local disk.
In Phase 3, ExternalUrlStorageProvider validates URL/image metadata; future phases
can swap in S3, Cloudflare R2, or Cloudinary implementing ImageStorageProvider.
"""

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlparse

ALLOWED_IMAGE_MIME_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})
ALLOWED_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB


@dataclass(frozen=True)
class ImageMetadata:
    """Validated image metadata."""

    url: str
    content_type: str | None = None
    size_bytes: int | None = None


class ImageStorageProvider(Protocol):
    """Protocol for pluggable persistent image storage providers."""

    def validate_url(self, url: str) -> str:
        """Validate an image URL or relative asset path."""
        ...

    def validate_upload_metadata(self, filename: str, content_type: str, size_bytes: int) -> None:
        """Validate image MIME type, extension, and byte size."""
        ...


class ExternalUrlStorageProvider:
    """Git-hosted repository asset path validator (prevents traversal and unapproved remote URLs)."""

    ALLOWED_REPO_PREFIX = "/wp-content/themes/emg-topas/assets/img/"

    def validate_url(self, url: str) -> str:
        cleaned = url.strip()
        if not cleaned:
            raise ValueError("Image URL cannot be empty.")
        if "\\" in cleaned or ".." in cleaned or "\x00" in cleaned:
            raise ValueError("Invalid image path.")
        if not cleaned.startswith(self.ALLOWED_REPO_PREFIX):
            raise ValueError(
                f"Image path must reference a repository asset under {self.ALLOWED_REPO_PREFIX}"
            )
        lower_path = cleaned.lower()
        if not any(lower_path.endswith(ext) for ext in ALLOWED_IMAGE_EXTENSIONS):
            raise ValueError("Unsupported image file extension. Allowed: jpg, jpeg, png, webp.")
        return cleaned

    def validate_upload_metadata(self, filename: str, content_type: str, size_bytes: int) -> None:
        if content_type.lower() not in ALLOWED_IMAGE_MIME_TYPES:
            raise ValueError(f"Unsupported image MIME type: {content_type}")
        lower_name = filename.lower()
        if not any(lower_name.endswith(ext) for ext in ALLOWED_IMAGE_EXTENSIONS):
            raise ValueError("Unsupported image file extension. Allowed: jpg, jpeg, png, webp.")
        if size_bytes <= 0 or size_bytes > MAX_IMAGE_SIZE_BYTES:
            raise ValueError(f"Image size must be between 1 byte and {MAX_IMAGE_SIZE_BYTES} bytes.")


def get_storage_provider() -> ImageStorageProvider:
    """Return configured image storage provider."""
    return ExternalUrlStorageProvider()
