"""Dedicated NVIDIA Nemotron 3.5 Parse document extraction client.

Official hosted endpoint verified against NVIDIA NIM API:
  POST https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-parse/parse
  multipart/form-data with key 'document' = (filename, image_bytes, mime_type)
  Response JSON: {"content": "<x_...><y_...>text<x_...><y_...><class_...>", "finish_reason": "stop", "usage": {...}}
"""

import asyncio
import hashlib
import io
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
from loguru import logger
from PIL import Image

from nova_study import config as cfg
from nova_study.ai.security import get_nvidia_key, redact_secrets, validate_key_format
from nova_study.database.connection import (
    db_execute,
    db_fetch_one,
    get_active_user_id,
    new_id,
    now_iso,
)
from nova_study.exceptions import (
    AuthenticationError,
    ConfigurationError,
    ExternalServiceError,
    FileOperationError,
    NetworkError,
    QuotaExhaustedError,
    RateLimitError,
)
from nova_study.utils.error_classifier import classify_error
from services.document_extraction.quality import validate_extraction_quality
from services.document_extraction.schema import BlockType, NormalizedBlock, NormalizedPage

# Regex matching Nemotron Parse spatial + semantic blocks:
# <x_0.1279><y_0.0984>Introduction<x_0.6465><y_0.2273><class_Title>
_NEMOTRON_BLOCK_RE = re.compile(
    r"<x_([0-9]*\.?[0-9]+)><y_([0-9]*\.?[0-9]+)>(.*?)<x_([0-9]*\.?[0-9]+)><y_([0-9]*\.?[0-9]+)><class_([^>]+)>",
    re.DOTALL,
)
_FORMULA_INLINE_RE = re.compile(r"(\$\$[^$]+\$\$|\$[^$\n]+\$|\\\[[^\]]+\\\])")

_CLASS_TO_BLOCK_TYPE: dict[str, BlockType] = {
    "title": "title",
    "section-header": "section_header",
    "section_header": "section_header",
    "header": "heading",
    "heading": "heading",
    "text": "paragraph",
    "paragraph": "paragraph",
    "list-item": "list_item",
    "list_item": "list_item",
    "table": "table",
    "formula": "formula",
    "equation": "formula",
    "caption": "caption",
    "picture": "figure",
    "image": "figure",
    "chart": "figure",
    "page-header": "page_header",
    "page_header": "page_header",
    "page-footer": "page_footer",
    "page_footer": "page_footer",
    "footnote": "footnote",
    "bibliography": "bibliography",
}

_MEMORY_CACHE: dict[str, dict[str, Any]] = {}
_CACHE_TTL_HOURS = 168  # 7 days


def get_nvidia_parse_model() -> str:
    return (
        os.environ.get("NVIDIA_PARSE_MODEL", "").strip()
        or cfg.NVIDIA_PARSE_MODEL
        or "nvidia/nemotron-3.5-parse"
    )


def get_nvidia_parse_url() -> str:
    return (
        os.environ.get("NVIDIA_PARSE_URL", "").strip().rstrip("/")
        or cfg.NVIDIA_PARSE_URL
        or "https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-parse/parse"
    )


def is_nvidia_parse_configured() -> bool:
    return validate_key_format("nvidia", get_nvidia_key())


def _prepare_image_payload(image_bytes: bytes, filename: str = "page.png") -> tuple[bytes, str, str]:
    """Validate and normalize image bytes to JPEG or PNG supported by Nemotron 3.5 Parse."""
    if not image_bytes:
        raise FileOperationError("Cannot parse empty image bytes.")

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            fmt = (img.format or "").upper()
            mode = img.mode
            if fmt == "JPEG" and mode in ("RGB", "L"):
                return image_bytes, filename if filename.lower().endswith((".jpg", ".jpeg")) else "page.jpg", "image/jpeg"
            if fmt == "PNG" and mode in ("RGB", "L", "RGBA"):
                return image_bytes, filename if filename.lower().endswith(".png") else "page.png", "image/png"

            converted = img.convert("RGB")
            buf = io.BytesIO()
            converted.save(buf, format="PNG")
            return buf.getvalue(), "page.png", "image/png"
    except Exception as exc:
        raise FileOperationError(f"Invalid or unreadable image for parsing: {exc}") from exc


