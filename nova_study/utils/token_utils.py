"""Token counting utilities with offline-safe fallback."""

import os

from nova_study.config import TIKTOKEN_CACHE_DIR

os.environ["TIKTOKEN_CACHE_DIR"] = TIKTOKEN_CACHE_DIR


def token_count(input_string: str) -> int:
    """Count tokens using tiktoken o200k_base with word-based offline fallback."""
    if not input_string:
        return 0
    try:
        import tiktoken

        encoding = tiktoken.get_encoding("o200k_base")
        return len(encoding.encode(input_string, disallowed_special=()))
    except Exception:
        return max(1, int(len(input_string.split()) * 1.3))
