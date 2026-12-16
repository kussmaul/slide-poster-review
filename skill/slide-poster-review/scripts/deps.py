"""Imported first by every script: a missing package prints how to install it, not a traceback.

The usual cause is running the scripts with a different Python than the one the packages were
installed for (e.g. a system `python` instead of a virtual environment's).
"""
from __future__ import annotations

import sys
from pathlib import Path

PACKAGES = {"pymupdf": "pymupdf", "fitz": "pymupdf", "pptx": "python-pptx", "fontTools": "fonttools",
            "numpy": "numpy", "daltonlens": "daltonlens", "PIL": "Pillow"}
REQUIREMENTS = Path(__file__).resolve().parents[1] / "requirements.txt"


def missing_message(module: str) -> str | None:
    pkg = PACKAGES.get((module or "").split(".")[0])
    if not pkg:
        return None
    return (f"error: the package {pkg} isn't installed for this Python ({sys.executable}).\n"
            f"Install the skill's packages once with:\n"
            f'  "{sys.executable}" -m pip install -r "{REQUIREMENTS}"\n'
            "or run the scripts with the Python they were installed for (e.g. a virtual environment's).")


_previous_hook = sys.excepthook


def _hook(exc_type, exc, tb):
    if issubclass(exc_type, ModuleNotFoundError) and (msg := missing_message(exc.name)):
        print(msg, file=sys.stderr)
        return
    _previous_hook(exc_type, exc, tb)


sys.excepthook = _hook
