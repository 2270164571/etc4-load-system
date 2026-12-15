"""Stage 4: Standardized user submissions (5 types, 3 scenarios), precheck, direct local export & inbox delivery."""
from __future__ import annotations

import json
import re
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from .config import read_json, write_json
from .exam_parts import (
    ANSWER_UNIT_TO_PART,
    PART_KEYS,
    PART_LABELS,
    PART_TO_ANSWER_UNITS,
    compute_patch_fingerprint,
    deep_desensitize,
    diff_answer_units,
    diff_exam_parts,
    get_part_data,
    sanitize_exam_content,
    set_part_data,
    sha256_bytes,
    validate_patch_payload_security,
)
from .local_override import LocalOverrideService
from .media_store import MediaStore
from .quality import part_quality
from .repository import OverlayRepository
from .transport import SyncConfigStore, build_configured_transport

# Strictly aligned with admin_platform/backend/services/submissions.py
SUBMISSION_TYPES: dict[str, dict[str, Any]] = {
    'exam_pdf': {
        'code': 'EXAM_PDF',
        'label': '原卷 PDF',
        'description': '真题原卷扫描件或高清电子版（.pdf）',
        'extensions': ['.pdf'],
        'max_bytes': 100 * 1024 * 1024,
    },
    'audio': {
        'code': 'AUDIO',
        'label': '听力音频',
        'description': '真题配套听力音频（MP3/M4A/WAV/OGG/FLAC）',
        'extensions': ['.mp3', '.m4a', '.wav', '.ogg', '.flac'],
        'max_bytes': 150 * 1024 * 1024,
    },
    'answer_json': {
        'code': 'ANSWER_JSON',
        'label': '答案与解析',
        'description': '分板块结构化答案与解析数据（.json）',
        'extensions': ['.json'],
        'max_bytes': 5 * 1024 * 1024,
    },
    'answer_pdf': {
        'code': 'ANSWER_PDF',
        'label': '答案解析 PDF',
        'description': '答案及解析文档 PDF（.pdf）',
        'extensions': ['.pdf'],
        'max_bytes': 100 * 1024 * 1024,
    },
    'exam_patch': {
        'code': 'EXAM_PATCH',
        'label': '试卷正文与题目',
        'description': '本地校对后的结构化试卷正文与题目补丁（.exam.json）',
        'extensions': ['.json'],
        'max_bytes': 5 * 1024 * 1024,
    },
}

SCENARIOS: dict[str, str] = {
    'supplement': '已有试卷补缺',
    'replace': '已有试卷替换纠错',
    'new_exam': '贡献新试卷',
}

STATUS_LABELS: dict[str, str] = {
    'pending': '待审核',
    'accepted': '已采纳',
    'rejected': '已驳回',
}

EXAM_ID_RE = re.compile(r'^cet[46]-20\d{2}-\d{2}-[123]$')


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _default_title(level: str, year: int, month: int, set_number: int) -> str:
    lv = '四级' if level == 'cet4' else '六级'
    return f'{year}.{month:02d} {lv} · 第 {set_number} 套'


