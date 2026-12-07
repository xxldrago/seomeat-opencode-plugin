"""SUPER UK Content System."""

from pathlib import Path
import sys


# Codex plugins must remain runnable in a clean local Python environment.
# Prefer the audited pure-Python dependencies bundled beside this package.
_VENDOR_ROOT = Path(__file__).resolve().parent.parent / "vendor"
if _VENDOR_ROOT.is_dir() and str(_VENDOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_VENDOR_ROOT))

__version__ = "1.5.13"
