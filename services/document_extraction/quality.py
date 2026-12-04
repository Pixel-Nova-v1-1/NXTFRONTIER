"""Extraction quality validation without silent fabrication or synthetic confidence."""

import re
from statistics import mean
from typing import Optional

from services.document_extraction.schema import (
    NormalizedBlock,
    QualityIssue,
    QualityReport,
    UncertainRegion,
)

# Detect merged lowercase->Uppercase or abnormally long alpha words typical of OCR space loss
_MERGED_CAMEL_RE = re.compile(r"\b[a-z]{3,}[A-Z][a-z]{2,}\b")
_MISSING_PUNCT_SPACE_RE = re.compile(r"[a-z]{2,}[,;][a-zA-Z]{2,}")
_LONG_TOKEN_RE = re.compile(r"\b[A-Za-z]{18,}\b")
# Suspicious CJK / replacement / stray symbol mixed into Latin OCR
_STRAY_NON_LATIN_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\ufffd]")
_MIDWORD_SYMBOL_RE = re.compile(r"\b[A-Za-z]+[&@#$%^*][A-Za-z]*\b")
_MIDWORD_DIGIT_RE = re.compile(r"\b[A-Za-z]{2,}[0158][A-Za-z]{2,}\b")
_REPEATED_CONSONANT_CLUSTER_RE = re.compile(r"[bcdfghjklmnpqrstvwxyzBCDFGHJKLMNPQRSTVWXYZ]{5,}")

_ALLOWED_LONG_TECHNICAL_SUBSTRINGS = (
    "http",
    "recommendation",
    "characterization",
    "implementation",
    "classification",
    "transformation",
    "representation",
    "initialization",
    "generalization",
    "multiplication",
    "differentiation",
    "interpretation",
    "acknowledgement",
    "phosphor",
)


