"""User-side System Feedback, Improvement Suggestions, Roadmap & Changelog client service."""
from __future__ import annotations

import platform
import re
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from .config import read_json, write_bytes_atomic, write_json
from .repository import OverlayRepository
from .transport import SyncConfigStore, build_configured_transport

SYSTEM_MODULES: dict[str, str] = {
    'library': '试卷库',
    'export': '配置与导出',
    'answers': '答案与解析',
    'practice': '在线练习',
    'speaklab': '口语跟读',
    'sync': '版本同步与社区',
    'settings': '设置与媒体',
    'global': '全局 / 其他',
}

SUGGESTION_MODULES: dict[str, str] = {
    **SYSTEM_MODULES,
    'new_module': '新增模块建议',
}

BUG_SEVERITIES: dict[str, str] = {
    'blocker': '阻塞使用',
    'major': '影响体验',
    'minor': '轻微界面问题',
}

BUG_STATUSES: dict[str, str] = {
    'queued': '待同步',
    'pending': '待处理',
    'confirmed': '已确认',
    'in_progress': '修复中',
    'fixed': '已修复',
    'closed': '无法复现或已关闭',
}

SUGGESTION_CATEGORIES: dict[str, str] = {
    'feature': '功能新增',
    'ux': '交互优化',
    'performance': '性能提升',
    'ui': '界面美化',
    'other': '其他',
}

SUGGESTION_PRIORITIES: dict[str, str] = {
    'high': '非常迫切',
    'medium': '希望改善',
    'low': '锦上添花',
}

SUGGESTION_STATUSES: dict[str, str] = {
    'queued': '待同步',
    'pending': '待评估',
    'planned': '已纳入计划',
    'in_progress': '开发中',
    'shipped': '已上线',
    'declined': '暂不考虑',
}

ROADMAP_STATUSES: dict[str, str] = {
    'evaluating': '调研评估中',
    'planned': '规划中',
    'in_progress': '开发中',
    'upcoming': '即将发布',
    'shipped': '已上线',
}

ROADMAP_STATUS_ORDER = {
    'in_progress': 0,
    'upcoming': 1,
    'planned': 2,
    'evaluating': 3,
    'shipped': 4,
}

CHANGELOG_TYPES: dict[str, str] = {
    'bug_fix': 'Bug 修复',
    'improvement': '模块改进',
}

ALLOWED_IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.webp'}
MAX_IMAGE_BYTES = 5 * 1024 * 1024
_ABS_WIN_RE = re.compile(r'[A-Za-z]:[\\/][^\s"\'<>|]+')
_SENSITIVE_KEY_RE = re.compile(r'(api[_-]?key|token|secret|password|authorization)', re.IGNORECASE)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def desensitize_text(text: str) -> str:
    cleaned = _ABS_WIN_RE.sub('<LOCAL_PATH>', str(text or ''))
    cleaned = re.sub(r'/(?:Users|home|root)/[^\s"\'<>|]+', '<LOCAL_PATH>', cleaned)
    return cleaned


