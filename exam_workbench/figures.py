"""Resolve writing figure images safely across official/local media layers."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .core.paths import get_data_dir
from .media_store import MediaStore


def figure_path(figure: dict[str, Any], media_store: MediaStore | None = None) -> Path:
    store = media_store if media_store is not None else MediaStore(get_data_dir())
    return store.resolve_figure(figure)
