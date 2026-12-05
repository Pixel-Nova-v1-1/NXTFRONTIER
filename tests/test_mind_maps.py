"""Tests for NotebookLM-style interactive Mind Map generation, expansion, and persistence."""

import io
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from nova_study.ai.base import AIResponse


@pytest.fixture()
def isolated_mindmap_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_mindmap.db"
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


def test_deterministic_mind_map_generation_expansion_and_crud(isolated_mindmap_db):
    with TestClient(app) as client:
        sub = client.post("/api/subjects", json={"name": "Machine Learning", "description": "Core ML"}).json()
        up = client.post(
            "/api/materials/upload",
            data={"subject_id": sub["id"], "title": "ML_Intro.md", "process_async": "false"},
            files={
                "file": (
                    "ml.md",
                    io.BytesIO(
                        b"# Supervised Learning\nTrains on labeled examples to predict outcomes.\n\n# Unsupervised Learning\nFinds hidden clusters and patterns in unlabeled datasets."
                    ),
                    "text/markdown",
                )
            },
        )
        assert up.status_code == 200
        mat = up.json()

        gen = client.post(
            "/api/mind-maps/generate",
            json={"subject_id": sub["id"], "material_id": mat["id"]},
        )
        assert gen.status_code == 200
        mm = gen.json()
        assert mm["node_count"] >= 3
        assert mm["root_node"]["id"] == "root"
        assert len(mm["root_node"]["children"]) >= 2

        first_branch_id = mm["root_node"]["children"][0]["id"]
        exp = client.post(
            f"/api/mind-maps/{mm['id']}/expand",
            json={"node_id": first_branch_id},
        )
        assert exp.status_code == 200
        assert exp.json()["id"] == mm["id"]

        listed = client.get(f"/api/mind-maps?subject_id={sub['id']}").json()
        assert len(listed) == 1

        deleted = client.delete(f"/api/mind-maps/{mm['id']}")
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] is True


def test_topic_extraction_does_not_save_a_mind_map(isolated_mindmap_db):
    with TestClient(app) as client:
        sub = client.post("/api/subjects", json={"name": "Biology"}).json()
        up = client.post(
            "/api/materials/upload",
            data={"subject_id": sub["id"], "title": "Cell Biology.md", "process_async": "false"},
            files={
                "file": (
                    "cells.md",
                    io.BytesIO(b"# Cell Structure\nCells contain a nucleus and membrane."),
                    "text/markdown",
                )
            },
        )
        assert up.status_code == 200

        extracted = client.post(
            "/api/mind-maps/topics",
            json={"subject_id": sub["id"]},
        )

        assert extracted.status_code == 200
        assert extracted.json()["subject_id"] == sub["id"]
        assert extracted.json()["root_node"]["children"]
        assert client.get(f"/api/mind-maps?subject_id={sub['id']}").json() == []


def test_ai_powered_mind_map_generation_with_citations(isolated_mindmap_db, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key-123456")

    mock_tree = {
        "title": "Machine Learning Foundations",
        "summary": "Overview of ML principles and applications.",
        "children": [
            {
                "label": "Core Definition",
                "summary": "Algorithms learning hidden patterns without explicit programming.",
                "citations": ["ML_Notes.txt (p. 1)"],
                "children": [
                    {
                        "label": "Learning from Experience",
                        "summary": "A computer program improving through data exposure.",
                        "citations": ["ML_Notes.txt (p. 1)"],
                        "children": [],
                    }
                ],
            },
            {
                "label": "Applications",
                "summary": "Used across speech, NLP, fraud detection, and robotics.",
                "citations": ["ML_Notes.txt (p. 1)"],
                "children": [],
            },
        ],
    }

    with patch(
        "nova_study.ai.model_router.model_router.route_request",
        new=AsyncMock(
            return_value=AIResponse(
                provider="gemini",
                model="gemini-2.5-flash",
                task="tutor_explanation",
                text="{}",
                parsed_json=mock_tree,
                latency_ms=120,
            )
        ),
    ):
        with TestClient(app) as client:
            sub = client.post("/api/subjects", json={"name": "AI & ML"}).json()
            mat = client.post(
                "/api/materials/upload",
                data={"subject_id": sub["id"], "title": "ML_Notes.txt", "process_async": "false"},
                files={
                    "file": (
                        "notes.txt",
                        io.BytesIO(b"Machine learning learns hidden patterns from datasets."),
                        "text/plain",
                    )
                },
            ).json()

            gen = client.post(
                "/api/mind-maps/generate",
                json={"subject_id": sub["id"], "material_id": mat["id"]},
            )
            assert gen.status_code == 200
            mm = gen.json()
            assert mm["provider"] == "gemini"
            assert mm["title"] == "Machine Learning Foundations"
            assert mm["node_count"] == 4
            assert mm["root_node"]["children"][0]["citations"] == ["ML_Notes.txt (p. 1)"]
