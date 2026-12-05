"""Read-only Google Classroom connection and coursework import endpoints."""

import base64
import ctypes
import hashlib
import json
import os
import re
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException
from fastapi.responses import RedirectResponse
from loguru import logger
from pydantic import BaseModel

from api.middleware import get_max_upload_size_bytes
from nova_study.config import UPLOADS_FOLDER
from nova_study.database.connection import (
    _use_postgres,
    db_connection,
    db_execute,
    db_fetch_all,
    db_fetch_one,
    get_active_user_id,
    new_id,
    now_iso,
)
from nova_study.exceptions import (
    ConfigurationError,
    ExternalServiceError,
    InvalidInputError,
    NotFoundError,
)
from nova_study.ingestion.service import extract_and_index_material
from nova_study.utils.encryption import get_secret_from_env
from services.progress import progress_broker

router = APIRouter(prefix="/classroom", tags=["google-classroom"])

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_API_URL = "https://classroom.googleapis.com/v1"
GOOGLE_DRIVE_API_URL = "https://www.googleapis.com/drive/v3"
CLASSROOM_SCOPES = (
    "https://www.googleapis.com/auth/classroom.courses.readonly "
    "https://www.googleapis.com/auth/classroom.coursework.me.readonly "
    "https://www.googleapis.com/auth/classroom.courseworkmaterials.readonly "
    "https://www.googleapis.com/auth/drive.readonly"
)
GOOGLE_DOC_MIME_TYPE = "application/vnd.google-apps.document"
GOOGLE_PDF_MIME_TYPE = "application/pdf"
GOOGLE_DOC_EXPORT_LIMIT = 10 * 1024 * 1024
MAX_DRIVE_FILE_SIZE = get_max_upload_size_bytes()
TOKEN_ID = "default"
OAUTH_STATE_TTL = timedelta(minutes=10)


class ImportCourseworkRequest(BaseModel):
    course_id: str
    coursework_id: str
    subject_id: str
    item_type: str = "assignment"
    operation_id: str | None = None


def _client_id() -> str | None:
    return get_secret_from_env("GOOGLE_CLASSROOM_CLIENT_ID")


def _client_secret() -> str | None:
    return get_secret_from_env("GOOGLE_CLASSROOM_CLIENT_SECRET")


def _redirect_uri() -> str:
    configured_uri = os.getenv("GOOGLE_CLASSROOM_REDIRECT_URI", "").strip()
    if configured_uri:
        return configured_uri

    render_url = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if render_url:
        return f"{render_url}/api/classroom/oauth/callback"

    return "http://localhost:5055/api/classroom/oauth/callback"


def _frontend_url() -> str:
    return os.getenv("GOOGLE_CLASSROOM_FRONTEND_URL", "http://localhost:3000").strip().rstrip("/")


def _is_configured() -> bool:
    return bool(_client_id() and _client_secret() and _redirect_uri())


def _fernet_types() -> tuple[Any, Any] | None:
    try:
        from cryptography.fernet import Fernet, InvalidToken
    except ImportError:
        return None
    return Fernet, InvalidToken


def _fernet_key() -> bytes:
    client_id = _client_id()
    client_secret = _client_secret()
    if not client_id or not client_secret:
        raise ConfigurationError("Google Classroom OAuth client credentials are not configured.")
    key_material = f"nova-study-classroom-token-v1:{client_id}:{client_secret}".encode()
    return base64.urlsafe_b64encode(hashlib.sha256(key_material).digest())


