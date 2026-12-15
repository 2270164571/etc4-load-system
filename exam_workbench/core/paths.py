"""Portable path resolution, repo-relative normalization, and project-relocation auto-healing."""
from __future__ import annotations

import os
import re
from pathlib import Path
import sys

APP_DATA_FOLDER_NAME = 'CET-Exam-Workbench'


def _detect_project_root() -> Path:
    if getattr(sys, 'frozen', False):
        meipass = getattr(sys, '_MEIPASS', '')
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = _detect_project_root()

DEFAULT_UPSTREAM_RELEASES_REL = '../四六级试卷管理系统/data/releases/current'
DEFAULT_UPSTREAM_INBOX_REL = '../四六级试卷管理系统/data/remote_inbox'

# Workspace-internal directory anchors used to auto-heal stale absolute paths after moving the project folder.
_WORKSPACE_ANCHORS = (
    'admin_platform/',
    'workbench_data/',
    '.venv/',
    '.venv-speaklab/',
    '.venv-speaklab-asr/',
    '.runtime/',
    'exam_workbench/',
)

_WIN_DRIVE_RE = re.compile(r'^[A-Za-z]:[\\/]')


def is_explicit_abs_path(raw: str) -> bool:
    s = str(raw or '').strip()
    if not s:
        return False
    return bool(_WIN_DRIVE_RE.match(s) or s.startswith('\\\\') or s.startswith('/'))


def _try_prepare_portable_dir(portable: Path) -> bool:
    """Create `portable` if needed and verify write access via a temporary probe file."""
    try:
        portable.mkdir(parents=True, exist_ok=True)
        probe = portable / f'.write_probe_{os.getpid()}'
        probe.write_bytes(b'')
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _default_frozen_data_dir() -> Path:
    exe_dir = Path(sys.executable).resolve().parent
    # Portable mode: if a sibling workbench_data folder already exists next to the executable, use it.
    portable = exe_dir / 'workbench_data'
    if portable.is_dir():
        return portable
    if os.name == 'nt':
        # Windows portable zip bundles default to storing all data in the sibling workbench_data folder,
        # falling back to %LOCALAPPDATA% only if the executable directory is read-only (e.g. Program Files).
        if _try_prepare_portable_dir(portable):
            return portable
        local_app = os.environ.get('LOCALAPPDATA', '').strip()
        if local_app:
            return (Path(local_app) / APP_DATA_FOLDER_NAME / 'workbench_data').resolve()
        return (Path.home() / 'AppData' / 'Local' / APP_DATA_FOLDER_NAME / 'workbench_data').resolve()
    if sys.platform == 'darwin':
        return (Path.home() / 'Library' / 'Application Support' / APP_DATA_FOLDER_NAME / 'workbench_data').resolve()
    xdg = os.environ.get('XDG_DATA_HOME', '').strip()
    if xdg:
        return (Path(xdg) / APP_DATA_FOLDER_NAME / 'workbench_data').resolve()
    return (Path.home() / '.local' / 'share' / APP_DATA_FOLDER_NAME / 'workbench_data').resolve()


def get_data_dir(explicit: Path | str | None = None, *, root: Path = PROJECT_ROOT) -> Path:
    """Resolve the active workbench_data directory dynamically (supporting frozen desktop bundles)."""
    if explicit is not None:
        p = Path(explicit)
        return p.resolve() if p.is_absolute() else (root / p).resolve()
    env_val = os.environ.get('WORKBENCH_DATA_DIR', '').strip()
    if env_val:
        return resolve_portable_path(env_val, base=root)
    if getattr(sys, 'frozen', False):
        return _default_frozen_data_dir()
    return (root / 'workbench_data').resolve()


def _extract_relocated_workspace_rel(raw_str: str, base: Path) -> str | None:
    """If raw_str was an absolute path inside a previously moved project root, extract its portable relative suffix."""
    norm = raw_str.replace('\\', '/')
    for anchor in _WORKSPACE_ANCHORS:
        marker = '/' + anchor
        idx = norm.find(marker)
        if idx == -1:
            continue
        rel_suffix = norm[idx + 1:].strip('/')
        anchor_top = anchor.rstrip('/')
        # Auto-heal when the old absolute path (and its pre-anchor project root) does not exist,
        # OR when the anchor directory exists inside our current project root while the old path is missing.
        old_project_root = Path(norm[:idx]) if idx > 0 else None
        raw_path = Path(raw_str)
        try:
            old_exists = raw_path.exists()
        except OSError:
            old_exists = False
        if old_exists:
            return None
        try:
            old_root_exists = bool(old_project_root and old_project_root.exists())
        except OSError:
            old_root_exists = False
        if (base / anchor_top).exists() or not old_root_exists:
            return rel_suffix
    return None


