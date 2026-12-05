"""Comprehensive unit, integration, and acceptance tests for Nova Study."""

import asyncio
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from pptx import Presentation

from api.main import app
from nova_study.config import DEFAULT_USER_ID
from nova_study.database.connection import db_fetch_all
from nova_study.database.migrations import run_migrations
from nova_study.exceptions import QuotaExhaustedError
from nova_study.ingestion.extractors import extract_study_file
from nova_study.learning.mastery import calculate_mastery_metrics, record_concept_attempt


@pytest.fixture()
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_nova_study.db"
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setattr("nova_study.config.DATABASE_PATH", str(db_file))
    monkeypatch.setattr("nova_study.config.UPLOADS_FOLDER", str(uploads_dir))
    monkeypatch.setattr("api.routers.materials.UPLOADS_FOLDER", str(uploads_dir))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("NVIDIA_API_KEY", "")
    return db_file


def test_mastery_never_jumps_to_mastered_from_single_answer():
    acc1, score1, level1, _ = calculate_mastery_metrics(
        attempts_count=1, correct_count=1, repeated_mistakes_count=0
    )
    assert acc1 == 1.0
    assert score1 < 0.45
    assert level1 != "mastered"

    _, score4, level4, diff4 = calculate_mastery_metrics(
        attempts_count=4, correct_count=4, repeated_mistakes_count=0
    )
    assert score4 >= 0.75
    assert level4 == "mastered"
    assert diff4 == "hard"

    _, penalized, _, _ = calculate_mastery_metrics(
        attempts_count=4, correct_count=3, repeated_mistakes_count=3
    )
    assert penalized < score4


def test_extractors_preserve_page_and_slide_numbers(tmp_path):
    # TXT
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("Newton's second law states F = m * a.", encoding="utf-8")
    doc_txt = extract_study_file(str(txt_file))
    assert doc_txt.file_type == "txt"
    assert doc_txt.segments[0].page_number == 1

    # Markdown
    md_file = tmp_path / "calculus.md"
    md_file.write_text("# Limits\nLimits approach a value.\n\n# Derivatives\nRate of change.", encoding="utf-8")
    doc_md = extract_study_file(str(md_file))
    assert doc_md.file_type == "markdown"
    assert len(doc_md.segments) == 2
    assert doc_md.segments[1].section_title == "Derivatives"

    # PPTX
    pptx_file = tmp_path / "slides.pptx"
    prs = Presentation()
    slide1 = prs.slides.add_slide(prs.slide_layouts[1])
    slide1.shapes.title.text = "Linear Algebra"
    slide1.placeholders[1].text = "Vectors and matrices form vector spaces."
    slide2 = prs.slides.add_slide(prs.slide_layouts[1])
    slide2.shapes.title.text = "Eigenvalues"
    slide2.placeholders[1].text = "A v = lambda v defines eigenvectors."
    prs.save(str(pptx_file))
    doc_pptx = extract_study_file(str(pptx_file))
    assert doc_pptx.file_type == "pptx"
    assert doc_pptx.page_count == 2
    assert doc_pptx.segments[0].slide_number == 1
    assert doc_pptx.segments[1].slide_number == 2

    # DOCX
    docx_file = tmp_path / "biology.docx"
    d = DocxDocument()
    d.add_heading("Cell Respiration", level=1)
    d.add_paragraph("Mitochondria synthesize ATP during oxidative phosphorylation.")
    d.save(str(docx_file))
    doc_docx = extract_study_file(str(docx_file))
    assert doc_docx.file_type == "docx"
    assert "ATP" in doc_docx.full_text

    # PDF fixture from repository
    smoke_pdf = Path(__file__).parent / "fixtures" / "smoke-test.pdf"
    if smoke_pdf.exists():
        doc_pdf = extract_study_file(str(smoke_pdf))
        assert doc_pdf.file_type == "pdf"
        assert doc_pdf.page_count >= 1
        assert doc_pdf.segments[0].page_number == 1


def test_image_extraction_handles_clear_or_blank_gracefully(tmp_path):
    img_path = tmp_path / "diagram.png"
    img = Image.new("RGB", (400, 120), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 40), "E = mc^2", fill="black")
    img.save(str(img_path))
    # Should either extract text via RapidOCR or raise a clean FileOperationError if tiny text wasn't detected
    try:
        res = extract_study_file(str(img_path))
        assert res.file_type == "image"
    except Exception as exc:
        assert "OCR" in str(exc) or "readable text" in str(exc)


