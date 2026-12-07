#!/usr/bin/env python3
"""Stable plugin-root entry point for the SUPER UK deterministic runtime."""

from __future__ import annotations

import os
import sys
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SKILL_ROOT = PLUGIN_ROOT / "skills" / "content-system-router"
sys.dont_write_bytecode = True
os.environ["SUPER_UK_SYSTEM_ROOT"] = str(SKILL_ROOT / "references" / "system")
sys.path.insert(0, str(SKILL_ROOT / "scripts" / "runtime"))

from super_uk_content.cli import main  # noqa: E402


if __name__ == "__main__":
    main()
