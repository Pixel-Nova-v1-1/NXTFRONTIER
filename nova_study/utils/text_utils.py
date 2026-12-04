"""Text sanitization and response normalization helpers."""

import re
from typing import Any, Tuple

THINK_PATTERN = re.compile(r"<think>(.*?)</think>", re.DOTALL)
THINK_PATTERN_NO_OPEN = re.compile(r"^(.*?)</think>", re.DOTALL)


def parse_thinking_content(content: str) -> Tuple[str, str]:
    """Separate optional <think> blocks from visible model output."""
    if not isinstance(content, str):
        return "", str(content) if content is not None else ""
    if len(content) > 100_000:
        return "", content
    matches = THINK_PATTERN.findall(content)
    if matches:
        thinking = "\n\n".join(m.strip() for m in matches)
        cleaned = re.sub(r"\n\s*\n\s*\n", "\n\n", THINK_PATTERN.sub("", content)).strip()
        return thinking, cleaned
    malformed = THINK_PATTERN_NO_OPEN.match(content)
    if malformed:
        return malformed.group(1).strip(), content[malformed.end() :].strip()
    stripped = content.lstrip()
    if stripped.startswith("<think>"):
        return stripped[len("<think>") :].strip(), ""
    return "", content


def clean_thinking_content(content: str) -> str:
    """Return content stripped of any <think> blocks."""
    _, cleaned = parse_thinking_content(content)
    return cleaned


def extract_text_content(content: Any) -> str:
    """Normalize string or multipart response payloads to plain text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
            elif isinstance(item, str):
                parts.append(item)
        return "".join(parts)
    return str(content)
