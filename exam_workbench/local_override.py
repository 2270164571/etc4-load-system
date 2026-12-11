"""Stage 3: User local lightweight override editing, per-part revert, and desensitized patch export."""
from __future__ import annotations

import json
import re
import shutil
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any
from uuid import uuid4

import fitz

from .exam_parts import (
    PART_KEYS,
    PART_LABELS,
    diff_answer_units,
    diff_exam_media,
    diff_exam_parts,
    get_part_data,
    sanitize_exam_content,
    set_part_data,
    validate_part_structure,
    validate_patch_payload_security,
)
from .quality import part_quality
from .repository import EXAM_ID_RE, OverlayRepository


class RevisionConflictError(ValueError):
    """Raised when saving a local override against an outdated official revision (HTTP 409)."""


class LocalOverrideService:
    def __init__(self, repo: OverlayRepository, catalogue) -> None:
        self.repo = repo
        self.catalogue = catalogue

    def get_workspace(self, exam_id: str) -> dict[str, Any]:
        eff = self.repo.get_effective_exam(exam_id)
        official_data = eff['official_data']
        effective_data = eff['effective_data']
        diffs = diff_exam_parts(official_data, effective_data)
        parts_map = {
            p: {
                'part': p,
                'label': PART_LABELS[p],
                'modified': p in eff['modified_parts'],
                'conflict': p in eff['conflict_parts'],
                'official': get_part_data(official_data, p),
                'effective': get_part_data(effective_data, p),
            }
            for p in PART_KEYS
        }
        flags = self.catalogue.media.media_flags(exam_id, eff.get('assets') or {})
        assets = eff.get('assets') or {}
        media_layers: dict[str, str | None] = {}
        media_files: dict[str, dict[str, Any] | None] = {}
        for mtype in ('exam_pdf', 'answer_pdf', 'audio'):
            resolved = self.catalogue.media.resolve_media(exam_id, mtype, assets)
            if resolved:
                fp, layer, meta = resolved
                media_layers[mtype] = layer
                info: dict[str, Any] = {
                    'filename': meta.get('original_filename') or fp.name,
                    'size': fp.stat().st_size,
                    'source_layer': layer,
                }
                if mtype == 'audio':
                    info['url'] = f'/api/exams/{exam_id}/audio'
                    info['shared_with'] = meta.get('shared_with') or []
                media_files[mtype] = info
            else:
                media_layers[mtype] = None
                media_files[mtype] = None

        official_answers = eff.get('official_answers') or {}
        local_answers = self.repo.list_local_answers(exam_id)
        scoped_off_answers = {uid: official_answers[uid] for uid in local_answers if uid in official_answers}
        raw_ans_diffs = diff_answer_units(scoped_off_answers, local_answers, ignore_source_meta=True)
        answer_diffs = [
            {
                'unit_id': d['unit_id'],
                'label': d['label'],
                'change_type': d['change_type'],
                'change_count': d['change_count'],
                'summary': d['summary'],
                'fields': d['fields'][:40],
            }
            for d in raw_ans_diffs
        ]
        local_media_entry = self.catalogue.media.list_local_media(exam_id)
        off_media_entry = self.catalogue.media.read_official_index().get(exam_id) or assets
        scoped_off_media = {m: off_media_entry[m] for m in local_media_entry if m in off_media_entry}
        media_diffs = diff_exam_media(scoped_off_media, local_media_entry)

        return {
            'exam_id': exam_id,
            'title': eff['metadata'].get('title') or exam_id,
            'metadata': eff['metadata'],
            'official_revision': eff['official_revision'],
            'official_version': eff.get('official_version') or '',
            'base_revision': eff['base_revision'],
            'base_version': eff.get('base_version') or '',
            'local_modified': eff['local_modified'],
            'local_source': eff['local_source'],
            'applied_patch_id': eff['applied_patch_id'],
            'modified_parts': eff['modified_parts'],
            'sync_status': eff['sync_status'],
            'conflict_parts': eff['conflict_parts'],
            'note': (eff.get('override') or {}).get('note') or '',
            'updated_at': eff['updated_at'],
            'has_exam_pdf': flags['has_exam_pdf'],
            'has_answer_pdf': flags['has_answer_pdf'],
            'has_audio': flags['has_audio'],
            'media_layers': media_layers,
            'media_files': media_files,
            'quality': part_quality(effective_data) if effective_data else {},
            'omission_specs': eff.get('omission_specs') or [],
            'parts': parts_map,
            'diffs': diffs,
            'answer_diffs': answer_diffs,
            'media_diffs': media_diffs,
        }

    def preview_draft(self, exam_id: str, parts_data: dict[str, Any] | None = None) -> dict[str, Any]:
        from .content import iter_blocks
        from .preview import layout_blocks
        from .relations import choices_for, resolve_content
        from .schemas import PART_LABELS as SCHEMA_PART_LABELS, ExportRequest

        with self.catalogue.lock:
            items = deepcopy(self.catalogue.items)
        if exam_id not in items:
            raise ValueError('试卷不存在，请刷新目录或同步官方题库')
        row = items[exam_id]
        data = deepcopy(row.get('_data') or {})
        if parts_data:
            for p, val in parts_data.items():
                validate_part_structure(p, val)
                set_part_data(data, p, sanitize_exam_content(val) if isinstance(val, dict) else val)
        row['_data'] = data
        row['parts'] = part_quality(data) if data else {}
        items[exam_id] = row
        request = ExportRequest(exam_ids=[exam_id], parts=list(SCHEMA_PART_LABELS))
        choices = choices_for(request, items)
        selected = resolve_content(row, request.parts, choices, items)
        return {
            'title': row['title'],
            'blocks': [{'kind': kind, 'text': text} for kind, text in iter_blocks(selected) if text.strip()],
            'layout_blocks': layout_blocks(selected, exam_id),
            'parts': row['parts'],
            'omissions': row.get('omissions', []),
            'provenance': selected['provenance'],
        }

    def save_override(
        self,
        exam_id: str,
        *,
        parts_data: dict[str, Any],
        base_revision: int | None = None,
        note: str = '',
    ) -> dict[str, Any]:
        if not isinstance(parts_data, dict) or not parts_data:
            raise ValueError('请至少提供一个待保存的板块数据')
        eff = self.repo.get_effective_exam(exam_id)
        official_rev = eff['official_revision']
        if base_revision is not None and int(base_revision) != official_rev and eff['base_revision'] != int(base_revision):
            raise RevisionConflictError(
                f'官方版本已更新至 v{official_rev}（请求基准为 v{base_revision}），请先刷新或解决同步冲突后再保存'
            )

        official_data = eff['official_data']
        existing_ov = eff.get('override') or {}
        merged_parts = deepcopy(existing_ov.get('parts_data') or {})

        for p, val in parts_data.items():
            validate_part_structure(p, val)
            clean_val = sanitize_exam_content(val) if isinstance(val, dict) else val
            if clean_val == get_part_data(official_data, p):
                merged_parts.pop(p, None)
            else:
                merged_parts[p] = clean_val

        if not merged_parts:
            conflict_answers = list(existing_ov.get('conflict_answer_units') or [])
            ignored_ans_rev = existing_ov.get('ignored_answer_official_revision')
            if conflict_answers or ignored_ans_rev is not None:
                existing_ov['parts_data'] = {}
                self.repo.save_override(exam_id, existing_ov)
            else:
                self.repo.delete_override(exam_id)
            self.catalogue.refresh()
            return self.get_workspace(exam_id)

        manifest = self.repo.get_official_manifest() or {}
        conflict_answers = list(existing_ov.get('conflict_answer_units') or [])
        record = {
            'exam_id': exam_id,
            'metadata': eff['metadata'],
            'base_release_id': manifest.get('release_id'),
            'base_exam_uid': eff.get('exam_uid') or existing_ov.get('base_exam_uid') or '',
            'base_revision': official_rev,
            'base_version': eff.get('official_version') or '',
            'source_type': 'user_edit',
            'applied_patch_id': None,
            'applied_parts': [],
            'parts_data': merged_parts,
            'note': str(note or '').strip(),
            'sync_status': 'conflict' if conflict_answers else 'local_ahead',
            'conflict_parts': [],
            'conflict_answer_units': conflict_answers,
            'pending_official_revision': existing_ov.get('pending_official_revision'),
            'ignored_official_revision': existing_ov.get('ignored_official_revision'),
            'ignored_official_exam_uid': existing_ov.get('ignored_official_exam_uid'),
            'ignored_answer_official_revision': existing_ov.get('ignored_answer_official_revision'),
            'ignored_answer_official_exam_uid': existing_ov.get('ignored_answer_official_exam_uid'),
            'created_at': existing_ov.get('created_at'),
        }
        self.repo.save_override(exam_id, record)
        self.catalogue.refresh()
        return self.get_workspace(exam_id)

    def revert_override(self, exam_id: str, parts: list[str] | None = None) -> dict[str, Any]:
        eff = self.repo.get_effective_exam(exam_id)
        ov = eff.get('override')
        if not ov:
            return self.get_workspace(exam_id)
        if not parts:
            conflict_answers = list(ov.get('conflict_answer_units') or [])
            ignored_ans_rev = ov.get('ignored_answer_official_revision')
            if conflict_answers or ignored_ans_rev is not None:
                ov['parts_data'] = {}
                ov['conflict_parts'] = []
                ov['sync_status'] = 'conflict' if conflict_answers else 'local_ahead'
                self.repo.save_override(exam_id, ov)
            else:
                self.repo.delete_override(exam_id)
            self.catalogue.refresh()
            return self.get_workspace(exam_id)

        parts_data = deepcopy(ov.get('parts_data') or {})
        conflict_parts = list(ov.get('conflict_parts') or [])
        conflict_answers = list(ov.get('conflict_answer_units') or [])
        for p in parts:
            if p not in PART_KEYS:
                raise ValueError(f'无效的板块名称：{p}')
            parts_data.pop(p, None)
            if p in conflict_parts:
                conflict_parts.remove(p)

        if not parts_data and not conflict_answers and ov.get('ignored_answer_official_revision') is None:
            self.repo.delete_override(exam_id)
        else:
            ov['parts_data'] = parts_data
            ov['conflict_parts'] = conflict_parts
            if not conflict_parts and not conflict_answers and ov.get('sync_status') == 'conflict':
                ov['sync_status'] = 'local_ahead'
            self.repo.save_override(exam_id, ov)
        self.catalogue.refresh()
        return self.get_workspace(exam_id)

    def build_desensitized_patch(self, exam_id: str) -> tuple[dict[str, Any], bytes, str]:
        eff = self.repo.get_effective_exam(exam_id)
        clean_doc = sanitize_exam_content(eff['effective_data'])
        clean_doc.setdefault('exam_id', exam_id)
        # Ensure all 6 part slots are preserved cleanly without host paths
        for p in PART_KEYS:
            val = get_part_data(clean_doc, p)
            if val is not None:
                set_part_data(clean_doc, p, val)
        raw = json.dumps(clean_doc, ensure_ascii=False, indent=2).encode('utf-8')
        filename = f'{exam_id}-local-patch.exam.json'
        return clean_doc, raw, filename

    def _parse_and_resolve_import_patch(self, filename: str, content: bytes) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
        if not content:
            raise ValueError('导入的补丁文件不能为空')
        if len(content) > 5 * 1024 * 1024:
            raise ValueError('导入的补丁文件体积不能超过 5 MB')
        try:
            parsed = json.loads(content.decode('utf-8'))
        except Exception as exc:
            raise ValueError(f'补丁 JSON 解析失败：{exc}') from exc
        if not isinstance(parsed, dict) or not any(
            k in parsed for k in ('writing', 'listening', 'reading', 'translation')
        ):
            raise ValueError('无效的脱敏补丁文件：缺少试卷板块结构')

        cleaned = sanitize_exam_content(parsed)
        validate_patch_payload_security(cleaned, label='导入补丁')

        # Auto-detect target exam_id strictly from file content or filename
        candidate_id = str(
            cleaned.get('exam_id')
            or (cleaned.get('metadata') or {}).get('id')
            or cleaned.get('id')
            or ''
        ).strip()
        if not EXAM_ID_RE.fullmatch(candidate_id):
            m = re.search(r'(cet[46]-20\d{2}-\d{2}-[123])', filename or '')
            candidate_id = m.group(1) if m else ''
        if not EXAM_ID_RE.fullmatch(candidate_id):
            raise ValueError('无法从补丁文件内容或文件名中识别目标试卷编号（如 cet4-2025-12-1）')

        pkg = self.repo.get_official_package(candidate_id)
        if pkg is None:
            raise ValueError(f'本地题库中尚未收录目标试卷 {candidate_id}，请先同步官方题库')

        for p in PART_KEYS:
            val = get_part_data(cleaned, p)
            if val is not None:
                validate_part_structure(p, val)

        diffs = diff_exam_parts(pkg.get('official') or {}, cleaned)
        return candidate_id, cleaned, diffs

    def preview_import_patch(self, filename: str, content: bytes) -> dict[str, Any]:
        exam_id, _, diffs = self._parse_and_resolve_import_patch(filename, content)
        eff = self.repo.get_effective_exam(exam_id)
        return {
            'exam_id': exam_id,
            'exam_title': eff['metadata'].get('title') or exam_id,
            'official_revision': eff['official_revision'],
            'official_version': eff.get('official_version'),
            'has_existing_override': bool(eff.get('local_modified')),
            'changed_parts': [
                {
                    'part': d['part'],
                    'label': d['label'],
                    'change_count': d['change_count'],
                }
                for d in diffs
            ],
        }

    def import_desensitized_patch(
        self,
        filename: str,
        content: bytes,
        *,
        parts: list[str] | None = None,
        confirm_overwrite: bool = False,
    ) -> dict[str, Any]:
        exam_id, cleaned, diffs = self._parse_and_resolve_import_patch(filename, content)
        if not diffs:
            raise ValueError('该补丁与本地官方基线完全一致，无实质差异可导入')
        available = [d['part'] for d in diffs]
        selected = [p for p in (parts or available) if p in available]
        if not selected:
            raise ValueError('请至少选择一个有差异的题目板块')

        eff = self.repo.get_effective_exam(exam_id)
        if eff.get('local_modified') and not confirm_overwrite:
            raise ValueError(f'本机对「{eff["metadata"].get("title") or exam_id}」已有本地修改，请确认覆盖后再导入')

        parts_data = {p: get_part_data(cleaned, p) for p in selected}
        ws = self.save_override(
            exam_id,
            parts_data=parts_data,
            base_revision=eff['official_revision'],
            note=f'从离线补丁导入（{", ".join(PART_LABELS.get(p, p) for p in selected)}）',
        )
        return {
            'exam_id': exam_id,
            'exam_title': eff['metadata'].get('title') or exam_id,
            'applied_parts': selected,
            'workspace': ws,
        }

    def extract_regions(
        self,
        exam_id: str,
        *,
        part: str,
        regions: list[dict[str, Any]],
        strategy: str = 'rapidocr',
    ) -> dict[str, Any]:
        if part not in PART_KEYS:
            raise ValueError(f'无效的板块名称：{part}')
        if not regions:
            raise ValueError('请至少框选一个提取区域')
        if strategy not in ('rapidocr', 'pymupdf', 'auto', 'marker'):
            raise ValueError('提取策略必须是 rapidocr / pymupdf / auto / marker')

        effective_strategy = 'pymupdf' if strategy == 'pymupdf' else 'rapidocr'

        row = self.catalogue.get(exam_id)
        resolved = self.catalogue.media.resolve_media(exam_id, 'exam_pdf', row.get('_assets'))
        if not resolved:
            raise ValueError('这套试卷尚未挂载原卷 PDF，请先在「设置与媒体」中导入原卷 PDF')
        pdf_path = resolved[0]

        from .region_ocr import extract_part_from_regions

        if effective_strategy == 'rapidocr':
            try:
                import rapidocr_onnxruntime  # noqa: F401
            except Exception as exc:
                raise ValueError('当前环境未安装 RapidOCR（rapidocr-onnxruntime），请安装后重试或改用「仅 PDF 文字」') from exc

        folder = self.repo.paths['runtime'] / 'region_extract' / f'region-{uuid4().hex}'
        folder.mkdir(parents=True, exist_ok=True)
        subset = folder / 'regions.pdf'
        try:
            with fitz.open(pdf_path) as pdf:
                with fitz.open() as sliced:
                    for item in regions:
                        page_no = int(item['page'])
                        bbox = item['bbox']
                        if not 1 <= page_no <= len(pdf):
                            raise ValueError(f'截图页码 {page_no} 超出原卷范围（共 {len(pdf)} 页）')
                        rect = fitz.Rect(bbox)
                        src_page = pdf[page_no - 1]
                        if rect.is_empty or rect.is_infinite or not src_page.rect.contains(rect) or rect.width < 10 or rect.height < 10:
                            raise ValueError('裁切区域必须位于页面内，且宽高不能小于 10 pt')
                        sliced.insert_pdf(pdf, from_page=page_no - 1, to_page=page_no - 1)
                        out_page = sliced[-1]
                        origin = out_page.cropbox_position
                        out_page.set_cropbox(
                            fitz.Rect(rect.x0 + origin.x, rect.y0 + origin.y, rect.x1 + origin.x, rect.y1 + origin.y)
                        )
                    sliced.save(subset)

            part_res = extract_part_from_regions(
                subset,
                part=part,
                level=row.get('level', 'cet4'),
                strategy=effective_strategy,
            )
            extracted = sanitize_exam_content(part_res.data) if isinstance(part_res.data, dict) else part_res.data

            return {
                'part': part,
                'data': extracted,
                'raw_text': part_res.raw_text,
                'regions_count': len(regions),
                'extractor': part_res.extractor,
            }
        finally:
            shutil.rmtree(folder, ignore_errors=True)