@pytest.mark.asyncio
async def test_subject_detail_fetches_related_data_concurrently(monkeypatch):
    from api.routers import subjects

    active_fetches = 0
    max_active_fetches = 0

    async def track_fetch():
        nonlocal active_fetches, max_active_fetches
        active_fetches += 1
        max_active_fetches = max(max_active_fetches, active_fetches)
        await asyncio.sleep(0)
        active_fetches -= 1

    async def fake_fetch_one(sql, params=()):
        await track_fetch()
        return {"id": "sub_test", "name": "Mathematics"}

    async def fake_fetch_all(sql, params=()):
        await track_fetch()
        return []

    monkeypatch.setattr(subjects, "db_fetch_one", fake_fetch_one)
    monkeypatch.setattr(subjects, "db_fetch_all", fake_fetch_all)
    monkeypatch.setattr(subjects, "_use_postgres", lambda: True)

    result = await subjects.get_subject("sub_test")

    assert max_active_fetches == 4
    assert result["materials"] == []
    assert result["concepts"] == []
    assert result["prerequisites"] == []


@pytest.mark.asyncio
async def test_subject_detail_sqlite_queries_keep_owner_scope(isolated_db):
    await run_migrations()
    with TestClient(app) as client:
        subject = client.post("/api/subjects", json={"name": "Mathematics"}).json()
        concept = client.post(
            f"/api/subjects/{subject['id']}/concepts",
            json={"name": "Algebra"},
        ).json()

        response = client.get(f"/api/subjects/{subject['id']}")

        assert response.status_code == 200
        detail = response.json()
        assert detail["concept_count"] == 1
        assert detail["concepts"][0]["id"] == concept["id"]
        assert detail["materials"] == []


@pytest.mark.asyncio
async def test_prerequisite_gating_blocks_advanced_recommendation(isolated_db):
    await run_migrations()
    with TestClient(app) as client:
        sub = client.post("/api/subjects", json={"name": "Mathematics", "description": "Core Math"}).json()
        c_alg = client.post(f"/api/subjects/{sub['id']}/concepts", json={"name": "Algebra", "difficulty": "easy"}).json()
        c_quad = client.post(f"/api/subjects/{sub['id']}/concepts", json={"name": "Quadratic Equations", "difficulty": "medium"}).json()
        client.post(
            "/api/prerequisites",
            json={"concept_id": c_quad["id"], "prerequisite_concept_id": c_alg["id"]},
        )

        # Record weak performance on Algebra
        await record_concept_attempt(concept_id=c_alg["id"], subject_id=sub["id"], is_correct=False)
        await record_concept_attempt(concept_id=c_alg["id"], subject_id=sub["id"], is_correct=False)

        path_res = client.get(f"/api/learning-path?subject_id={sub['id']}&refresh=true").json()
        rec_concepts = [r["concept_id"] for r in path_res["recommended"]]
        assert c_alg["id"] in rec_concepts
        assert c_quad["id"] not in rec_concepts
        alg_rec = next(r for r in path_res["recommended"] if r["concept_id"] == c_alg["id"])
        assert "prerequisite" in alg_rec["reason"].lower()


