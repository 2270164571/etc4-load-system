"""Stage 5: Privacy-first anonymous telemetry client (5 minimal events, async non-blocking queue)."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from .transport import SyncConfigStore, build_configured_transport

BATCH_MAX_SIZE = 20
BATCH_FLUSH_INTERVAL_SEC = 180.0

ALLOWED_EVENT_TYPES = {
    'heartbeat',
    'exam_view',
    'exam_export',
    'check_update',
    'patch_apply',
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


class TelemetryService:
    """Async, fail-silent telemetry strictly honoring telemetry_enabled and anonymous client_id."""

    def __init__(self, telemetry_dir: Path, config_store: SyncConfigStore, app_version: str = '2.0.0') -> None:
        self.telemetry_dir = telemetry_dir.resolve()
        self.telemetry_dir.mkdir(parents=True, exist_ok=True)
        self.pending_path = self.telemetry_dir / 'pending_events.jsonl'
        self.config_store = config_store
        self.app_version = app_version
        self.lock = RLock()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='wb-telemetry')
        self._last_flush_mono: float = time.monotonic()
        self._pending_count: int = 0

    def is_enabled(self) -> bool:
        return bool(self.config_store.get_sync_settings().get('telemetry_enabled', True))

    def record_event(
        self,
        event_type: str,
        *,
        exam_id: str | None = None,
        patch_id: str | None = None,
        meta: dict[str, Any] | None = None,
        sync_flush: bool = False,
    ) -> dict[str, Any] | None:
        if not self.is_enabled():
            return None
        etype = str(event_type or '').strip()
        if etype not in ALLOWED_EVENT_TYPES:
            raise ValueError(f'不支持的统计事件类型：{etype}')
        event: dict[str, Any] = {
            'id': f'evt-{uuid4().hex[:10]}',
            'type': etype,
            'client_id': self.config_store.get_client_id(),
            'timestamp': _utc_now(),
            'simulated': False,
        }
        if exam_id:
            event['exam_id'] = str(exam_id).strip()
        if patch_id:
            event['patch_id'] = str(patch_id).strip()
        merged_meta = dict(meta or {})
        if etype == 'heartbeat':
            merged_meta.setdefault('app_version', self.app_version)
        if merged_meta:
            event['meta'] = merged_meta

        should_flush = False
        if etype == 'heartbeat':
            if sync_flush:
                self._push_heartbeat_only(event)
                self.flush()
            else:
                self.executor.submit(self._dispatch_heartbeat, event)
            return event

        with self.lock:
            with self.pending_path.open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(event, ensure_ascii=False) + '\n')
            self._pending_count += 1
            elapsed = time.monotonic() - self._last_flush_mono
            if sync_flush or self._pending_count >= BATCH_MAX_SIZE or elapsed >= BATCH_FLUSH_INTERVAL_SEC:
                should_flush = True

        if sync_flush:
            self.flush()
        elif should_flush:
            self.executor.submit(self.flush)
        return event

    def _push_heartbeat_only(self, event: dict[str, Any]) -> int:
        if not self.is_enabled():
            return 0
        try:
            transport = build_configured_transport(self.config_store)
            return transport.push_analytics_events([event])
        except Exception:
            return 0

    def _dispatch_heartbeat(self, event: dict[str, Any]) -> None:
        self._push_heartbeat_only(event)
        with self.lock:
            elapsed = time.monotonic() - self._last_flush_mono
            need_flush = self._pending_count > 0 and (
                self._pending_count >= BATCH_MAX_SIZE or elapsed >= BATCH_FLUSH_INTERVAL_SEC
            )
        if need_flush:
            self.flush()

    def record_heartbeat(self, *, sync_flush: bool = False) -> dict[str, Any] | None:
        return self.record_event('heartbeat', sync_flush=sync_flush)

    def flush(self) -> int:
        if not self.is_enabled():
            return 0
        with self.lock:
            if not self.pending_path.is_file():
                return 0
            lines = [ln.strip() for ln in self.pending_path.read_text(encoding='utf-8').splitlines() if ln.strip()]
            if not lines:
                return 0
            events: list[dict[str, Any]] = []
            for ln in lines:
                try:
                    ev = json.loads(ln)
                    if isinstance(ev, dict) and ev.get('type') in ALLOWED_EVENT_TYPES:
                        events.append(ev)
                except Exception:
                    continue
            if not events:
                self.pending_path.write_text('', encoding='utf-8')
                return 0
            try:
                transport = build_configured_transport(self.config_store)
                sent = transport.push_analytics_events(events)
                if sent > 0:
                    self.pending_path.write_text('', encoding='utf-8')
                    self._pending_count = 0
                    self._last_flush_mono = time.monotonic()
                return sent
            except Exception:
                # Fail-silent: keep events queued for next flush
                return 0

    def shutdown(self) -> None:
        try:
            self.flush()
        except Exception:
            pass
        self.executor.shutdown(wait=False, cancel_futures=True)
