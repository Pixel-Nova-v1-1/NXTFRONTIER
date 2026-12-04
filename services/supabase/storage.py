"""Private Supabase Storage service for user-documents with validation, optional compression, and signed URLs."""

import gzip
import hashlib
import mimetypes
import os
import re
import uuid
from pathlib import Path
from typing import Optional

from loguru import logger

from nova_study import config as cfg
from nova_study.ai.security import redact_secrets
from nova_study.exceptions import FileOperationError, InvalidInputError, UnsupportedTypeException
from services.supabase.client import get_storage_bucket, get_supabase_admin_client

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".pptx",
    ".docx",
    ".txt",
    ".md",
    ".markdown",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
}

EXTENSION_TO_MIME = {
    ".pdf": "application/pdf",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}

# Formats already compressed by nature (never re-compressed so quality & CPU are preserved)
ALREADY_COMPRESSED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".pdf", ".pptx", ".docx"}
COMPRESSIBLE_EXTS = {".txt", ".md", ".markdown", ".bmp"}

_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_\-]+$")


def sanitize_original_filename(filename: str) -> str:
    """Strip directories and unsafe characters from user-supplied filenames."""
    base = Path(filename or "document.txt").name
    cleaned = re.sub(r"[^A-Za-z0-9._\- ]+", "_", base).strip(" .")
    return cleaned[:160] or "document.txt"


def validate_upload_file(
    raw_bytes: bytes,
    filename: str,
    *,
    declared_mime: Optional[str] = None,
    max_bytes: Optional[int] = None,
) -> tuple[str, str, str]:
    """Validate file size, extension, MIME type, and magic-byte signature.

    Returns (sanitized_original_filename, extension, canonical_mime_type).
    """
    if not raw_bytes:
        raise InvalidInputError("Uploaded file is empty.")

    limit = max_bytes or (cfg.DEFAULT_MAX_UPLOAD_SIZE_MB * 1024 * 1024)
    if len(raw_bytes) > limit:
        raise InvalidInputError(
            f"File exceeds maximum allowed upload size of {limit // (1024 * 1024)} MB."
        )

    safe_name = sanitize_original_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext == ".ppt":
        raise UnsupportedTypeException(
            "Legacy binary '.ppt' cannot be parsed cleanly. Please save as '.pptx' or '.pdf'."
        )
    if ext not in ALLOWED_EXTENSIONS:
        raise UnsupportedTypeException(
            f"Unsupported file extension '{ext}'. Allowed: PDF, PPTX, DOCX, TXT, MD, PNG, JPG, WEBP, BMP."
        )

    # Magic-byte signature check to prevent disguised executables/scripts
    head = raw_bytes[:16]
    if head.startswith(b"MZ") or head.startswith(b"\x7fELF"):
        raise UnsupportedTypeException("Executable binary uploads are forbidden.")

    if ext == ".pdf" and not raw_bytes[:1024].lstrip().startswith(b"%PDF-"):
        raise InvalidInputError("File signature does not match a valid PDF document.")
    if ext in (".pptx", ".docx") and not head.startswith(b"PK\x03\x04"):
        raise InvalidInputError(f"File signature does not match a valid {ext.upper()} archive.")
    if ext == ".png" and not head.startswith(b"\x89PNG\r\n\x1a\n"):
        raise InvalidInputError("File signature does not match a valid PNG image.")
    if ext in (".jpg", ".jpeg") and not head.startswith(b"\xff\xd8\xff"):
        raise InvalidInputError("File signature does not match a valid JPEG image.")
    if ext == ".webp" and not (head.startswith(b"RIFF") and raw_bytes[8:12] == b"WEBP"):
        raise InvalidInputError("File signature does not match a valid WEBP image.")
    if ext == ".bmp" and not head.startswith(b"BM"):
        raise InvalidInputError("File signature does not match a valid BMP image.")
    if ext in (".txt", ".md", ".markdown") and b"\x00" in raw_bytes[:4096]:
        raise InvalidInputError("Binary null bytes detected inside plain text/markdown file.")

    canonical_mime = EXTENSION_TO_MIME.get(ext) or mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    if declared_mime:
        decl = declared_mime.split(";")[0].strip().lower()
        if decl and decl != "application/octet-stream":
            # Allow text/plain for markdown or image/jpg alias
            if ext in (".jpg", ".jpeg") and decl in ("image/jpeg", "image/jpg"):
                pass
            elif ext in (".md", ".markdown") and decl in ("text/markdown", "text/plain", "text/x-markdown"):
                pass
            elif decl != canonical_mime:
                logger.debug(f"MIME mismatch ignored after valid signature check: declared={decl}, canonical={canonical_mime}")

    return safe_name, ext, canonical_mime


def build_storage_path(user_id: str, document_id: str, ext: str, *, compressed: bool = False) -> str:
    """Build collision-free, traversal-proof private object path: {user_id}/{document_id}/original.<ext>."""
    if not _SAFE_SEGMENT_RE.match(user_id) or not _SAFE_SEGMENT_RE.match(document_id):
        raise InvalidInputError("Invalid user or document identifier for storage path.")
    clean_ext = ext.lstrip(".").lower()
    if compressed:
        return f"{user_id}/{document_id}/compressed.gz"
    return f"{user_id}/{document_id}/original.{clean_ext}"


