"""Security, validation, compression, secret-redaction, and live Supabase RLS tests."""

import io
import os
import uuid
from pathlib import Path

import httpx
import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from nova_study.ai.security import redact_secrets
from nova_study.exceptions import InvalidInputError, UnsupportedTypeException
from services.supabase.storage import (
    build_storage_path,
    maybe_compress_for_storage,
    sanitize_original_filename,
    validate_upload_file,
)


def test_file_validation_rejects_malicious_and_spoofed_uploads():
    # Executable masquerading as PDF
    with pytest.raises((InvalidInputError, UnsupportedTypeException)):
        validate_upload_file(b"MZ\x90\x00not-really-a-pdf", "lecture.pdf")

    # Executable binary
    with pytest.raises(UnsupportedTypeException):
        validate_upload_file(b"MZ\x90\x00...", "payload.exe")

    # Unsupported extension
    with pytest.raises(UnsupportedTypeException):
        validate_upload_file(b"hello", "archive.zip")

    # Legacy .ppt rejected cleanly
    with pytest.raises(UnsupportedTypeException):
        validate_upload_file(b"\xd0\xcf\x11\xe0", "old_slides.ppt")

    # Valid PDF header accepted and path-traversal stripped
    safe_name, ext, mime = validate_upload_file(b"%PDF-1.7\n1 0 obj\n", "../../etc/passwd/notes.pdf")
    assert safe_name == "notes.pdf"
    assert ext == ".pdf"
    assert mime == "application/pdf"


def test_storage_path_prevents_traversal():
    path = build_storage_path("user_123", "doc_456", ".pdf")
    assert path == "user_123/doc_456/original.pdf"

    with pytest.raises(InvalidInputError):
        build_storage_path("../evil", "doc_456", ".pdf")

    assert sanitize_original_filename("../../my notes?.pdf") == "my notes_.pdf"


def test_intelligent_compression_skips_already_compressed_and_compresses_text():
    # Already compressed formats must NEVER be re-compressed
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".pdf", ".docx", ".pptx"):
        comp, size = maybe_compress_for_storage(b"A" * 5000, ext)
        assert comp is None and size is None

    # Repetitive large text compresses significantly (>= 10% reduction)
    raw_txt = ("Machine learning discovers patterns in datasets.\n" * 60).encode("utf-8")
    comp_txt, comp_size = maybe_compress_for_storage(raw_txt, ".txt")
    assert comp_txt is not None and comp_size is not None
    assert comp_size < len(raw_txt) * 0.9


def test_secret_redaction_covers_supabase_credentials_and_signed_urls():
    fake_db = "postgresql://postgres.proj:SuperSecretPgPass99@aws-1.pooler.supabase.com:5432/postgres"
    fake_srv = "sb_secret_TestPrivilegedSecretKey123456"
    signed = "https://proj.supabase.co/storage/v1/object/sign/user-documents/u/d/original.pdf?token=eyJhbGciOiJIUzI1NiJ9.abc123.sig456"

    redacted = redact_secrets(f"Failed connecting {fake_db} with {fake_srv} url={signed}")
    assert "SuperSecretPgPass99" not in redacted
    assert fake_srv not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "token=[REDACTED]" in redacted


def test_privileged_credentials_absent_from_frontend_source():
    frontend_src = Path("frontend/src")
    forbidden_patterns = (
        "SUPABASE_SERVICE_ROLE_KEY",
        "SUPABASE_DB_URL",
        "sb_secret_",
        "ADITYAGAYHAI",
    )
    for file_path in frontend_src.rglob("*"):
        if file_path.is_file() and file_path.suffix in (".ts", ".tsx", ".js", ".jsx", ".mjs"):
            content = file_path.read_text(encoding="utf-8", errors="ignore")
            for pat in forbidden_patterns:
                assert pat not in content, f"Forbidden secret pattern '{pat}' found in {file_path}"


