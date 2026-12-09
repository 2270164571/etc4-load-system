"""Stage 3: Community unreviewed patch browsing, two-level diffing, per-part apply & revert."""
from __future__ import annotations

from copy import deepcopy
from threading import RLock
from typing import Any

from .answer_materials import materials as build_answer_materials
from .config import read_json, write_json
from .transport import build_configured_transport
from .exam_parts import (
    ANSWER_UNIT_TO_PART,
    MEDIA_TYPE_LABELS,
    PART_KEYS,
    PART_LABELS,
    PART_TO_ANSWER_UNITS,
    answer_comparable_result,
    answer_unit_label,
    deep_desensitize,
    diff_answer_units,
    diff_exam_parts,
    diff_part_fields,
    get_part_data,
    sanitize_exam_content,
    set_part_data,
    sort_answer_units,
    validate_part_structure,
)
from .preview import layout_blocks
from .repository import OverlayRepository

PATCH_KIND_LABELS: dict[str, str] = {
    'exam_patch': '试卷补丁',
    'answer_patch': '答案补丁',
    'media_patch': '资源补丁',
}


class PatchOverwriteRequiredError(ValueError):
    """Raised when applying a community patch would overwrite existing local edits without confirmation (HTTP 409)."""


class CommunityPatchConsumer:
    def __init__(self, repo: OverlayRepository, catalogue, telemetry=None, media_store=None, sync_service=None) -> None:
        self.repo = repo
        self.catalogue = catalogue
        self.telemetry = telemetry
        self.media_store = media_store
        self.sync_service = sync_service
        patches_dir = self.repo.paths['local_patches']
        self.media_patch_state_path = patches_dir / 'applied_media_patches.json'
        self.uploaded_patches_path = patches_dir / 'uploaded_patches.json'
        self._migrate_legacy_patch_state()
        self.lock = RLock()

    def _migrate_legacy_patch_state(self) -> None:
        local_dir = self.repo.paths['local']
        for dst in (self.media_patch_state_path, self.uploaded_patches_path):
            legacy = local_dir / dst.name
            if legacy.is_file() and not dst.exists():
                try:
                    legacy.replace(dst)
                except OSError:
                    pass

    def _raw_patches(self) -> list[dict[str, Any]]:
        doc = self.repo.get_official_domain('community_patches')
        items = doc.get('items') or []
        return [item for item in items if isinstance(item, dict) and (item.get('patch_id') or item.get('id'))]

    @staticmethod
    def _pid(item: dict[str, Any]) -> str:
        return str(item.get('patch_id') or item.get('id'))

    def _find_patch(self, patch_id: str) -> dict[str, Any]:
        for item in self._raw_patches():
            if self._pid(item) == patch_id:
                return item
        raise KeyError(f'社区补丁不存在：{patch_id}')

    def _read_media_patch_state(self) -> dict[str, dict[str, Any]]:
        if not self.media_patch_state_path.is_file():
            return {}
        try:
            data = read_json(self.media_patch_state_path)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _write_media_patch_state(self, state: dict[str, dict[str, Any]]) -> None:
        write_json(self.media_patch_state_path, state)

    def _applied_map(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for eid, ov in self.repo.list_overrides().items():
            pid = ov.get('applied_patch_id')
            if pid:
                out[pid] = {'exam_id': eid, 'applied_parts': ov.get('applied_parts') or ov.get('modified_parts') or []}
        for eid in self.repo.list_all_local_answer_exam_ids():
            for uid, doc in self.repo.list_local_answers(eid).items():
                pid = doc.get('applied_patch_id')
                if pid:
                    entry = out.setdefault(pid, {'exam_id': eid, 'applied_parts': []})
                    part = ANSWER_UNIT_TO_PART.get(uid, uid)
                    if part not in entry['applied_parts']:
                        entry['applied_parts'].append(part)
        for pid, mstate in self._read_media_patch_state().items():
            if isinstance(mstate, dict):
                out[pid] = {
                    'exam_id': mstate.get('exam_id'),
                    'applied_parts': [mstate.get('media_type')] if mstate.get('media_type') else [],
                }
        return out

    def _compute_compat_status(self, patch: dict[str, Any]) -> tuple[str, str]:
        raw_status = str(patch.get('status') or 'available')
        if raw_status in ('merged', 'merged_official'):
            return 'merged', '已并入官方版本'
        if raw_status in ('taken_down', 'rejected'):
            return 'taken_down', patch.get('status_label') or '已下架'
        exam_id = patch.get('exam_id')
        pkg = self.repo.get_official_package(exam_id) if exam_id else None
        local_off_rev = int((pkg or {}).get('revision') or 0)
        patch_base_rev = int(patch.get('base_revision') or 0)
        base_ver = str(patch.get('base_version') or '').strip() or (
            str(pkg.get('version')) if pkg and int(pkg.get('revision') or 0) == patch_base_rev and pkg.get('version') else f'v{patch_base_rev}'
        )
        off_ver = str((pkg or {}).get('version') or (f'v{local_off_rev}' if local_off_rev else ''))
        if raw_status == 'conflict' or (local_off_rev > 0 and patch_base_rev > 0 and patch_base_rev < local_off_rev):
            return 'conflict', f'基于旧版 {base_ver}（当前官方 {off_ver}，可能存在冲突）'
        return 'compatible', patch.get('status_label') or f'适配官方 {base_ver}'

    def list_patches(
        self,
        *,
        exam_id: str | None = None,
        status: str | None = None,
        patch_kind: str | None = None,
        q: str | None = None,
    ) -> dict[str, Any]:
        applied = self._applied_map()
        uploaded_ids = {str(r.get('patch_id') or r.get('id') or '') for r in self._read_uploaded()}
        my_client_id = self.sync_service.config_store.get_client_id() if self.sync_service is not None else ''
        items: list[dict[str, Any]] = []
        query = (q or '').strip().lower()
        for raw in self._raw_patches():
            pid = self._pid(raw)
            eid = str(raw.get('exam_id') or '')
            if exam_id and eid != exam_id:
                continue
            p_kind = str(raw.get('patch_kind') or 'exam_patch')
            if p_kind == 'media_patch':
                continue
            if patch_kind and patch_kind != 'all' and p_kind != patch_kind:
                continue
            compat_status, compat_label = self._compute_compat_status(raw)
            if status and status != 'all' and compat_status != status:
                continue
            title = str(raw.get('exam_title') or eid)
            summary_text = str(raw.get('summary_text') or '')
            note = str(raw.get('note') or '')
            if query and query not in f'{pid} {eid} {title} {summary_text} {note}'.lower():
                continue
            changed_parts = list(raw.get('changed_parts') or [])
            media_info = raw.get('media_info')
            if p_kind == 'media_patch' and isinstance(media_info, dict):
                m_label = MEDIA_TYPE_LABELS.get(str(media_info.get('media_type') or ''), '媒体资源')
                part_labels = [m_label]
            else:
                part_labels = [PART_LABELS.get(p, p) for p in changed_parts]
            app_info = applied.get(pid)
            is_mine = (pid in uploaded_ids) or (bool(my_client_id) and str(raw.get('client_id') or '') == my_client_id)
            pkg = self.repo.get_official_package(eid) if eid else None
            base_rev_int = int(raw.get('base_revision') or 0)
            base_ver = str(raw.get('base_version') or '').strip() or (
                str(pkg.get('version')) if pkg and int(pkg.get('revision') or 0) == base_rev_int and pkg.get('version') else f'v{base_rev_int}'
            )
            items.append({
                'patch_id': pid,
                'submission_id': raw.get('submission_id'),
                'patch_kind': p_kind,
                'patch_kind_label': PATCH_KIND_LABELS.get(p_kind, '社区补丁'),
                'exam_id': eid,
                'level': 'cet4' if eid.startswith('cet4-') else ('cet6' if eid.startswith('cet6-') else ''),
                'exam_title': title,
                'badge': raw.get('badge') or ('已审核 · 资源贡献' if p_kind == 'media_patch' else '免审 · 社区补丁'),
                'base_revision': base_rev_int,
                'base_version': base_ver,
                'is_mine': is_mine,
                'status': compat_status,
                'raw_status': raw.get('status') or 'available',
                'status_label': compat_label,
                'adoption_count': int(raw.get('adoption_count') or 0),
                'changed_parts': changed_parts,
                'changed_part_labels': part_labels,
                'changed_answer_units': list(raw.get('changed_answer_units') or []),
                'media_info': media_info,
                'summary_items': raw.get('summary_items') or [],
                'summary_text': summary_text,
                'note': note,
                'applied_locally': app_info is not None,
                'applied_parts': (app_info or {}).get('applied_parts') or [],
                'created_at': raw.get('created_at'),
                'updated_at': raw.get('updated_at'),
            })
        items.sort(key=lambda x: (-int(x['adoption_count']), str(x.get('updated_at') or '')), reverse=False)
        return {'count': len(items), 'items': items}

    def get_patch_detail(self, patch_id: str) -> dict[str, Any]:
        raw = self._find_patch(patch_id)
        pid = self._pid(raw)
        eid = str(raw['exam_id'])
        p_kind = str(raw.get('patch_kind') or 'exam_patch')
        pkg = self.repo.get_official_package(eid) or {}
        compat_status, compat_label = self._compute_compat_status(raw)
        applied = self._applied_map().get(pid)

        diffs: list[dict[str, Any]] = []
        answer_diffs: list[dict[str, Any]] = []
        slides: list[dict[str, Any]] = []
        media_info = raw.get('media_info')
        can_apply = False
        changed_parts = list(raw.get('changed_parts') or [])

        if p_kind == 'answer_patch':
            raw_base_ans = raw.get('base_answers')
            base_answers = raw_base_ans if isinstance(raw_base_ans, dict) and raw_base_ans else (pkg.get('answers') or {})
            patch_answers = raw.get('patch_answers') or {}
            answer_diffs = diff_answer_units(base_answers, patch_answers)
            if not changed_parts:
                seen_p: list[str] = []
                for ad in answer_diffs:
                    pt = ANSWER_UNIT_TO_PART.get(ad['unit_id'], ad['unit_id'])
                    if pt not in seen_p:
                        seen_p.append(pt)
                changed_parts = seen_p
            can_apply = bool(patch_answers) and compat_status not in ('merged', 'taken_down')

            try:
                unit_map = {
                    u['id']: u
                    for u in build_answer_materials({
                        'id': eid,
                        **(pkg.get('metadata') or {}),
                        '_data': pkg.get('official') or {},
                    })
                }
            except Exception:
                unit_map = {}
            ad_map = {ad['unit_id']: ad for ad in answer_diffs}
            unit_ids = [ad['unit_id'] for ad in answer_diffs] or sort_answer_units(patch_answers.keys())
            for uid in unit_ids:
                part = ANSWER_UNIT_TO_PART.get(uid, uid)
                after_res = answer_comparable_result(patch_answers.get(uid))
                before_res = answer_comparable_result(base_answers.get(uid))
                unit_obj = unit_map.get(uid) or {
                    'id': uid,
                    'part': part,
                    'title': answer_unit_label(uid),
                    'questions': [],
                    'paragraphs': [],
                    'source': {},
                }
                if not before_res and after_res:
                    slide_fields = [
                        {'path': f['path'], 'before': None, 'after': f['after']}
                        for f in diff_part_fields({}, after_res, prefix=uid, limit=120)
                    ]
                elif before_res and not after_res:
                    slide_fields = [
                        {'path': f['path'], 'before': f['before'], 'after': None}
                        for f in diff_part_fields(before_res, {}, prefix=uid, limit=120)
                    ]
                else:
                    slide_fields = diff_part_fields(before_res or {}, after_res or {}, prefix=uid, limit=120)
                slides.append({
                    'id': uid,
                    'part': part,
                    'label': unit_obj.get('title') or answer_unit_label(uid),
                    'slide_kind': 'answer_unit',
                    'change_count': len(slide_fields) or int((ad_map.get(uid) or {}).get('change_count') or 0),
                    'unit': unit_obj,
                    'answer_result': after_res,
                    'fields': slide_fields,
                    'before': before_res,
                    'after': after_res,
                })
        elif p_kind == 'media_patch':
            can_apply = isinstance(media_info, dict) and bool(media_info.get('rel_path')) and compat_status not in ('merged', 'taken_down')
        else:
            raw_base_snap = raw.get('base_snapshot')
            base_data = raw_base_snap if isinstance(raw_base_snap, dict) and raw_base_snap else (pkg.get('official') or {})
            patch_data = raw.get('patch_data') or {}
            diffs = diff_exam_parts(base_data, patch_data) if patch_data else (raw.get('part_diffs') or [])
            if diffs:
                changed_parts = [d['part'] for d in diffs]
            can_apply = bool(patch_data) and compat_status not in ('merged', 'taken_down')

            diff_map = {d['part']: d for d in diffs}
            for part in changed_parts:
                after_part = get_part_data(patch_data, part)
                before_part = get_part_data(base_data, part)
                part_doc = set_part_data({}, part, deepcopy(after_part)) if after_part is not None else {}
                base_part_doc = set_part_data({}, part, deepcopy(before_part)) if before_part is not None else {}
                slide_fields = (diff_map.get(part) or {}).get('fields') or diff_part_fields(
                    before_part or {},
                    after_part or {},
                    prefix=part,
                    limit=120,
                )
                slides.append({
                    'id': part,
                    'part': part,
                    'label': PART_LABELS.get(part, part),
                    'slide_kind': 'exam_part',
                    'change_count': len(slide_fields) or int((diff_map.get(part) or {}).get('change_count') or 0),
                    'base_preview': {'title': '', 'layout_blocks': layout_blocks(base_part_doc, eid)},
                    'preview': {'title': '', 'layout_blocks': layout_blocks(part_doc, eid)},
                    'fields': slide_fields,
                    'before': before_part,
                    'after': after_part,
                })

        uploaded_ids = {str(r.get('patch_id') or r.get('id') or '') for r in self._read_uploaded()}
        my_client_id = self.sync_service.config_store.get_client_id() if self.sync_service is not None else ''
        is_mine = (pid in uploaded_ids) or (bool(my_client_id) and str(raw.get('client_id') or '') == my_client_id)
        base_rev_int = int(raw.get('base_revision') or 0)
        base_ver = str(raw.get('base_version') or '').strip() or (
            str(pkg.get('version')) if pkg and int(pkg.get('revision') or 0) == base_rev_int and pkg.get('version') else f'v{base_rev_int}'
        )
        return {
            'patch_id': pid,
            'submission_id': raw.get('submission_id'),
            'patch_kind': p_kind,
            'patch_kind_label': PATCH_KIND_LABELS.get(p_kind, '社区补丁'),
            'exam_id': eid,
            'level': 'cet4' if eid.startswith('cet4-') else ('cet6' if eid.startswith('cet6-') else ''),
            'exam_title': raw.get('exam_title') or (pkg.get('metadata') or {}).get('title') or eid,
            'badge': raw.get('badge') or ('已审核 · 资源贡献' if p_kind == 'media_patch' else '免审 · 社区补丁'),
            'base_revision': base_rev_int,
            'base_version': base_ver,
            'is_mine': is_mine,
            'local_official_revision': int(pkg.get('revision') or 0),
            'status': compat_status,
            'status_label': compat_label,
            'adoption_count': int(raw.get('adoption_count') or 0),
            'changed_parts': changed_parts,
            'changed_answer_units': list(raw.get('changed_answer_units') or []),
            'summary_items': raw.get('summary_items') or [],
            'summary_text': raw.get('summary_text') or '',
            'note': raw.get('note') or '',
            'applied_locally': applied is not None,
            'applied_parts': (applied or {}).get('applied_parts') or [],
            'can_apply': can_apply,
            'diffs': diffs,
            'answer_diffs': answer_diffs,
            'slides': slides,
            'media_info': media_info,
        }

    def apply_patch(
        self,
        patch_id: str,
        *,
        parts: list[str] | None = None,
        confirm_overwrite: bool = False,
    ) -> dict[str, Any]:
        raw = self._find_patch(patch_id)
        pid = self._pid(raw)
        eid = str(raw['exam_id'])
        p_kind = str(raw.get('patch_kind') or 'exam_patch')
        compat_status, _ = self._compute_compat_status(raw)
        if compat_status == 'taken_down':
            raise ValueError('该社区补丁已被管理员下架，无法应用')
        if compat_status == 'merged':
            raise ValueError('该社区补丁已并入官方版本，请直接同步官方更新')

        eff = self.repo.get_effective_exam(eid)

        if p_kind == 'answer_patch':
            patch_answers = raw.get('patch_answers')
            if not isinstance(patch_answers, dict) or not patch_answers:
                raise ValueError('该答案补丁缺少有效答案数据，请先刷新社区补丁索引')
            local_answers = self.repo.list_local_answers(eid)
            available_parts: list[str] = []
            for uid in patch_answers.keys():
                pt = ANSWER_UNIT_TO_PART.get(uid, uid)
                if pt not in available_parts:
                    available_parts.append(pt)
            selected_parts = list(parts) if parts else available_parts
            target_units: list[str] = []
            for p in selected_parts:
                if p not in PART_KEYS:
                    raise ValueError(f'无效的板块：{p}')
                for uid in PART_TO_ANSWER_UNITS.get(p, []):
                    if uid in patch_answers:
                        target_units.append(uid)
            if not target_units:
                raise ValueError('所选题目类型在本答案补丁中无可用内容')

            if not confirm_overwrite:
                for uid in target_units:
                    cur = local_answers.get(uid)
                    if cur and cur.get('applied_patch_id') != pid:
                        raise PatchOverwriteRequiredError('本机已有这些题型的本地答案修订，确认覆盖后可继续应用')

            applied_units: list[str] = []
            for uid in target_units:
                doc = deep_desensitize(deepcopy(patch_answers[uid]))
                doc['source_type'] = 'community_patch'
                doc['applied_patch_id'] = pid
                doc['applied_submission_id'] = raw.get('submission_id')
                doc['base_revision'] = eff['official_revision']
                self.repo.save_local_answer(eid, uid, doc)
                applied_units.append(uid)

            if self.telemetry is not None:
                self.telemetry.record_event('patch_apply', exam_id=eid, patch_id=pid, meta={'patch_kind': 'answer_patch', 'units': applied_units})

            return {
                'patch_id': pid,
                'patch_kind': 'answer_patch',
                'exam_id': eid,
                'applied_parts': selected_parts,
                'applied_units': applied_units,
                'base_revision': eff['official_revision'],
            }

        if p_kind == 'media_patch':
            media_info = raw.get('media_info')
            if not isinstance(media_info, dict) or not media_info.get('rel_path'):
                raise ValueError('该资源补丁缺少媒体文件索引信息')
            if self.media_store is None or self.sync_service is None:
                raise ValueError('当前运行环境未挂载媒体同步组件，无法下载资源补丁')
            mtype = str(media_info.get('media_type') or '')
            fname = str(media_info.get('filename') or f'{eid}-{mtype}')
            rel_path = str(media_info['rel_path'])
            existing_local = self.media_store.list_local_media(eid).get(mtype)
            m_state = self._read_media_patch_state()
            if existing_local and (m_state.get(pid) or {}).get('exam_id') != eid and not confirm_overwrite:
                raise PatchOverwriteRequiredError('本机已导入该类型的本地媒体文件，确认覆盖后可继续应用')

            transport = self.sync_service.get_transport()
            content = transport.read_release_bytes(rel_path)
            self.media_store.import_local_media(eid, mtype, fname, content)
            m_state[pid] = {'exam_id': eid, 'media_type': mtype, 'filename': fname}
            self._write_media_patch_state(m_state)
            self.catalogue.refresh()
            if self.telemetry is not None:
                self.telemetry.record_event('patch_apply', exam_id=eid, patch_id=pid, meta={'patch_kind': 'media_patch', 'media_type': mtype})
            return {
                'patch_id': pid,
                'patch_kind': 'media_patch',
                'exam_id': eid,
                'applied_parts': [mtype],
                'base_revision': eff['official_revision'],
            }

        patch_data = raw.get('patch_data')
        if not isinstance(patch_data, dict):
            raise ValueError('该补丁索引未包含完整补丁数据，请先同步最新大版本')

        official_data = eff['official_data']
        existing_ov = eff.get('override')
        if (
            existing_ov
            and existing_ov.get('parts_data')
            and existing_ov.get('applied_patch_id') != pid
            and not confirm_overwrite
        ):
            raise PatchOverwriteRequiredError('本机对该试卷已有本地修改或其他社区补丁，确认覆盖后可继续应用')

        diffs = diff_exam_parts(official_data, patch_data)
        available_changed = [d['part'] for d in diffs]
        if not available_changed:
            raise ValueError('该补丁与当前本地官方基线无实质差异，无需应用')

        selected_parts = list(parts) if parts else available_changed
        for p in selected_parts:
            if p not in PART_KEYS:
                raise ValueError(f'无效的板块：{p}')

        parts_data: dict[str, Any] = {}
        for p in selected_parts:
            val = get_part_data(patch_data, p)
            validate_part_structure(p, val)
            clean_val = sanitize_exam_content(val) if isinstance(val, dict) else val
            if clean_val != get_part_data(official_data, p):
                parts_data[p] = clean_val

        if not parts_data:
            raise ValueError('所选板块与当前官方基线完全一致，无需应用')

        manifest = self.repo.get_official_manifest() or {}
        record = {
            'exam_id': eid,
            'metadata': eff['metadata'],
            'base_release_id': manifest.get('release_id'),
            'base_revision': eff['official_revision'],
            'source_type': 'community_patch',
            'applied_patch_id': pid,
            'applied_submission_id': raw.get('submission_id'),
            'applied_parts': sorted(parts_data.keys(), key=lambda x: PART_KEYS.index(x)),
            'parts_data': parts_data,
            'note': f"已应用社区补丁 {pid}（{raw.get('note') or '社区贡献'}）",
            'sync_status': 'local_ahead',
            'conflict_parts': [],
            'pending_official_revision': None,
            'ignored_official_revision': None,
        }
        saved = self.repo.save_override(eid, record)
        self.catalogue.refresh()

        if self.telemetry is not None:
            self.telemetry.record_event('patch_apply', exam_id=eid, patch_id=pid, meta={'patch_kind': 'exam_patch', 'parts': saved['modified_parts']})

        return {
            'patch_id': pid,
            'patch_kind': 'exam_patch',
            'exam_id': eid,
            'applied_parts': saved['modified_parts'],
            'sync_status': saved['sync_status'],
            'base_revision': eff['official_revision'],
        }

    def revert_patch(self, patch_id: str) -> dict[str, Any]:
        for eid, ov in self.repo.list_overrides().items():
            if ov.get('applied_patch_id') == patch_id:
                self.repo.delete_override(eid)
                self.catalogue.refresh()
                return {'patch_id': patch_id, 'exam_id': eid, 'reverted': True}

        reverted_ans_exam = None
        for eid in self.repo.list_all_local_answer_exam_ids():
            for uid, doc in self.repo.list_local_answers(eid).items():
                if doc.get('applied_patch_id') == patch_id:
                    self.repo.delete_local_answer(eid, uid)
                    reverted_ans_exam = eid
        if reverted_ans_exam is not None:
            return {'patch_id': patch_id, 'exam_id': reverted_ans_exam, 'reverted': True}

        m_state = self._read_media_patch_state()
        if patch_id in m_state:
            info = m_state.pop(patch_id)
            self._write_media_patch_state(m_state)
            eid = str(info.get('exam_id') or '')
            mtype = str(info.get('media_type') or '')
            if self.media_store is not None and eid and mtype:
                self.media_store.delete_local_media(eid, mtype)
            self.catalogue.refresh()
            return {'patch_id': patch_id, 'exam_id': eid, 'reverted': True}

        raise ValueError('本机未应用该社区补丁')

    def refresh_from_upstream(self) -> dict[str, Any]:
        """Pull only the independent community_patches.json index from upstream without a full release sync."""
        if self.sync_service is None:
            raise ValueError('当前运行环境未挂载同步服务')
        transport = self.sync_service.get_transport()
        doc = transport.read_release_json('community_patches.json')
        if not isinstance(doc, dict):
            raise ValueError('上游社区补丁索引格式无效')
        self.repo.save_official_domain('community_patches', doc)
        items = doc.get('items') or []
        return {'count': len(items), 'updated_at': doc.get('updated_at')}

    # ------------------------------------------------------------------
    # My uploaded patches & withdrawal
    # ------------------------------------------------------------------
    def _read_uploaded(self) -> list[dict[str, Any]]:
        if not self.uploaded_patches_path.is_file():
            return []
        try:
            data = read_json(self.uploaded_patches_path)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _write_uploaded(self, rows: list[dict[str, Any]]) -> None:
        write_json(self.uploaded_patches_path, rows)

    def record_uploaded_patch(self, entry: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            rows = self._read_uploaded()
            pid = str(entry.get('patch_id') or entry.get('id') or '')
            rows = [r for r in rows if str(r.get('patch_id') or r.get('id') or '') != pid]
            rows.insert(0, deepcopy(entry))
            self._write_uploaded(rows)
        return entry

    def list_my_patches(self) -> list[dict[str, Any]]:
        mine = self._read_uploaded()
        official_map = {self._pid(item): item for item in self._raw_patches()}
        out: list[dict[str, Any]] = []
        for entry in mine:
            item = deepcopy(entry)
            pid = str(item.get('patch_id') or item.get('id') or '')
            remote = official_map.get(pid)
            if remote:
                compat_status, compat_label = self._compute_compat_status(remote)
                item['status'] = compat_status
                item['status_label'] = compat_label
                item['adoption_count'] = int(remote.get('adoption_count') or 0)
                item['synced_to_community'] = True
                item['updated_at'] = remote.get('updated_at') or item.get('updated_at')
            else:
                item.setdefault('status', 'pending_sync')
                item.setdefault('status_label', '已直传（待同步最新社区索引）')
                item.setdefault('adoption_count', 0)
                item['synced_to_community'] = False
            out.append(item)
        return out

    def withdraw_my_patch(self, patch_id: str) -> dict[str, Any]:
        pid = str(patch_id or '').strip()
        if not pid:
            raise ValueError('补丁编号不能为空')
        if self.sync_service is None:
            raise ValueError('当前运行环境未挂载同步服务')
        with self.lock:
            mine = self.list_my_patches()
            target = next((item for item in mine if str(item.get('patch_id') or item.get('id')) == pid), None)
            if target is None:
                raise KeyError(f'未在本机上传记录中找到补丁：{pid}')
            if target.get('status') == 'merged':
                raise ValueError('该补丁已并入官方版本，无法撤回')
            client_id = self.sync_service.config_store.get_client_id()
            transport = build_configured_transport(self.sync_service.config_store)
            transport.withdraw_patch(pid, client_id)
            remaining = [r for r in self._read_uploaded() if str(r.get('patch_id') or r.get('id')) != pid]
            self._write_uploaded(remaining)
            # Also remove from local community_patches cache immediately for instant UI feedback
            doc = self.repo.get_official_domain('community_patches')
            items = [it for it in (doc.get('items') or []) if self._pid(it) != pid]
            if len(items) != len(doc.get('items') or []):
                doc['items'] = items
                doc['count'] = len(items)
                self.repo.save_official_domain('community_patches', doc)
        return {'patch_id': pid, 'withdrawn': True}
