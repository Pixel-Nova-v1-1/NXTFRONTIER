"""Hybrid RAG retriever combining SQLite FTS5 BM25 and NumPy cosine similarity."""

import json
import re
from dataclasses import dataclass
from typing import List, Optional

import numpy as np
from loguru import logger

from nova_study.ai.model_router import model_router
from nova_study.ai.security import redact_secrets
from nova_study.config import MAX_RETRIEVED_CHUNKS
from nova_study.database.connection import _use_postgres, db_fetch_all, get_active_user_id


@dataclass
class RetrievedChunk:
    """Retrieved chunk with citation metadata."""

    chunk_id: str
    material_id: str
    material_title: str
    subject_id: str
    content: str
    page_number: Optional[int]
    slide_number: Optional[int]
    section_title: Optional[str]
    score: float

    @property
    def citation_label(self) -> str:
        loc_parts = []
        if self.slide_number is not None:
            loc_parts.append(f"Slide {self.slide_number}")
        elif self.page_number is not None:
            loc_parts.append(f"p. {self.page_number}")
        if self.section_title and self.section_title not in (
            f"Page {self.page_number}",
            f"Slide {self.slide_number}",
        ):
            loc_parts.append(self.section_title)
        loc = f" ({', '.join(loc_parts)})" if loc_parts else ""
        return f"{self.material_title}{loc}"


def _build_fts_query(query: str) -> str:
    tokens = re.findall(r"[a-zA-Z0-9_]{2,}", query)
    if not tokens:
        return ""
    return " OR ".join(f'"{tok}"' for tok in tokens[:10])


async def retrieve_relevant_chunks(
    query: str,
    *,
    subject_id: Optional[str] = None,
    material_id: Optional[str] = None,
    limit: int = MAX_RETRIEVED_CHUNKS,
) -> List[RetrievedChunk]:
    """Retrieve top relevant study chunks using Supabase pgvector (when active) or SQLite hybrid BM25 + vector."""
    limit = max(1, min(limit, 8))
    if not query or not query.strip():
        return []

    if _use_postgres():
        from services.supabase.client import is_supabase_configured

        if is_supabase_configured():
            from services.supabase.documents import retrieve_supabase_chunks

            return await retrieve_supabase_chunks(
                query,
                user_id=get_active_user_id(),
                subject_id=subject_id,
                document_ids=[material_id] if material_id else None,
                limit=limit,
            )

    where_clauses = ["1=1"]
    params: list[str] = []
    if subject_id:
        where_clauses.append("c.subject_id = ?")
        params.append(subject_id)
    if material_id:
        where_clauses.append("c.material_id = ?")
        params.append(material_id)

    where_sql = " AND ".join(where_clauses)
    rows = await db_fetch_all(
        f"""
        SELECT
            c.id AS chunk_id,
            c.material_id,
            m.title AS material_title,
            c.subject_id,
            c.content,
            c.page_number,
            c.slide_number,
            c.section_title,
            c.embedding_json
        FROM extracted_chunks c
        JOIN study_materials m ON m.id = c.material_id
        WHERE {where_sql}
        ORDER BY c.chunk_index ASC
        """,
        tuple(params),
    )
    if not rows:
        return []

    # 1. Keyword BM25 ranks via SQLite FTS5
    bm25_ranks: dict[str, int] = {}
    fts_expr = _build_fts_query(query)
    if fts_expr:
        try:
            fts_where = ["chunks_fts MATCH ?"]
            fts_params: list[str] = [fts_expr]
            if subject_id:
                fts_where.append("subject_id = ?")
                fts_params.append(subject_id)
            if material_id:
                fts_where.append("material_id = ?")
                fts_params.append(material_id)
            fts_rows = await db_fetch_all(
                f"""
                SELECT chunk_id, bm25(chunks_fts) AS rank_score
                FROM chunks_fts
                WHERE {' AND '.join(fts_where)}
                ORDER BY rank_score ASC
                LIMIT 25
                """,
                tuple(fts_params),
            )
            for idx, r in enumerate(fts_rows):
                bm25_ranks[r["chunk_id"]] = idx
        except Exception as exc:
            logger.debug(f"FTS5 lookup skipped: {exc}")

    # 2. Vector cosine similarity via NumPy (matches stored vector dimension to compatible embedding provider)
    vec_ranks: dict[str, int] = {}
    vec_scores: dict[str, float] = {}
    embedded_rows = [r for r in rows if r.get("embedding_json")]
    has_embed_provider = any(
        p in model_router.configured_providers() for p in ("gemini", "nvidia")
    )
    if embedded_rows and has_embed_provider:
        try:
            existing_dim: Optional[int] = None
            try:
                sample_vec = json.loads(embedded_rows[0]["embedding_json"])
                if isinstance(sample_vec, list) and sample_vec:
                    existing_dim = len(sample_vec)
            except Exception:
                existing_dim = None

            emb_resp = await model_router.route_embeddings(
                [query],
                input_type="query",
                preferred_dimension=existing_dim,
            )
            q_vecs = emb_resp.vectors
            if q_vecs and q_vecs[0]:
                q_arr = np.array(q_vecs[0], dtype=np.float32)
                q_norm = np.linalg.norm(q_arr)
                if q_norm > 0:
                    q_arr = q_arr / q_norm
                    scored_ids: list[tuple[str, float]] = []
                    for r in embedded_rows:
                        try:
                            emb = np.array(json.loads(r["embedding_json"]), dtype=np.float32)
                            if emb.shape != q_arr.shape:
                                continue
                            e_norm = np.linalg.norm(emb)
                            if e_norm == 0:
                                continue
                            sim = float(np.dot(emb / e_norm, q_arr))
                            scored_ids.append((r["chunk_id"], sim))
                        except Exception:
                            continue
                    scored_ids.sort(key=lambda item: item[1], reverse=True)
                    for idx, (cid, sim) in enumerate(scored_ids[:25]):
                        vec_ranks[cid] = idx
                        vec_scores[cid] = sim
        except Exception as exc:
            logger.warning(f"Vector similarity retrieval fell back to keyword search: {redact_secrets(exc)}")

    # 3. Reciprocal Rank Fusion + token overlap tiebreaker
    query_terms = set(re.findall(r"[a-zA-Z0-9]{2,}", query.lower()))
    row_by_id = {r["chunk_id"]: r for r in rows}
    combined: list[tuple[float, dict]] = []

    for cid, row in row_by_id.items():
        score = 0.0
        if cid in vec_ranks:
            score += 1.0 / (40 + vec_ranks[cid]) + max(0.0, vec_scores.get(cid, 0.0)) * 0.5
        if cid in bm25_ranks:
            score += 1.0 / (40 + bm25_ranks[cid])
        if query_terms:
            lowered_content = row["content"].lower()
            hits = sum(1 for term in query_terms if term in lowered_content)
            score += (hits / max(1, len(query_terms))) * 0.08
        if score > 0:
            combined.append((score, row))

    combined.sort(key=lambda item: item[0], reverse=True)
    if not combined:
        # Fallback to first chunks of the scoped material if query had only stop words
        combined = [(0.01, r) for r in rows[:limit]]

    results: List[RetrievedChunk] = []
    for score, row in combined[:limit]:
        results.append(
            RetrievedChunk(
                chunk_id=row["chunk_id"],
                material_id=row["material_id"],
                material_title=row["material_title"],
                subject_id=row["subject_id"],
                content=row["content"],
                page_number=row["page_number"],
                slide_number=row["slide_number"],
                section_title=row["section_title"],
                score=round(float(score), 4),
            )
        )
    return results