def to_portable_path(raw: Path | str | None, *, base: Path = PROJECT_ROOT) -> str:
    """Normalize a path inside `base` to a POSIX relative path; auto-heal stale relocated project paths."""
    s = str(raw or '').strip()
    if not s:
        return ''
    base_resolved = base.resolve()

    if not is_explicit_abs_path(s):
        cleaned = s.replace('\\', '/').strip()
        while cleaned.startswith('./'):
            cleaned = cleaned[2:]
        return cleaned or '.'

    try:
        cand = Path(s).resolve()
        if cand == base_resolved:
            return '.'
        if cand.is_relative_to(base_resolved):
            return cand.relative_to(base_resolved).as_posix()
    except OSError:
        pass

    healed = _extract_relocated_workspace_rel(s, base_resolved)
    if healed is not None:
        return healed
    return s


def resolve_portable_path(raw: Path | str, *, base: Path = PROJECT_ROOT) -> Path:
    """Resolve a portable relative path (or auto-healed relocated absolute path) against `base`."""
    s = str(raw or '').strip()
    base_resolved = base.resolve()
    if not s or s == '.':
        return base_resolved

    if not is_explicit_abs_path(s):
        return (base_resolved / s.replace('\\', '/')).resolve()

    healed = _extract_relocated_workspace_rel(s, base_resolved)
    if healed is not None:
        return (base_resolved / healed).resolve()

    return Path(s).resolve()


def ensure_data_dirs(data_dir: Path | str | None = None) -> dict[str, Path]:
    """Ensure all standard official/, local/, runtime/, and models/ subdirectories exist."""
    base = get_data_dir(data_dir)
    paths = {
        'data_dir': base,
        'models': base / 'models',
        'official': base / 'official',
        'official_exams': base / 'official' / 'exams',
        'official_media': base / 'official' / 'media',
        'official_figures': base / 'official' / 'media' / 'figures',
        'official_exam_pdfs': base / 'official' / 'media' / 'exam_pdfs',
        'official_answer_pdfs': base / 'official' / 'media' / 'answer_pdfs',
        'official_audio': base / 'official' / 'media' / 'audio',
        'local': base / 'local',
        'local_overrides': base / 'local' / 'overrides',
        'local_patches': base / 'local' / 'patches',
        'local_answers': base / 'local' / 'answers',
        'local_practice': base / 'local' / 'practice',
        'local_media': base / 'local' / 'media',
        'local_media_files': base / 'local' / 'media' / 'files',
        'local_feedback': base / 'local' / 'my_feedback',
        'local_feedback_attachments': base / 'local' / 'my_feedback' / 'attachments',
        'local_system_feedback': base / 'local' / 'my_system_feedback',
        'local_system_feedback_attachments': base / 'local' / 'my_system_feedback' / 'attachments',
        'local_submissions': base / 'local' / 'my_submissions',
        'local_telemetry': base / 'local' / 'telemetry',
        'local_config': base / 'local' / 'config',
        'local_speaklab': base / 'local' / 'speaklab',
        'local_speaklab_speeches': base / 'local' / 'speaklab' / 'speeches',
        'local_speaklab_words': base / 'local' / 'speaklab' / 'words',
        'local_speaklab_words_audio': base / 'local' / 'speaklab' / 'words' / 'audio',
        'local_speaklab_tts': base / 'local' / 'speaklab' / 'audio' / 'tts',
        'local_speaklab_recordings': base / 'local' / 'speaklab' / 'audio' / 'recordings',
        'runtime': base / 'runtime',
        'exports': base / 'runtime' / 'exports',
        'answer_runs': base / 'runtime' / 'answer_runs',
        'el_imports': base / 'runtime' / 'el_imports',
        'el_choices_cache': base / 'runtime' / 'el_imports' / 'choices_cache',
        'speaklab_tmp': base / 'runtime' / 'speaklab_tmp',
        'local_speaklab_voice_samples': base / 'runtime' / 'speaklab_tmp' / 'voice_samples',
        'region_extract': base / 'runtime' / 'region_extract',
        'logs': base / 'runtime' / 'logs',
    }
    for folder in paths.values():
        folder.mkdir(parents=True, exist_ok=True)
    return paths
