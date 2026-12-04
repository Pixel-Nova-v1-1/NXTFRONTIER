"""Tests for Tutor session listing/loading and using saved tutor chat text in mastery assessment."""

import io
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from nova_study.ai.base import AIResponse
from nova_study.ai.tools import tool_get_student_mastery
from nova_study.ai.tutor_context import fetch_recent_tutor_context


@pytest.fixture()
def isolated_tutor_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_tutor_ctx.db"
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


@pytest.mark.asyncio
async def test_tutor_session_persists_lists_and_feeds_mastery_and_quiz_context(isolated_tutor_db):
    captured_quiz_prompt: list[str] = []

    async def fake_route_request(request):
        if request.task == "quiz_generation":
            captured_quiz_prompt.append(request.prompt)
            return AIResponse(
                provider="gemini",
                model="gemini-test",
                task="quiz_generation",
                text="{}",
                parsed_json={
                    "title": "Computational Models Check",
                    "questions": [
                        {
                            "question_type": "mcq",
                            "concept_name": "Computational Models",
                            "difficulty": "medium",
                            "prompt": "How do computational models produce outputs?",
                            "options": [
                                "By applying learned patterns and rules",
                                "By human introspection",
                                "By random guessing",
                                "By hardware interrupts only",
                            ],
                            "correct_answer": "By applying learned patterns and rules",
                            "explanation": "They apply learned patterns or rules to inputs.",
                            "source_reference": "AI Notes (p. 1)",
                        }
                    ],
                },
            )
        return AIResponse(
            provider="gemini",
            model="gemini-test",
            task="tutor_explanation",
            text="{}",
            parsed_json={
                "answer": "**Computational Models** apply learned patterns [AI Notes (p. 1)].",
                "suggested_followups": ["Quiz me on Computational Models"],
            },
        )

    with (
        patch("nova_study.ai.orchestrator.model_router.is_any_provider_configured", return_value=True),
        patch("nova_study.ai.orchestrator.model_router.route_request", side_effect=fake_route_request),
        patch("nova_study.learning.quiz_engine.model_router.route_request", side_effect=fake_route_request),
        TestClient(app) as client,
    ):
        sub = client.post("/api/subjects", json={"name": "AI Systems", "description": "Core AI"}).json()
        up = client.post(
            "/api/materials/upload",
            data={"subject_id": sub["id"], "title": "AI Notes", "process_async": "false"},
            files={
                "file": (
                    "ai.md",
                    io.BytesIO(
                        b"# Computational Models\nProcesses inputs using learned patterns, rules, or models."
                    ),
                    "text/markdown",
                )
            },
        )
        assert up.status_code == 200
        mat_id = up.json()["id"]

        # 1. Send a tutor turn and confirm session lists and loads cleanly
        msg = client.post(
            "/api/tutor/message",
            json={
                "message": "I am confused about Computational Models vs rule-based systems",
                "subject_id": sub["id"],
                "material_id": mat_id,
            },
        )
        assert msg.status_code == 200
        ses_id = msg.json()["session_id"]

        sessions_res = client.get("/api/tutor/sessions")
        assert sessions_res.status_code == 200
        sessions = sessions_res.json()
        assert len(sessions) == 1
        assert sessions[0]["id"] == ses_id
        assert sessions[0]["material_id"] == mat_id
        assert sessions[0]["message_count"] == 2

        detail_res = client.get(f"/api/tutor/sessions/{ses_id}")
        assert detail_res.status_code == 200
        assert len(detail_res.json()["messages"]) == 2

        # 2. Verify saved tutor discussions flow into mastery assessment tool & quiz generation
        ctx = await fetch_recent_tutor_context(user_id="student_default", subject_id=sub["id"])
        assert "confused about Computational Models" in ctx["formatted_context"]

        mastery_out = await tool_get_student_mastery(subject_id=sub["id"])
        assert any("Computational Models" in q for q in mastery_out["recent_tutor_discussions"])

        q_res = client.post(
            "/api/assessments/generate",
            json={
                "subject_id": sub["id"],
                "material_id": mat_id,
                "difficulty": "medium",
                "num_questions": 1,
                "question_types": ["mcq"],
            },
        )
        assert q_res.status_code == 200
        assert captured_quiz_prompt
        assert "<recent_tutor_discussions>" in captured_quiz_prompt[0]
        assert "Computational Models" in captured_quiz_prompt[0]
