"""Normalized document extraction schema shared across offline OCR, native PDF, and NVIDIA Nemotron Parse."""

from typing import Literal, Optional

from pydantic import BaseModel, Field

BlockType = Literal[
    "title",
    "heading",
    "section_header",
    "paragraph",
    "list_item",
    "table",
    "formula",
    "caption",
    "figure",
    "page_header",
    "page_footer",
    "footnote",
    "bibliography",
    "other",
]

QualitySeverity = Literal["info", "warning", "error"]


class QualityIssue(BaseModel):
    """A single detected extraction quality issue."""

    code: str
    severity: QualitySeverity
    message: str
    excerpt: Optional[str] = None


class UncertainRegion(BaseModel):
    """A region of extracted text flagged for human review without fabrication."""

    reason: str
    text: str
    line_index: Optional[int] = None
    bbox: Optional[list[float]] = None
    confidence: Optional[float] = None


class QualityReport(BaseModel):
    """Quality validation summary for an extracted page or document."""

    passed: bool
    flagged_for_review: bool = False
    char_count: int = 0
    word_count: int = 0
    paragraph_count: int = 0
    issues: list[QualityIssue] = Field(default_factory=list)
    uncertain_regions: list[UncertainRegion] = Field(default_factory=list)
    mean_confidence: Optional[float] = None


class NormalizedBlock(BaseModel):
    """A single structural layout block in reading order."""

    block_id: str
    reading_order: int
    block_type: BlockType = "paragraph"
    heading_level: Optional[int] = None
    text: str
    bbox: Optional[list[float]] = None
    raw_class: Optional[str] = None
    confidence: Optional[float] = None


class NormalizedPage(BaseModel):
    """Normalized page-level extraction preserving layout, hierarchy, and raw output."""

    document_id: Optional[str] = None
    page_number: int
    slide_number: Optional[int] = None
    heading_hierarchy: list[str] = Field(default_factory=list)
    paragraphs: list[str] = Field(default_factory=list)
    lists: list[str] = Field(default_factory=list)
    tables: list[str] = Field(default_factory=list)
    math_expressions: list[str] = Field(default_factory=list)
    blocks: list[NormalizedBlock] = Field(default_factory=list)
    normalized_text: str = ""
    raw_extracted_text: str = ""
    extractor_used: str = "unknown"
    model_id: Optional[str] = None
    routing_reason: str = ""
    cached: bool = False
    latency_ms: int = 0
    quality: QualityReport = Field(default_factory=lambda: QualityReport(passed=True))


class NormalizedDocument(BaseModel):
    """Full normalized extraction document across all pages/slides."""

    document_id: Optional[str] = None
    title: str
    file_type: str
    source_hash: str
    page_count: int
    pages: list[NormalizedPage] = Field(default_factory=list)
    full_normalized_text: str = ""
    full_raw_text: str = ""
    warnings: list[str] = Field(default_factory=list)
    flagged_for_review: bool = False
