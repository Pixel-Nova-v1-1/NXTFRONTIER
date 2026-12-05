from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from api.main import app
from nova_study.database.connection import db_fetch_all, db_fetch_one
from nova_study.database.migrations import run_migrations


def test_classroom_redirect_uri_uses_render_url_when_not_explicitly_configured(monkeypatch):
    from api.routers.classroom import _redirect_uri

    monkeypatch.delenv("GOOGLE_CLASSROOM_REDIRECT_URI", raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://nova-study-api.onrender.com/")

    assert _redirect_uri() == "https://nova-study-api.onrender.com/api/classroom/oauth/callback"


def test_classroom_redirect_uri_prefers_explicit_configuration(monkeypatch):
    from api.routers.classroom import _redirect_uri

    monkeypatch.setenv(
        "GOOGLE_CLASSROOM_REDIRECT_URI",
        "https://api.example.com/api/classroom/oauth/callback",
    )
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://another-api.onrender.com")

    assert _redirect_uri() == "https://api.example.com/api/classroom/oauth/callback"


@pytest.fixture
def classroom_db(tmp_path, monkeypatch):
    database_path = tmp_path / "classroom_test.db"
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setenv("DATABASE_PATH", str(database_path))
    monkeypatch.setattr("nova_study.config.DATABASE_PATH", str(database_path))
    monkeypatch.setattr("api.routers.classroom.UPLOADS_FOLDER", str(uploads))
    monkeypatch.setattr("api.routers.materials.UPLOADS_FOLDER", str(uploads))
    monkeypatch.setenv("NOVA_STUDY_PASSWORD", "")
    return database_path


@pytest.mark.asyncio
async def test_classroom_oauth_state_is_one_time_and_tokens_are_persisted(
    classroom_db, monkeypatch
):
    await run_migrations()
    monkeypatch.setenv("GOOGLE_CLASSROOM_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("GOOGLE_CLASSROOM_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv(
        "GOOGLE_CLASSROOM_REDIRECT_URI",
        "http://localhost:5055/api/classroom/oauth/callback",
    )

    token = {
        "access_token": "classroom-access-token",
        "refresh_token": "classroom-refresh-token",
        "expires_at": 4_000_000_000,
    }
    with TestClient(app) as client:
        start = client.get("/api/classroom/oauth/start")
        assert start.status_code == 200
        authorization_params = parse_qs(urlparse(start.json()["authorization_url"]).query)
        state = authorization_params["state"][0]
        assert authorization_params["prompt"] == ["select_account consent"]
        assert "https://www.googleapis.com/auth/drive.readonly" in authorization_params["scope"][0]

        with (
            patch("api.routers.classroom._token_request", new=AsyncMock(return_value=token)),
            patch("api.routers.classroom._encrypt_token", return_value="encrypted-token-data"),
        ):
            callback = client.get(
                "/api/classroom/oauth/callback",
                params={"code": "authorization-code", "state": state},
                follow_redirects=False,
            )
        assert callback.status_code == 303
        assert "classroom=connected" in callback.headers["location"]

        stored = await db_fetch_one(
            "SELECT encrypted_token FROM classroom_tokens WHERE id = 'default'"
        )
        assert stored is not None
        assert stored["encrypted_token"] == "encrypted-token-data"
        assert client.get("/api/classroom/status").json()["connected"] is True

        replay = client.get(
            "/api/classroom/oauth/callback",
            params={"code": "authorization-code", "state": state},
            follow_redirects=False,
        )
        assert "classroom=invalid_state" in replay.headers["location"]


def test_classroom_tokens_are_encrypted_when_fernet_is_available(monkeypatch):
    from api.routers.classroom import _decrypt_token, _encrypt_token

    monkeypatch.setenv("GOOGLE_CLASSROOM_CLIENT_ID", "test-client-id")
    monkeypatch.setenv("GOOGLE_CLASSROOM_CLIENT_SECRET", "test-client-secret")
    token = {"access_token": "private-token", "expires_at": 1234}

    encrypted = _encrypt_token(token)

    assert "private-token" not in encrypted
    assert encrypted.startswith(("fernet:", "dpapi:"))
    assert _decrypt_token(encrypted) == token


def test_classroom_assignment_import_text_includes_description_and_attached_links():
    from api.routers.classroom import _format_coursework_material

    content = _format_coursework_material(
        {"name": "Biology"},
        {
            "title": "Cell structure",
            "description": "Review the cell diagram.",
            "materials": [
                {
                    "driveFile": {
                        "driveFile": {
                            "title": "Cell diagram",
                            "alternateLink": "https://drive.google.com/file/d/example",
                        }
                    }
                },
                {"link": {"title": "Reading", "url": "https://example.com/reading"}},
            ],
        },
    )

    assert "Google Classroom course: Biology" in content
    assert "Review the cell diagram." in content
    assert "https://drive.google.com/file/d/example" in content
    assert "https://example.com/reading" in content


@pytest.mark.asyncio
async def test_drive_attachments_download_google_docs_and_pdfs(monkeypatch):
    from api.routers.classroom import (
        GOOGLE_DRIVE_API_URL,
        _download_drive_attachment,
    )

    metadata = AsyncMock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "id": "doc-id",
                    "name": "Lecture notes",
                    "mimeType": "application/vnd.google-apps.document",
                },
            ),
            httpx.Response(
                200,
                json={
                    "id": "pdf-id",
                    "name": "Handout",
                    "mimeType": "application/pdf",
                    "size": "5",
                },
            ),
        ]
    )
    download = AsyncMock(side_effect=[b"Google Docs text", b"%PDF-1.7"])
    monkeypatch.setattr("api.routers.classroom._google_api_get", metadata)
    monkeypatch.setattr("api.routers.classroom._google_api_download", download)

    doc = await _download_drive_attachment("doc-id")
    pdf = await _download_drive_attachment("pdf-id")

    assert doc is not None and doc["file_type"] == "txt"
    assert doc["content"] == b"Google Docs text"
    assert download.await_args_list[0].args[0] == (
        f"{GOOGLE_DRIVE_API_URL}/files/doc-id/export"
    )
    assert download.await_args_list[0].args[1] == {"mimeType": "text/plain"}
    assert pdf is not None and pdf["file_type"] == "pdf"
    assert pdf["content"] == b"%PDF-1.7"
    assert download.await_args_list[1].args[1]["alt"] == "media"