@pytest.mark.skipif(
    os.environ.get("RUN_LIVE_SUPABASE_TESTS") != "1",
    reason="Set RUN_LIVE_SUPABASE_TESTS=1 to run live multi-user Supabase Auth/RLS/Storage/pgvector tests",
)
@pytest.mark.asyncio
async def test_live_supabase_multi_user_rls_storage_pgvector_and_rag():
    """End-to-end live verification against Supabase Auth, Storage, PostgreSQL, pgvector, and RLS."""
    load_dotenv(".env", override=True)
    os.environ["NOVA_STUDY_FORCE_SQLITE"] = "0"

    from api.main import app
    from services.supabase.client import (
        close_pg_pool,
        get_supabase_admin_client,
        get_supabase_anon_key,
        get_supabase_url,
    )
    from supabase import create_client

    admin = get_supabase_admin_client()
    supa_url = get_supabase_url()
    anon_key = get_supabase_anon_key()

    tag = uuid.uuid4().hex[:8]
    email_a = f"nova_rls_a_{tag}@example.com"
    email_b = f"nova_rls_b_{tag}@example.com"
    pw = f"NovaTest!{tag}99"

    user_a = admin.auth.admin.create_user({"email": email_a, "password": pw, "email_confirm": True}).user
    user_b = admin.auth.admin.create_user({"email": email_b, "password": pw, "email_confirm": True}).user
    uid_a = str(user_a.id)
    uid_b = str(user_b.id)

    try:
        client_a = create_client(supa_url, anon_key)
        sess_a = client_a.auth.sign_in_with_password({"email": email_a, "password": pw}).session
        jwt_a = sess_a.access_token

        client_b = create_client(supa_url, anon_key)
        sess_b = client_b.auth.sign_in_with_password({"email": email_b, "password": pw}).session
        jwt_b = sess_b.access_token

        headers_a = {"Authorization": f"Bearer {jwt_a}"}
        headers_b = {"Authorization": f"Bearer {jwt_b}"}

        with TestClient(app) as api:
            # 0. Unauthenticated request rejected with 401
            unauth = api.get("/api/materials")
            assert unauth.status_code == 401

            # 1. User A creates a subject & uploads a study document
            sub_resp = api.post(
                "/api/subjects",
                headers=headers_a,
                json={"name": f"Supabase ML {tag}", "description": "Multi-user RLS test"},
            )
            assert sub_resp.status_code == 200
            subject_a_id = sub_resp.json()["id"]

            sample_notes = (
                "Gradient Descent Optimization\n\n"
                "Gradient descent updates model parameters iteratively in the opposite direction "
                "of the loss function gradient using a step size called the learning rate.\n"
            ).encode("utf-8")

            up_resp = api.post(
                "/api/materials/upload",
                headers=headers_a,
                data={"subject_id": subject_a_id, "title": "GD_Notes", "process_async": "false"},
                files={"file": ("gd_notes.txt", io.BytesIO(sample_notes), "text/plain")},
            )
            assert up_resp.status_code == 200
            doc_a = up_resp.json()
            doc_a_id = doc_a["id"]
            assert doc_a["status"] == "ready"
            assert doc_a["chunk_count"] >= 1
            assert doc_a["compressed_size"] is not None  # .txt intelligently compressed

            # 2. User A can retrieve their document, signed URL, and download content
            list_a = api.get("/api/materials", headers=headers_a)
            assert list_a.status_code == 200
            assert any(d["id"] == doc_a_id for d in list_a.json())

            signed_resp = api.get(f"/api/materials/{doc_a_id}/signed-url", headers=headers_a)
            assert signed_resp.status_code == 200
            signed_url = signed_resp.json()["signed_url"]
            dl = httpx.get(signed_url, timeout=15)
            assert dl.status_code == 200
            assert b"Gradient Descent Optimization" in dl.content

            # Public unauthenticated URL without token must fail (private bucket)
            public_probe = httpx.get(
                f"{supa_url}/storage/v1/object/public/user-documents/{doc_a['storage_path']}",
                timeout=10,
            )
            assert public_probe.status_code in (400, 403, 404)

            # 3. User B CANNOT see, open, reprocess, or delete User A's document via API
            list_b = api.get("/api/materials", headers=headers_b)
            assert list_b.status_code == 200
            assert all(d["id"] != doc_a_id for d in list_b.json())
            assert api.get(f"/api/materials/{doc_a_id}", headers=headers_b).status_code == 404
            assert api.get(f"/api/materials/{doc_a_id}/signed-url", headers=headers_b).status_code == 404
            assert api.delete(f"/api/materials/{doc_a_id}", headers=headers_b).status_code == 404
            assert api.get(f"/api/subjects/{subject_a_id}", headers=headers_b).status_code == 404

            # 4. Direct PostgREST & Storage RLS checks using User B's JWT
            rls_docs_b = httpx.get(
                f"{supa_url}/rest/v1/documents?select=id",
                headers={"apikey": anon_key, "Authorization": f"Bearer {jwt_b}"},
                timeout=10,
            )
            assert rls_docs_b.status_code == 200
            assert rls_docs_b.json() == []

            rls_chunks_b = httpx.get(
                f"{supa_url}/rest/v1/document_chunks?select=id",
                headers={"apikey": anon_key, "Authorization": f"Bearer {jwt_b}"},
                timeout=10,
            )
            assert rls_chunks_b.status_code == 200
            assert rls_chunks_b.json() == []

            # Even if User B spoofs p_user_id = uid_a on match_document_chunks RPC, RLS/auth.uid() blocks it
            zero_vec = "[" + ",".join(["0.0"] * 3072) + "]"
            rpc_spoof = httpx.post(
                f"{supa_url}/rest/v1/rpc/match_document_chunks",
                headers={
                    "apikey": anon_key,
                    "Authorization": f"Bearer {jwt_b}",
                    "Content-Type": "application/json",
                },
                json={"query_embedding": zero_vec, "match_count": 5, "p_user_id": uid_a},
                timeout=15,
            )
            assert rpc_spoof.status_code == 200
            assert rpc_spoof.json() == []

            # Storage RLS check: User B cannot download User A's object directly
            storage_b = httpx.get(
                f"{supa_url}/storage/v1/object/authenticated/user-documents/{doc_a['storage_path']}",
                headers={"apikey": anon_key, "Authorization": f"Bearer {jwt_b}"},
                timeout=10,
            )
            assert storage_b.status_code in (400, 403, 404)

            # 5. Reprocessing must remain idempotent (no duplicate chunks)
            initial_chunks = doc_a["chunk_count"]
            reproc = api.post(
                f"/api/materials/{doc_a_id}/reprocess?force_reextract=true",
                headers=headers_a,
            )
            assert reproc.status_code == 200
            assert reproc.json()["chunk_count"] == initial_chunks

            # 6. User A asks AI Tutor grounded in their Supabase document and gets page citation
            if os.environ.get("GEMINI_API_KEY") or os.environ.get("GROQ_API_KEY"):
                tutor_resp = api.post(
                    "/api/tutor/message",
                    headers=headers_a,
                    json={
                        "message": "What is the learning rate in gradient descent according to my notes?",
                        "subject_id": subject_a_id,
                        "material_id": doc_a_id,
                        "explanation_depth": "simple",
                    },
                )
                assert tutor_resp.status_code == 200
                tdata = tutor_resp.json()
                assert len(tdata["citations"]) >= 1
                assert tdata["citations"][0]["page_number"] == 1

            # 7. Complete deletion removes storage object, chunks, embeddings, and document row
            del_resp = api.delete(f"/api/materials/{doc_a_id}", headers=headers_a)
            assert del_resp.status_code == 200
            assert api.get(f"/api/materials/{doc_a_id}", headers=headers_a).status_code == 404
            remaining_objs = admin.storage.from_("user-documents").list(f"{uid_a}/{doc_a_id}")
            assert remaining_objs == []
    finally:
        await close_pg_pool()
        try:
            admin.auth.admin.delete_user(uid_a)
        except Exception:
            pass
        try:
            admin.auth.admin.delete_user(uid_b)
        except Exception:
            pass
