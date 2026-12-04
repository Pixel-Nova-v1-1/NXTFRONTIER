"""End-to-end study material ingestion and indexing service."""

import hashlib
import json
from typing import Optional

from loguru import logger

from nova_study.ai.model_router import model_router
from nova_study.ai.security import redact_secrets
from nova_study.database.connection import db_execute, db_executemany, db_fetch_all, new_id, now_iso
from nova_study.ingestion.chunker import chunk_segments
from nova_study.ingestion.extractors import extract_study_file_async


async def extract_and_index_material(
    material_id: str,
    subject_id: str,
    file_path: str,
    *,
    auto_embed: bool = True,
    extraction_mode: str = "auto",
) -> dict:
    """Extract document text, preserve page/slide chunks & raw extraction, populate FTS5, and optionally embed."""
    await db_execute(
        "UPDATE study_materials SET processing_status = 'processing', processing_error = NULL, updated_at = ? WHERE id = ?",
        (now_iso(), material_id),
    )

    try:
        extracted = await extract_study_file_async(
            file_path,
            document_id=material_id,
            mode=extraction_mode,
        )
        full_text = extracted.full_text
        content_hash = hashlib.sha256(full_text.encode("utf-8")).hexdigest()
        norm_doc = extracted.normalized
        raw_text = norm_doc.full_raw_text if norm_doc else full_text
        extraction_method = (
            ",".join(dict.fromkeys(p.extractor_used for p in norm_doc.pages))
            if norm_doc and norm_doc.pages
            else "legacy"
        )
        flagged_for_review = 1 if (norm_doc and norm_doc.flagged_for_review) else 0
        metadata_json = norm_doc.model_dump_json() if norm_doc else None
        chunks = chunk_segments(extracted.segments)

        # Clear any prior chunks for idempotent re-indexing
        await db_execute("DELETE FROM extracted_chunks WHERE material_id = ?", (material_id,))
        await db_execute("DELETE FROM chunks_fts WHERE material_id = ?", (material_id,))

        embeddings: Optional[list[list[float]]] = None
        embed_warning: Optional[str] = None
        has_embed_provider = any(
            p in model_router.configured_providers() for p in ("gemini", "nvidia")
        )
        if auto_embed and chunks and has_embed_provider:
            try:
                emb_resp = await model_router.route_embeddings(
                    [c.content for c in chunks],
                    input_type="passage",
                )
                embeddings = emb_resp.vectors
                if len(embeddings) != len(chunks):
                    embeddings = None
            except Exception as exc:
                safe_err = redact_secrets(exc)
                embed_warning = f"Indexed keyword search (embeddings deferred: {safe_err})"
                logger.warning(f"Embedding skipped for material {material_id}: {safe_err}")

        now = now_iso()
        chunk_rows = []
        fts_rows = []
        for idx, chunk in enumerate(chunks):
            cid = new_id("chk")
            emb_json = json.dumps(embeddings[idx]) if embeddings else None
            chunk_rows.append(
                (
                    cid,
                    material_id,
                    subject_id,
                    chunk.chunk_index,
                    chunk.page_number,
                    chunk.slide_number,
                    chunk.section_title,
                    chunk.content,
                    chunk.token_count,
                    emb_json,
                    now,
                )
            )
            fts_rows.append(
                (
                    cid,
                    subject_id,
                    material_id,
                    chunk.content,
                    chunk.section_title or "",
                )
            )

        if chunk_rows:
            await db_executemany(
                """
                INSERT INTO extracted_chunks (
                    id, material_id, subject_id, chunk_index, page_number, slide_number,
                    section_title, content, token_count, embedding_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                chunk_rows,
            )
            await db_executemany(
                "INSERT INTO chunks_fts (chunk_id, subject_id, material_id, content, section_title) VALUES (?, ?, ?, ?, ?)",
                fts_rows,
            )

        warnings = list(extracted.warnings)
        if embed_warning:
            warnings.append(embed_warning)

        await db_execute(
            """
            UPDATE study_materials
            SET page_count = ?, processing_status = 'completed',
                processing_error = ?, extracted_text = ?, raw_extracted_text = ?,
                extraction_metadata_json = ?, extraction_method = ?,
                flagged_for_review = ?, content_hash = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                extracted.page_count,
                "; ".join(warnings) if warnings else None,
                full_text,
                raw_text,
                metadata_json,
                extraction_method,
                flagged_for_review,
                content_hash,
                now_iso(),
                material_id,
            ),
        )
        return {
            "status": "completed",
            "page_count": extracted.page_count,
            "chunks_created": len(chunk_rows),
            "embedded": bool(embeddings),
            "extraction_method": extraction_method,
            "flagged_for_review": bool(flagged_for_review),
            "warnings": warnings,
        }
    except Exception as exc:
        safe_err = redact_secrets(exc)
        logger.error(f"Failed processing study material {material_id}: {safe_err}")
        await db_execute(
            """
            UPDATE study_materials
            SET processing_status = 'failed', processing_error = ?, updated_at = ?
            WHERE id = ?
            """,
            (safe_err[:400], now_iso(), material_id),
        )
        return {
            "status": "failed",
            "error": safe_err,
        }


async def reembed_all_materials(subject_id: Optional[str] = None) -> dict:
    """Re-compute chunk embeddings safely across existing materials when changing embedding models."""
    where = "WHERE subject_id = ?" if subject_id else ""
    params = (subject_id,) if subject_id else ()
    chunks = await db_fetch_all(
        f"SELECT id, content FROM extracted_chunks {where} ORDER BY material_id, chunk_index ASC",
        params,
    )
    if not chunks:
        return {"updated_chunks": 0, "provider": None, "dimension": 0}

    emb_resp = await model_router.route_embeddings(
        [c["content"] for c in chunks],
        input_type="passage",
    )
    if len(emb_resp.vectors) != len(chunks):
        raise RuntimeError("Embedding response count did not match chunk count during re-embedding.")

    updates = [
        (json.dumps(emb_resp.vectors[idx]), chunks[idx]["id"])
        for idx in range(len(chunks))
    ]
    await db_executemany(
        "UPDATE extracted_chunks SET embedding_json = ? WHERE id = ?",
        updates,
    )
    return {
        "updated_chunks": len(updates),
        "provider": emb_resp.provider,
        "model": emb_resp.model,
        "dimension": emb_resp.dimension,
    }
