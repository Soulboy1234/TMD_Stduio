"""Immutable, content-addressed raw response archive."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from thermodensity.core.exceptions import StorageError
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
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            with target.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != digest:
                    raise StorageError(f"Existing raw response has an invalid SHA-256: {relative}")
        else:
            with NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
                temp_path = Path(temporary.name)
                try:
                    temporary.write(data)
                    temporary.close()
                    temp_path.replace(target)
                finally:
                    temp_path.unlink(missing_ok=True)
    except OSError as error:
        raise StorageError(f"Cannot archive the {product.product_id} response: {error}") from error
    metadata = (headers.get("content-type"), headers.get("etag"), headers.get("last-modified"))
    source_file_id = sha256(json.dumps([relative.as_posix(), url, metadata]).encode()).hexdigest()
    return RawFile(
        role, source_file_id, digest, len(data), url, relative.as_posix(), *metadata, downloaded_at
    )