def desensitize_payload(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if _SENSITIVE_KEY_RE.search(str(k)):
                continue
            out[k] = desensitize_payload(v)
        return out
    if isinstance(value, list):
        return [desensitize_payload(item) for item in value]
    if isinstance(value, str):
        return desensitize_text(value)
    return value


class SystemFeedbackClientService:
    def __init__(self, repo: OverlayRepository, config_store: SyncConfigStore) -> None:
        self.repo = repo
        self.config_store = config_store
        self.base_dir = repo.paths['local_system_feedback']
        self.attachments_dir = repo.paths['local_system_feedback_attachments']
        self.index_path = self.base_dir / 'index.json'
        self.lock = RLock()

    def get_taxonomy(self) -> dict[str, Any]:
        manifest = self.repo.get_official_manifest() or {}
        return {
            'modules': SYSTEM_MODULES,
            'suggestion_modules': SUGGESTION_MODULES,
            'bug_severities': BUG_SEVERITIES,
            'bug_statuses': BUG_STATUSES,
            'suggestion_categories': SUGGESTION_CATEGORIES,
            'suggestion_priorities': SUGGESTION_PRIORITIES,
            'suggestion_statuses': SUGGESTION_STATUSES,
            'roadmap_statuses': ROADMAP_STATUSES,
            'changelog_types': CHANGELOG_TYPES,
            'env_defaults': {
                'app_version': '2.1.1',
                'official_release_version': manifest.get('release_version') or manifest.get('release_id') or '未同步',
                'os': f'{platform.system()} {platform.release()}'.strip(),
                'python_version': platform.python_version(),
            },
        }

    # ------------------------------------------------------------------
    # Local Index I/O
    # ------------------------------------------------------------------
    def _read_index(self) -> list[dict[str, Any]]:
        if not self.index_path.is_file():
            return []
        try:
            data = read_json(self.index_path)
            if isinstance(data, dict) and isinstance(data.get('items'), list):
                return data['items']
            if isinstance(data, list):
                return data
        except Exception:
            pass
        return []

    def _write_index(self, items: list[dict[str, Any]]) -> None:
        write_json(self.index_path, {'updated_at': _utc_now(), 'items': items})

    def _validate_and_save_attachments(
        self,
        item_id: str,
        files: list[tuple[str, bytes]],
        *,
        max_count: int,
    ) -> tuple[list[dict[str, Any]], list[tuple[str, bytes]]]:
        if len(files) > max_count:
            raise ValueError(f'最多上传 {max_count} 张图片')
        meta_list: list[dict[str, Any]] = []
        raw_list: list[tuple[str, bytes]] = []
        for idx, (fname, content) in enumerate(files):
            ext = Path(fname or 'image.png').suffix.lower()
            if ext not in ALLOWED_IMAGE_EXTS:
                raise ValueError('仅支持 PNG/JPG/WEBP 格式图片')
            if len(content) > MAX_IMAGE_BYTES:
                raise ValueError('单张图片大小不能超过 5MB')
            stored_name = f'{item_id}-{idx}-{uuid4().hex[:6]}{ext}'
            dest = self.attachments_dir / stored_name
            write_bytes_atomic(dest, content)
            meta_list.append({
                'filename': stored_name,
                'original_filename': Path(fname or stored_name).name,
                'size': len(content),
                'url': f'/api/system-feedback/attachments/{stored_name}',
            })
            raw_list.append((Path(fname or stored_name).name, content))
        return meta_list, raw_list

    def _load_local_attachment_bytes(self, item: dict[str, Any]) -> list[tuple[str, bytes]]:
        out: list[tuple[str, bytes]] = []
        for att in item.get('attachments') or []:
            fname = str(att.get('filename') or '').strip()
            if not fname:
                continue
            fp = (self.attachments_dir / Path(fname).name).resolve()
            if fp.is_file() and fp.is_relative_to(self.attachments_dir.resolve()):
                out.append((str(att.get('original_filename') or fname), fp.read_bytes()))
        return out

    def _check_recent_duplicate(self, kind: str, module: str, title: str, body: str) -> None:
        now_ts = datetime.now(timezone.utc).timestamp()
        for existing in self._read_index():
            if existing.get('kind') != kind or existing.get('module') != module:
                continue
            if str(existing.get('title') or '').strip() != title:
                continue
            existing_body = str(existing.get('description') if kind == 'bug' else existing.get('pain_point') or '').strip()
            if existing_body != body:
                continue
            try:
                created_ts = datetime.fromisoformat(str(existing.get('created_at') or '').replace('Z', '+00:00')).timestamp()
                if now_ts - created_ts < 300:
                    raise ValueError('请勿在 5 分钟内重复提交完全相同的内容')
            except ValueError as exc:
                if '重复提交' in str(exc):
                    raise
                continue

    # ------------------------------------------------------------------
    # Submit Bug & Suggestion
    # ------------------------------------------------------------------
    def submit_bug(
        self,
        *,
        module: str,
        severity: str,
        title: str,
        description: str,
        expected_result: str = '',
        include_env: bool = True,
        env_snapshot: dict[str, Any] | None = None,
        files: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        mod = str(module or '').strip()
        if mod not in SYSTEM_MODULES:
            raise ValueError('请选择有效的所属模块')
        sev = str(severity or 'major').strip()
        if sev not in BUG_SEVERITIES:
            raise ValueError('请选择有效的严重程度')
        clean_title = desensitize_text(str(title or '').strip())
        clean_desc = desensitize_text(str(description or '').strip())
        clean_expected = desensitize_text(str(expected_result or '').strip())[:500]
        if len(clean_title) < 5 or len(clean_title) > 80:
            raise ValueError('Bug 标题需在 5-80 个字符之间')
        if len(clean_desc) < 10 or len(clean_desc) > 2000:
            raise ValueError('问题描述与复现步骤需在 10-2000 个字符之间')

        with self.lock:
            self._check_recent_duplicate('bug', mod, clean_title, clean_desc)
            bug_id = f"sbug-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid4().hex[:6]}"
            att_meta, raw_files = self._validate_and_save_attachments(bug_id, files or [], max_count=4)
            now = _utc_now()
            client_id = self.config_store.get_client_id()
            clean_env = desensitize_payload(env_snapshot) if include_env and isinstance(env_snapshot, dict) else None
            record: dict[str, Any] = {
                'id': bug_id,
                'kind': 'bug',
                'module': mod,
                'module_label': SYSTEM_MODULES[mod],
                'severity': sev,
                'severity_label': BUG_SEVERITIES[sev],
                'title': clean_title,
                'description': clean_desc,
                'expected_result': clean_expected,
                'include_env': bool(include_env),
                'env_snapshot': clean_env,
                'attachments': att_meta,
                'client_id': client_id,
                'created_at': now,
                'updated_at': now,
                'delivery_status': 'queued',
                'delivery_error': '',
                'status': 'queued',
                'status_label': BUG_STATUSES['queued'],
                'admin_reply': '',
                'fixed_version': '',
            }

            try:
                transport = build_configured_transport(self.config_store)
                upstream_payload = {
                    k: v
                    for k, v in record.items()
                    if k not in ('attachments', 'delivery_status', 'delivery_error', 'status_label')
                }
                upstream_payload['status'] = 'pending'
                res = transport.push_system_bug(upstream_payload, attachments=raw_files)
                if res.get('delivered'):
                    record['delivery_status'] = 'delivered'
                    record['delivered_at'] = _utc_now()
                    record['status'] = 'pending'
                    record['status_label'] = BUG_STATUSES['pending']
            except Exception as exc:
                record['delivery_status'] = 'queued'
                record['delivery_error'] = str(exc)
                record['status'] = 'queued'
                record['status_label'] = BUG_STATUSES['queued']

            items = self._read_index()
            items.insert(0, record)
            self._write_index(items)
            return record

    def submit_suggestion(
        self,
        *,
        module: str,
        category: str,
        priority: str,
        title: str,
        pain_point: str,
        proposal: str = '',
        files: list[tuple[str, bytes]] | None = None,
    ) -> dict[str, Any]:
        mod = str(module or '').strip()
        if mod not in SUGGESTION_MODULES:
            raise ValueError('请选择有效的目标模块')
        cat = str(category or 'feature').strip()
        if cat not in SUGGESTION_CATEGORIES:
            raise ValueError('请选择有效的建议类型')
        pri = str(priority or 'medium').strip()
        if pri not in SUGGESTION_PRIORITIES:
            raise ValueError('请选择有效的期望优先级')
        clean_title = desensitize_text(str(title or '').strip())
        clean_pain = desensitize_text(str(pain_point or '').strip())
        clean_proposal = desensitize_text(str(proposal or '').strip())[:1500]
        if len(clean_title) < 5 or len(clean_title) > 80:
            raise ValueError('建议标题需在 5-80 个字符之间')
        if len(clean_pain) < 10 or len(clean_pain) > 1500:
            raise ValueError('请至少输入 10 个字，描述您的使用场景或痛点')

        with self.lock:
            self._check_recent_duplicate('suggestion', mod, clean_title, clean_pain)
            sug_id = f"ssug-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid4().hex[:6]}"
            att_meta, raw_files = self._validate_and_save_attachments(sug_id, files or [], max_count=2)
            now = _utc_now()
            client_id = self.config_store.get_client_id()
            record: dict[str, Any] = {
                'id': sug_id,
                'kind': 'suggestion',
                'module': mod,
                'module_label': SUGGESTION_MODULES[mod],
                'category': cat,
                'category_label': SUGGESTION_CATEGORIES[cat],
                'priority': pri,
                'priority_label': SUGGESTION_PRIORITIES[pri],
                'title': clean_title,
                'pain_point': clean_pain,
                'proposal': clean_proposal,
                'attachments': att_meta,
                'client_id': client_id,
                'created_at': now,
                'updated_at': now,
                'delivery_status': 'queued',
                'delivery_error': '',
                'status': 'queued',
                'status_label': SUGGESTION_STATUSES['queued'],
                'admin_reply': '',
                'roadmap_id': '',
                'shipped_version': '',
            }

            try:
                transport = build_configured_transport(self.config_store)
                upstream_payload = {
                    k: v
                    for k, v in record.items()
                    if k not in ('attachments', 'delivery_status', 'delivery_error', 'status_label')
                }
                upstream_payload['status'] = 'pending'
                res = transport.push_system_suggestion(upstream_payload, attachments=raw_files)
                if res.get('delivered'):
                    record['delivery_status'] = 'delivered'
                    record['delivered_at'] = _utc_now()
                    record['status'] = 'pending'
                    record['status_label'] = SUGGESTION_STATUSES['pending']
            except Exception as exc:
                record['delivery_status'] = 'queued'
                record['delivery_error'] = str(exc)
                record['status'] = 'queued'
                record['status_label'] = SUGGESTION_STATUSES['queued']

            items = self._read_index()
            items.insert(0, record)
            self._write_index(items)
            return record

    def retry_item(self, item_id: str) -> dict[str, Any]:
        with self.lock:
            items = self._read_index()
            target = next((it for it in items if it.get('id') == item_id), None)
            if target is None:
                raise KeyError(f'未找到反馈记录：{item_id}')
            if target.get('delivery_status') == 'delivered':
                return target
            transport = build_configured_transport(self.config_store)
            raw_files = self._load_local_attachment_bytes(target)
            upstream_payload = {
                k: v
                for k, v in target.items()
                if k not in ('attachments', 'delivery_status', 'delivery_error', 'status_label')
            }
            upstream_payload['status'] = 'pending'
            if target.get('kind') == 'bug':
                transport.push_system_bug(upstream_payload, attachments=raw_files)
                target['status'] = 'pending'
                target['status_label'] = BUG_STATUSES['pending']
            else:
                transport.push_system_suggestion(upstream_payload, attachments=raw_files)
                target['status'] = 'pending'
                target['status_label'] = SUGGESTION_STATUSES['pending']
            target['delivery_status'] = 'delivered'
            target['delivery_error'] = ''
            target['delivered_at'] = _utc_now()
            target['updated_at'] = _utc_now()
            self._write_index(items)
            return target

    # ------------------------------------------------------------------
    # Read Views: My Feedback, Roadmap, Changelog & Fast Sync
    # ------------------------------------------------------------------
    def _official_status_map(self) -> dict[str, dict[str, Any]]:
        doc = self.repo.get_official_domain('system_feedback_status')
        return {
            str(it['id']): it
            for it in (doc.get('items') or [])
            if isinstance(it, dict) and it.get('id')
        }

    def list_my_feedback(self, *, kind: str | None = None, status: str | None = None) -> dict[str, Any]:
        with self.lock:
            local_items = deepcopy(self._read_index())
        official_map = self._official_status_map()
        merged: list[dict[str, Any]] = []
        queued_count = 0
        for item in local_items:
            iid = str(item.get('id') or '')
            if item.get('delivery_status') == 'queued':
                queued_count += 1
            snap = official_map.get(iid)
            if snap:
                item['status'] = snap.get('status') or item.get('status')
                item['status_label'] = snap.get('status_label') or (
                    BUG_STATUSES.get(item['status'], item['status'])
                    if item.get('kind') == 'bug'
                    else SUGGESTION_STATUSES.get(item['status'], item['status'])
                )
                item['admin_reply'] = snap.get('admin_reply') or item.get('admin_reply') or ''
                if item.get('kind') == 'bug':
                    item['fixed_version'] = snap.get('fixed_version') or item.get('fixed_version') or ''
                else:
                    item['roadmap_id'] = snap.get('roadmap_id') or item.get('roadmap_id') or ''
                    item['shipped_version'] = snap.get('shipped_version') or item.get('shipped_version') or ''
                item['official_updated_at'] = snap.get('updated_at')
            if kind and kind != 'all' and item.get('kind') != kind:
                continue
            if status and status != 'all' and item.get('status') != status:
                continue
            merged.append(item)
        return {
            'items': merged,
            'total': len(merged),
            'queued_count': queued_count,
        }

    def get_roadmap(self, *, module: str | None = None, status: str | None = None) -> dict[str, Any]:
        doc = self.repo.get_official_domain('system_roadmap')
        raw_items = [it for it in (doc.get('items') or []) if isinstance(it, dict)]
        has_synced = bool(doc.get('updated_at')) or (self.repo.official_dir / 'system_roadmap.json').is_file()
        my_ids = {str(it.get('id')) for it in self._read_index() if it.get('id')}
        out: list[dict[str, Any]] = []
        for item in raw_items:
            if item.get('status') == 'shipped':
                continue
            if module and module != 'all' and item.get('module') != module:
                continue
            if status and status != 'all' and item.get('status') != status:
                continue
            row = dict(item)
            linked = [str(x) for x in (row.get('linked_suggestion_ids') or [])]
            row['related_to_me'] = any(sid in my_ids for sid in linked)
            out.append(row)
        out.sort(
            key=lambda x: (
                ROADMAP_STATUS_ORDER.get(str(x.get('status') or 'planned'), 9),
                int(x.get('sort_order') or 100),
            )
        )
        return {
            'items': out,
            'total': len(out),
            'has_synced': has_synced,
            'updated_at': doc.get('updated_at'),
        }

    def get_changelog(
        self,
        *,
        change_type: str | None = None,
        module: str | None = None,
        q: str | None = None,
    ) -> dict[str, Any]:
        doc = self.repo.get_official_domain('system_changelog')
        raw_items = [it for it in (doc.get('items') or []) if isinstance(it, dict)]
        has_synced = bool(doc.get('updated_at')) or (self.repo.official_dir / 'system_changelog.json').is_file()
        my_ids = {str(it.get('id')) for it in self._read_index() if it.get('id')}
        kw = (q or '').strip().lower()
        out: list[dict[str, Any]] = []
        for item in raw_items:
            if change_type and change_type != 'all' and item.get('change_type') != change_type:
                continue
            if module and module != 'all' and item.get('module') != module:
                continue
            if kw:
                hay = ' '.join([
                    str(item.get('version') or ''),
                    str(item.get('title') or ''),
                    str(item.get('description') or ''),
                    str(item.get('module_label') or ''),
                    ' '.join(str(x) for x in (item.get('source_ids') or [])),
                ]).lower()
                if kw not in hay:
                    continue
            row = dict(item)
            sids = [str(x) for x in (row.get('source_ids') or [])]
            row['related_to_me'] = any(sid in my_ids for sid in sids)
            out.append(row)
        out.sort(key=lambda x: (str(x.get('release_date') or ''), str(x.get('version') or ''), str(x.get('updated_at') or '')), reverse=True)
        return {
            'items': out,
            'total': len(out),
            'has_synced': has_synced,
            'updated_at': doc.get('updated_at'),
        }

    def sync_system_feedback(self) -> dict[str, Any]:
        """Fast sync of system_roadmap, system_changelog, system_feedback_status + flush queued items."""
        transport = build_configured_transport(self.config_store)
        synced: list[str] = []
        errors: list[str] = []
        for domain, filename in (
            ('system_roadmap', 'system_roadmap.json'),
            ('system_changelog', 'system_changelog.json'),
            ('system_feedback_status', 'system_feedback_status.json'),
        ):
            try:
                raw = transport.read_release_bytes(filename)
                self.repo.write_official_domain_bytes(domain, raw)
                synced.append(domain)
            except FileNotFoundError:
                continue
            except Exception as exc:
                errors.append(f'{domain}: {exc}')

        retried = 0
        for item in self._read_index():
            if item.get('delivery_status') == 'queued':
                try:
                    self.retry_item(str(item['id']))
                    retried += 1
                except Exception:
                    continue

        pruned = 0
        if 'system_feedback_status' in synced:
            with self.lock:
                pruned = int(
                    self.repo.reconcile_synced_domains(['system_feedback_status']).get('system_feedback_status', 0)
                )

        return {
            'synced_domains': synced,
            'pruned': pruned,
            'retried_queued': retried,
            'errors': errors,
            'synced_at': _utc_now(),
        }

    def get_attachment_path(self, filename: str) -> Path:
        safe = Path(filename).name
        fp = (self.attachments_dir / safe).resolve()
        if not fp.is_relative_to(self.attachments_dir.resolve()) or not fp.is_file():
            raise FileNotFoundError('附件不存在')
        return fp