def parse_nemotron_markup(
    raw_content: str,
    *,
    api_confidence: Optional[float] = None,
) -> tuple[list[NormalizedBlock], str, list[str], list[str], list[str], list[str], list[str]]:
    """Parse Nemotron 3.5 Parse tagged output into normalized blocks, text, and structural lists.

    Never fabricates confidence scores: block.confidence is set only if the API returns one.
    """
    blocks: list[NormalizedBlock] = []
    heading_hierarchy: list[str] = []
    paragraphs: list[str] = []
    lists: list[str] = []
    tables: list[str] = []
    math_expressions: list[str] = []
    norm_sections: list[str] = []

    matches = list(_NEMOTRON_BLOCK_RE.finditer(raw_content or ""))
    if not matches:
        # Fallback if a response returns plain markdown without spatial tags
        cleaned = (raw_content or "").strip()
        if cleaned:
            blocks.append(
                NormalizedBlock(
                    block_id="blk_0",
                    reading_order=0,
                    block_type="paragraph",
                    text=cleaned,
                    confidence=api_confidence,
                )
            )
            paragraphs.append(cleaned)
            norm_sections.append(cleaned)
        return blocks, "\n\n".join(norm_sections), heading_hierarchy, paragraphs, lists, tables, math_expressions

    for idx, m in enumerate(matches):
        x1, y1, raw_txt, x2, y2, raw_cls = m.groups()
        text = raw_txt.strip()
        cls_key = raw_cls.strip().lower()
        btype: BlockType = _CLASS_TO_BLOCK_TYPE.get(cls_key, "other")
        bbox = [round(float(x1), 4), round(float(y1), 4), round(float(x2), 4), round(float(y2), 4)]

        heading_level: Optional[int] = None
        if btype == "title":
            heading_level = 1
        elif btype in ("heading", "section_header"):
            heading_level = 2

        blocks.append(
            NormalizedBlock(
                block_id=f"blk_{idx}",
                reading_order=idx,
                block_type=btype,
                heading_level=heading_level,
                text=text,
                bbox=bbox,
                raw_class=raw_cls.strip(),
                confidence=api_confidence,
            )
        )

        if not text:
            continue

        # Collect inline or dedicated math expressions
        if btype == "formula":
            math_expressions.append(text)
        else:
            for fm in _FORMULA_INLINE_RE.findall(text):
                if fm not in math_expressions:
                    math_expressions.append(fm)

        if btype == "title":
            clean_heading = re.sub(r"^#{1,6}\s+", "", text).strip()
            clean_heading = re.sub(r"^\*\*(.+)\*\*$", r"\1", clean_heading).strip()
            heading_hierarchy.append(clean_heading)
            norm_sections.append(f"# {clean_heading}")
        elif btype in ("heading", "section_header"):
            clean_heading = re.sub(r"^#{1,6}\s+", "", text).strip()
            clean_heading = re.sub(r"^\*\*(.+)\*\*$", r"\1", clean_heading).strip()
            heading_hierarchy.append(clean_heading)
            norm_sections.append(f"## {clean_heading}")
        elif btype == "list_item":
            lists.append(text)
            bullet = text if text.startswith(("-", "*", "•")) or re.match(r"^\d+[\.)]\s", text) else f"- {text}"
            norm_sections.append(bullet)
        elif btype == "table":
            tables.append(text)
            norm_sections.append(text)
        elif btype == "formula":
            norm_sections.append(text)
        elif btype in ("page_header", "page_footer"):
            # Retain in blocks & raw_extracted_text; keep clean page header metadata out of main prose unless substantive
            if len(text) > 35 and "page no" not in text.lower():
                norm_sections.append(text)
        elif btype == "paragraph":
            # Avoid including isolated single-digit page numbers captured right next to Page-header
            if idx <= 2 and text.isdigit() and any(b.block_type == "page_header" for b in blocks[:idx]):
                continue
            paragraphs.append(text)
            norm_sections.append(text)
        else:
            norm_sections.append(text)

    normalized_text = "\n\n".join(s for s in norm_sections if s).strip()
    if not normalized_text and blocks:
        normalized_text = "\n\n".join(b.text for b in blocks if b.text).strip()

    return (
        blocks,
        normalized_text,
        heading_hierarchy,
        paragraphs,
        lists,
        tables,
        math_expressions,
    )


async def _cache_get(cache_key: str) -> Optional[dict[str, Any]]:
    if cache_key in _MEMORY_CACHE:
        return _MEMORY_CACHE[cache_key]
    try:
        row = await db_fetch_one(
            "SELECT payload_json, expires_at FROM ai_response_cache WHERE cache_key = ?",
            (cache_key,),
        )
        if not row:
            return None
        if row.get("expires_at") and str(row["expires_at"]) < now_iso():
            return None
        data = json.loads(row["payload_json"])
        _MEMORY_CACHE[cache_key] = data
        return data
    except Exception:
        return None


