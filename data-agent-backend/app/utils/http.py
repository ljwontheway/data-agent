"""HTTP response helpers."""

from __future__ import annotations

from urllib.parse import quote


def content_disposition_attachment(filename: str) -> str:
    """Build Content-Disposition for file downloads with non-ASCII filenames (RFC 5987)."""
    ascii_fallback = "".join(
        c if ord(c) < 128 and c not in ('"', "\\") else "_"
        for c in filename
    ).strip() or "download"
    encoded = quote(filename, safe="")
    return f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded}'
