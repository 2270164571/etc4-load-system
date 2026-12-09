"""Core infrastructure layer: portable paths, atomic I/O, unified config store, and HTTP helpers."""
from .config_store import SyncConfigStore, WorkbenchConfigStore
from .desensitize import desensitize_payload, desensitize_text, is_abs_host_path
from .http_multipart import build_multipart_body, parse_multipart_or_raw
from .io import read_json, utc_now, write_bytes_atomic, write_json
from .paths import (
    DEFAULT_UPSTREAM_INBOX_REL,
    DEFAULT_UPSTREAM_RELEASES_REL,
    PROJECT_ROOT,
    ensure_data_dirs,
    get_data_dir,
    resolve_portable_path,
    to_portable_path,
)

__all__ = [
    'DEFAULT_UPSTREAM_INBOX_REL',
    'DEFAULT_UPSTREAM_RELEASES_REL',
    'PROJECT_ROOT',
    'SyncConfigStore',
    'WorkbenchConfigStore',
    'build_multipart_body',
    'desensitize_payload',
    'desensitize_text',
    'ensure_data_dirs',
    'get_data_dir',
    'is_abs_host_path',
    'parse_multipart_or_raw',
    'read_json',
    'resolve_portable_path',
    'to_portable_path',
    'utc_now',
    'write_bytes_atomic',
    'write_json',
]
