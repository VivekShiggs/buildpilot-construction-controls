from __future__ import annotations

import hashlib
import re
import uuid
from pathlib import Path
from typing import Optional, Tuple

from fastapi import HTTPException, UploadFile

from ..config import settings

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".csv",
    ".txt",
    ".zip",
    ".dwg",
    ".ifc",
    ".glb",
    ".gltf",
}

SAFE_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".zip": "application/zip",
    ".dwg": "application/acad",
    ".ifc": "application/x-step",
    ".glb": "model/gltf-binary",
    ".gltf": "model/gltf+json",
}


def sanitize_filename(filename: str) -> str:
    name = Path(filename or "file").name
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(" .")
    return (name or "file")[:180]


def validate_upload(filename: str, size: int, declared_type: str = "") -> str:
    safe_name = sanitize_filename(filename)
    extension = Path(safe_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"File type '{extension or 'unknown'}' is not allowed",
        )
    if size <= 0:
        raise HTTPException(status_code=400, detail="File is empty")
    if size > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            status_code=413, detail=f"File exceeds {settings.max_upload_mb} MB limit"
        )
    return safe_name


def _content_type(extension: str, declared_type: str) -> str:
    if declared_type and declared_type in SAFE_CONTENT_TYPES.values():
        return declared_type
    return SAFE_CONTENT_TYPES.get(extension, "application/octet-stream")


def save_upload(company_id: str, filename: str, data: bytes) -> Tuple[str, str, int, str]:
    """Persist a private file and return (storage_key, safe_name, size, checksum)."""
    safe_name = validate_upload(filename, len(data))
    extension = Path(safe_name).suffix.lower()
    key = f"{settings.s3_prefix}/{company_id}/{uuid.uuid4().hex}{extension}"
    checksum = hashlib.sha256(data).hexdigest()

    if settings.storage_backend == "s3":
        _s3_client().put_object(
            Bucket=settings.s3_bucket,
            Key=key,
            Body=data,
            ContentType=_content_type(extension, ""),
            ServerSideEncryption="AES256",
            Metadata={"company-id": company_id, "sha256": checksum},
        )
    else:
        path = Path(settings.local_storage_path) / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        try:
            path.chmod(0o600)
        except OSError:
            pass
    return key, safe_name, len(data), checksum


def read_local(key: str) -> Optional[Path]:
    if settings.storage_backend == "s3":
        return None
    root = Path(settings.local_storage_path).resolve()
    path = (root / key).resolve()
    if root not in path.parents:
        raise HTTPException(status_code=400, detail="Invalid storage key")
    return path if path.is_file() else None


def delete_file(key: str) -> None:
    if settings.storage_backend == "s3":
        try:
            _s3_client().delete_object(Bucket=settings.s3_bucket, Key=key)
        except Exception:  # pragma: no cover - best effort cleanup
            pass
        return
    path = read_local(key)
    if path:
        path.unlink(missing_ok=True)


def presigned_url(key: str, filename: str) -> Optional[str]:
    if settings.storage_backend != "s3":
        return None
    return _s3_client().generate_presigned_url(
        "get_object",
        Params={
            "Bucket": settings.s3_bucket,
            "Key": key,
            "ResponseContentDisposition": f'attachment; filename="{sanitize_filename(filename)}"',
        },
        ExpiresIn=settings.presigned_url_seconds,
    )


def _s3_client():  # pragma: no cover - requires AWS
    import boto3
    from botocore.config import Config

    # Credentials come from the IAM task role. Never from static keys in code.
    return boto3.client(
        "s3",
        region_name=settings.aws_region,
        config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
    )


def content_type_for(filename: str) -> str:
    return SAFE_CONTENT_TYPES.get(Path(filename).suffix.lower(), "application/octet-stream")