@pytest.mark.asyncio
async def test_end_to_end_student_acceptance_workflow(isolated_db, monkeypatch):
    """Verify full Section 13 acceptance workflow end-to-end."""
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-for-mocked-gemini")

    mocked_quiz_payload = {
        "title": "Linear Algebra Check",
        "questions": [
            {
                "question_type": "mcq",
                "concept_name": "Eigenvalues",
                "difficulty": "medium",
                "prompt": "Which equation defines an eigenvector v of matrix A?",
                "options": ["A v = lambda v", "A + v = 0", "det(A) = 1", "v^T v = 0"],
                "correct_answer": "A v = lambda v",
                "explanation": "By definition, A v = lambda v where lambda is the eigenvalue.",
                "source_reference": "Linear_Notes.pdf (p. 1)",
            },
            {
                "question_type": "true_false",
                "concept_name": "Determinants",
                "difficulty": "medium",
                "prompt": "An invertible square matrix has a non-zero determinant.",
                "options": ["True", "False"],
                "correct_answer": "True",
                "explanation": "A matrix is invertible if and only if its determinant is non-zero.",
                "source_reference": "Linear_Notes.pdf (p. 1)",
            },
        ],
    }

    mocked_tutor_payload = {
        "answer": "An eigenvector satisfies $A v = \\lambda v$ [Linear_Notes.pdf (p. 1)].",
        "suggested_followups": ["How do you compute eigenvalues using the characteristic polynomial?"],
    }

    with (
        patch("nova_study.ai.gemini_client.GeminiClient.embed_texts", new=AsyncMock(return_value=[[0.1, 0.2, 0.3]])),
        patch("nova_study.ai.gemini_client.GeminiClient.generate_json", new=AsyncMock(side_effect=[mocked_tutor_payload, mocked_quiz_payload])),
    ):
        with TestClient(app) as client:
            # 1. Create subject
            sub_resp = client.post("/api/subjects", json={"name": "Linear Algebra", "description": "Matrices & Spectra"})
            assert sub_resp.status_code == 200
            subject_id = sub_resp.json()["id"]

            # 2 & 3. Upload PDF (smoke-test.pdf or generated multi-page PDF) and index
            smoke_pdf = Path(__file__).parent / "fixtures" / "smoke-test.pdf"
            pdf_bytes = smoke_pdf.read_bytes()
            up_resp = client.post(
                "/api/materials/upload",
                data={"subject_id": subject_id, "title": "Linear_Notes.pdf", "process_async": "false"},
                files={"file": ("Linear_Notes.pdf", BytesIO(pdf_bytes), "application/pdf")},
            )
            assert up_resp.status_code == 200
            mat = up_resp.json()
            assert mat["processing_status"] == "completed"
            assert mat["page_count"] >= 1

            # 4 & 5. Ask AI Tutor -> grounded explanation with citation & tool timeline
            tutor_resp = client.post(
                "/api/tutor/message",
                json={
                    "message": "Explain eigenvectors from my notes",
                    "subject_id": subject_id,
                    "material_id": mat["id"],
                    "explanation_depth": "simple",
                },
            )
            assert tutor_resp.status_code == 200
            t_data = tutor_resp.json()
            assert "Linear_Notes.pdf" in t_data["answer"]
            assert len(t_data["citations"]) >= 1
            assert len(t_data["activity_timeline"]) >= 1

            # 6. Generate quiz from material
            qz_resp = client.post(
                "/api/assessments/generate",
                json={
                    "subject_id": subject_id,
                    "material_id": mat["id"],
                    "difficulty": "medium",
                    "num_questions": 2,
                    "question_types": ["mcq", "true_false"],
                },
            )
            assert qz_resp.status_code == 200
            quiz = qz_resp.json()
            assert quiz["question_count"] == 2

            # 7 & 8. Submit 1 wrong (Eigenvalues) and 1 right (Determinants)
            q1, q2 = quiz["questions"][0], quiz["questions"][1]
            subm_resp = client.post(
                f"/api/assessments/quizzes/{quiz['id']}/submit",
                json={
                    "answers": [
                        {"question_id": q1["id"], "student_answer": "A + v = 0"},
                        {"question_id": q2["id"], "student_answer": "True"},
                    ],
                    "time_taken_seconds": 45,
                },
            )
            assert subm_resp.status_code == 200
            eval_data = subm_resp.json()
            assert eval_data["score_percent"] == 50.0
            assert eval_data["correct_count"] == 1

            # 9-13. Verify attempts, mastery, gaps, recommendations, dashboard & knowledge map
            attempts = client.get(f"/api/assessments/attempts?subject_id={subject_id}").json()
            assert len(attempts) == 1

            kmap = client.get(f"/api/knowledge-map?subject_id={subject_id}").json()
            assert kmap["summary"]["total_concepts"] >= 2
            assert len(kmap["gaps"]) >= 1

            lpath = client.get(f"/api/learning-path?subject_id={subject_id}").json()
            assert len(lpath["recommended"]) >= 1
            rec_id = lpath["recommended"][0]["id"]

            # 14. Complete recommended activity
            comp = client.post(f"/api/learning-path/{rec_id}/complete")
            assert comp.status_code == 200
            assert comp.json()["completed"] is True

            # 15. Dashboard reflects updated progress
            dash = client.get("/api/dashboard").json()
            assert dash["overview"]["subject_count"] == 1
            assert dash["overview"]["total_assessments"] == 1

            logs = await db_fetch_all("SELECT * FROM agent_execution_logs WHERE user_id = ?", (DEFAULT_USER_ID,))
            assert len(logs) == 1


@pytest.mark.asyncio
async def test_quota_exhaustion_returns_429_and_preserves_progress(isolated_db, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    with patch(
        "nova_study.ai.gemini_client.GeminiClient.generate_json",
        new=AsyncMock(side_effect=QuotaExhaustedError("Gemini free-tier quota is currently exhausted.")),
    ):
        with TestClient(app) as client:
            sub = client.post("/api/subjects", json={"name": "Physics"}).json()
            client.post(
                "/api/materials/upload",
                data={"subject_id": sub["id"], "title": "Physics.txt", "process_async": "false"},
                files={"file": ("Physics.txt", BytesIO(b"Force equals mass times acceleration."), "text/plain")},
            )
            resp = client.post(
                "/api/tutor/message",
                json={"message": "Explain force", "subject_id": sub["id"]},
            )
            assert resp.status_code == 429
            assert "quota" in resp.json()["detail"].lower()
            # Existing subject & material remain intact
            mats = client.get(f"/api/materials?subject_id={sub['id']}").json()
            assert len(mats) == 1
            assert mats[0]["processing_status"] == "completed"


def test_unsupported_upload_rejected_cleanly(isolated_db):
    with TestClient(app) as client:
        sub = client.post("/api/subjects", json={"name": "Chem"}).json()
        resp = client.post(
            "/api/materials/upload",
            data={"subject_id": sub["id"], "process_async": "false"},
            files={"file": ("malware.exe", BytesIO(b"MZ..."), "application/octet-stream")},
        )
        assert resp.status_code == 415
