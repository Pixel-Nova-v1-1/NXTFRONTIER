"""Intelligent extraction router across native PDF/text, offline OCR, and NVIDIA Nemotron 3.5 Parse."""

import hashlib
import io
import re
import time
from pathlib import Path
from typing import Callable, Literal, Optional

import numpy as np
from loguru import logger
from PIL import Image

from nova_study.ai.security import redact_secrets
from nova_study.exceptions import FileOperationError, UnsupportedTypeException
from services.document_extraction.nvidia_parser import (
    is_nvidia_parse_configured,
    nvidia_document_parser,
)
from services.document_extraction.quality import validate_extraction_quality
from services.document_extraction.schema import (
    NormalizedBlock,
    NormalizedDocument,
    NormalizedPage,
)

ExtractionMode = Literal["auto", "nvidia", "offline"]

_MATH_OR_TABLE_RE = re.compile(r"([=±×÷∑∫√≤≥≠≈]|\\frac|\\sum|\\int|\|[^|\n]+\|)")


def run_offline_ocr_structured(
    image_bytes: bytes,
    *,
    page_number: int = 1,
    document_id: Optional[str] = None,
    routing_reason: str = "offline_ocr",
) -> NormalizedPage:
    """Run RapidOCR and normalize lines, bounding boxes, and real per-line confidences."""
    t0 = time.perf_counter()
    blocks: list[NormalizedBlock] = []
    lines: list[str] = []
    img_w, img_h = 1, 1

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img_w, img_h = max(1, img.width), max(1, img.height)
    except Exception:
        pass

    try:
        from rapidocr_onnxruntime import RapidOCR

        # Reuse cached singleton from extractors if already initialized
        from nova_study.ingestion import extractors as legacy_ext

        if legacy_ext._RAPID_OCR_INSTANCE is None:
            legacy_ext._RAPID_OCR_INSTANCE = RapidOCR()
        result, _ = legacy_ext._RAPID_OCR_INSTANCE(image_bytes)
        if result:
            for idx, item in enumerate(result):
                if len(item) < 2 or not item[1]:
                    continue
                txt = str(item[1]).strip()
                if not txt:
                    continue
                conf = float(item[2]) if len(item) >= 3 and item[2] is not None else None
                bbox_norm: Optional[list[float]] = None
                box_pts = item[0]
                if isinstance(box_pts, (list, tuple)) and len(box_pts) >= 4:
                    try:
                        xs = [float(p[0]) / img_w for p in box_pts]
                        ys = [float(p[1]) / img_h for p in box_pts]
                        bbox_norm = [
                            round(min(xs), 4),
                            round(min(ys), 4),
                            round(max(xs), 4),
                            round(max(ys), 4),
                        ]
                    except Exception:
                        bbox_norm = None

                lines.append(txt)
                blocks.append(
                    NormalizedBlock(
                        block_id=f"ocr_{idx}",
                        reading_order=idx,
                        block_type="paragraph",
                        text=txt,
                        bbox=bbox_norm,
                        raw_class="RapidOCR",
                        confidence=round(conf, 4) if conf is not None else None,
                    )
                )
    except ImportError:
        logger.debug("rapidocr-onnxruntime not installed; offline OCR unavailable")
    except Exception as exc:
        logger.warning(f"Offline RapidOCR failed: {redact_secrets(exc)}")

    raw_text = "\n".join(lines).strip()
    latency_ms = int((time.perf_counter() - t0) * 1000)
    quality = validate_extraction_quality(
        raw_text,
        blocks=blocks,
        page_number=page_number,
        document_id=document_id,
    )
    return NormalizedPage(
        document_id=document_id,
        page_number=page_number,
        paragraphs=[raw_text] if raw_text else [],
        blocks=blocks,
        normalized_text=raw_text,
        raw_extracted_text=raw_text,
        extractor_used="offline_ocr",
        model_id="rapidocr-onnxruntime",
        routing_reason=routing_reason,
        cached=False,
        latency_ms=latency_ms,
        quality=quality,
    )