class SubmissionClientService:
    def __init__(
        self,
        repo: OverlayRepository,
        config_store: SyncConfigStore,
        override_service: LocalOverrideService,
        patch_consumer=None,
        media_store: MediaStore | None = None,
    ) -> None:
        self.repo = repo
        self.config_store = config_store
        self.override_service = override_service
        self.patch_consumer = patch_consumer
        self.media = media_store or MediaStore(repo.data_dir)
        self.submissions_dir = repo.paths['local_submissions']
        self.index_path = self.submissions_dir / 'index.json'
        self.lock = RLock()

    def get_taxonomy(self) -> dict[str, Any]:
        return {
            'submission_types': SUBMISSION_TYPES,
            'scenarios': SCENARIOS,
            'status_labels': STATUS_LABELS,
        }

    def _read_mine(self) -> list[dict[str, Any]]:
        if not self.index_path.is_file():
            return []
        try:
            data = read_json(self.index_path)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _write_mine(self, rows: list[dict[str, Any]]) -> None:
        write_json(self.index_path, rows)

    def _existing_sha_set(self) -> set[str]:
        shas: set[str] = set()
        for entry in self._read_mine():
            if entry.get('status') in ('pending', 'accepted'):
                sha = (entry.get('file') or {}).get('sha256')
                if sha:
                    shas.add(str(sha))
        official_doc = self.repo.get_official_domain('submissions_status')
        for item in official_doc.get('items') or []:
            if isinstance(item, dict) and item.get('status') in ('pending', 'accepted'):
                sha = (item.get('file') or {}).get('sha256')
                if sha:
                    shas.add(str(sha))
        return shas

    def _existing_fingerprint_map(self) -> dict[str, str]:
        """Map canonical patch fingerprint -> existing patch_id to prevent duplicate community patch uploads."""
        fps: dict[str, str] = {}
        patches_doc = self.repo.get_official_domain('community_patches')
        for item in patches_doc.get('items') or []:
            if isinstance(item, dict) and item.get('status') in ('available', 'conflict'):
                fp = item.get('fingerprint')
                if fp:
                    fps[str(fp)] = str(item.get('patch_id') or item.get('id') or '社区补丁')
        if self.patch_consumer is not None:
            for item in self.patch_consumer._read_uploaded():
                fp = item.get('fingerprint')
                if fp:
                    fps[str(fp)] = str(item.get('patch_id') or item.get('id') or '已上传补丁')
        return fps

    def _resolve_target(
        self,
        *,
        scenario: str,
        exam_id: str | None,
        level: str | None,
        year: int | None,
        month: int | None,
        set_number: int | None,
    ) -> tuple[str, dict[str, Any], int]:
        if scenario not in SCENARIOS:
            raise ValueError(f'无效的投稿场景：{scenario}')
        if scenario == 'new_exam':
            if level not in ('cet4', 'cet6'):
                raise ValueError('贡献新试卷请选择级别（四级或六级）')
            if not (year and 2000 <= int(year) <= 2099):
                raise ValueError('年份须在 2000–2099 之间')
            if not (month and 1 <= int(month) <= 12):
                raise ValueError('月份须在 1–12 之间')
            if not (set_number and 1 <= int(set_number) <= 3):
                raise ValueError('套号须为 1、2 或 3')
            eid = f'{level}-{int(year)}-{int(month):02d}-{int(set_number)}'
            if self.repo.get_official_package(eid) is not None:
                raise ValueError(f'题库已收录 {eid}，请切换为「已有试卷补缺」或「已有试卷替换纠错」场景')
            official_subs = self.repo.get_official_domain('submissions_status')
            for sub in official_subs.get('items') or []:
                if (
                    isinstance(sub, dict)
                    and sub.get('scenario') == 'new_exam'
                    and sub.get('status') == 'accepted'
                    and sub.get('target_exam_id') == eid
                ):
                    raise ValueError(f'试卷 {eid} 的新卷投稿已被采纳，请先同步最新版本或切换为补缺/纠错场景')
            meta = {
                'id': eid,
                'level': level,
                'year': int(year),
                'month': int(month),
                'set_number': int(set_number),
                'title': _default_title(level, int(year), int(month), int(set_number)),
            }
            return eid, meta, 0

        eid = str(exam_id or '').strip()
        if not EXAM_ID_RE.fullmatch(eid):
            raise ValueError('请选择有效的目标试卷')
        eff = self.repo.get_effective_exam(eid)
        return eid, eff['metadata'], int(eff['official_revision'] or 0)

    def _check_supplement_missing(
        self,
        exam_id: str,
        submission_type: str,
        payload: dict[str, Any] | None = None,
    ) -> str | None:
        """Verify the target module/asset is actually missing in official data for supplement scenario."""
        eff = self.repo.get_effective_exam(exam_id)
        assets = eff.get('assets') or {}
        flags = self.media.media_flags(exam_id, assets)

        if submission_type == 'exam_pdf':
            if flags['has_exam_pdf']:
                return '该试卷已有原卷 PDF，无需补缺（如需替换清晰版本请切换为「已有试卷替换纠错」）'
            return None

        if submission_type == 'answer_pdf':
            if flags['has_answer_pdf']:
                return '该试卷已有答案解析 PDF，无需补缺（如需替换清晰版本请切换为「已有试卷替换纠错」）'
            return None

        if submission_type == 'audio':
            if flags['has_audio']:
                return '该试卷已有听力音频，无需补缺（如需替换音频请切换为「已有试卷替换纠错」）'
            return None

        if submission_type == 'exam_patch':
            official_data = eff.get('official_data') or {}
            parts = part_quality(official_data) if official_data else {}
            missing_parts = [p for p in PART_KEYS if not (parts.get(p) or {}).get('available')]
            if not missing_parts:
                return '该试卷正文与题目 6 个模块均已完整，无需补缺（如需修正内容请使用「报错纠错」或发布社区补丁）'
            if payload is not None:
                provided_missing = [p for p in missing_parts if get_part_data(payload, p)]
                if not provided_missing:
                    missing_labels = '、'.join(PART_LABELS.get(p, p) for p in missing_parts)
                    return f'该试卷当前缺失【{missing_labels}】，您提交的补丁未包含任何缺失模块的有效内容'
            return None

        if submission_type == 'answer_json':
            official_answers = eff.get('official_answers') or {}
            all_units = [u for units in PART_TO_ANSWER_UNITS.values() for u in units]
            missing_units = [u for u in all_units if not official_answers.get(u)]
            if not missing_units:
                return '该试卷所有模块的官方答案与解析均已完整，无需补缺（如需修正答案请使用「报错纠错」或发布社区补丁）'
            if payload is not None:
                raw_units = payload.get('units') if isinstance(payload.get('units'), dict) else payload
                submitted_units = [
                    str(k)
                    for k, v in (raw_units or {}).items()
                    if k in ANSWER_UNIT_TO_PART and v
                ]
                if not submitted_units:
                    return '答案与解析 JSON 未包含有效的答案单元（writing/listening/reading_a/reading_b/reading_c-0/reading_c-1/translation）'
                if not any(u in missing_units for u in submitted_units):
                    return '您提交的答案单元在官方题库中均已存在，无需补缺（如需修正答案请使用「报错纠错」或发布社区补丁）'
            return None

        return None

    def _validate_and_clean_payload(self, submission_type: str, filename: str, content: bytes) -> tuple[bytes, str]:
        tdef = SUBMISSION_TYPES.get(submission_type)
        if not tdef:
            raise ValueError(f'无效的投稿资料类型：{submission_type}')
        ext = Path(filename or '').suffix.lower()
        if ext not in tdef['extensions']:
            raise ValueError(f'文件后缀 {ext or "（无）"} 不符合「{tdef["label"]}」要求，允许：{", ".join(tdef["extensions"])}')
        if not content:
            raise ValueError('投稿文件内容不能为空')
        if len(content) > int(tdef['max_bytes']):
            limit_mb = int(tdef['max_bytes']) // (1024 * 1024)
            raise ValueError(f'文件大小超出上限（最大 {limit_mb} MB）')

        if submission_type == 'exam_patch':
            try:
                parsed = json.loads(content.decode('utf-8'))
            except Exception as exc:
                raise ValueError(f'试卷补丁 JSON 无法解析：{exc}') from exc
            if not isinstance(parsed, dict) or not any(
                k in parsed for k in ('writing', 'listening', 'reading', 'translation')
            ):
                raise ValueError('试卷正文与题目补丁缺少有效的试卷板块结构')
            cleaned = sanitize_exam_content(parsed)
            validate_patch_payload_security(cleaned, label='试卷补丁')
            content = json.dumps(cleaned, ensure_ascii=False, indent=2).encode('utf-8')
        elif submission_type == 'answer_json':
            try:
                parsed = json.loads(content.decode('utf-8'))
            except Exception as exc:
                raise ValueError(f'答案 JSON 无法解析：{exc}') from exc
            if not isinstance(parsed, dict) or not parsed:
                raise ValueError('答案与解析 JSON 必须为非空对象')
            cleaned = deep_desensitize(parsed)
            validate_patch_payload_security(cleaned, label='答案补丁')
            content = json.dumps(cleaned, ensure_ascii=False, indent=2).encode('utf-8')

        return content, sha256_bytes(content)

    def precheck(
        self,
        *,
        submission_type: str,
        scenario: str,
        filename: str,
        size: int,
        sha256: str | None = None,
        exam_id: str | None = None,
        level: str | None = None,
        year: int | None = None,
        month: int | None = None,
        set_number: int | None = None,
    ) -> dict[str, Any]:
        warnings: list[str] = []
        errors: list[str] = []
        tdef = SUBMISSION_TYPES.get(submission_type)
        if not tdef:
            errors.append(f'无效的资料类型：{submission_type}')
        elif scenario == 'replace' and submission_type not in ('exam_pdf', 'answer_pdf', 'audio'):
            errors.append('「已有试卷替换纠错」仅支持原卷 PDF、答案解析 PDF 和听力音频类型')
        else:
            ext = Path(filename or '').suffix.lower()
            if ext not in tdef['extensions']:
                errors.append(f'文件后缀不支持，允许：{", ".join(tdef["extensions"])}')
            if size <= 0:
                errors.append('文件不能为空')
            elif size > int(tdef['max_bytes']):
                errors.append(f'文件大小超过上限（{int(tdef["max_bytes"]) // (1024 * 1024)} MB）')

        target_exam_id = None
        try:
            target_exam_id, _, _ = self._resolve_target(
                scenario=scenario,
                exam_id=exam_id,
                level=level,
                year=year,
                month=month,
                set_number=set_number,
            )
        except ValueError as exc:
            errors.append(str(exc))

        if scenario == 'supplement' and target_exam_id and tdef:
            missing_err = self._check_supplement_missing(target_exam_id, submission_type)
            if missing_err:
                errors.append(missing_err)

        duplicate = bool(sha256 and sha256 in self._existing_sha_set())
        if duplicate:
            errors.append('检测到相同 SHA256 文件已在待审核或已采纳队列中，请勿重复投稿')

        return {
            'ok': len(errors) == 0,
            'target_exam_id': target_exam_id,
            'duplicate': duplicate,
            'errors': errors,
            'warnings': warnings,
        }

    def _package_local_answers(self, exam_id: str) -> tuple[bytes, str]:
        docs = self.repo.list_local_answers(exam_id)
        if not docs:
            raise ValueError('本机尚未为该试卷生成本地答案文档')
        bundle: dict[str, Any] = {uid: deep_desensitize(doc) for uid, doc in docs.items()}
        payload = {'exam_id': exam_id, 'units': bundle}
        raw = json.dumps(payload, ensure_ascii=False, indent=2).encode('utf-8')
        return raw, f'{exam_id}-local-answers.json'

    def submit(
        self,
        *,
        submission_type: str,
        scenario: str,
        exam_id: str | None = None,
        level: str | None = None,
        year: int | None = None,
        month: int | None = None,
        set_number: int | None = None,
        filename: str | None = None,
        content: bytes | None = None,
        use_local_source: bool = False,
        note: str = '',
        contributor: str = '',
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if scenario == 'replace' and submission_type not in ('exam_pdf', 'answer_pdf', 'audio'):
            raise ValueError('「已有试卷替换纠错」仅支持原卷 PDF、答案解析 PDF 和听力音频类型')
        target_exam_id, target_meta, base_rev = self._resolve_target(
            scenario=scenario,
            exam_id=exam_id,
            level=level,
            year=year,
            month=month,
            set_number=set_number,
        )

        if use_local_source:
            if submission_type == 'exam_patch':
                eff = self.repo.get_effective_exam(target_exam_id)
                if not eff['local_modified']:
                    raise ValueError('该试卷在本机暂无本地修订，无法直接打包提交')
                _, content, filename = self.override_service.build_desensitized_patch(target_exam_id)
                if not note:
                    note = f"本机修订直投（修改板块：{', '.join(eff['modified_parts'])}）"
            elif submission_type == 'answer_json':
                content, filename = self._package_local_answers(target_exam_id)
            else:
                raise ValueError('仅「试卷正文与题目」和「答案与解析」支持从本机数据一键直投')

        if content is None or not filename:
            raise ValueError('请上传投稿文件或选择本机数据源直投')

        clean_bytes, digest = self._validate_and_clean_payload(submission_type, filename, content)
        if scenario == 'supplement':
            parsed_payload: dict[str, Any] | None = None
            if submission_type in ('exam_patch', 'answer_json'):
                try:
                    loaded = json.loads(clean_bytes.decode('utf-8'))
                    if isinstance(loaded, dict):
                        parsed_payload = loaded
                except Exception:
                    parsed_payload = None
            missing_err = self._check_supplement_missing(target_exam_id, submission_type, payload=parsed_payload)
            if missing_err:
                raise ValueError(missing_err)
        if digest in self._existing_sha_set():
            raise ValueError('相同内容（SHA256 一致）已提交过，请勿重复投稿')
        fp = (extra or {}).get('fingerprint')
        if fp:
            dup_id = self._existing_fingerprint_map().get(str(fp))
            if dup_id:
                raise ValueError(f'检测到完全相同的补丁内容（{dup_id}），请勿重复上传')

        now = _utc_now()
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d')
        sub_id = f'sub-{stamp}-{uuid4().hex[:8]}'
        client_id = self.config_store.get_client_id()
        tdef = SUBMISSION_TYPES[submission_type]

        record: dict[str, Any] = {
            'id': sub_id,
            'submission_type': submission_type,
            'submission_type_code': tdef['code'],
            'submission_type_label': tdef['label'],
            'scenario': scenario,
            'scenario_label': SCENARIOS[scenario],
            'target_exam_id': target_exam_id,
            'exam_id': target_exam_id,
            'target_metadata': target_meta,
            'level': target_meta.get('level'),
            'year': target_meta.get('year'),
            'month': target_meta.get('month'),
            'set_number': target_meta.get('set_number'),
            'base_revision': base_rev,
            'note': str(note or '').strip(),
            'contributor': str(contributor or '').strip() or client_id,
            'client_id': client_id,
            'status': 'pending',
            'status_label': STATUS_LABELS['pending'],
            'extra': dict(extra or {}),
            'file': {
                'original_filename': Path(filename).name,
                'sha256': digest,
                'size': len(clean_bytes),
            },
            'created_at': now,
            'updated_at': now,
        }

        transport = build_configured_transport(self.config_store)
        delivery = transport.push_submission(record, clean_bytes, filename)

        local_entry = {
            **record,
            'id': str(delivery.get('id') or sub_id),
            'delivered': bool(delivery.get('delivered')),
            'delivery_channel': delivery.get('channel'),
        }
        with self.lock:
            mine = self._read_mine()
            mine.insert(0, local_entry)
            self._write_mine(mine)
        return local_entry

    def list_mine(self) -> list[dict[str, Any]]:
        mine = self._read_mine()
        official_doc = self.repo.get_official_domain('submissions_status')
        official_map = {
            str(item.get('id')): item
            for item in (official_doc.get('items') or [])
            if isinstance(item, dict) and item.get('id')
        }
        merged: list[dict[str, Any]] = []
        for entry in mine:
            item = deepcopy(entry)
            remote = official_map.get(str(item.get('id')))
            if remote:
                item['status'] = remote.get('status') or item['status']
                item['status_label'] = STATUS_LABELS.get(item['status'], item['status'])
                item['reject_reason_code'] = remote.get('reject_reason_code')
                item['reject_reason_label'] = remote.get('reject_reason_label')
                item['review_note'] = remote.get('review_note') or remote.get('reject_reason') or ''
                item['updated_at'] = remote.get('updated_at') or item.get('updated_at')
                item['synced_from_official'] = True
            else:
                item['synced_from_official'] = False
            merged.append(item)
        return merged

    def withdraw_submission(self, submission_id: str) -> dict[str, Any]:
        sid = str(submission_id or '').strip()
        if not sid:
            raise ValueError('投稿编号不能为空')
        with self.lock:
            merged = self.list_mine()
            target = next((item for item in merged if str(item.get('id')) == sid), None)
            if target is None:
                raise FileNotFoundError(f'投稿记录不存在：{sid}')
            if str(target.get('status') or 'pending') != 'pending':
                raise ValueError('仅待审核状态的投稿支持撤回，审核完毕后不可撤回')
            client_id = self.config_store.get_client_id()
            transport = build_configured_transport(self.config_store)
            transport.withdraw_submission(sid, client_id)
            remaining = [entry for entry in self._read_mine() if str(entry.get('id')) != sid]
            self._write_mine(remaining)
        return {'submission_id': sid, 'withdrawn': True}

    def sync_from_official(self) -> dict[str, Any]:
        """Pull latest submissions_status.json from remote and reconcile local submission records."""
        transport = build_configured_transport(self.config_store)
        res = self.repo.sync_official_domains(transport, ['submissions_status', 'community_patches'])
        if res['errors'] and not res['synced_domains']:
            raise RuntimeError('; '.join(res['errors']))
        items = self.list_mine()
        return {
            'synced_domains': res['synced_domains'],
            'pruned': int(res['pruned'].get('submissions_status', 0)),
            'errors': res['errors'],
            'count': len(items),
            'items': items,
        }

    def get_patch_publish_preview(self, exam_id: str) -> dict[str, Any]:
        """Inspect local exam-part & answer changes grouped by question type for publishing patches."""
        eff = self.repo.get_effective_exam(exam_id)
        official_data = eff['official_data']
        effective_data = eff['effective_data']
        fp_map = self._existing_fingerprint_map()

        part_diffs = diff_exam_parts(official_data, effective_data)
        exam_parts: list[dict[str, Any]] = []
        for d in part_diffs:
            p = d['part']
            part_payload = get_part_data(effective_data, p)
            fp = compute_patch_fingerprint(exam_id, f'exam_patch:{p}', part_payload)
            exam_parts.append({
                'part': p,
                'label': d['label'],
                'change_count': d['change_count'],
                'summary': d.get('summary') or f"变更 {d['change_count']} 处",
                'fingerprint': fp,
                'already_submitted': fp in fp_map,
                'existing_ref': fp_map.get(fp),
            })

        official_pkg = self.repo.get_official_package(exam_id) or {}
        official_answers = official_pkg.get('answers') or {}
        local_answers = self.repo.list_local_answers(exam_id)
        ans_diffs = diff_answer_units(official_answers, local_answers)
        grouped_ans: dict[str, dict[str, Any]] = {}
        for ad in ans_diffs:
            uid = ad['unit_id']
            p = ANSWER_UNIT_TO_PART.get(uid, uid)
            if p not in grouped_ans:
                grouped_ans[p] = {
                    'part': p,
                    'label': PART_LABELS.get(p, ad['label']),
                    'unit_ids': [],
                    'change_count': 0,
                    'summaries': [],
                }
            grouped_ans[p]['unit_ids'].append(uid)
            grouped_ans[p]['change_count'] += int(ad.get('change_count') or 1)
            grouped_ans[p]['summaries'].append(ad.get('summary') or ad['label'])

        answer_parts: list[dict[str, Any]] = []
        for p in PART_KEYS:
            grp = grouped_ans.get(p)
            if not grp:
                continue
            bundle = {
                uid: deep_desensitize(local_answers[uid])
                for uid in grp['unit_ids']
                if uid in local_answers
            }
            if not bundle:
                continue
            fp = compute_patch_fingerprint(exam_id, f'answer_patch:{p}', bundle)
            answer_parts.append({
                'part': p,
                'label': grp['label'],
                'unit_ids': grp['unit_ids'],
                'change_count': grp['change_count'],
                'summary': '；'.join(grp['summaries']),
                'fingerprint': fp,
                'already_submitted': fp in fp_map,
                'existing_ref': fp_map.get(fp),
            })

        return {
            'exam_id': exam_id,
            'exam_title': eff['metadata'].get('title') or exam_id,
            'official_revision': eff['official_revision'],
            'official_version': eff.get('official_version'),
            'exam_parts': exam_parts,
            'answer_parts': answer_parts,
        }

    def publish_patches(
        self,
        exam_id: str,
        *,
        exam_parts: list[str] | None = None,
        answer_parts: list[str] | None = None,
        note: str = '',
        contributor: str = '',
        also_submit: bool = False,
    ) -> dict[str, Any]:
        """Publish selected question-type modifications directly to community patches (and optionally submit for review)."""
        selected_exam = [p for p in (exam_parts or []) if p in PART_KEYS]
        selected_ans = [p for p in (answer_parts or []) if p in PART_KEYS]
        if not selected_exam and not selected_ans:
            raise ValueError('请至少选择一个有改动的题目类型（试卷正文或答案解析）')

        eff = self.repo.get_effective_exam(exam_id)
        official_data = eff['official_data']
        effective_data = eff['effective_data']
        exam_title = eff['metadata'].get('title') or exam_id
        base_rev = int(eff['official_revision'] or 0)
        base_ver = str(eff.get('official_version') or '').strip() or (f'v{base_rev}' if base_rev else '')
        client_id = str(contributor or '').strip() or self.config_store.get_client_id()
        transport = build_configured_transport(self.config_store)
        fp_map = self._existing_fingerprint_map()
        published: list[dict[str, Any]] = []
        now = _utc_now()
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d')

        if selected_exam:
            patch_doc = sanitize_exam_content(deepcopy(official_data))
            actual_parts: list[str] = []
            for p in selected_exam:
                local_val = get_part_data(effective_data, p)
                off_val = get_part_data(official_data, p)
                if local_val == off_val:
                    continue
                if local_val is None and off_val is not None:
                    raise ValueError(f'安全拦截：禁止将官方已有板块「{PART_LABELS.get(p, p)}」整体清空')
                patch_doc = set_part_data(patch_doc, p, deepcopy(local_val))
                actual_parts.append(p)
            if not actual_parts:
                raise ValueError('所选试卷正文题型与当前官方基线无实质差异')
            patch_doc = sanitize_exam_content(patch_doc)
            validate_patch_payload_security(patch_doc, label='试卷补丁')
            selected_payload = {p: get_part_data(patch_doc, p) for p in actual_parts}
            fp = compute_patch_fingerprint(exam_id, 'exam_patch', selected_payload)
            if fp in fp_map:
                raise ValueError(f'检测到完全相同的补丁内容（{fp_map[fp]}），请勿重复上传')

            labels = '、'.join(PART_LABELS.get(p, p) for p in actual_parts)
            sub_note = note.strip() or f'试卷补丁（{labels}）'
            patch_id = f'pat-{stamp}-{uuid4().hex[:8]}'
            sub_id = None
            if also_submit:
                raw_bytes = json.dumps(patch_doc, ensure_ascii=False, indent=2).encode('utf-8')
                sub_entry = self.submit(
                    submission_type='exam_patch',
                    scenario='replace',
                    exam_id=exam_id,
                    filename=f'{exam_id}-exam-patch.exam.json',
                    content=raw_bytes,
                    note=sub_note,
                    contributor=client_id,
                    extra={
                        'patch_kind': 'exam_patch',
                        'selected_parts': actual_parts,
                        'fingerprint': fp,
                        'unreviewed_auto_publish': True,
                    },
                )
                sub_id = sub_entry['id']

            patch_payload = {
                'patch_id': patch_id,
                'patch_kind': 'exam_patch',
                'exam_id': exam_id,
                'exam_title': exam_title,
                'base_revision': base_rev,
                'base_version': base_ver,
                'selected_parts': actual_parts,
                'base_snapshot': sanitize_exam_content(deepcopy(official_data)),
                'patch_data': patch_doc,
                'fingerprint': fp,
                'note': sub_note,
                'client_id': client_id,
                'submission_id': sub_id,
            }
            delivery = transport.push_patch(patch_payload)
            uploaded_entry = {
                'patch_id': str(delivery.get('patch_id') or patch_id),
                'patch_kind': 'exam_patch',
                'patch_kind_label': '试卷补丁',
                'exam_id': exam_id,
                'exam_title': exam_title,
                'base_revision': base_rev,
                'changed_parts': actual_parts,
                'changed_part_labels': [PART_LABELS.get(p, p) for p in actual_parts],
                'fingerprint': fp,
                'note': sub_note,
                'also_submitted': also_submit,
                'submission_id': sub_id,
                'status': 'pending_sync',
                'status_label': '已直传社区补丁池',
                'adoption_count': 0,
                'created_at': now,
                'updated_at': now,
            }
            if self.patch_consumer is not None:
                self.patch_consumer.record_uploaded_patch(uploaded_entry)
            published.append(uploaded_entry)

        if selected_ans:
            local_answers = self.repo.list_local_answers(exam_id)
            official_pkg = self.repo.get_official_package(exam_id) or {}
            official_answers = official_pkg.get('answers') or {}
            bundle: dict[str, Any] = {}
            actual_ans_parts: list[str] = []
            for p in selected_ans:
                part_has_change = False
                for uid in PART_TO_ANSWER_UNITS.get(p, []):
                    if uid in local_answers and local_answers[uid] != official_answers.get(uid):
                        bundle[uid] = deep_desensitize(local_answers[uid])
                        part_has_change = True
                if part_has_change:
                    actual_ans_parts.append(p)
            if not bundle:
                raise ValueError('所选答案题型与当前官方基线无实质差异')
            validate_patch_payload_security(bundle, label='答案补丁')
            fp = compute_patch_fingerprint(exam_id, 'answer_patch', bundle)
            if fp in fp_map:
                raise ValueError(f'检测到完全相同的补丁内容（{fp_map[fp]}），请勿重复上传')

            labels = '、'.join(PART_LABELS.get(p, p) for p in actual_ans_parts)
            sub_note = note.strip() or f'答案补丁（{labels}）'
            patch_id = f'pat-{stamp}-{uuid4().hex[:8]}'
            sub_id = None
            if also_submit:
                payload = {
                    'exam_id': exam_id,
                    'patch_kind': 'answer_patch',
                    'selected_parts': actual_ans_parts,
                    'units': bundle,
                }
                raw_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode('utf-8')
                sub_entry = self.submit(
                    submission_type='answer_json',
                    scenario='replace',
                    exam_id=exam_id,
                    filename=f'{exam_id}-answer-patch.json',
                    content=raw_bytes,
                    note=sub_note,
                    contributor=client_id,
                    extra={
                        'patch_kind': 'answer_patch',
                        'selected_parts': actual_ans_parts,
                        'unit_ids': sorted(bundle.keys()),
                        'fingerprint': fp,
                        'unreviewed_auto_publish': True,
                    },
                )
                sub_id = sub_entry['id']

            patch_payload = {
                'patch_id': patch_id,
                'patch_kind': 'answer_patch',
                'exam_id': exam_id,
                'exam_title': exam_title,
                'base_revision': base_rev,
                'base_version': base_ver,
                'selected_parts': actual_ans_parts,
                'base_answers': {
                    uid: deep_desensitize(official_answers[uid])
                    for uid in bundle
                    if uid in official_answers
                },
                'patch_answers': bundle,
                'fingerprint': fp,
                'note': sub_note,
                'client_id': client_id,
                'submission_id': sub_id,
            }
            delivery = transport.push_patch(patch_payload)
            uploaded_entry = {
                'patch_id': str(delivery.get('patch_id') or patch_id),
                'patch_kind': 'answer_patch',
                'patch_kind_label': '答案补丁',
                'exam_id': exam_id,
                'exam_title': exam_title,
                'base_revision': base_rev,
                'changed_parts': actual_ans_parts,
                'changed_part_labels': [PART_LABELS.get(p, p) for p in actual_ans_parts],
                'fingerprint': fp,
                'note': sub_note,
                'also_submitted': also_submit,
                'submission_id': sub_id,
                'status': 'pending_sync',
                'status_label': '已直传社区补丁池',
                'adoption_count': 0,
                'created_at': now,
                'updated_at': now,
            }
            if self.patch_consumer is not None:
                self.patch_consumer.record_uploaded_patch(uploaded_entry)
            published.append(uploaded_entry)

        if published and self.patch_consumer is not None:
            try:
                self.patch_consumer.refresh_from_upstream()
            except Exception:
                pass

        return {
            'exam_id': exam_id,
            'count': len(published),
            'items': published,
            'also_submit': also_submit,
        }
