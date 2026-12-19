from __future__ import annotations

from typing import Optional

from fastapi import APIRouter

router = APIRouter(prefix="/planning", tags=["planning"])

# Import submodules for their route registration side effects.
from . import core, controls, analysis, io  # noqa: E402,F401
