"""Compatibility import for the shared legacy-device graph helpers."""

from __future__ import annotations

import sys
from pathlib import Path


DEVICES_DIR = Path(__file__).resolve().parents[1]
if str(DEVICES_DIR) not in sys.path:
    sys.path.insert(0, str(DEVICES_DIR))

from common.legacy_document import *  # noqa: F403,E402