def _detect_complex_or_handwritten_cues(image_bytes: bytes, offline_page: NormalizedPage) -> Optional[str]:
    """Return a non-empty routing reason if the image likely needs NVIDIA Nemotron 3.5 Parse."""
    if not offline_page.normalized_text:
        return "empty_offline_ocr"

    if not offline_page.quality.passed:
        codes = ",".join(i.code for i in offline_page.quality.issues[:3])
        return f"offline_quality_failed:{codes}"

    confs = [b.confidence for b in offline_page.blocks if b.confidence is not None]
    if confs:
        mean_c = sum(confs) / len(confs)
        min_c = min(confs)
        if mean_c < 0.93 or min_c < 0.86:
            return f"low_ocr_confidence(mean={mean_c:.2f},min={min_c:.2f})"

    # Detect multi-column / table structure (multiple distinct x-regions sharing vertical y band)
    boxed = [b for b in offline_page.blocks if b.bbox and len(b.bbox) == 4]
    row_collisions = 0
    for i in range(len(boxed)):
        y_mid_i = (boxed[i].bbox[1] + boxed[i].bbox[3]) / 2.0  # type: ignore[index]
        for j in range(i + 1, len(boxed)):
            y_mid_j = (boxed[j].bbox[1] + boxed[j].bbox[3]) / 2.0  # type: ignore[index]
            if abs(y_mid_i - y_mid_j) < 0.025:
                x_gap = abs(boxed[i].bbox[0] - boxed[j].bbox[0])  # type: ignore[index]
                if x_gap > 0.22:
                    row_collisions += 1
                    if row_collisions >= 2:
                        return "multi_column_or_table_layout"

    # Detect math expressions / equations that offline OCR often mangles
    if len(_MATH_OR_TABLE_RE.findall(offline_page.normalized_text)) >= 2:
        return "mathematical_or_structured_notation"

    # Check visual background complexity (lined/ruled notebook paper or non-uniform scan)
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            gray = img.convert("L").resize((256, 256))
            arr = np.asarray(gray, dtype=np.float32)
            # Clean digital screenshots/printed renders have >75% near-white uniform background
            near_white_ratio = float(np.mean(arr > 238))
            row_means = np.mean(arr, axis=1)
            # Ruled notebook lines create periodic horizontal intensity dips
            horizontal_line_dips = int(np.sum(np.diff(row_means) < -6.0))
            if horizontal_line_dips >= 6 and near_white_ratio < 0.72:
                return "ruled_or_scanned_notebook_background"
    except Exception:
        pass

    return None