def _dpapi_crypt(value: bytes, *, protect: bool) -> bytes:
    if sys.platform != "win32":
        raise ConfigurationError("This saved Classroom token must be decrypted on Windows.")

    from ctypes import wintypes

    class DataBlob(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
        ]

    win_dll = getattr(ctypes, "WinDLL")
    crypt32 = win_dll("crypt32", use_last_error=True)
    kernel32 = win_dll("kernel32", use_last_error=True)
    source_buffer = ctypes.create_string_buffer(value)
    source_blob = DataBlob(
        len(value),
        ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_ubyte)),
    )
    output_blob = DataBlob()
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    if protect:
        operation = crypt32.CryptProtectData
        operation.argtypes = [
            ctypes.POINTER(DataBlob),
            wintypes.LPCWSTR,
            ctypes.POINTER(DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(DataBlob),
        ]
        operation.restype = wintypes.BOOL
        succeeded = operation(
            ctypes.byref(source_blob),
            "Nova Study Google Classroom token",
            None,
            None,
            None,
            1,
            ctypes.byref(output_blob),
        )
    else:
        operation = crypt32.CryptUnprotectData
        operation.argtypes = [
            ctypes.POINTER(DataBlob),
            ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(DataBlob),
        ]
        operation.restype = wintypes.BOOL
        succeeded = operation(
            ctypes.byref(source_blob),
            None,
            None,
            None,
            None,
            1,
            ctypes.byref(output_blob),
        )
    if not succeeded:
        win_error = getattr(ctypes, "WinError")
        get_last_error = getattr(ctypes, "get_last_error")
        raise win_error(get_last_error())
    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree(output_blob.pbData)


def _encrypt_token(token: dict[str, Any]) -> str:
    serialized = json.dumps(token).encode()
    fernet_types = _fernet_types()
    if fernet_types:
        fernet, _ = fernet_types
        return "fernet:" + fernet(_fernet_key()).encrypt(serialized).decode()
    if os.name == "nt":
        protected = _dpapi_crypt(serialized, protect=True)
        return "dpapi:" + base64.urlsafe_b64encode(protected).decode()
    raise ConfigurationError(
        "Google Classroom token encryption is unavailable. Reinstall backend dependencies."
    )


def _decrypt_token(encrypted_token: str) -> dict[str, Any]:
    if encrypted_token.startswith("dpapi:"):
        try:
            ciphertext = base64.urlsafe_b64decode(encrypted_token[6:].encode())
        except ValueError as exc:
            raise ConfigurationError(
                "Saved Google Classroom credentials are invalid. Reconnect your account."
            ) from exc
        serialized = _dpapi_crypt(ciphertext, protect=False)
    elif encrypted_token.startswith("fernet:"):
        fernet_types = _fernet_types()
        if not fernet_types:
            raise ConfigurationError(
                "Google Classroom token encryption is unavailable. Reinstall backend dependencies."
            )
        fernet, invalid_token = fernet_types
        try:
            serialized = fernet(_fernet_key()).decrypt(encrypted_token[7:].encode())
        except invalid_token as exc:
            raise ConfigurationError(
                "Saved Google Classroom credentials cannot be decrypted. Reconnect your account."
            ) from exc
    else:
        raise ConfigurationError(
            "Saved Google Classroom credentials are invalid. Reconnect your account."
        )
    try:
        token = json.loads(serialized)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ConfigurationError(
            "Saved Google Classroom credentials are invalid. Reconnect your account."
        ) from exc
    if not isinstance(token, dict):
        raise ConfigurationError(
            "Saved Google Classroom credentials are invalid. Reconnect your account."
        )
    return token


def _token_row_id(user_id: str | None = None) -> str:
    return (user_id or get_active_user_id()) if _use_postgres() else TOKEN_ID


async def _save_token(token: dict[str, Any], *, user_id: str | None = None) -> None:
    row_id = _token_row_id(user_id)
    await db_execute(
        """
        INSERT INTO classroom_tokens (id, encrypted_token, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            encrypted_token = excluded.encrypted_token,
            updated_at = excluded.updated_at
        """,
        (row_id, _encrypt_token(token), now_iso()),
    )


async def _load_token() -> dict[str, Any]:
    row = await db_fetch_one(
        "SELECT encrypted_token FROM classroom_tokens WHERE id = ?", (_token_row_id(),)
    )
    if not row:
        raise HTTPException(status_code=401, detail="Connect a Google Classroom account first.")
    return _decrypt_token(row["encrypted_token"])


async def _token_request(payload: dict[str, str]) -> dict[str, Any]:
    client_id = _client_id()
    client_secret = _client_secret()
    if not client_id or not client_secret:
        raise ConfigurationError("Google Classroom OAuth client credentials are not configured.")
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(
                GOOGLE_TOKEN_URL,
                data={**payload, "client_id": client_id, "client_secret": client_secret},
            )
    except httpx.HTTPError as exc:
        raise ExternalServiceError("Could not reach Google OAuth.") from exc
    if not response.is_success:
        try:
            response_body = response.json()
        except ValueError:
            response_body = {}
        if isinstance(response_body, dict) and response_body.get("error") == "invalid_grant":
            raise ConfigurationError("Google Classroom authorization expired. Connect your account again.")
        raise ExternalServiceError(f"Google OAuth token request failed ({response.status_code}).")
    try:
        token = response.json()
    except ValueError as exc:
        raise ExternalServiceError("Google OAuth returned an invalid token response.") from exc
    if not isinstance(token, dict) or not token.get("access_token"):
        raise ExternalServiceError("Google OAuth did not return an access token.")
    token["expires_at"] = datetime.now(timezone.utc).timestamp() + int(token.get("expires_in", 3600))
    return token


async def _refresh_access_token(token: dict[str, Any]) -> dict[str, Any]:
    row_id = _token_row_id()
    refresh_token = token.get("refresh_token")
    if not isinstance(refresh_token, str) or not refresh_token:
        await db_execute("DELETE FROM classroom_tokens WHERE id = ?", (row_id,))
        raise ConfigurationError("Google Classroom authorization expired. Connect your account again.")
    try:
        refreshed = await _token_request(
            {"grant_type": "refresh_token", "refresh_token": refresh_token}
        )
    except ConfigurationError as exc:
        await db_execute("DELETE FROM classroom_tokens WHERE id = ?", (row_id,))
        raise ConfigurationError("Google Classroom authorization expired. Connect your account again.") from exc
    refreshed["refresh_token"] = refreshed.get("refresh_token") or refresh_token
    await _save_token(refreshed)
    return refreshed


async def _get_access_token(force_refresh: bool = False) -> str:
    token = await _load_token()
    expiry = float(token.get("expires_at", 0))
    if force_refresh or expiry <= datetime.now(timezone.utc).timestamp() + 60:
        token = await _refresh_access_token(token)
    access_token = token.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise ConfigurationError("Google Classroom authorization is invalid. Connect your account again.")
    return access_token


async def _google_api_get(
    url: str,
    params: dict[str, str] | None = None,
) -> httpx.Response:
    for attempt in range(2):
        access_token = await _get_access_token(force_refresh=attempt == 1)
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.get(
                    url,
                    params=params,
                    headers={"Authorization": f"Bearer {access_token}"},
                )
        except httpx.HTTPError as exc:
            raise ExternalServiceError("Could not reach the Google Classroom API.") from exc
        if response.status_code == 401 and attempt == 0:
            continue
        if not response.is_success:
            raise ExternalServiceError(
                f"Google API request failed ({response.status_code})."
            )
        return response
    raise ConfigurationError("Google Classroom authorization expired. Connect your account again.")


async def _classroom_get(path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
    response = await _google_api_get(f"{GOOGLE_API_URL}/{path}", params)
    try:
        result = response.json()
    except ValueError as exc:
        raise ExternalServiceError("Google Classroom returned an invalid response.") from exc
    if not isinstance(result, dict):
        raise ExternalServiceError("Google Classroom returned an invalid response.")
    return result


async def _google_api_download(
    url: str,
    params: dict[str, str],
    max_bytes: int,
) -> bytes:
    for attempt in range(2):
        access_token = await _get_access_token(force_refresh=attempt == 1)
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                async with client.stream(
                    "GET",
                    url,
                    params=params,
                    headers={"Authorization": f"Bearer {access_token}"},
                ) as response:
                    if response.status_code == 401 and attempt == 0:
                        continue
                    if not response.is_success:
                        raise ExternalServiceError(
                            f"Google Drive download failed ({response.status_code})."
                        )
                    content_length = response.headers.get("content-length")
                    if content_length:
                        try:
                            declared_size = int(content_length)
                        except ValueError as exc:
                            raise ExternalServiceError(
                                "Google Drive returned an invalid content length."
                            ) from exc
                        if declared_size > max_bytes:
                            raise InvalidInputError(
                                f"Attached file exceeds Nova Study's {MAX_DRIVE_FILE_SIZE // (1024 * 1024)} MB import limit."
                            )
                    content = bytearray()
                    async for chunk in response.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > max_bytes:
                            raise InvalidInputError(
                                f"Attached file exceeds Nova Study's {MAX_DRIVE_FILE_SIZE // (1024 * 1024)} MB import limit."
                            )
                    return bytes(content)
        except httpx.HTTPError as exc:
            raise ExternalServiceError("Could not reach the Google Drive API.") from exc
    raise ConfigurationError("Google Classroom authorization expired. Connect your account again.")


async def _download_drive_attachment(file_id: str) -> dict[str, Any] | None:
    encoded_id = quote(file_id, safe="")
    metadata_response = await _google_api_get(
        f"{GOOGLE_DRIVE_API_URL}/files/{encoded_id}",
        {"fields": "id,name,mimeType,size,webViewLink", "supportsAllDrives": "true"},
    )
    try:
        metadata = metadata_response.json()
    except ValueError as exc:
        raise ExternalServiceError("Google Drive returned invalid file metadata.") from exc
    if not isinstance(metadata, dict):
        raise ExternalServiceError("Google Drive returned invalid file metadata.")

    mime_type = metadata.get("mimeType")
    if mime_type == GOOGLE_DOC_MIME_TYPE:
        extension = "txt"
        download_url = f"{GOOGLE_DRIVE_API_URL}/files/{encoded_id}/export"
        params = {"mimeType": "text/plain"}
        max_bytes = min(GOOGLE_DOC_EXPORT_LIMIT, MAX_DRIVE_FILE_SIZE)
    elif mime_type == GOOGLE_PDF_MIME_TYPE:
        extension = "pdf"
        file_size = metadata.get("size")
        if file_size is not None and int(file_size) > MAX_DRIVE_FILE_SIZE:
            raise InvalidInputError(
                f"Attached file exceeds Nova Study's {MAX_DRIVE_FILE_SIZE // (1024 * 1024)} MB import limit."
            )
        download_url = f"{GOOGLE_DRIVE_API_URL}/files/{encoded_id}"
        params = {"alt": "media", "supportsAllDrives": "true"}
        max_bytes = MAX_DRIVE_FILE_SIZE
    else:
        return None

    content = await _google_api_download(download_url, params, max_bytes)
    if not content:
        raise ExternalServiceError("Google Drive returned an empty attachment.")
    if mime_type == GOOGLE_DOC_MIME_TYPE and len(content) > GOOGLE_DOC_EXPORT_LIMIT:
        raise InvalidInputError("Google Docs exports are limited to 10 MB.")
    return {
        "drive_file_id": file_id,
        "title": str(metadata.get("name") or "Google Classroom attachment"),
        "file_type": extension,
        "content": content,
        "source_url": metadata.get("webViewLink"),
    }


def _coursework_drive_file_ids(coursework: dict[str, Any]) -> list[str]:
    materials = coursework.get("materials")
    if not isinstance(materials, list):
        return []
    file_ids: list[str] = []
    seen: set[str] = set()
    for material in materials:
        if not isinstance(material, dict):
            continue
        drive_file = material.get("driveFile")
        if isinstance(drive_file, dict):
            drive_file = drive_file.get("driveFile", drive_file)
        if not isinstance(drive_file, dict):
            continue
        file_id = drive_file.get("id")
        if isinstance(file_id, str) and file_id and file_id not in seen:
            seen.add(file_id)
            file_ids.append(file_id)
    return file_ids


async def _list_pages(
    path: str,
    collection: str,
    extra_params: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page_token: str | None = None
    while True:
        params = {"pageSize": "100", **(extra_params or {})}
        if page_token:
            params["pageToken"] = page_token
        result = await _classroom_get(path, params)
        values = result.get(collection, [])
        if isinstance(values, list):
            items.extend(item for item in values if isinstance(item, dict))
        page_token = result.get("nextPageToken")
        if not isinstance(page_token, str) or not page_token:
            return items


def _format_coursework_material(
    course: dict[str, Any], coursework: dict[str, Any]
) -> str:
    title = str(coursework.get("title") or "Untitled coursework").strip()
    sections = [
        f"Google Classroom course: {str(course.get('name') or 'Unknown course').strip()}",
        f"Assignment: {title}",
    ]
    if coursework.get("description"):
        sections.extend(["", "Description:", str(coursework["description"]).strip()])
    if coursework.get("question"):
        sections.extend(["", "Question:", str(coursework["question"]).strip()])

    due_date = coursework.get("dueDate")
    due_time = coursework.get("dueTime")
    if isinstance(due_date, dict):
        date_text = "-".join(
            str(due_date.get(key, "")).zfill(2) for key in ("year", "month", "day")
        )
        if isinstance(due_time, dict):
            date_text += " " + ":".join(
                str(due_time.get(key, "00")).zfill(2) for key in ("hours", "minutes")
            )
        sections.extend(["", f"Due: {date_text}"])

    materials = coursework.get("materials")
    if isinstance(materials, list):
        links: list[str] = []
        for material in materials:
            if not isinstance(material, dict):
                continue
            drive_file = material.get("driveFile")
            if isinstance(drive_file, dict):
                drive_file = drive_file.get("driveFile", drive_file)
                if isinstance(drive_file, dict):
                    name = drive_file.get("title") or "Google Drive attachment"
                    url = drive_file.get("alternateLink")
                    links.append(f"- {name}" + (f": {url}" if url else ""))
            link = material.get("link")
            if isinstance(link, dict) and link.get("url"):
                links.append(f"- {link.get('title') or 'Link'}: {link['url']}")
            video = material.get("youtubeVideo")
            if isinstance(video, dict) and video.get("alternateLink"):
                links.append(
                    f"- {video.get('title') or 'YouTube video'}: {video['alternateLink']}"
                )
        if links:
            sections.extend(["", "Attached resources:", *links])
    return "\n".join(sections).strip() + "\n"


def _frontend_redirect(result: str) -> RedirectResponse:
    return RedirectResponse(
        f"{_frontend_url()}/classroom?{urlencode({'classroom': result})}",
        status_code=303,
    )


@router.get("/status")
async def classroom_status():
    token = await db_fetch_one(
        "SELECT updated_at FROM classroom_tokens WHERE id = ?", (_token_row_id(),)
    )
    return {
        "configured": _is_configured(),
        "connected": token is not None,
        "connected_at": token["updated_at"] if token else None,
    }


@router.get("/oauth/start")
async def start_oauth():
    if not _is_configured():
        raise ConfigurationError(
            "Set GOOGLE_CLASSROOM_CLIENT_ID and GOOGLE_CLASSROOM_CLIENT_SECRET in the backend environment."
        )
    state = secrets.token_urlsafe(32)
    state_hash = hashlib.sha256(state.encode()).hexdigest()
    cutoff = (datetime.now(timezone.utc) - OAUTH_STATE_TTL).isoformat()
    if _use_postgres():
        uid = get_active_user_id()
        await db_execute("DELETE FROM classroom_oauth_states WHERE created_at < ?", (cutoff,))
        await db_execute(
            "INSERT INTO classroom_oauth_states (state_hash, user_id, created_at) VALUES (?, ?, ?)",
            (state_hash, uid, now_iso()),
        )
    else:
        async with db_connection() as conn:
            await conn.execute("DELETE FROM classroom_oauth_states WHERE created_at < ?", (cutoff,))
            await conn.execute(
                "INSERT INTO classroom_oauth_states (state_hash, created_at) VALUES (?, ?)",
                (state_hash, now_iso()),
            )
            await conn.commit()
    authorization_url = GOOGLE_AUTH_URL + "?" + urlencode(
        {
            "client_id": _client_id(),
            "redirect_uri": _redirect_uri(),
            "response_type": "code",
            "scope": CLASSROOM_SCOPES,
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "select_account consent",
            "state": state,
        }
    )
    return {"authorization_url": authorization_url}


@router.get("/oauth/callback")
async def oauth_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    if not state:
        return _frontend_redirect("error")
    state_hash = hashlib.sha256(state.encode()).hexdigest()
    cutoff = (datetime.now(timezone.utc) - OAUTH_STATE_TTL).isoformat()
    state_user_id: str | None = None
    if _use_postgres():
        from services.supabase.client import get_pg_pool

        pool = await get_pg_pool()
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "DELETE FROM public.classroom_oauth_states "
                    "WHERE state_hash = %s AND created_at >= %s RETURNING user_id",
                    (state_hash, cutoff),
                )
                row = await cur.fetchone()
            await conn.commit()
        valid_state = row is not None
        if row:
            state_user_id = str(row.get("user_id") or "") or None
    else:
        async with db_connection() as conn:
            cursor = await conn.execute(
                "DELETE FROM classroom_oauth_states WHERE state_hash = ? AND created_at >= ?",
                (state_hash, cutoff),
            )
            await conn.commit()
            valid_state = cursor.rowcount == 1
    if not valid_state:
        return _frontend_redirect("invalid_state")
    if error or not code:
        return _frontend_redirect("denied")
    try:
        token = await _token_request(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": _redirect_uri(),
            }
        )
    except (ConfigurationError, ExternalServiceError) as exc:
        logger.warning(f"Google Classroom OAuth callback failed: {exc}")
        return _frontend_redirect("error")
    await _save_token(token, user_id=state_user_id)
    return _frontend_redirect("connected")


@router.delete("/connection")
async def disconnect_classroom():
    await db_execute("DELETE FROM classroom_tokens WHERE id = ?", (_token_row_id(),))
    return {"disconnected": True}


@router.get("/courses")
async def list_courses():
    courses = await _list_pages(
        "courses",
        "courses",
        {"studentId": "me", "courseStates": "ACTIVE"},
    )
    return [
        {
            "id": course.get("id"),
            "name": course.get("name", "Untitled course"),
            "section": course.get("section"),
            "description": course.get("description"),
            "alternate_link": course.get("alternateLink"),
        }
        for course in courses
        if course.get("id")
    ]


@router.get("/courses/{course_id}/coursework")
async def list_coursework(course_id: str, subject_id: str | None = None):
    encoded_course = quote(course_id, safe="")
    coursework = await _list_pages(f"courses/{encoded_course}/courseWork", "courseWork")
    try:
        materials = await _list_pages(
            f"courses/{encoded_course}/courseWorkMaterials", "courseWorkMaterial"
        )
    except ExternalServiceError as exc:
        if "(403)" in str(exc):
            raise ExternalServiceError(
                "Missing permission to read class notes/materials. Click Disconnect and Connect Google Classroom again, and check all permission boxes."
            ) from exc
        logger.warning("Could not fetch courseWorkMaterials: {}", exc)
        materials = []

    imported_ids: set[str] = set()
    if subject_id:
        rows = await db_fetch_all(
            """
            SELECT coursework_id FROM classroom_imports
            WHERE course_id = ? AND subject_id = ?
            """,
            (course_id, subject_id),
        )
        imported_ids = {row["coursework_id"] for row in rows}

    combined = [
        ("assignment", item) for item in coursework if item.get("id")
    ] + [
        ("material", item) for item in materials if item.get("id")
    ]

    return [
        {
            "id": item.get("id"),
            "course_id": course_id,
            "item_type": item_type,
            "title": item.get("title", "Untitled coursework" if item_type == "assignment" else "Untitled material"),
            "description": item.get("description"),
            "state": item.get("state"),
            "due_date": item.get("dueDate"),
            "materials": item.get("materials")
            if isinstance(item.get("materials"), list)
            else [],
            "alternate_link": item.get("alternateLink"),
            "already_imported": item.get("id") in imported_ids,
        }
        for item_type, item in combined
    ]


@router.post("/import")
async def import_coursework(
    payload: ImportCourseworkRequest,
    background_tasks: BackgroundTasks,
):
    uid = get_active_user_id()

    def _emit_import(
        *,
        lifecycle: str,
        mode: str = "determinate",
        percent: float,
        stage: str,
        stage_label: str,
        description: str | None = None,
        stage_min: float | None = None,
        stage_max: float | None = None,
        error: str | None = None,
    ) -> None:
        progress_broker.emit(
            payload.operation_id,
            user_id=uid,
            operation_type="classroom_import",
            lifecycle=lifecycle,  # type: ignore[arg-type]
            mode=mode,  # type: ignore[arg-type]
            percent=percent,
            stage=stage,
            stage_label=stage_label,
            description=description,
            stage_min=stage_min,
            stage_max=stage_max,
            error=error,
            result_id=payload.coursework_id,
        )

    _emit_import(
        lifecycle="preparing",
        percent=10.0,
        stage="connecting",
        stage_label="Checking Google Classroom item",
        description="Verifying subject and checking for prior imports...",
    )

    subject = await db_fetch_one(
        "SELECT id FROM subjects WHERE id = ? AND user_id = ?",
        (payload.subject_id, uid),
    )
    if not subject:
        _emit_import(
            lifecycle="failed",
            percent=10.0,
            stage="failed",
            stage_label="Subject not found",
            error=f"Subject '{payload.subject_id}' not found",
        )
        raise NotFoundError(f"Subject '{payload.subject_id}' not found")

    if _use_postgres():
        from services.supabase.documents import (
            create_and_upload_document,
            get_user_document,
            process_supabase_document,
        )

        existing_imp = await db_fetch_one(
            "SELECT document_id FROM public.classroom_imports WHERE coursework_id = ? AND subject_id = ?",
            (payload.coursework_id, payload.subject_id),
        )
        if existing_imp:
            existing_doc = await get_user_document(str(existing_imp["document_id"]), user_id=uid)
            att_rows = await db_fetch_all(
                "SELECT document_id FROM public.classroom_import_attachments "
                "WHERE coursework_id = ? AND subject_id = ?",
                (payload.coursework_id, payload.subject_id),
            )
            att_docs = [
                await get_user_document(str(r["document_id"]), user_id=uid)
                for r in att_rows
            ]
            _emit_import(
                lifecycle="completed",
                percent=100.0,
                stage="completed",
                stage_label="Already imported",
                description="Coursework and attachments were already linked to this subject.",
            )
            return {
                "already_imported": True,
                "imported_materials": [existing_doc, *att_docs],
                "imported_attachment_count": len(att_docs),
            }
    else:
        existing = await db_fetch_one(
            """
            SELECT m.id, m.subject_id, m.title, m.file_name, m.file_type, m.file_size,
                   m.page_count, m.processing_status, m.processing_error, m.created_at, m.updated_at
            FROM classroom_imports i
            JOIN study_materials m ON m.id = i.material_id
            WHERE i.coursework_id = ? AND i.subject_id = ?
            """,
            (payload.coursework_id, payload.subject_id),
        )
        if existing:
            attachments = await db_fetch_all(
                """
                SELECT m.id, m.subject_id, m.title, m.file_name, m.file_type, m.file_size,
                       m.page_count, m.processing_status, m.processing_error, m.created_at, m.updated_at
                FROM classroom_import_attachments a
                JOIN study_materials m ON m.id = a.material_id
                WHERE a.coursework_id = ? AND a.subject_id = ?
                ORDER BY m.created_at
                """,
                (payload.coursework_id, payload.subject_id),
            )
            _emit_import(
                lifecycle="completed",
                percent=100.0,
                stage="completed",
                stage_label="Already imported",
                description="Coursework and attachments were already linked to this subject.",
            )
            return {
                "already_imported": True,
                "imported_materials": [existing, *attachments],
                "imported_attachment_count": len(attachments),
            }

    _emit_import(
        lifecycle="processing",
        mode="stage_estimated",
        percent=22.0,
        stage="fetching_coursework",
        stage_label="Fetching coursework metadata from Classroom",
        description="Retrieving assignment instructions and attachment list...",
        stage_min=22.0,
        stage_max=40.0,
    )

    course_id = quote(payload.course_id, safe="")
    coursework_id = quote(payload.coursework_id, safe="")
    course = await _classroom_get(f"courses/{course_id}")
    endpoint = "courseWorkMaterials" if payload.item_type == "material" else "courseWork"
    coursework = await _classroom_get(f"courses/{course_id}/{endpoint}/{coursework_id}")
    content = _format_coursework_material(course, coursework)

    uploads_root = Path(UPLOADS_FOLDER).resolve()
    now = now_iso()
    assignment_title = str(coursework.get("title") or "Google Classroom coursework").strip()
    drive_ids = _coursework_drive_file_ids(coursework)
    drive_attachments = []
    for idx, drive_file_id in enumerate(drive_ids, start=1):
        dl_pct = 42.0 + ((idx - 1) / max(1, len(drive_ids))) * 32.0
        _emit_import(
            lifecycle="processing",
            percent=round(dl_pct, 1),
            stage="downloading_attachments",
            stage_label=f"Downloading attachment {idx} of {len(drive_ids)}",
            description="Saving Google Drive file for study indexing...",
        )
        attachment = await _download_drive_attachment(drive_file_id)
        if attachment:
            drive_attachments.append(attachment)

    _emit_import(
        lifecycle="finalizing",
        percent=82.0,
        stage="saving_materials",
        stage_label="Saving imported materials & queueing indexing",
        description=f"Preparing {1 + len(drive_attachments)} item(s)...",
    )

    content_items: list[dict[str, Any]] = [
        {
            "title": assignment_title,
            "file_type": "txt",
            "content": content.encode("utf-8"),
            "drive_file_id": None,
        }
    ]
    for attachment in drive_attachments:
        content_items.append(
            {
                "title": f"{assignment_title} - {attachment['title']}",
                "file_type": attachment["file_type"],
                "content": attachment["content"],
                "drive_file_id": attachment["drive_file_id"],
            }
        )

    if _use_postgres():
        from services.supabase.documents import (
            create_and_upload_document,
            process_supabase_document,
        )

        imported_docs: list[dict[str, Any]] = []
        for item in content_items:
            ext = item["file_type"]
            mime_guess = "application/pdf" if ext == "pdf" else "text/plain"
            safe_slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", item["title"])[:60] or "classroom_note"
            doc, is_dup = await create_and_upload_document(
                user_id=uid,
                subject_id=payload.subject_id,
                title=item["title"],
                raw_bytes=item["content"],
                original_filename=f"{safe_slug}.{ext}",
                declared_mime=mime_guess,
            )
            imported_docs.append({**doc, "drive_file_id": item["drive_file_id"]})
            if not is_dup:
                background_tasks.add_task(
                    process_supabase_document,
                    document_id=doc["id"],
                    user_id=uid,
                    raw_bytes=item["content"],
                    extraction_mode="auto",
                )

        note_doc = imported_docs[0]
        await db_execute(
            """
            INSERT INTO public.classroom_imports (
                course_id, coursework_id, subject_id, document_id, imported_at
            ) VALUES (?, ?, ?, ?::uuid, ?)
            ON CONFLICT (coursework_id, subject_id) DO NOTHING
            """,
            (payload.course_id, payload.coursework_id, payload.subject_id, note_doc["id"], now),
        )
        for doc in imported_docs[1:]:
            await db_execute(
                """
                INSERT INTO public.classroom_import_attachments (
                    coursework_id, subject_id, drive_file_id, document_id
                ) VALUES (?, ?, ?, ?::uuid)
                ON CONFLICT (coursework_id, subject_id, drive_file_id) DO NOTHING
                """,
                (payload.coursework_id, payload.subject_id, doc["drive_file_id"], doc["id"]),
            )
        _emit_import(
            lifecycle="completed",
            percent=100.0,
            stage="completed",
            stage_label="Import complete",
            description=f"Imported {len(imported_docs)} item(s). Background indexing started.",
        )
        return {
            "already_imported": False,
            "imported_materials": [
                {k: v for k, v in d.items() if k != "drive_file_id"} for d in imported_docs
            ],
            "imported_attachment_count": len(drive_attachments),
        }

    imported_materials: list[dict[str, Any]] = []
    for item in content_items:
        material_id = new_id("mat")
        file_name = f"{material_id}.{item['file_type']}"
        destination = (uploads_root / file_name).resolve()
        if not destination.is_relative_to(uploads_root):
            raise HTTPException(status_code=400, detail="Invalid imported material path.")
        destination.write_bytes(item["content"])
        material = {
            "id": material_id,
            "subject_id": payload.subject_id,
            "title": item["title"],
            "file_name": file_name,
            "file_type": item["file_type"],
            "file_path": str(destination),
            "file_size": len(item["content"]),
            "page_count": 0,
            "processing_status": "pending",
            "processing_error": None,
            "created_at": now,
            "updated_at": now,
            "drive_file_id": item["drive_file_id"],
        }
        await db_execute(
            """
            INSERT INTO study_materials (
                id, subject_id, title, file_name, file_type, file_path,
                file_size, page_count, processing_status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'pending', ?, ?)
            """,
            (
                material["id"],
                material["subject_id"],
                material["title"],
                material["file_name"],
                material["file_type"],
                material["file_path"],
                material["file_size"],
                now,
                now,
            ),
        )
        imported_materials.append(material)

    note = imported_materials[0]
    await db_execute(
        """
        INSERT INTO classroom_imports (
            course_id, coursework_id, subject_id, material_id, imported_at
        ) VALUES (?, ?, ?, ?, ?)
        """,
        (payload.course_id, payload.coursework_id, payload.subject_id, note["id"], now),
    )
    for material in imported_materials[1:]:
        await db_execute(
            """
            INSERT INTO classroom_import_attachments (
                coursework_id, subject_id, drive_file_id, material_id
            ) VALUES (?, ?, ?, ?)
            """,
            (
                payload.coursework_id,
                payload.subject_id,
                material["drive_file_id"],
                material["id"],
            ),
        )
    for material in imported_materials:
        background_tasks.add_task(
            extract_and_index_material,
            material["id"],
            payload.subject_id,
            material["file_path"],
            auto_embed=True,
            extraction_mode="auto",
        )
    _emit_import(
        lifecycle="completed",
        percent=100.0,
        stage="completed",
        stage_label="Import complete",
        description=f"Imported {len(imported_materials)} item(s). Background indexing started.",
    )
    return {
        "already_imported": False,
        "imported_materials": [
            {key: value for key, value in material.items() if key != "file_path"}
            for material in imported_materials
        ],
        "imported_attachment_count": len(drive_attachments),
    }
