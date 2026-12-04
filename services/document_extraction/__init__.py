"""Document extraction package with NVIDIA Nemotron 3.5 Parse, quality validation, and smart routing."""

from services.document_extraction.nvidia_parser import (
    NvidiaDocumentParser,
    get_nvidia_parse_model,
    get_nvidia_parse_url,
    is_nvidia_parse_configured,
    nvidia_document_parser,
    parse_nemotron_markup,
)
from services.document_extraction.quality import validate_extraction_quality
from services.document_extraction.router import (
    ExtractionMode,
    extract_and_normalize_document,
    extract_image_bytes_smart,
    run_offline_ocr_structured,
)
from services.document_extraction.schema import (
    NormalizedBlock,
    NormalizedDocument,
    NormalizedPage,
    QualityIssue,
    QualityReport,
    UncertainRegion,
)

__all__ = [
    "ExtractionMode",
    "NormalizedBlock",
    "NormalizedDocument",
    "NormalizedPage",
    "NvidiaDocumentParser",
    "QualityIssue",
    "QualityReport",
    "UncertainRegion",
    "extract_and_normalize_document",
    "extract_image_bytes_smart",
    "get_nvidia_parse_model",
    "get_nvidia_parse_url",
    "is_nvidia_parse_configured",
    "nvidia_document_parser",
    "parse_nemotron_markup",
    "run_offline_ocr_structured",
    "validate_extraction_quality",
]
