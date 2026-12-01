"""Object storage client abstraction (Aliyun OSS default)."""

from __future__ import annotations

from loguru import logger

from app.config import settings

_storage_client: "OSSStorageClient | None" = None


class OSSStorageClient:
    """Thin wrapper for Aliyun OSS operations used by export flow."""

    def __init__(self) -> None:
        try:
            import oss2  # type: ignore
        except Exception as e:
            raise RuntimeError(
                "未安装 oss2，请先执行 `pip install oss2` 或 `pip install -r requirements.txt`"
            ) from e

        if settings.STORAGE_TYPE.lower() != "oss":
            raise ValueError(f"Unsupported STORAGE_TYPE: {settings.STORAGE_TYPE}")
        if not settings.STORAGE_BUCKET:
            raise ValueError("STORAGE_BUCKET is required for OSS storage")
        if not settings.OSS_ENDPOINT:
            raise ValueError("OSS_ENDPOINT is required for OSS storage")
        if not settings.OSS_ACCESS_KEY_ID or not settings.OSS_ACCESS_KEY_SECRET:
            raise ValueError("OSS_ACCESS_KEY_ID / OSS_ACCESS_KEY_SECRET are required for OSS storage")

        self._oss2 = oss2
        auth = self._oss2.Auth(settings.OSS_ACCESS_KEY_ID, settings.OSS_ACCESS_KEY_SECRET)
        endpoint = settings.OSS_ENDPOINT
        if not endpoint.startswith(("http://", "https://")):
            endpoint = f"https://{endpoint}"
        self.bucket = self._oss2.Bucket(auth, endpoint, settings.STORAGE_BUCKET)
        self.object_prefix = settings.OSS_OBJECT_PREFIX.strip("/")

    def _normalize_key(self, object_key: str) -> str:
        key = object_key.strip().lstrip("/")
        if not key:
            raise ValueError("object_key cannot be empty")
        if self.object_prefix and not key.startswith(f"{self.object_prefix}/"):
            key = f"{self.object_prefix}/{key}"
        return key

    def upload(self, object_key: str, content: bytes, content_type: str | None = None) -> str:
        key = self._normalize_key(object_key)
        headers = {}
        if content_type:
            headers["Content-Type"] = content_type
        self.bucket.put_object(key, content, headers=headers or None)
        logger.info(f"[OSS] Uploaded object: key={key}, bytes={len(content)}")
        return key

    def presign_get(self, object_key: str, expires: int | None = None) -> str:
        key = self._normalize_key(object_key)
        ttl = expires or settings.OSS_PRESIGN_EXPIRES_SECONDS
        return self.bucket.sign_url("GET", key, ttl)

    def exists(self, object_key: str) -> bool:
        key = self._normalize_key(object_key)
        return self.bucket.object_exists(key)

    def delete(self, object_key: str) -> None:
        key = self._normalize_key(object_key)
        self.bucket.delete_object(key)
        logger.info(f"[OSS] Deleted object: key={key}")


def get_storage_client() -> OSSStorageClient:
    global _storage_client
    if _storage_client is None:
        _storage_client = OSSStorageClient()
    return _storage_client
