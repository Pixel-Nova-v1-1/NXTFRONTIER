"""Secret loading helpers for Nova Study."""

import os
from pathlib import Path
from typing import Optional

from loguru import logger


def get_secret_from_env(var_name: str, fallback_var_name: Optional[str] = None) -> Optional[str]:
    """Read a secret from `<VAR>_FILE`, `<VAR>`, or optional fallback env var."""
    for name in (var_name, fallback_var_name):
        if not name:
            continue
        file_path = os.environ.get(f"{name}_FILE")
        if file_path:
            try:
                path = Path(file_path)
                if path.exists() and path.is_file():
                    secret = path.read_text(encoding="utf-8").strip()
                    if secret:
                        return secret
            except Exception as exc:
                logger.warning(f"Failed reading secret file for {name}: {exc}")
        val = os.environ.get(name)
        if val is not None and val != "":
            return val
    return None
