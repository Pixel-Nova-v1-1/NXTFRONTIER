"""Study material ingestion, extraction, chunking, and hybrid retrieval."""

from .chunker import ChunkPayload, chunk_segments
from .extractors import (
    ExtractedDocument,
    ExtractedSegment,
    extract_study_file,
    supported_extensions,
)
from .retriever import RetrievedChunk, retrieve_relevant_chunks
from .service import extract_and_index_material

__all__ = [
    "ChunkPayload",
    "ExtractedDocument",
    "ExtractedSegment",
    "RetrievedChunk",
    "chunk_segments",
    "extract_and_index_material",
    "extract_study_file",
    "retrieve_relevant_chunks",
    "supported_extensions",
]
