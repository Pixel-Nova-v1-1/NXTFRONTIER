"""End-to-end study material ingestion and indexing service."""

import hashlib
import json
from typing import Optional

from loguru import logger

from nova_study.ai.gemini_client import gemini_client, is_gemini_configured
from nova_study.database.connection import db_execute, db_executemany, new_id, now_iso
from nova_study.ingestion.chunker import chunk_segments
from nova_study.ingestion.extractors import extract_study_file


async def extract_and_index_material(
    material_id: str,
    subject_id: str,
    file_path: str,
    *,
    auto_embed: bool = True,
) -> dict:
    """Extract document text, preserve page/slide chunks, populate FTS5, and optionally embed."""
    await db_execute(
        "UPDATE study_materials SET processing_status = 'processing', processing_error = NULL, updated_at = ? WHERE id = ?",
        (now_iso(), material_id),
    )

    try:
        extracted = extract_study_file(file_path)
        full_text = extracted.full_text
        content_hash = hashlib.sha256(full_text.encode("utf-8")).hexdigest()
        chunks = chunk_segments(extracted.segments)

        # Clear any prior chunks for idempotent re-indexing
        await db_execute("DELETE FROM extracted_chunks WHERE material_id = ?", (material_id,))
        await db_execute("DELETE FROM chunks_fts WHERE material_id = ?", (material_id,))

        embeddings: Optional[list[list[float]]] = None
        embed_warning: Optional[str] = None
        if auto_embed and chunks and is_gemini_configured():
            try:
                embeddings = await gemini_client.embed_texts([c.content for c in chunks])
                if len(embeddings) != len(chunks):
                    embeddings = None
            except Exception as exc:
                embed_warning = f"Indexed keyword search (embeddings deferred: {exc})"
                logger.warning(f"Embedding skipped for material {material_id}: {exc}")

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
                processing_error = ?, extracted_text = ?, content_hash = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                extracted.page_count,
                "; ".join(warnings) if warnings else None,
                full_text,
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
            "warnings": warnings,
        }
    except Exception as exc:
        logger.error(f"Failed processing study material {material_id}: {exc}")
        await db_execute(
            """
            UPDATE study_materials
            SET processing_status = 'failed', processing_error = ?, updated_at = ?
            WHERE id = ?
            """,
            (str(exc)[:400], now_iso(), material_id),
        )
        return {
            "status": "failed",
            "error": str(exc),
        }
