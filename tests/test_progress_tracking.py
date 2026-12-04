"""End-to-end tests for real-time staged progress tracking across ingestion and AI workflows."""

import io
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from nova_study.ai.base import AIResponse
from nova_study.config import DEFAULT_USER_ID
from services.progress import progress_broker


@pytest.fixture()
def isolated_progress_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_progress.db"
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setattr("nova_study.config.DATABASE_PATH", str(db_file))
    monkeypatch.setattr("nova_study.config.UPLOADS_FOLDER", str(uploads_dir))
    monkeypatch.setattr("api.routers.materials.UPLOADS_FOLDER", str(uploads_dir))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("NVIDIA_API_KEY", "")
    return db_file


def test_progress_broker_clamps_incomplete_below_100_and_isolates_users():
    evt = progress_broker.emit(
        "op_clamp_test",
        user_id="user_a",
        operation_type="document_upload",
        lifecycle="processing",
        mode="stage_estimated",
        percent=100.0,
        stage="extracting",
        stage_label="Extracting text",
        stage_min=25.0,
        stage_max=60.0,
    )
    assert evt is not None
    assert evt.percent == 99.0
    assert progress_broker.get_latest("op_clamp_test", user_id="user_a") is not None
    assert progress_broker.get_latest("op_clamp_test", user_id="user_b") is None

    done = progress_broker.emit(
        "op_clamp_test",
        user_id="user_a",
        operation_type="document_upload",
        lifecycle="completed",
        mode="determinate",
        percent=100.0,
        stage="completed",
        stage_label="Completed",
    )
    assert done is not None
    assert done.percent == 100.0


