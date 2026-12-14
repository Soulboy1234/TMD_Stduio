"""Immutable, content-addressed raw response archive."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from thermodensity.core.exceptions import StorageError
from thermodensity.core.files import atomic_output, file_sha256
from thermodensity.data.types import Product


@dataclass(frozen=True)
class RawFile:
    role: str
    source_file_id: str
    sha256: str
    byte_count: int
    source_url: str
    relative_path: str
    media_type: str | None
    etag: str | None
    last_modified: str | None
    downloaded_at_utc: datetime


def store_raw(
    root: Path,
    product: Product,
    role: str,
    url: str,
    data: bytes,
    headers: Mapping[str, str],
    downloaded_at: datetime,
) -> RawFile:
    digest = sha256(data).hexdigest()
    relative = Path("raw", product.source, product.product_id, f"{digest}.raw")
    target = root / relative
    try:
        if target.exists():
            if file_sha256(target) != digest:
                raise StorageError(f"Existing raw response has an invalid SHA-256: {relative}")
        else:
            with atomic_output(target) as temporary:
                temporary.write_bytes(data)
    except OSError as error:
        raise StorageError(f"Cannot archive the {product.product_id} response: {error}") from error
    metadata = (headers.get("content-type"), headers.get("etag"), headers.get("last-modified"))
    source_file_id = sha256(json.dumps([relative.as_posix(), url, metadata]).encode()).hexdigest()
    return RawFile(
        role, source_file_id, digest, len(data), url, relative.as_posix(), *metadata, downloaded_at
    )
