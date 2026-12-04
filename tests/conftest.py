"""Pytest configuration for Nova Study backend tests."""

import os
import sys
from pathlib import Path

os.environ["NOVA_STUDY_PASSWORD"] = ""

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