def test_progress_endpoints_and_cross_user_isolation(isolated_progress_db):
    progress_broker.emit(
        "op_http_1",
        user_id=DEFAULT_USER_ID,
        operation_type="tutor",
        lifecycle="processing",
        mode="stage_estimated",
        percent=52.0,
        stage="generating",
        stage_label="Generating response",
        stage_min=46.0,
        stage_max=86.0,
    )
    progress_broker.emit(
        "op_other_user",
        user_id="another-user-id",
        operation_type="tutor",
        lifecycle="processing",
        mode="determinate",
        percent=40.0,
        stage="retrieving",
        stage_label="Retrieving",
    )

    with TestClient(app) as client:
        res = client.get("/api/progress/op_http_1")
        assert res.status_code == 200
        body = res.json()
        assert body["operation_id"] == "op_http_1"
        assert body["percent"] == 52.0
        assert body["mode"] == "stage_estimated"

        # Another user's operation is not readable
        res_other = client.get("/api/progress/op_other_user")
        assert res_other.status_code == 404

        cancel_res = client.post("/api/progress/op_http_1/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["lifecycle"] == "cancelled"
        assert progress_broker.is_cancelled("op_http_1") is True


def test_document_upload_emits_real_staged_progress_and_100_on_completion(isolated_progress_db):
    recorded: list[tuple[str, str, float]] = []
    orig_emit = progress_broker.emit

    def spy_emit(operation_id, *args, **kwargs):
        evt = orig_emit(operation_id, *args, **kwargs)
        if evt and operation_id == "op_doc_upload_1":
            recorded.append((evt.lifecycle, evt.stage, evt.percent))
        return evt

    with (
        patch.object(progress_broker, "emit", side_effect=spy_emit),
        TestClient(app) as client,
    ):
        sub = client.post("/api/subjects", json={"name": "Biology", "description": "Cells"}).json()
        up = client.post(
            "/api/materials/upload",
            data={
                "subject_id": sub["id"],
                "title": "Cell Structure",
                "process_async": "false",
                "operation_id": "op_doc_upload_1",
            },
            files={
                "file": (
                    "cells.md",
                    io.BytesIO(
                        b"# Mitochondria\nPowerhouse of eukaryotic cells.\n\n# Ribosomes\nSynthesize proteins."
                    ),
                    "text/markdown",
                )
            },
        )
        assert up.status_code == 200

    assert len(recorded) >= 5
    stages = [s for _, s, _ in recorded]
    percents = [p for _, _, p in recorded]
    assert "validating" in stages or "extracting" in stages
    assert "chunking" in stages
    assert "saving" in stages
    assert recorded[-1][0] == "completed"
    assert recorded[-1][2] == 100.0
    # Ensure monotonically non-decreasing percents and no premature 100%
    assert percents == sorted(percents)
    assert all(p < 100.0 for p in percents[:-1])


def test_ocr_failure_stops_below_100_with_failed_lifecycle(isolated_progress_db):
    recorded: list[tuple[str, str, float, str | None]] = []
    orig_emit = progress_broker.emit

    def spy_emit(operation_id, *args, **kwargs):
        evt = orig_emit(operation_id, *args, **kwargs)
        if evt and operation_id == "op_ocr_fail_1":
            recorded.append((evt.lifecycle, evt.stage, evt.percent, evt.error))
        return evt

    with (
        patch.object(progress_broker, "emit", side_effect=spy_emit),
        patch(
            "nova_study.ingestion.service.extract_study_file_async",
            new=AsyncMock(side_effect=RuntimeError("OCR provider timed out")),
        ),
        TestClient(app) as client,
    ):
        sub = client.post("/api/subjects", json={"name": "Physics", "description": "Mechanics"}).json()
        up = client.post(
            "/api/materials/upload",
            data={
                "subject_id": sub["id"],
                "title": "Scan.png",
                "process_async": "false",
                "operation_id": "op_ocr_fail_1",
            },
            files={"file": ("scan.png", io.BytesIO(b"\x89PNG\r\n\x1a\nfake"), "image/png")},
        )
        assert up.status_code == 200
        assert up.json()["processing_status"] == "failed"

    assert any(lc == "failed" for lc, _, _, _ in recorded)
    assert all(pct < 100.0 for _, _, pct, _ in recorded)
    assert any(err and "OCR provider timed out" in err for _, _, _, err in recorded)


def test_ai_tutor_quiz_eval_recommendations_and_mindmap_emit_progress(isolated_progress_db):
    observed: dict[str, list[tuple[str, str, float]]] = {
        "op_tutor_1": [],
        "op_quiz_1": [],
        "op_eval_1": [],
        "op_path_1": [],
        "op_map_1": [],
    }
    orig_emit = progress_broker.emit

    def spy_emit(operation_id, *args, **kwargs):
        evt = orig_emit(operation_id, *args, **kwargs)
        if evt and operation_id in observed:
            observed[operation_id].append((evt.lifecycle, evt.stage, evt.percent))
        return evt

    mock_quiz_json = {
        "title": "Neural Nets Quiz",
        "questions": [
            {
                "prompt": "What activates non-linearity in a neuron?",
                "question_type": "mcq",
                "difficulty": "medium",
                "options": ["Activation function", "Optimizer", "Batch size", "Epoch"],
                "correct_answer": "Activation function",
                "explanation": "Activation functions introduce non-linearity.",
                "concept_name": "Activation Functions",
                "source_reference": "Notes (p. 1)",
            }
        ],
    }

    with (
        patch.object(progress_broker, "emit", side_effect=spy_emit),
        patch(
            "nova_study.learning.quiz_engine.model_router.route_request",
            new=AsyncMock(
                return_value=AIResponse(
                    text="{}",
                    provider="gemini",
                    model="gemini-test",
                    task="quiz_generation",
                    parsed_json=mock_quiz_json,
                )
            ),
        ),
        TestClient(app) as client,
    ):
        sub = client.post("/api/subjects", json={"name": "AI", "description": "Deep learning"}).json()
        up = client.post(
            "/api/materials/upload",
            data={"subject_id": sub["id"], "title": "NN Basics", "process_async": "false"},
            files={
                "file": (
                    "nn.md",
                    io.BytesIO(
                        b"# Neural Networks\nActivation functions introduce non-linearity so networks learn complex boundaries."
                    ),
                    "text/markdown",
                )
            },
        )
        assert up.status_code == 200
        mat_id = up.json()["id"]

        # 1. Tutor
        t_res = client.post(
            "/api/tutor/message",
            json={
                "message": "Explain activation functions",
                "subject_id": sub["id"],
                "material_id": mat_id,
                "operation_id": "op_tutor_1",
            },
        )
        assert t_res.status_code == 200

        # 2. Quiz generation
        q_res = client.post(
            "/api/assessments/generate",
            json={
                "subject_id": sub["id"],
                "material_id": mat_id,
                "difficulty": "medium",
                "num_questions": 1,
                "question_types": ["mcq"],
                "operation_id": "op_quiz_1",
            },
        )
        assert q_res.status_code == 200
        quiz = q_res.json()

        # 3. Answer evaluation
        e_res = client.post(
            f"/api/assessments/quizzes/{quiz['id']}/submit",
            json={
                "answers": [
                    {
                        "question_id": quiz["questions"][0]["id"],
                        "student_answer": "Activation function",
                    }
                ],
                "time_taken_seconds": 12,
                "operation_id": "op_eval_1",
            },
        )
        assert e_res.status_code == 200

        # 4. Learning path refresh
        lp_res = client.get(
            "/api/learning-path",
            params={"subject_id": sub["id"], "refresh": "true", "operation_id": "op_path_1"},
        )
        assert lp_res.status_code == 200

        # 5. Mind map
        mm_res = client.post(
            "/api/mind-maps/generate",
            json={
                "subject_id": sub["id"],
                "material_id": mat_id,
                "operation_id": "op_map_1",
            },
        )
        assert mm_res.status_code == 200

    for op_id, events in observed.items():
        assert len(events) >= 3, f"Expected multiple progress events for {op_id}, got {events}"
        assert events[-1][0] == "completed", f"{op_id} did not end completed: {events}"
        assert events[-1][2] == 100.0, f"{op_id} did not reach 100%: {events}"
        assert all(pct < 100.0 for _, _, pct in events[:-1]), f"{op_id} reached 100% prematurely: {events}"


def test_pdf_multi_page_extraction_invokes_page_progress_callback(tmp_path):
    """Verify multi-page PDF progress callback iterates pages cleanly."""
    import asyncio

    from pypdf import PdfWriter

    from services.document_extraction.router import extract_and_normalize_document

    pdf_path = tmp_path / "sample.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.add_blank_page(width=200, height=200)
    with open(pdf_path, "wb") as fh:
        writer.write(fh)

    page_callbacks: list[tuple[int, int, str]] = []
    # Blank pages produce no text so FileOperationError is expected after scanning all pages;
    # we still verify page callbacks fired for each page.
    try:
        asyncio.run(
            extract_and_normalize_document(
                pdf_path,
                document_id="doc_pdf_test",
                on_page_progress=lambda idx, total, kind: page_callbacks.append((idx, total, kind)),
            )
        )
    except Exception:
        pass

    assert len(page_callbacks) >= 2
    assert page_callbacks[0][1] == 2