async def _cache_set(cache_key: str, payload: dict[str, Any]) -> None:
    _MEMORY_CACHE[cache_key] = payload
    try:
        expires = (datetime.now(timezone.utc) + timedelta(hours=_CACHE_TTL_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        await db_execute(
            """
            INSERT OR REPLACE INTO ai_response_cache (cache_key, kind, payload_json, expires_at, created_at)
            VALUES (?, 'nvidia_nemotron_parse', ?, ?, ?)
            """,
            (cache_key, json.dumps(payload), expires, now_iso()),
        )
    except Exception:
        # Safe when running unit tests without initialized DB
        pass


async def _record_parse_usage(
    *,
    model_id: str,
    output_tokens: Optional[int],
    latency_ms: int,
    success: bool,
    cached: bool,
    error_type: Optional[str] = None,
) -> None:
    if not cfg.AI_ENABLE_USAGE_TRACKING:
        return
    try:
        await db_execute(
            """
            INSERT INTO ai_usage_logs (
                id, user_id, provider, model, task, request_timestamp,
                input_tokens, output_tokens, latency_ms, success, cached,
                fallback_reason, escalation_reason, estimated_cost_usd, error_type, created_at
            ) VALUES (?, ?, 'nvidia', ?, 'document_parse', ?, NULL, ?, ?, ?, ?, NULL, NULL, 0.0, ?, ?)
            """,
            (
                new_id("use"),
                get_active_user_id(),
                model_id,
                now_iso(),
                output_tokens,
                max(0, int(latency_ms)),
                1 if success else 0,
                1 if cached else 0,
                error_type,
                now_iso(),
            ),
        )
    except Exception:
        pass


class NvidiaDocumentParser:
    """Client for NVIDIA Nemotron 3.5 Parse hosted free endpoint with hash caching and bounded retries."""

    async def parse_image(
        self,
        image_bytes: bytes,
        *,
        page_number: int = 1,
        document_id: Optional[str] = None,
        filename: str = "page.png",
        routing_reason: str = "handwritten_or_complex_image",
        use_cache: bool = True,
        timeout_seconds: Optional[float] = None,
    ) -> NormalizedPage:
        """Send an image securely to NVIDIA Nemotron 3.5 Parse and return a NormalizedPage."""
        api_key = get_nvidia_key()
        if not validate_key_format("nvidia", api_key):
            raise ConfigurationError(
                "NVIDIA_API_KEY is not configured on the backend. Add it to your .env file to enable Nemotron 3.5 Parse."
            )

        model_id = get_nvidia_parse_model()
        endpoint_url = get_nvidia_parse_url()
        prepared_bytes, safe_name, mime_type = _prepare_image_payload(image_bytes, filename)

        img_hash = hashlib.sha256(prepared_bytes).hexdigest()
        cache_key = f"nvparse:{model_id}:{img_hash}"

        if use_cache:
            cached_payload = await _cache_get(cache_key)
            if cached_payload and cached_payload.get("content"):
                raw_content = str(cached_payload["content"])
                api_conf = cached_payload.get("confidence")
                blocks, norm_text, headings, paras, lists, tables, math_exprs = parse_nemotron_markup(
                    raw_content,
                    api_confidence=float(api_conf) if isinstance(api_conf, (int, float)) else None,
                )
                quality = validate_extraction_quality(
                    norm_text,
                    blocks=blocks,
                    page_number=page_number,
                    document_id=document_id,
                )
                await _record_parse_usage(
                    model_id=model_id,
                    output_tokens=cached_payload.get("output_tokens"),
                    latency_ms=0,
                    success=True,
                    cached=True,
                )
                return NormalizedPage(
                    document_id=document_id,
                    page_number=page_number,
                    heading_hierarchy=headings,
                    paragraphs=paras,
                    lists=lists,
                    tables=tables,
                    math_expressions=math_exprs,
                    blocks=blocks,
                    normalized_text=norm_text,
                    raw_extracted_text=raw_content,
                    extractor_used="nvidia_nemotron_parse",
                    model_id=model_id,
                    routing_reason=routing_reason,
                    cached=True,
                    latency_ms=0,
                    quality=quality,
                )

        max_retries = max(0, min(3, int(os.environ.get("AI_MAX_RETRIES", str(cfg.AI_MAX_RETRIES)) or cfg.AI_MAX_RETRIES)))
        timeout = float(timeout_seconds or os.environ.get("AI_REQUEST_TIMEOUT", str(cfg.AI_REQUEST_TIMEOUT)) or cfg.AI_REQUEST_TIMEOUT)

        last_exc: Optional[Exception] = None
        t0 = time.perf_counter()

        for attempt in range(max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(
                        endpoint_url,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Accept": "application/json",
                        },
                        files={"document": (safe_name, prepared_bytes, mime_type)},
                    )

                if resp.status_code == 200:
                    body = resp.json()
                    raw_content = str(body.get("content") or "")
                    if not raw_content.strip():
                        raise ExternalServiceError(
                            "NVIDIA Nemotron 3.5 Parse returned an empty extraction response."
                        )

                    usage = body.get("usage") or {}
                    out_tok = int(usage["output_tokens"]) if isinstance(usage.get("output_tokens"), int) else None
                    # Only retain confidence if NVIDIA actually returned one; never fabricate
                    raw_conf = body.get("confidence")
                    api_conf = float(raw_conf) if isinstance(raw_conf, (int, float)) else None

                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    if use_cache:
                        await _cache_set(
                            cache_key,
                            {
                                "content": raw_content,
                                "output_tokens": out_tok,
                                "confidence": api_conf,
                                "finish_reason": body.get("finish_reason"),
                            },
                        )

                    blocks, norm_text, headings, paras, lists, tables, math_exprs = parse_nemotron_markup(
                        raw_content,
                        api_confidence=api_conf,
                    )
                    quality = validate_extraction_quality(
                        norm_text,
                        blocks=blocks,
                        page_number=page_number,
                        document_id=document_id,
                    )
                    await _record_parse_usage(
                        model_id=model_id,
                        output_tokens=out_tok,
                        latency_ms=latency_ms,
                        success=True,
                        cached=False,
                    )
                    return NormalizedPage(
                        document_id=document_id,
                        page_number=page_number,
                        heading_hierarchy=headings,
                        paragraphs=paras,
                        lists=lists,
                        tables=tables,
                        math_expressions=math_exprs,
                        blocks=blocks,
                        normalized_text=norm_text,
                        raw_extracted_text=raw_content,
                        extractor_used="nvidia_nemotron_parse",
                        model_id=model_id,
                        routing_reason=routing_reason,
                        cached=False,
                        latency_ms=latency_ms,
                        quality=quality,
                    )

                safe_body = redact_secrets(resp.text[:300])
                status = resp.status_code

                # Never retry auth / bad model / 402 billing errors
                if status in (401, 403):
                    raise AuthenticationError(
                        "NVIDIA NIM authentication failed. Check NVIDIA_API_KEY in backend .env."
                    )
                if status == 402:
                    raise QuotaExhaustedError(
                        "NVIDIA free endpoint quota/credits exhausted; paid fallback is disabled."
                    )
                if status in (404, 410):
                    raise ConfigurationError(
                        f"Configured NVIDIA Parse model ({model_id}) or endpoint is unavailable on this account."
                    )

                if status == 429:
                    retry_after_raw = resp.headers.get("retry-after", "")
                    delay = min(5.0, float(retry_after_raw)) if retry_after_raw.isdigit() else min(5.0, float(2 ** attempt))
                    last_exc = RateLimitError(
                        f"NVIDIA Nemotron 3.5 Parse free endpoint rate limit reached (HTTP 429): {safe_body}"
                    )
                    if attempt < max_retries:
                        logger.warning(f"NVIDIA Parse HTTP 429 on attempt {attempt + 1}; backing off {delay:.1f}s")
                        await asyncio.sleep(delay)
                        continue
                    raise last_exc

                if status >= 500:
                    delay = min(4.0, float(2 ** attempt))
                    last_exc = ExternalServiceError(
                        f"NVIDIA Nemotron 3.5 Parse service temporarily unavailable (HTTP {status})."
                    )
                    if attempt < max_retries:
                        logger.warning(f"NVIDIA Parse HTTP {status} on attempt {attempt + 1}; retrying in {delay:.1f}s")
                        await asyncio.sleep(delay)
                        continue
                    raise last_exc

                raise ExternalServiceError(
                    f"NVIDIA Nemotron 3.5 Parse returned HTTP {status}: {safe_body}"
                )

            except (AuthenticationError, ConfigurationError, QuotaExhaustedError):
                raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = NetworkError(
                    f"NVIDIA Nemotron 3.5 Parse request failed or timed out: {redact_secrets(exc)}"
                )
                if attempt < max_retries:
                    delay = min(4.0, float(2 ** attempt))
                    logger.warning(f"NVIDIA Parse transient network error on attempt {attempt + 1}; retrying in {delay:.1f}s")
                    await asyncio.sleep(delay)
                    continue
                raise last_exc from exc
            except RateLimitError:
                raise
            except Exception as exc:
                exc_cls, msg = classify_error(exc, provider="nvidia")
                last_exc = exc_cls(msg)
                break

        latency_ms = int((time.perf_counter() - t0) * 1000)
        await _record_parse_usage(
            model_id=model_id,
            output_tokens=None,
            latency_ms=latency_ms,
            success=False,
            cached=False,
            error_type=type(last_exc).__name__ if last_exc else "ExternalServiceError",
        )
        if last_exc:
            raise last_exc
        raise ExternalServiceError("NVIDIA Nemotron 3.5 Parse failed unexpectedly.")


nvidia_document_parser = NvidiaDocumentParser()