async def extract_image_bytes_smart(
    image_bytes: bytes,
    *,
    page_number: int = 1,
    document_id: Optional[str] = None,
    filename: str = "page.png",
    mode: ExtractionMode = "auto",
) -> tuple[NormalizedPage, list[str]]:
    """Route a page image cleanly between offline OCR (clean printed) and NVIDIA Nemotron 3.5 Parse (handwritten/complex)."""
    warnings: list[str] = []

    if mode == "offline":
        page = run_offline_ocr_structured(
            image_bytes,
            page_number=page_number,
            document_id=document_id,
            routing_reason="explicit_offline_mode",
        )
        if not page.normalized_text:
            raise FileOperationError(
                f"Could not extract readable text from '{filename}' using local offline OCR."
            )
        return page, ["Extracted via local offline OCR."]

    if mode == "nvidia":
        page = await nvidia_document_parser.parse_image(
            image_bytes,
            page_number=page_number,
            document_id=document_id,
            filename=filename,
            routing_reason="explicit_nvidia_mode",
        )
        return page, []

    # Auto mode: run fast local RapidOCR probe first (0 API cost) to avoid sending clean printed pages needlessly
    offline_page = run_offline_ocr_structured(
        image_bytes,
        page_number=page_number,
        document_id=document_id,
        routing_reason="clean_printed_image_offline_ocr",
    )
    nvidia_reason = _detect_complex_or_handwritten_cues(image_bytes, offline_page)

    if nvidia_reason is None:
        return offline_page, ["Clean printed text detected; used local offline OCR."]

    # Route handwritten / complex / poor-OCR page to NVIDIA Nemotron 3.5 Parse
    if is_nvidia_parse_configured():
        try:
            nvidia_page = await nvidia_document_parser.parse_image(
                image_bytes,
                page_number=page_number,
                document_id=document_id,
                filename=filename,
                routing_reason=nvidia_reason,
            )
            if nvidia_page.quality.flagged_for_review:
                warnings.append(
                    f"Page {page_number} extracted via NVIDIA Nemotron 3.5 Parse with review flags."
                )
            return nvidia_page, warnings
        except Exception as exc:
            safe_msg = redact_secrets(exc)
            logger.warning(
                f"NVIDIA Nemotron 3.5 Parse unavailable on page {page_number} ({safe_msg}); checking offline fallback."
            )
            if offline_page.normalized_text:
                offline_page.routing_reason = f"offline_fallback_after_nvidia_error:{nvidia_reason}"
                offline_page.quality.flagged_for_review = True
                warnings.append(
                    f"NVIDIA Nemotron 3.5 Parse unavailable ({safe_msg}). Used local offline OCR fallback; please review extracted text."
                )
                return offline_page, warnings
            raise FileOperationError(
                f"NVIDIA Nemotron 3.5 Parse unavailable ({safe_msg}) and local offline OCR found no readable text."
            ) from exc

    # NVIDIA key not configured -> use offline OCR if available, otherwise raise clear config/extraction error
    if offline_page.normalized_text:
        offline_page.routing_reason = f"offline_no_nvidia_key:{nvidia_reason}"
        offline_page.quality.flagged_for_review = True
        warnings.append(
            f"Handwritten/complex page detected ({nvidia_reason}), but NVIDIA_API_KEY is not configured. Used local offline OCR; review recommended."
        )
        return offline_page, warnings

    raise FileOperationError(
        f"Could not extract readable text from '{filename}' using local OCR, and NVIDIA_API_KEY is not configured for Nemotron 3.5 Parse."
    )


