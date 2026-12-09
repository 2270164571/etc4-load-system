"""Layered paths and atomic JSON I/O facade backed by exam_workbench.core."""
from __future__ import annotations

import os
from pathlib import Path

from .core.io import read_json, write_bytes_atomic, write_json
from .core.paths import (
    DEFAULT_UPSTREAM_INBOX_REL,
    DEFAULT_UPSTREAM_RELEASES_REL,
    PROJECT_ROOT,
    ensure_data_dirs,
    get_data_dir,
    resolve_portable_path,
    to_portable_path,
)

os.environ.setdefault('PYTHONDONTWRITEBYTECODE', '1')

ROOT = PROJECT_ROOT
DATA_DIR = get_data_dir()

# 1. Read-only Official Baseline Layer (written exclusively by SyncService)
OFFICIAL_DIR = DATA_DIR / 'official'
OFFICIAL_EXAMS = OFFICIAL_DIR / 'exams'
OFFICIAL_MEDIA = OFFICIAL_DIR / 'media'
OFFICIAL_MANIFEST = OFFICIAL_DIR / 'manifest.json'

# 2. User Local Override & Personal Data Layer (gitignored)
LOCAL_DIR = DATA_DIR / 'local'
LOCAL_OVERRIDES = LOCAL_DIR / 'overrides'
LOCAL_PATCHES = LOCAL_DIR / 'patches'
LOCAL_ANSWERS = LOCAL_DIR / 'answers'
LOCAL_PRACTICE = LOCAL_DIR / 'practice'
LOCAL_MEDIA = LOCAL_DIR / 'media'
LOCAL_FEEDBACK = LOCAL_DIR / 'my_feedback'
LOCAL_SUBMISSIONS = LOCAL_DIR / 'my_submissions'
LOCAL_TELEMETRY = LOCAL_DIR / 'telemetry'
LOCAL_CONFIG = LOCAL_DIR / 'config'

# 3. Runtime & Temporary Layer (gitignored)
RUNTIME_DIR = DATA_DIR / 'runtime'
EXPORTS = RUNTIME_DIR / 'exports'
ANSWER_RUNS = RUNTIME_DIR / 'answer_runs'
EL_IMPORTS = RUNTIME_DIR / 'el_imports'
LOGS_DIR = RUNTIME_DIR / 'logs'

# Default local closed-loop upstream paths (relative constants preferred; Path objects kept for compatibility)
DEFAULT_UPSTREAM_RELEASES_DIR = ROOT / DEFAULT_UPSTREAM_RELEASES_REL
DEFAULT_UPSTREAM_INBOX_DIR = ROOT / DEFAULT_UPSTREAM_INBOX_REL

__all__ = [
    'ANSWER_RUNS',
    'DATA_DIR',
    'DEFAULT_UPSTREAM_INBOX_DIR',
    'DEFAULT_UPSTREAM_INBOX_REL',
    'DEFAULT_UPSTREAM_RELEASES_DIR',
    'DEFAULT_UPSTREAM_RELEASES_REL',
    'EL_IMPORTS',
    'EXPORTS',
    'LOCAL_ANSWERS',
    'LOCAL_CONFIG',
    'LOCAL_DIR',
    'LOCAL_FEEDBACK',
    'LOCAL_MEDIA',
    'LOCAL_OVERRIDES',
    'LOCAL_PATCHES',
    'LOCAL_PRACTICE',
    'LOCAL_SUBMISSIONS',
    'LOCAL_TELEMETRY',
    'LOGS_DIR',
    'OFFICIAL_DIR',
    'OFFICIAL_EXAMS',
    'OFFICIAL_MANIFEST',
    'OFFICIAL_MEDIA',
    'ROOT',
    'RUNTIME_DIR',
    'ensure_data_dirs',
    'get_data_dir',
    'read_json',
    'resolve_portable_path',
    'to_portable_path',
    'write_bytes_atomic',
    'write_json',
]
