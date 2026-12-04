"""Lightweight pure-Python document extractors preserving page and slide numbers."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Callable, List, Optional

if TYPE_CHECKING:
    from services.document_extraction.schema import NormalizedDocument

from loguru import logger

from nova_study.exceptions import FileOperationError, UnsupportedTypeException

SUPPORTED_DOCUMENT_EXTENSIONS = {
    ".pdf",
    ".pptx",
    ".ppt",
    ".docx",
    ".txt",
    ".md",
    ".markdown",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
}


def supported_extensions() -> set[str]:
    """Return supported study material file extensions."""
    return set(SUPPORTED_DOCUMENT_EXTENSIONS)


@dataclass
class ExtractedSegment:
    """Single extracted page, slide, or section of a study document."""

    text: str
    page_number: Optional[int] = None
    slide_number: Optional[int] = None
    section_title: Optional[str] = None


@dataclass
class ExtractedDocument:
    """Structured extraction result for a study material."""

    title: str
    file_type: str
    page_count: int
    segments: List[ExtractedSegment]
    warnings: List[str]
    normalized: Optional["NormalizedDocument"] = field(default=None)

    @property
    def full_text(self) -> str:
        parts = []
        for seg in self.segments:
            prefix = ""
            if seg.slide_number is not None:
                prefix = f"[Slide {seg.slide_number}] "
            elif seg.page_number is not None:
                prefix = f"[Page {seg.page_number}] "
            if seg.section_title:
                prefix += f"{seg.section_title}\n"
            parts.append(f"{prefix}{seg.text}".strip())
        return "\n\n".join(p for p in parts if p)


_RAPID_OCR_INSTANCE = None


def _run_local_ocr_on_image_bytes(image_bytes: bytes) -> str:
    """Run local OCR using RapidOCR (no AI API cost) if installed."""
    global _RAPID_OCR_INSTANCE
    try:
        from rapidocr_onnxruntime import RapidOCR

        if _RAPID_OCR_INSTANCE is None:
            _RAPID_OCR_INSTANCE = RapidOCR()
        result, _ = _RAPID_OCR_INSTANCE(image_bytes)
        if not result:
            return ""
        lines = [item[1] for item in result if len(item) >= 2 and item[1]]
        return "\n".join(lines).strip()
    except ImportError:
        logger.debug("rapidocr-onnxruntime not installed; skipping image OCR")
        return ""
    except Exception as exc:
        logger.warning(f"Local OCR failed: {exc}")
        return ""


def _extract_pdf(path: Path) -> ExtractedDocument:
    from pypdf import PdfReader

    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        raise FileOperationError(f"Could not open PDF '{path.name}': {exc}") from exc

    segments: List[ExtractedSegment] = []
    warnings: List[str] = []
    for idx, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if not text:
            # Attempt lightweight local OCR on embedded page images if text layer is empty
            ocr_texts = []
            try:
                for image_file in page.images:
                    ocr_out = _run_local_ocr_on_image_bytes(image_file.data)
                    if ocr_out:
                        ocr_texts.append(ocr_out)
            except Exception:
                pass
            text = "\n".join(ocr_texts).strip()
            if text:
                warnings.append(f"Applied local OCR on scanned page {idx}.")
        if text:
            segments.append(
                ExtractedSegment(
                    text=text,
                    page_number=idx,
                    section_title=f"Page {idx}",
                )
            )

    if not segments:
        raise FileOperationError(
            f"No readable text was found in PDF '{path.name}'. If it is a scanned document, ensure OCR is available or upload clear page images."
        )

    title = (reader.metadata.title if reader.metadata and reader.metadata.title else None) or path.stem
    return ExtractedDocument(
        title=str(title).strip() or path.stem,
        file_type="pdf",
        page_count=len(reader.pages),
        segments=segments,
        warnings=warnings,
    )


def _extract_pptx(path: Path) -> ExtractedDocument:
    from pptx import Presentation

    try:
        prs = Presentation(str(path))
    except Exception as exc:
        raise FileOperationError(f"Could not open PowerPoint '{path.name}': {exc}") from exc

    segments: List[ExtractedSegment] = []
    for idx, slide in enumerate(prs.slides, start=1):
        lines: list[str] = []
        slide_title: Optional[str] = None
        if slide.shapes.title and slide.shapes.title.text:
            slide_title = slide.shapes.title.text.strip()
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    txt = para.text.strip()
                    if txt:
                        lines.append(txt)
            if shape.has_table:
                for row in shape.table.rows:
                    row_cells = [c.text.strip() for c in row.cells if c.text.strip()]
                    if row_cells:
                        lines.append(" | ".join(row_cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append(f"Speaker Notes: {notes}")

        body = "\n".join(dict.fromkeys(lines)).strip()
        if body:
            segments.append(
                ExtractedSegment(
                    text=body,
                    slide_number=idx,
                    section_title=slide_title or f"Slide {idx}",
                )
            )

    if not segments:
        raise FileOperationError(f"No readable slide text found in '{path.name}'.")

    return ExtractedDocument(
        title=path.stem,
        file_type="pptx",
        page_count=len(prs.slides),
        segments=segments,
        warnings=[],
    )


def _extract_legacy_ppt(path: Path) -> ExtractedDocument:
    raise UnsupportedTypeException(
        f"Legacy binary '.ppt' ('{path.name}') cannot be parsed cleanly without external office converters. Please save or export it as '.pptx' or '.pdf' and re-upload."
    )


def _extract_docx(path: Path) -> ExtractedDocument:
    from docx import Document

    try:
        doc = Document(str(path))
    except Exception as exc:
        raise FileOperationError(f"Could not open DOCX '{path.name}': {exc}") from exc

    segments: List[ExtractedSegment] = []
    current_title = "Section 1"
    buffer: list[str] = []
    word_counter = 0

    def _flush() -> None:
        nonlocal buffer, word_counter
        text = "\n".join(buffer).strip()
        if text:
            est_page = max(1, (word_counter // 350) + 1)
            segments.append(
                ExtractedSegment(
                    text=text,
                    page_number=est_page,
                    section_title=current_title,
                )
            )
            word_counter += len(text.split())
        buffer = []

    for para in doc.paragraphs:
        txt = para.text.strip()
        if not txt:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        if style_name.startswith("heading"):
            _flush()
            current_title = txt[:120]
        else:
            buffer.append(txt)

    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                buffer.append(" | ".join(cells))

    _flush()

    if not segments:
        raise FileOperationError(f"No readable text found in DOCX '{path.name}'.")

    page_count = max(seg.page_number or 1 for seg in segments)
    return ExtractedDocument(
        title=path.stem,
        file_type="docx",
        page_count=page_count,
        segments=segments,
        warnings=[],
    )


def _extract_text_or_markdown(path: Path, ext: str) -> ExtractedDocument:
    raw_bytes = path.read_bytes()
    try:
        content = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        content = raw_bytes.decode("latin-1", errors="replace")

    content = content.strip()
    if not content:
        raise FileOperationError(f"Uploaded file '{path.name}' is empty.")

    segments: List[ExtractedSegment] = []
    if ext in (".md", ".markdown"):
        current_heading = path.stem
        lines: list[str] = []
        section_idx = 1
        for line in content.splitlines():
            if line.lstrip().startswith("#"):
                body = "\n".join(lines).strip()
                if body:
                    segments.append(
                        ExtractedSegment(
                            text=body,
                            page_number=section_idx,
                            section_title=current_heading,
                        )
                    )
                    section_idx += 1
                    lines = []
                current_heading = line.lstrip("#").strip() or current_heading
            else:
                lines.append(line)
        tail = "\n".join(lines).strip()
        if tail:
            segments.append(
                ExtractedSegment(
                    text=tail,
                    page_number=section_idx,
                    section_title=current_heading,
                )
            )
    else:
        segments.append(
            ExtractedSegment(
                text=content,
                page_number=1,
                section_title=path.stem,
            )
        )

    return ExtractedDocument(
        title=path.stem,
        file_type="markdown" if ext in (".md", ".markdown") else "txt",
        page_count=max(1, len(segments)),
        segments=segments,
        warnings=[],
    )


def _extract_image(path: Path) -> ExtractedDocument:
    from PIL import Image

    try:
        with Image.open(path) as img:
            img.verify()
    except Exception as exc:
        raise FileOperationError(f"Invalid or corrupted image '{path.name}': {exc}") from exc

    image_bytes = path.read_bytes()
    text = _run_local_ocr_on_image_bytes(image_bytes)
    if not text:
        raise FileOperationError(
            f"Could not extract readable text from image '{path.name}' using local OCR. Ensure the text is clear and high-contrast, or upload a PDF/document."
        )

    return ExtractedDocument(
        title=path.stem,
        file_type="image",
        page_count=1,
        segments=[
            ExtractedSegment(
                text=text,
                page_number=1,
                section_title="Image OCR",
            )
        ],
        warnings=["Extracted via local offline OCR."],
    )


def extract_study_file(file_path: str) -> ExtractedDocument:
    """Extract text and page/slide metadata from a supported study file."""
    path = Path(file_path)
    if not path.exists():
        raise FileOperationError(f"File not found: {file_path}")

    ext = path.suffix.lower()
    if ext not in SUPPORTED_DOCUMENT_EXTENSIONS:
        raise UnsupportedTypeException(
            f"Unsupported file type '{ext}'. Supported types: PDF, PPTX, DOCX, TXT, Markdown, and images (PNG/JPG/WEBP)."
        )

    if ext == ".pdf":
        return _extract_pdf(path)
    if ext == ".pptx":
        return _extract_pptx(path)
    if ext == ".ppt":
        return _extract_legacy_ppt(path)
    if ext == ".docx":
        return _extract_docx(path)
    if ext in (".txt", ".md", ".markdown"):
        return _extract_text_or_markdown(path, ext)
    return _extract_image(path)


async def extract_study_file_async(
    file_path: str,
    *,
    document_id: Optional[str] = None,
    mode: str = "auto",
    on_page_progress: Optional[Callable[[int, int, str], None]] = None,
) -> ExtractedDocument:
    """Async extraction using intelligent routing (native PDF, offline OCR, and NVIDIA Nemotron 3.5 Parse)."""
    from services.document_extraction.router import ExtractionMode, extract_and_normalize_document

    safe_mode: ExtractionMode = mode if mode in ("auto", "nvidia", "offline") else "auto"  # type: ignore[assignment]
    norm_doc = await extract_and_normalize_document(
        file_path,
        document_id=document_id,
        mode=safe_mode,
        on_page_progress=on_page_progress,
    )
    segments: List[ExtractedSegment] = []
    for page in norm_doc.pages:
        if not page.normalized_text.strip():
            continue
        section_title = (
            page.heading_hierarchy[0]
            if page.heading_hierarchy
            else (f"Slide {page.slide_number}" if page.slide_number is not None else f"Page {page.page_number}")
        )
        segments.append(
            ExtractedSegment(
                text=page.normalized_text,
                page_number=page.page_number if page.slide_number is None else None,
                slide_number=page.slide_number,
                section_title=section_title,
            )
        )

    return ExtractedDocument(
        title=norm_doc.title,
        file_type=norm_doc.file_type,
        page_count=norm_doc.page_count,
        segments=segments,
        warnings=list(norm_doc.warnings),
        normalized=norm_doc,
    )
