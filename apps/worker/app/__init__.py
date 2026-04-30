from __future__ import annotations

from pathlib import Path
import sys

_SHARED_PYTHON_PATH = Path(__file__).resolve().parents[3] / "packages" / "python_shared"

if str(_SHARED_PYTHON_PATH) not in sys.path:
    sys.path.append(str(_SHARED_PYTHON_PATH))