def compute_sha256(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()


def maybe_compress_for_storage(raw_bytes: bytes, ext: str) -> tuple[Optional[bytes], Optional[int]]:
    """Intelligent optional compression: preserves original and compresses only when savings >= 10%."""
    enabled = (
        os.environ.get("SUPABASE_ENABLE_COMPRESSION", "").strip().lower()
        not in ("0", "false", "no")
        if os.environ.get("SUPABASE_ENABLE_COMPRESSION")
        else cfg.SUPABASE_ENABLE_COMPRESSION
    )
    if not enabled or ext in ALREADY_COMPRESSED_EXTS or ext not in COMPRESSIBLE_EXTS:
        return None, None

    compressed = gzip.compress(raw_bytes, compresslevel=6)
    if len(compressed) < int(len(raw_bytes) * 0.90):
        return compressed, len(compressed)
    return None, None


class SupabaseStorageService:
    """Manages private user-scoped objects inside the 'user-documents' Supabase Storage bucket."""

    def ensure_private_bucket(self) -> None:
        bucket_name = get_storage_bucket()
        client = get_supabase_admin_client()
        try:
            buckets = client.storage.list_buckets()
            if any(getattr(b, "id", None) == bucket_name or getattr(b, "name", None) == bucket_name for b in buckets):
                return
            client.storage.create_bucket(bucket_name, options={"public": False})
            logger.info(f"Created private Supabase Storage bucket '{bucket_name}'")
        except Exception as exc:
            logger.warning(f"Could not verify/create storage bucket '{bucket_name}': {redact_secrets(exc)}")

    def upload_document(
        self,
        *,
        user_id: str,
        document_id: Optional[str],
        raw_bytes: bytes,
        original_filename: str,
        declared_mime: Optional[str] = None,
    ) -> dict:
        """Validate, safely store original in private bucket, and optionally store compressed copy."""
        doc_id = document_id or str(uuid.uuid4())
        safe_name, ext, mime_type = validate_upload_file(
            raw_bytes,
            original_filename,
            declared_mime=declared_mime,
        )
        storage_path = build_storage_path(user_id, doc_id, ext, compressed=False)
        file_hash = compute_sha256(raw_bytes)

        bucket_name = get_storage_bucket()
        client = get_supabase_admin_client()

        try:
            client.storage.from_(bucket_name).upload(
                path=storage_path,
                file=raw_bytes,
                file_options={"content-type": mime_type, "upsert": "false"},
            )
        except Exception as exc:
            raise FileOperationError(f"Failed uploading document to private storage: {redact_secrets(exc)}") from exc

        compressed_path: Optional[str] = None
        compressed_size: Optional[int] = None
        comp_bytes, comp_len = maybe_compress_for_storage(raw_bytes, ext)
        if comp_bytes is not None and comp_len is not None:
            cand_path = build_storage_path(user_id, doc_id, ext, compressed=True)
            try:
                client.storage.from_(bucket_name).upload(
                    path=cand_path,
                    file=comp_bytes,
                    file_options={"content-type": "application/gzip", "upsert": "false"},
                )
                compressed_path = cand_path
                compressed_size = comp_len
            except Exception as exc:
                logger.warning(f"Optional compressed copy skipped for {doc_id}: {redact_secrets(exc)}")

        return {
            "document_id": doc_id,
            "filename": f"original{ext}",
            "original_filename": safe_name,
            "storage_path": storage_path,
            "compressed_storage_path": compressed_path,
            "mime_type": mime_type,
            "file_size": len(raw_bytes),
            "compressed_size": compressed_size,
            "file_hash": file_hash,
        }

    def download_document_bytes(self, storage_path: str, *, expected_user_id: str) -> bytes:
        """Download original document bytes from private storage after strict prefix ownership check."""
        if not storage_path.startswith(f"{expected_user_id}/"):
            raise InvalidInputError("Storage path does not belong to the authenticated user.")
        bucket_name = get_storage_bucket()
        client = get_supabase_admin_client()
        try:
            data = client.storage.from_(bucket_name).download(storage_path)
            return bytes(data)
        except Exception as exc:
            raise FileOperationError(f"Could not download document from private storage: {redact_secrets(exc)}") from exc

    def create_signed_url(
        self,
        storage_path: str,
        *,
        expected_user_id: str,
        expires_in: Optional[int] = None,
    ) -> str:
        """Create a short-lived signed URL after verifying path ownership. Never log signed URLs."""
        if not storage_path.startswith(f"{expected_user_id}/"):
            raise InvalidInputError("Storage path does not belong to the authenticated user.")
        ttl = max(30, min(int(expires_in or cfg.SUPABASE_SIGNED_URL_TTL_SECONDS), 3600))
        bucket_name = get_storage_bucket()
        client = get_supabase_admin_client()
        try:
            res = client.storage.from_(bucket_name).create_signed_url(storage_path, ttl)
            signed = res.get("signedURL") or res.get("signedUrl") or ""
            if not signed:
                raise FileOperationError("Storage did not return a signed URL.")
            return str(signed)
        except FileOperationError:
            raise
        except Exception as exc:
            raise FileOperationError(f"Could not generate signed URL: {redact_secrets(exc)}") from exc

    def delete_document_objects(
        self,
        *,
        expected_user_id: str,
        storage_path: str,
        compressed_storage_path: Optional[str] = None,
    ) -> None:
        """Delete original and optional compressed objects from private storage."""
        paths: list[str] = []
        for p in (storage_path, compressed_storage_path):
            if p:
                if not p.startswith(f"{expected_user_id}/"):
                    raise InvalidInputError("Storage path ownership mismatch during deletion.")
                paths.append(p)
        if not paths:
            return
        bucket_name = get_storage_bucket()
        client = get_supabase_admin_client()
        try:
            client.storage.from_(bucket_name).remove(paths)
        except Exception as exc:
            raise FileOperationError(f"Failed deleting file(s) from private storage: {redact_secrets(exc)}") from exc


supabase_storage = SupabaseStorageService()
