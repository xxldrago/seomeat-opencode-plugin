#!/usr/bin/env python3
"""Run the SUPER UK deterministic runtime bundled with this personal skill."""

from __future__ import annotations

import os
import sys
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
os.environ["SUPER_UK_SYSTEM_ROOT"] = str(SKILL_ROOT / "references" / "system")
sys.path.insert(0, str(SKILL_ROOT / "scripts" / "runtime"))

from super_uk_content.cli import main  # noqa: E402


if __name__ == "__main__":
    main()
