"""Unit and integration tests for NVIDIA Nemotron 3.5 Parse, quality validation, routing, and RAG citations."""

import io
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from api.main import app
from nova_study.ai.base import AIResponse, EmbeddingResponse
from nova_study.database.connection import db_fetch_one
from nova_study.database.migrations import run_migrations
from services.document_extraction.nvidia_parser import (
    _MEMORY_CACHE,
    NvidiaDocumentParser,
    parse_nemotron_markup,
)
from services.document_extraction.quality import validate_extraction_quality
from services.document_extraction.router import (
    extract_and_normalize_document,
    extract_image_bytes_smart,
)
from services.document_extraction.schema import NormalizedBlock, NormalizedPage


@pytest.fixture()
def isolated_extraction_db(tmp_path, monkeypatch):
    _MEMORY_CACHE.clear()
    db_file = tmp_path / "test_extract.db"
    uploads_dir = tmp_path / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setattr("nova_study.config.DATABASE_PATH", str(db_file))
    monkeypatch.setattr("nova_study.config.UPLOADS_FOLDER", str(uploads_dir))
    monkeypatch.setattr("api.routers.materials.UPLOADS_FOLDER", str(uploads_dir))
    return db_file


def test_parse_nemotron_markup_preserves_structure_and_no_fake_confidence():
    raw = (
        "<x_0.1><y_0.05>Date / / Page No.<x_0.8><y_0.09><class_Page-header>\n\n"
        "<x_0.1><y_0.1>Introduction<x_0.6><y_0.2><class_Title>\n\n"
        "<x_0.1><y_0.22>## What is ML?<x_0.6><y_0.26><class_Section-header>\n\n"
        "<x_0.1><y_0.28>Machine learning learns patterns from data.<x_0.9><y_0.38><class_Text>\n\n"
        "<x_0.1><y_0.40>Supervised learning<x_0.5><y_0.44><class_List-item>\n\n"
        "<x_0.1><y_0.46>$$y = Wx + b$$<x_0.5><y_0.52><class_Formula>"
    )
    blocks, norm_text, headings, paras, lists, tables, math_exprs = parse_nemotron_markup(raw)
    assert len(blocks) == 6
    assert headings == ["Introduction", "What is ML?"]
    assert "## ##" not in norm_text
    assert "# Introduction" in norm_text
    assert "## What is ML?" in norm_text
    assert "- Supervised learning" in norm_text
    assert paras == ["Machine learning learns patterns from data."]
    assert lists == ["Supervised learning"]
    assert math_exprs == ["$$y = Wx + b$$"]
    assert blocks[1].bbox == [0.1, 0.1, 0.6, 0.2]
    assert all(b.confidence is None for b in blocks)


def test_quality_validator_flags_ocr_defects_without_inventing_text():
    garbled = (
        "Intxocuction\n"
        "WhatimachineLeauning\n"
        "clxone& 大\n"
        "Repeated line of corrupted OCR text here\n"
        "Repeated line of corrupted OCR text here"
    )
    report = validate_extraction_quality(
        garbled,
        blocks=[NormalizedBlock(block_id="b0", reading_order=0, text="Intxocuction", confidence=0.58)],
        page_number=1,
        document_id="doc_1",
        require_document_id=True,
    )
    codes = {i.code for i in report.issues}
    assert not report.passed
    assert report.flagged_for_review
    assert "merged_or_missing_spaces" in codes
    assert "suspicious_character_substitutions" in codes
    assert "duplicated_text" in codes
    assert "low_ocr_confidence" in codes
    assert report.mean_confidence == 0.58
    assert len(report.uncertain_regions) >= 1


