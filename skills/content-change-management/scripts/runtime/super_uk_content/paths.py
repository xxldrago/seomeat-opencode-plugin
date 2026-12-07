from __future__ import annotations

import os
from pathlib import Path


def system_root() -> Path:
    """Return the complete system-data root in a source tree or an installed wheel."""

    explicit_root = os.environ.get("SUPER_UK_SYSTEM_ROOT")
    if explicit_root:
        configured = Path(explicit_root).expanduser().resolve()
        if (configured / "registry").is_dir():
            return configured
        raise FileNotFoundError(
            f"SUPER_UK_SYSTEM_ROOT does not contain registry data: {configured}"
        )

    package_root = Path(__file__).resolve().parent
    source_root = package_root.parent
    if (source_root / "registry").is_dir():
        return source_root
    packaged_root = package_root / "resources"
    if (packaged_root / "registry").is_dir():
        return packaged_root
    layout_candidates = (
        package_root.parents[2] / "references" / "system",
        package_root.parents[1] / "system",
    )
    for candidate in layout_candidates:
        if (candidate / "registry").is_dir():
            return candidate
    raise FileNotFoundError("SUPER UK system resources are missing")
