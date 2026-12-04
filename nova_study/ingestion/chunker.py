"""Page- and slide-aware chunking built on RecursiveCharacterTextSplitter."""

from dataclasses import dataclass
from typing import List, Optional

from langchain_text_splitters import RecursiveCharacterTextSplitter

from nova_study.config import CHUNK_OVERLAP, CHUNK_SIZE, MIN_CHUNK_SIZE
from nova_study.ingestion.extractors import ExtractedSegment
from nova_study.utils.token_utils import token_count


@dataclass
class ChunkPayload:
    """A single chunk carrying source page/slide metadata."""

    chunk_index: int
    content: str
    token_count: int
    page_number: Optional[int] = None
    slide_number: Optional[int] = None
    section_title: Optional[str] = None


def chunk_segments(
    segments: List[ExtractedSegment],
    chunk_size: int = CHUNK_SIZE,
    chunk_overlap: int = CHUNK_OVERLAP,
) -> List[ChunkPayload]:
    """Split extracted document segments into bounded chunks preserving page/slide references."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        length_function=token_count,
        separators=["\n\n", "\n", ". ", ", ", " ", ""],
    )

    payloads: List[ChunkPayload] = []
    idx = 0

    for seg in segments:
        cleaned = (seg.text or "").strip()
        if not cleaned:
            continue
        if token_count(cleaned) <= chunk_size:
            pieces = [cleaned]
        else:
            pieces = [p.strip() for p in splitter.split_text(cleaned) if p and p.strip()]

        for piece in pieces:
            tcount = token_count(piece)
            if len(pieces) > 1 and tcount < MIN_CHUNK_SIZE:
                continue
            payloads.append(
                ChunkPayload(
                    chunk_index=idx,
                    content=piece,
                    token_count=tcount,
                    page_number=seg.page_number,
                    slide_number=seg.slide_number,
                    section_title=seg.section_title,
                )
            )
            idx += 1

    return payloads