@pytest.mark.asyncio
async def test_smart_router_skips_nvidia_for_native_pdf_and_clean_offline_ocr(tmp_path, monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-TestSecretKey1234567890")
    smoke_pdf = Path(__file__).parent / "fixtures" / "smoke-test.pdf"
    with patch(
        "services.document_extraction.nvidia_parser.NvidiaDocumentParser.parse_image",
        new=AsyncMock(side_effect=AssertionError("NVIDIA API must not be called for native PDF text")),
    ):
        doc = await extract_and_normalize_document(str(smoke_pdf), document_id="doc_pdf", mode="auto")
        assert doc.file_type == "pdf"
        assert all(p.extractor_used == "native_pdf" for p in doc.pages)

    # Clean printed image where offline OCR reports high confidence and clean spacing
    img = Image.new("RGB", (400, 120), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    clean_page = NormalizedPage(
        page_number=1,
        paragraphs=["Linear algebra deals with vector spaces and linear mappings."],
        blocks=[
            NormalizedBlock(
                block_id="ocr_0",
                reading_order=0,
                text="Linear algebra deals with vector spaces and linear mappings.",
                bbox=[0.05, 0.1, 0.9, 0.3],
                confidence=0.98,
            )
        ],
        normalized_text="Linear algebra deals with vector spaces and linear mappings.",
        raw_extracted_text="Linear algebra deals with vector spaces and linear mappings.",
        extractor_used="offline_ocr",
        quality=validate_extraction_quality(
            "Linear algebra deals with vector spaces and linear mappings.",
            page_number=1,
        ),
    )
    with (
        patch("services.document_extraction.router.run_offline_ocr_structured", return_value=clean_page),
        patch(
            "services.document_extraction.nvidia_parser.NvidiaDocumentParser.parse_image",
            new=AsyncMock(side_effect=AssertionError("NVIDIA API must not be called for clean printed image")),
        ),
    ):
        selected, _ = await extract_image_bytes_smart(buf.getvalue(), page_number=1, mode="auto")
        assert selected.extractor_used == "offline_ocr"


@pytest.mark.asyncio
async def test_nvidia_parser_caching_429_backoff_and_secret_redaction(isolated_extraction_db, monkeypatch):
    await run_migrations()
    secret_key = "nvapi-SuperSecretDoNotLeak99999"
    monkeypatch.setenv("NVIDIA_API_KEY", secret_key)
    monkeypatch.setenv("AI_MAX_RETRIES", "1")

    img = Image.new("RGB", (200, 100), "white")
    ImageDraw.Draw(img).text((10, 30), "Notes", fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    calls = {"count": 0}

    class FakeResponse:
        def __init__(self, status_code: int, body: dict | None = None, text: str = ""):
            self.status_code = status_code
            self._body = body or {}
            self.text = text
            self.headers = {"retry-after": "0"}

        def json(self):
            return self._body

    async def fake_post(self, url, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            return FakeResponse(429, text=f"Rate limit hit with key {secret_key}")
        return FakeResponse(
            200,
            body={
                "content": "<x_0.1><y_0.1>Machine Learning<x_0.6><y_0.2><class_Title>\n\n<x_0.1><y_0.25>Notes on gradient descent.<x_0.9><y_0.4><class_Text>",
                "finish_reason": "stop",
                "usage": {"output_tokens": 22},
            },
        )

    parser = NvidiaDocumentParser()
    with patch.object(httpx.AsyncClient, "post", new=fake_post):
        page1 = await parser.parse_image(png_bytes, page_number=1, document_id="mat_1")
        assert calls["count"] == 2
        assert page1.cached is False
        assert page1.heading_hierarchy == ["Machine Learning"]
        assert page1.quality.mean_confidence is None

        # Second identical image bytes must hit cache with 0 additional HTTP calls
        page2 = await parser.parse_image(png_bytes, page_number=1, document_id="mat_1")
        assert calls["count"] == 2
        assert page2.cached is True

    # Ensure secret key is redacted if endpoint fails outright
    async def fail_post(self, url, **kwargs):
        return FakeResponse(401, text=f"Unauthorized token {secret_key}")

    with patch.object(httpx.AsyncClient, "post", new=fail_post):
        with pytest.raises(Exception) as exc_info:
            await parser.parse_image(png_bytes, page_number=1, use_cache=False)
        assert secret_key not in str(exc_info.value)


@pytest.mark.asyncio
async def test_upload_handwritten_image_rag_and_tutor_page_citation(isolated_extraction_db, monkeypatch):
    secret_key = "nvapi-TestKeyForUploadFlow12345"
    monkeypatch.setenv("NVIDIA_API_KEY", secret_key)
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key-123456")

    ml_path = Path("data/uploads/mat_d74816600428_ml.jpeg")
    if not ml_path.exists():
        pytest.skip("Handwritten ML image fixture not present")

    fake_nvidia_page = NormalizedPage(
        document_id="mat_test",
        page_number=1,
        heading_hierarchy=["Introduction", "What is machine Learning?"],
        paragraphs=[
            "A Computer program which learns from experience is called a machine learning program or simply a learning program."
        ],
        normalized_text=(
            "# Introduction\n\n## What is machine Learning?\n\n"
            "A Computer program which learns from experience is called a machine learning program or simply a learning program."
        ),
        raw_extracted_text="<x_0.1><y_0.1>Introduction<x_0.6><y_0.2><class_Title>",
        extractor_used="nvidia_nemotron_parse",
        model_id="nvidia/nemotron-3.5-parse",
        routing_reason="offline_quality_failed:merged_or_missing_spaces",
        cached=False,
        latency_ms=420,
        quality=validate_extraction_quality(
            "A Computer program which learns from experience is called a machine learning program or simply a learning program.",
            page_number=1,
            document_id="mat_test",
        ),
    )

    with (
        patch(
            "services.document_extraction.nvidia_parser.NvidiaDocumentParser.parse_image",
            new=AsyncMock(return_value=fake_nvidia_page),
        ),
        patch(
            "nova_study.ai.model_router.model_router.route_embeddings",
            new=AsyncMock(
                return_value=EmbeddingResponse(
                    provider="gemini",
                    model="gemini-embedding-001",
                    vectors=[[0.2, 0.4, 0.8]],
                    dimension=3,
                )
            ),
        ),
        patch(
            "nova_study.ai.model_router.model_router.route_request",
            new=AsyncMock(
                return_value=AIResponse(
                    provider="gemini",
                    model="gemini-2.5-flash",
                    task="rag_qa",
                    text=json.dumps(
                        {
                            "answer": "According to your handwritten notes, a computer program that learns from experience is called a machine learning program [ML_Notes (p. 1)].",
                            "suggested_followups": ["Give examples of machine learning applications from my notes."],
                        }
                    ),
                    parsed_json={
                        "answer": "According to your handwritten notes, a computer program that learns from experience is called a machine learning program [ML_Notes (p. 1)].",
                        "suggested_followups": ["Give examples of machine learning applications from my notes."],
                    },
                    latency_ms=150,
                )
            ),
        ),
    ):
        with TestClient(app) as client:
            sub = client.post("/api/subjects", json={"name": "Machine Learning"}).json()
            up_resp = client.post(
                "/api/materials/upload",
                data={"subject_id": sub["id"], "title": "ML_Notes", "process_async": "false"},
                files={"file": ("ml.jpeg", io.BytesIO(ml_path.read_bytes()), "image/jpeg")},
            )
            assert up_resp.status_code == 200
            mat = up_resp.json()
            assert mat["processing_status"] == "completed"
            assert mat["extraction_method"] == "nvidia_nemotron_parse"
            assert mat["raw_extracted_text"]
            assert mat["extraction_metadata"]["pages"][0]["heading_hierarchy"] == [
                "Introduction",
                "What is machine Learning?",
            ]
            assert mat["chunks"][0]["page_number"] == 1
            assert secret_key not in json.dumps(mat)

            row = await db_fetch_one("SELECT raw_extracted_text FROM study_materials WHERE id = ?", (mat["id"],))
            assert row and row["raw_extracted_text"]

            tutor_resp = client.post(
                "/api/tutor/message",
                json={
                    "message": "What is a machine learning program according to my handwritten notes?",
                    "subject_id": sub["id"],
                    "material_id": mat["id"],
                },
            )
            assert tutor_resp.status_code == 200
            t_data = tutor_resp.json()
            assert "p. 1" in t_data["answer"]
            assert t_data["citations"][0]["page_number"] == 1
            assert "p. 1" in t_data["citations"][0]["citation"]
