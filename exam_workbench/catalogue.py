"""Dual-layer exam catalogue backed by OverlayRepository (official + local) and MediaStore."""
from __future__ import annotations

from copy import deepcopy
from threading import RLock
from typing import Any

from .media_store import MediaStore
from .quality import part_quality
from .repository import OverlayRepository


class Catalogue:
    def __init__(self, repo: OverlayRepository | None = None, media: MediaStore | None = None) -> None:
        self.repo = repo or OverlayRepository()
        self.media = media or MediaStore(self.repo.data_dir)
        self.lock = RLock()
        self.items: dict[str, dict[str, Any]] = {}
        self.refresh()

    def refresh(self) -> int:
        items: dict[str, dict[str, Any]] = {}
        for eff in self.repo.list_effective_exams():
            eid = eff['exam_id']
            items[eid] = self._entry(eff)
        with self.lock:
            from .relations import attach_relations
            attach_relations(items, runtime_dir=self.repo.paths['runtime'])
            self.items = items
        return len(items)

    def _entry(self, eff: dict[str, Any]) -> dict[str, Any]:
        meta = deepcopy(eff['metadata'])
        data = deepcopy(eff['effective_data'])
        parts = part_quality(data) if data else {}
        present = [v for v in parts.values() if v['available']]
        formal_failed = (data or {}).get('extraction', {}).get('formal_validation', {}).get('passed') is False
        status = (
            'pending'
            if not data or not present
            else ('review' if formal_failed or any(v['issues'] for v in present) else 'ready')
        )
        entry: dict[str, Any] = {
            **meta,
            'id': eff['exam_id'],
            '_data': data,
            '_official_data': deepcopy(eff['official_data']),
            '_omission_specs': deepcopy(eff['omission_specs']),
            '_official_answers': deepcopy(eff['official_answers']),
            '_assets': deepcopy(eff['assets']),
            'parts': parts,
            'status': status,
            'scope': 'partial' if len(present) < 6 else 'full',
            'extractor': (data or {}).get('extraction', {}).get('extractor', 'official'),
            'data_version': eff['official_revision'],
            'official_revision': eff['official_revision'],
            'official_version': eff.get('official_version') or '',
            'base_revision': eff['base_revision'],
            'base_version': eff.get('base_version') or '',
            'updated_at': eff['updated_at'],
            'local_modified': eff['local_modified'],
            'local_source': eff['local_source'],
            'applied_patch_id': eff['applied_patch_id'],
            'modified_parts': eff['modified_parts'],
            'sync_status': eff['sync_status'],
            'conflict_parts': eff['conflict_parts'],
            'pending_official_revision': eff['pending_official_revision'],
            'ignored_official_revision': eff['ignored_official_revision'],
            'changelog': eff['changelog'],
            'has_official_answers': bool(eff['official_answers']),
        }
        return entry

    def list(self, level: str | None = None, years: list[int] | None = None) -> list[dict[str, Any]]:
        open_fb = self.repo.count_open_feedback_by_exam()
        avail_patches = self.repo.count_available_patches_by_exam()
        with self.lock:
            rows = []
            for item in self.items.values():
                if level and item.get('level') != level:
                    continue
                if years and item.get('year') not in years:
                    continue
                public = {k: v for k, v in item.items() if not k.startswith('_')}
                assets = item.get('_assets') or {}
                eid = item['id']
                flags = self.media.media_flags(eid, assets)
                public['audio'] = self.media.audio_metadata(eid, assets)
                public['has_exam_pdf'] = flags['has_exam_pdf']
                public['has_answer_pdf'] = flags['has_answer_pdf']
                public['has_local_answers'] = self.repo.has_local_answers(eid)
                public['open_feedback_count'] = open_fb.get(eid, 0)
                public['available_patches_count'] = avail_patches.get(eid, 0)
                rows.append(public)
        return sorted(rows, key=lambda x: (-int(x.get('year') or 0), -int(x.get('month') or 0), int(x.get('set_number') or 0)))

    def get(self, key: str) -> dict[str, Any]:
        with self.lock:
            if key not in self.items:
                raise ValueError('试卷不存在，请刷新目录或同步官方题库')
            return deepcopy(self.items[key])

    def selection(self, request):
        from .relations import choices_for, resolve_content
        with self.lock:
            needed_ids = set(request.exam_ids)
            for choice in getattr(request, 'completion_choices', None) or ():
                needed_ids.add(choice.exam_id)
                needed_ids.add(choice.source_id)
                row = self.items.get(choice.exam_id)
                if row:
                    omission = next((o for o in row.get('omissions', []) if o['part'] == choice.part), None)
                    candidate = next((c for c in (omission or {}).get('candidates', []) if c['source_id'] == choice.source_id), None)
                    for node in (candidate or {}).get('chain_evidence', []):
                        needed_ids.add(node['exam_id'])
            items = {eid: deepcopy(self.items[eid]) for eid in needed_ids if eid in self.items}
        choices = choices_for(request, items)
        selected = []
        warnings = []
        for key in request.exam_ids:
            row = items.get(key)
            if row is None:
                raise ValueError('试卷不存在，请刷新目录')
            if row['_data'] is None:
                raise ValueError(f"{row['title']} 暂无结构化正文内容")
            for part in request.parts:
                if any(o['part'] == part for o in row.get('omissions', [])):
                    continue
                quality = row['parts'].get(part)
                if not quality or not quality['available']:
                    issues_text = '；'.join(quality['issues']) if quality else '板块缺失'
                    raise ValueError(f"{row['title']} 的{quality['label'] if quality else part}不可用：{issues_text}")
                if quality['issues']:
                    warnings.append(f"{row['title']} · {quality['label']}：{'；'.join(quality['issues'])}")
            selected.append((row['title'], resolve_content(row, request.parts, choices, items)))
        if warnings and not request.allow_warnings:
            raise ValueError('所选内容需要核对。请查看提示并勾选允许导出待核对内容。' + '；'.join(warnings[:3]))
        return selected, warnings

    def preview(self, key: str, request, *, mode: str = 'effective'):
        from .relations import choices_for, resolve_content
        with self.lock:
            items = deepcopy(self.items)
        row = self.get(key)
        if mode == 'official':
            row['_data'] = deepcopy(row['_official_data'])
            items[key] = row
        choices = choices_for(request, items)
        return row, resolve_content(row, request.parts, choices, items)