@pytest.mark.asyncio
async def test_import_assignment_creates_note_and_attached_materials(
    classroom_db, monkeypatch
):
    await run_migrations()
    with TestClient(app) as client:
        subject = client.post("/api/subjects", json={"name": "Physics"}).json()
        coursework_response = {
            "title": "Motion revision",
            "description": "Review these notes before class.",
            "materials": [
                {"driveFile": {"driveFile": {"id": "doc-id"}}},
                {"driveFile": {"driveFile": {"id": "pdf-id"}}},
            ],
        }
        monkeypatch.setattr(
            "api.routers.classroom._classroom_get",
            AsyncMock(
                side_effect=[
                    {"name": "Physics"},
                    coursework_response,
                ]
            ),
        )
        drive_download = AsyncMock(
            side_effect=[
                {
                    "drive_file_id": "doc-id",
                    "title": "Lecture notes",
                    "file_type": "txt",
                    "content": b"Newton's laws",
                },
                {
                    "drive_file_id": "pdf-id",
                    "title": "Class handout",
                    "file_type": "pdf",
                    "content": b"%PDF-1.7",
                },
            ]
        )
        monkeypatch.setattr("api.routers.classroom._download_drive_attachment", drive_download)
        monkeypatch.setattr(
            "api.routers.classroom.extract_and_index_material",
            AsyncMock(),
        )

        response = client.post(
            "/api/classroom/import",
            json={
                "course_id": "course-1",
                "coursework_id": "work-1",
                "subject_id": subject["id"],
            },
        )

        assert response.status_code == 200
        imported = response.json()
        assert imported["already_imported"] is False
        assert imported["imported_attachment_count"] == 2
        assert [item["file_type"] for item in imported["imported_materials"]] == [
            "txt",
            "txt",
            "pdf",
        ]
        note_row = await db_fetch_one(
            "SELECT file_path FROM study_materials WHERE id = ?",
            (imported["imported_materials"][0]["id"],),
        )
        assert note_row is not None
        assert "Review these notes" in Path(note_row["file_path"]).read_text(encoding="utf-8")

        linked_attachments = await db_fetch_all(
            "SELECT drive_file_id FROM classroom_import_attachments ORDER BY drive_file_id"
        )
        assert [row["drive_file_id"] for row in linked_attachments] == ["doc-id", "pdf-id"]

        duplicate = client.post(
            "/api/classroom/import",
            json={
                "course_id": "course-1",
                "coursework_id": "work-1",
                "subject_id": subject["id"],
            },
        )
        assert duplicate.status_code == 200
        assert duplicate.json()["already_imported"] is True
        assert duplicate.json()["imported_attachment_count"] == 2
        assert drive_download.await_count == 2
