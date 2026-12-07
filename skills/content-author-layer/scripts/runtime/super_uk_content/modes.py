from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from .paths import system_root
from .utils import read_static_data


MODE_NAMES = ("standard", "simple")
DEFAULT_MODE = "standard"


def default_registry_root() -> Path:
    return system_root() / "registry"


def load_modes(registry_root: str | Path | None = None) -> dict[str, Any]:
    root = Path(registry_root) if registry_root else default_registry_root()
    payload = read_static_data(root / "modes.yaml")
    modes = payload.get("modes", {})
    if tuple(modes) != MODE_NAMES:
        raise ValueError("the system must expose exactly standard and simple modes")
    if payload.get("default_mode") != DEFAULT_MODE:
        raise ValueError("standard must be the default mode")
    if any("audit" in name.lower() for name in modes):
        raise ValueError("Audit is not an execution mode")
    return payload


def mode_policy(mode: str | None, registry_root: str | Path | None = None) -> dict[str, Any]:
    selected = mode or DEFAULT_MODE
    payload = load_modes(registry_root)
    if selected not in payload["modes"]:
        raise ValueError(
            f"unsupported mode: {selected}; expected one of: "
            + ", ".join(MODE_NAMES)
            + "; fast is a host service tier, not a content mode"
        )
    result = deepcopy(payload["modes"][selected])
    result["id"] = selected
    return result