async def extract_and_normalize_document(
    file_path: str,
    *,
    document_id: Optional[str] = None,
    mode: ExtractionMode = "auto",
    on_page_progress: Optional[Callable[[int, int, str], None]] = None,
) -> NormalizedDocument:
    """Extract and normalize any supported study file with intelligent PDF/image routing."""
    from nova_study.ingestion.extractors import (
        SUPPORTED_DOCUMENT_EXTENSIONS,
        _extract_docx,
        _extract_legacy_ppt,
        _extract_pptx,
        _extract_text_or_markdown,
    )

    path = Path(file_path)
    if not path.exists():
        raise FileOperationError(f"File not found: {file_path}")

    ext = path.suffix.lower()
    if ext not in SUPPORTED_DOCUMENT_EXTENSIONS:
        raise UnsupportedTypeException(
            f"Unsupported file type '{ext}'. Supported types: PDF, PPTX, DOCX, TXT, Markdown, and images (PNG/JPG/WEBP)."
        )

    raw_bytes = path.read_bytes()
    source_hash = hashlib.sha256(raw_bytes).hexdigest()

    # 1. Image files -> intelligent routing between offline OCR and NVIDIA Nemotron 3.5 Parse
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        try:
            with Image.open(path) as img:
                img.verify()
        except Exception as exc:
            raise FileOperationError(f"Invalid or corrupted image '{path.name}': {exc}") from exc

        if on_page_progress:
            on_page_progress(0, 1, "Running OCR / AI document parsing on image")
        page, page_warnings = await extract_image_bytes_smart(
            raw_bytes,
            page_number=1,
            document_id=document_id,
            filename=path.name,
            mode=mode,
        )
        if on_page_progress:
            on_page_progress(1, 1, f"Completed image extraction ({page.extractor_used})")
        return NormalizedDocument(
            document_id=document_id,
            title=path.stem,
            file_type="image",
            source_hash=source_hash,
            page_count=1,
            pages=[page],
            full_normalized_text=f"[Page 1]\n{page.normalized_text}".strip(),
            full_raw_text=page.raw_extracted_text,
            warnings=page_warnings,
            flagged_for_review=page.quality.flagged_for_review,
        )

    # 2. PDF -> prefer native pypdf text extraction; route scanned/empty-text pages with images to smart image extraction
    if ext == ".pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(str(path))
        except Exception as exc:
            raise FileOperationError(f"Could not open PDF '{path.name}': {exc}") from exc

        pages: list[NormalizedPage] = []
        warnings: list[str] = []
        total_pdf_pages = max(1, len(reader.pages))

        for idx, pdf_page in enumerate(reader.pages, start=1):
            if on_page_progress:
                on_page_progress(idx - 1, total_pdf_pages, f"Extracting PDF page {idx} of {total_pdf_pages}")
            native_text = (pdf_page.extract_text() or "").strip()
            if native_text and len(native_text) >= 25:
                quality = validate_extraction_quality(
                    native_text,
                    page_number=idx,
                    document_id=document_id,
                )
                if quality.passed or len(native_text) >= 80:
                    pages.append(
                        NormalizedPage(
                            document_id=document_id,
                            page_number=idx,
                            heading_hierarchy=[f"Page {idx}"],
                            paragraphs=[p.strip() for p in re.split(r"\n\s*\n", native_text) if p.strip()],
                            blocks=[
                                NormalizedBlock(
                                    block_id=f"pdf_{idx}_0",
                                    reading_order=0,
                                    block_type="paragraph",
                                    text=native_text,
                                )
                            ],
                            normalized_text=native_text,
                            raw_extracted_text=native_text,
                            extractor_used="native_pdf",
                            model_id="pypdf",
                            routing_reason="native_pdf_text_layer",
                            quality=quality,
                        )
                    )
                    continue

            # Scanned/image-only PDF page -> extract embedded images and route smartly
            page_parts: list[NormalizedPage] = []
            try:
                for img_idx, image_file in enumerate(pdf_page.images):
                    try:
                        img_page, img_warns = await extract_image_bytes_smart(
                            image_file.data,
                            page_number=idx,
                            document_id=document_id,
                            filename=f"{path.stem}_p{idx}_{img_idx}.png",
                            mode=mode,
                        )
                        page_parts.append(img_page)
                        warnings.extend(img_warns)
                    except Exception as exc:
                        warnings.append(f"Scanned page {idx} image {img_idx + 1}: {redact_secrets(exc)}")
            except Exception:
                pass

            if page_parts:
                if len(page_parts) == 1:
                    pages.append(page_parts[0])
                else:
                    merged_norm = "\n\n".join(p.normalized_text for p in page_parts if p.normalized_text)
                    merged_raw = "\n\n".join(p.raw_extracted_text for p in page_parts if p.raw_extracted_text)
                    merged_blocks = [b for p in page_parts for b in p.blocks]
                    pages.append(
                        NormalizedPage(
                            document_id=document_id,
                            page_number=idx,
                            heading_hierarchy=[h for p in page_parts for h in p.heading_hierarchy],
                            paragraphs=[pr for p in page_parts for pr in p.paragraphs],
                            lists=[li for p in page_parts for li in p.lists],
                            tables=[tb for p in page_parts for tb in p.tables],
                            math_expressions=[me for p in page_parts for me in p.math_expressions],
                            blocks=merged_blocks,
                            normalized_text=merged_norm,
                            raw_extracted_text=merged_raw,
                            extractor_used=page_parts[0].extractor_used,
                            model_id=page_parts[0].model_id,
                            routing_reason="scanned_pdf_multi_image",
                            quality=validate_extraction_quality(
                                merged_norm,
                                blocks=merged_blocks,
                                page_number=idx,
                                document_id=document_id,
                            ),
                        )
                    )
                warnings.append(f"Applied image extraction on scanned PDF page {idx}.")
            elif native_text:
                pages.append(
                    NormalizedPage(
                        document_id=document_id,
                        page_number=idx,
                        paragraphs=[native_text],
                        normalized_text=native_text,
                        raw_extracted_text=native_text,
                        extractor_used="native_pdf",
                        model_id="pypdf",
                        routing_reason="native_pdf_short_text",
                        quality=validate_extraction_quality(native_text, page_number=idx, document_id=document_id),
                    )
                )

        if not pages:
            raise FileOperationError(
                f"No readable text was found in PDF '{path.name}'. If it is a scanned document, ensure OCR/NVIDIA Parse is available or upload clear page images."
            )

        title = (reader.metadata.title if reader.metadata and reader.metadata.title else None) or path.stem
        full_norm = "\n\n".join(f"[Page {p.page_number}]\n{p.normalized_text}".strip() for p in pages if p.normalized_text)
        full_raw = "\n\n".join(p.raw_extracted_text for p in pages if p.raw_extracted_text)
        return NormalizedDocument(
            document_id=document_id,
            title=str(title).strip() or path.stem,
            file_type="pdf",
            source_hash=source_hash,
            page_count=len(reader.pages),
            pages=pages,
            full_normalized_text=full_norm,
            full_raw_text=full_raw,
            warnings=list(dict.fromkeys(warnings)),
            flagged_for_review=any(p.quality.flagged_for_review for p in pages),
        )

    # 3. PPTX / DOCX / TXT / MD -> wrap existing proven extractors in NormalizedDocument
    if on_page_progress:
        on_page_progress(0, 1, f"native_{ext.lstrip('.')}_start")
    if ext == ".pptx":
        legacy = _extract_pptx(path)
    elif ext == ".ppt":
        legacy = _extract_legacy_ppt(path)
    elif ext == ".docx":
        legacy = _extract_docx(path)
    else:
        legacy = _extract_text_or_markdown(path, ext)

    pages = []
    total_segs = max(1, len(legacy.segments))
    for idx, seg in enumerate(legacy.segments, start=1):
        if on_page_progress:
            on_page_progress(idx, total_segs, f"native_{legacy.file_type}")
        pnum = seg.page_number or seg.slide_number or idx
        q = validate_extraction_quality(seg.text, page_number=pnum, document_id=document_id)
        pages.append(
            NormalizedPage(
                document_id=document_id,
                page_number=pnum,
                slide_number=seg.slide_number,
                heading_hierarchy=[seg.section_title] if seg.section_title else [],
                paragraphs=[p.strip() for p in re.split(r"\n\s*\n", seg.text) if p.strip()],
                blocks=[
                    NormalizedBlock(
                        block_id=f"seg_{idx}_0",
                        reading_order=0,
                        block_type="paragraph",
                        text=seg.text,
                    )
                ],
                normalized_text=seg.text,
                raw_extracted_text=seg.text,
                extractor_used=f"native_{legacy.file_type}",
                model_id=None,
                routing_reason=f"native_{legacy.file_type}_parser",
                quality=q,
            )
        )

    return NormalizedDocument(
        document_id=document_id,
        title=legacy.title,
        file_type=legacy.file_type,
        source_hash=source_hash,
        page_count=legacy.page_count,
        pages=pages,
        full_normalized_text=legacy.full_text,
        full_raw_text=legacy.full_text,
        warnings=list(legacy.warnings),
        flagged_for_review=any(p.quality.flagged_for_review for p in pages),
    )