def _is_url_or_code(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith(("http://", "https://", "```", "|"))


def validate_extraction_quality(
    text: str,
    *,
    blocks: Optional[list[NormalizedBlock]] = None,
    page_number: Optional[int] = None,
    document_id: Optional[str] = None,
    require_document_id: bool = False,
) -> QualityReport:
    """Assess extraction quality across 8 structural and lexical checks without inventing text."""
    issues: list[QualityIssue] = []
    uncertain_regions: list[UncertainRegion] = []
    cleaned = (text or "").strip()

    # 8. Missing page metadata
    if page_number is None or page_number < 1:
        issues.append(
            QualityIssue(
                code="missing_page_metadata",
                severity="warning",
                message="Page number metadata is missing or invalid.",
            )
        )
    if require_document_id and not (document_id and document_id.strip()):
        issues.append(
            QualityIssue(
                code="missing_document_id",
                severity="warning",
                message="Document ID metadata is missing.",
            )
        )

    # 3. Empty or unusually short extraction
    words = re.findall(r"\S+", cleaned)
    alpha_words = re.findall(r"[A-Za-z0-9]+", cleaned)
    if not cleaned:
        issues.append(
            QualityIssue(
                code="empty_extraction",
                severity="error",
                message="Extracted text is empty.",
            )
        )
        return QualityReport(
            passed=False,
            flagged_for_review=True,
            char_count=0,
            word_count=0,
            paragraph_count=0,
            issues=issues,
            uncertain_regions=uncertain_regions,
            mean_confidence=None,
        )

    if len(cleaned) < 20 or len(alpha_words) < 3:
        issues.append(
            QualityIssue(
                code="unusually_short_extraction",
                severity="warning",
                message=f"Extraction is unusually short ({len(cleaned)} chars, {len(alpha_words)} tokens).",
                excerpt=cleaned[:120],
            )
        )
        uncertain_regions.append(
            UncertainRegion(
                reason="Unusually short extraction — verify image legibility or completeness",
                text=cleaned[:200],
            )
        )

    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]

    # 1. Missing or merged spaces
    merged_hits: list[tuple[int, str]] = []
    for idx, line in enumerate(lines):
        if _is_url_or_code(line):
            continue
        for tok in _MERGED_CAMEL_RE.findall(line):
            merged_hits.append((idx, tok))
        for tok in _MISSING_PUNCT_SPACE_RE.findall(line):
            merged_hits.append((idx, tok))
        for tok in _LONG_TOKEN_RE.findall(line):
            low = tok.lower()
            if not any(sub in low for sub in _ALLOWED_LONG_TECHNICAL_SUBSTRINGS):
                merged_hits.append((idx, tok))

    if merged_hits:
        sample = ", ".join(tok for _, tok in merged_hits[:5])
        issues.append(
            QualityIssue(
                code="merged_or_missing_spaces",
                severity="warning",
                message=f"Detected {len(merged_hits)} likely merged-word or missing-space token(s).",
                excerpt=sample,
            )
        )
        for idx, tok in merged_hits[:5]:
            uncertain_regions.append(
                UncertainRegion(
                    reason="Possible merged words or missing spaces",
                    text=lines[idx][:220],
                    line_index=idx + 1,
                )
            )

    # 2. Suspicious character substitutions
    sub_hits: list[tuple[int, str]] = []
    for idx, line in enumerate(lines):
        if _is_url_or_code(line):
            continue
        if _STRAY_NON_LATIN_RE.search(line):
            sub_hits.append((idx, line[:120]))
        for m in _MIDWORD_SYMBOL_RE.findall(line):
            sub_hits.append((idx, m))
        for m in _MIDWORD_DIGIT_RE.findall(line):
            sub_hits.append((idx, m))
        for m in _REPEATED_CONSONANT_CLUSTER_RE.findall(line):
            if m.lower() not in ("https", "strengths", "twelfths"):
                sub_hits.append((idx, m))

    if sub_hits:
        sample = ", ".join(s for _, s in sub_hits[:5])
        issues.append(
            QualityIssue(
                code="suspicious_character_substitutions",
                severity="warning",
                message=f"Detected {len(sub_hits)} suspicious character substitution(s).",
                excerpt=sample,
            )
        )
        for idx, _ in sub_hits[:5]:
            uncertain_regions.append(
                UncertainRegion(
                    reason="Suspicious character substitution in OCR output",
                    text=lines[idx][:220],
                    line_index=idx + 1,
                )
            )

    # 4. Missing paragraphs in large prose blocks
    if len(cleaned) > 700 and len(paragraphs) <= 1 and len(lines) > 6:
        issues.append(
            QualityIssue(
                code="missing_paragraphs",
                severity="warning",
                message="Long extracted page lacks paragraph breaks.",
            )
        )

    # 5. Duplicated text
    dup_count = 0
    seen_long_lines: set[str] = set()
    prev_line = ""
    for idx, line in enumerate(lines):
        norm = re.sub(r"\s+", " ", line.lower())
        if len(norm) >= 20:
            if norm == prev_line or norm in seen_long_lines:
                dup_count += 1
                uncertain_regions.append(
                    UncertainRegion(
                        reason="Duplicated extracted text line",
                        text=line[:200],
                        line_index=idx + 1,
                    )
                )
            seen_long_lines.add(norm)
        prev_line = norm

    if dup_count:
        issues.append(
            QualityIssue(
                code="duplicated_text",
                severity="warning",
                message=f"Detected {dup_count} duplicated line(s) in extraction.",
            )
        )

    # 6. Broken reading order (fragmented single-word lines OR out-of-order bounding boxes)
    if len(lines) >= 8:
        single_word_lines = sum(1 for ln in lines if len(ln.split()) <= 1 and len(ln) > 1)
        if single_word_lines / len(lines) >= 0.55:
            issues.append(
                QualityIssue(
                    code="fragmented_reading_order",
                    severity="warning",
                    message=f"Fragmented line breaks ({single_word_lines}/{len(lines)} single-token lines) suggest broken reading order.",
                )
            )

    if blocks:
        y_jumps = 0
        prev_y: Optional[float] = None
        prev_x: Optional[float] = None
        for b in blocks:
            if b.bbox and len(b.bbox) >= 4:
                x1, y1 = float(b.bbox[0]), float(b.bbox[1])
                if prev_y is not None and prev_x is not None:
                    # Only flag backward vertical jump if not clearly moving to a right column
                    if y1 < prev_y - 0.15 and x1 <= prev_x + 0.25:
                        y_jumps += 1
                prev_y, prev_x = y1, x1
        if y_jumps >= 2:
            issues.append(
                QualityIssue(
                    code="broken_reading_order",
                    severity="warning",
                    message=f"Detected {y_jumps} backward vertical bounding-box jumps.",
                )
            )

    # 7. Unexpected OCR output (excessive symbol noise)
    non_space_chars = [ch for ch in cleaned if not ch.isspace()]
    if non_space_chars:
        weird_chars = sum(
            1
            for ch in non_space_chars
            if not (ch.isalnum() or ch in ".,;:!?'-()[]{}/\\+*=%#$&\"`~<>|_")
        )
        if weird_chars / len(non_space_chars) > 0.12:
            issues.append(
                QualityIssue(
                    code="unexpected_ocr_output",
                    severity="warning",
                    message="High ratio of unexpected or non-standard characters in extracted output.",
                )
            )

    # Confidence scores: retain real scores when provided, NEVER fabricate when absent
    conf_values: list[float] = []
    if blocks:
        for b in blocks:
            if b.confidence is not None:
                conf_values.append(float(b.confidence))
                if b.confidence < 0.72 and b.text.strip():
                    uncertain_regions.append(
                        UncertainRegion(
                            reason=f"Low OCR confidence ({b.confidence:.2f})",
                            text=b.text.strip()[:220],
                            bbox=b.bbox,
                            confidence=round(float(b.confidence), 4),
                        )
                    )
    mean_conf = round(mean(conf_values), 4) if conf_values else None
    if mean_conf is not None and mean_conf < 0.80:
        issues.append(
            QualityIssue(
                code="low_ocr_confidence",
                severity="warning",
                message=f"Low mean OCR confidence ({mean_conf:.2f}).",
            )
        )

    # Deduplicate uncertain regions by (reason, text)
    dedup_regions: list[UncertainRegion] = []
    seen_reg: set[tuple[str, str]] = set()
    for reg in uncertain_regions:
        key = (reg.reason, reg.text)
        if key not in seen_reg:
            seen_reg.add(key)
            dedup_regions.append(reg)

    has_blocking_or_major = any(
        i.severity == "error"
        or i.code
        in (
            "merged_or_missing_spaces",
            "suspicious_character_substitutions",
            "fragmented_reading_order",
            "unexpected_ocr_output",
            "low_ocr_confidence",
            "duplicated_text",
        )
        for i in issues
    )
    flagged = bool(issues or dedup_regions)

    return QualityReport(
        passed=not has_blocking_or_major,
        flagged_for_review=flagged,
        char_count=len(cleaned),
        word_count=len(words),
        paragraph_count=len(paragraphs),
        issues=issues,
        uncertain_regions=dedup_regions[:15],
        mean_confidence=mean_conf,
    )
