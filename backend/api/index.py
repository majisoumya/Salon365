"""Vercel Python Function ASGI entrypoint for Salon360 FastAPI."""

import sys
from pathlib import Path

# Ensure `backend/` is on sys.path so `app.*` imports resolve cleanly on Vercel.
_BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from app.main import app  # noqa: E402, F401
