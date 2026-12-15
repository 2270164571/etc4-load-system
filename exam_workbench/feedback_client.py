"""Stage 4: Standardized user feedback taxonomy, duplicate/upvote check, screenshots & inbox delivery."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from .config import read_json, write_bytes_atomic, write_json
from .exam_parts import PART_LABELS, deep_desensitize
from .repository import OverlayRepository
from .transport import SyncConfigStore, build_configured_transport

# Strictly aligned with admin_platform/backend/services/feedback.py
META_FIELD_LABELS: dict[str, str] = {
    'level': '考试级别',
    'year': '年份',
    'month': '月份',
    'set_number': '套号',
    'title': '试卷标题',
    'duplicate': '重复收录',
}

FEEDBACK_CATEGORIES: dict[str, dict[str, Any]] = {
    'content': {
        'code': 'CONTENT',
        'label': '试题正文',
        'description': '结构化试卷六大板块的正文、题目、选项或排版存在问题',
        'subtypes': [
            {'code': 'CONTENT_TYPO_OCR', 'label': '文字错漏 / OCR 识别错误', 'description': '拼写错误、多字漏字、标点错误、乱码或 OCR 误识', 'require_note': False},
            {'code': 'CONTENT_MISSING', 'label': '题目 / 段落缺失', 'description': '缺少整题、选项、文章段落或写作/翻译题干', 'require_note': False},
            {'code': 'CONTENT_ORDER_MISMATCH', 'label': '题号 / 选项错位', 'description': '题号跳号/重复、选项 ABCD 错位、题目归错板块', 'require_note': False},
            {'code': 'CONTENT_FORMAT', 'label': '排版与格式异常', 'description': '换行错乱、下划线/空格位丢失、词库/表格结构错位', 'require_note': False},
            {'code': 'CONTENT_OTHER', 'label': '其他正文问题', 'description': '以上未涵盖的正文类问题', 'require_note': True},
        ],
    },
    'answer': {
        'code': 'ANSWER',
        'label': '结构化答案与解析',
        'description': '分板块结构化参考答案、解析、范文或译文存在错误或错位',
        'subtypes': [
            {'code': 'ANSWER_INCORRECT', 'label': '参考答案错误', 'description': '客观题选项错误、范文或参考译文明显有误', 'require_note': False},
            {'code': 'ANSWER_EXPLANATION_DEFECT', 'label': '解析缺失或有误', 'description': '缺少解析、解析逻辑错误或与题目不符', 'require_note': False},
            {'code': 'ANSWER_MAPPING_ERROR', 'label': '题号与答案错位', 'description': '答案整体串行、题号与对应答案不匹配', 'require_note': False},
            {'code': 'ANSWER_FORMAT', 'label': '答案排版格式异常', 'description': '结构化显示错乱、换行/分段异常或乱码', 'require_note': False},
            {'code': 'ANSWER_OTHER', 'label': '其他答案问题', 'description': '以上未涵盖的结构化答案问题', 'require_note': True},
        ],
    },
    'exam_pdf': {
        'code': 'EXAM_PDF',
        'label': '原卷 PDF 文件',
        'description': '关联的原始真题 PDF 存在缺页、模糊、倒置、不匹配或损坏问题',
        'subtypes': [
            {'code': 'EXAM_PDF_MISSING_PAGE', 'label': '缺页或内容残缺', 'description': '缺少部分页面或边缘裁切导致文字不全', 'require_note': False},
            {'code': 'EXAM_PDF_LOW_QUALITY', 'label': '扫描模糊 / 不可辨认', 'description': '分辨率过低、阴影遮挡、污渍或重影难以阅读', 'require_note': False},
            {'code': 'EXAM_PDF_PAGE_ORDER', 'label': '页面顺序错乱或倒置', 'description': '页码颠倒、页面旋转方向错误或混入多余页', 'require_note': False},
            {'code': 'EXAM_PDF_MISMATCH', 'label': '文件与目标试卷不匹配', 'description': '年份、月份、级别或套号与当前试卷不一致', 'require_note': False},
            {'code': 'EXAM_PDF_CORRUPTED', 'label': '文件损坏 / 无法打开', 'description': 'PDF 无法渲染、白屏或解析报错', 'require_note': False},
            {'code': 'EXAM_PDF_OTHER', 'label': '其他原卷 PDF 问题', 'description': '以上未涵盖的原卷 PDF 问题', 'require_note': True},
        ],
    },
    'answer_pdf': {
        'code': 'ANSWER_PDF',
        'label': '答案 PDF 文件',
        'description': '关联的答案解析 PDF 存在缺页、模糊、倒置、不匹配或损坏问题',
        'subtypes': [
            {'code': 'ANSWER_PDF_MISSING_PAGE', 'label': '缺页或内容残缺', 'description': '缺少部分答案页或解析内容被裁切', 'require_note': False},
            {'code': 'ANSWER_PDF_LOW_QUALITY', 'label': '扫描模糊 / 不可辨认', 'description': '分辨率过低、遮挡或重影难以阅读', 'require_note': False},
            {'code': 'ANSWER_PDF_PAGE_ORDER', 'label': '页面顺序错乱或倒置', 'description': '页码错乱、方向倒置或混入无关页', 'require_note': False},
            {'code': 'ANSWER_PDF_MISMATCH', 'label': '文件与目标试卷不匹配', 'description': '答案 PDF 对应年份/级别/套号与当前试卷不一致', 'require_note': False},
            {'code': 'ANSWER_PDF_CORRUPTED', 'label': '文件损坏 / 无法打开', 'description': 'PDF 无法渲染或解析报错', 'require_note': False},
            {'code': 'ANSWER_PDF_OTHER', 'label': '其他答案 PDF 问题', 'description': '以上未涵盖的答案 PDF 问题', 'require_note': True},
        ],
    },
    'audio': {
        'code': 'AUDIO',
        'label': '听力音频',
        'description': '关联听力音频存在缺失、不匹配、截断漏录或音质异常问题',
        'subtypes': [
            {'code': 'AUDIO_UNPLAYABLE', 'label': '音频缺失或无法播放', 'description': '未关联音频、加载失败或格式异常无法解码', 'require_note': False},
            {'code': 'AUDIO_MISMATCH', 'label': '音频与试题不匹配', 'description': '音频内容属于其他年份、级别或套卷', 'require_note': False},
            {'code': 'AUDIO_TRUNCATED', 'label': '音频截断或漏录', 'description': '结尾缺失或中间跳过某段对话/篇章', 'require_note': False},
            {'code': 'AUDIO_QUALITY_DEFECT', 'label': '音质异常（杂音 / 静音 / 爆音）', 'description': '长时间无声、严重电流声、音量过低或卡顿', 'require_note': False},
            {'code': 'AUDIO_OTHER', 'label': '其他音频问题', 'description': '以上未涵盖的音频问题', 'require_note': True},
        ],
    },
    'metadata': {
        'code': 'METADATA',
        'label': '试卷元信息',
        'description': '试卷级别、年份、月份、套号、标题标注有误或重复收录',
        'subtypes': [
            {'code': 'META_IDENTITY_ERROR', 'label': '级别 / 年份 / 月份 / 套号有误', 'description': '试卷基础标识信息标注错误', 'require_note': False},
            {'code': 'META_DUPLICATE_EXAM', 'label': '试卷重复收录', 'description': '与题库中另一套试卷实质重复', 'require_note': False},
            {'code': 'META_OTHER', 'label': '其他元信息问题', 'description': '标题或索引归类异常', 'require_note': True},
        ],
    },
}

STATUS_LABELS = {
    'pending': '待处理',
    'in_progress': '处理中',
    'resolved': '已修复',
    'ignored': '已忽略',
}

ALLOWED_IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.webp'}
MAX_SCREENSHOT_BYTES = 8 * 1024 * 1024


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


class FeedbackClientService:
    def __init__(self, repo: OverlayRepository, config_store: SyncConfigStore) -> None:
        self.repo = repo
        self.config_store = config_store
        self.feedback_dir = repo.paths['local_feedback']
        self.attachments_dir = repo.paths['local_feedback_attachments']
        self.index_path = self.feedback_dir / 'index.json'
        self.upvotes_path = self.feedback_dir / 'upvotes.json'
        self.lock = RLock()

    def get_taxonomy(self) -> dict[str, Any]:
        return {
            'categories': FEEDBACK_CATEGORIES,
            'part_labels': PART_LABELS,
            'meta_field_labels': META_FIELD_LABELS,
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

    def _read_upvotes(self) -> dict[str, str]:
        if not self.upvotes_path.is_file():
            return {}
        try:
            data = read_json(self.upvotes_path)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save_screenshot(self, filename: str, content: bytes) -> dict[str, Any]:
        ext = Path(filename or 'screenshot.png').suffix.lower() or '.png'
        if ext not in ALLOWED_IMAGE_EXTS:
            raise ValueError(f'不支持的截图格式（{ext}），仅允许 PNG/JPG/WEBP')
        if not content:
            raise ValueError('截图内容为空')
        if len(content) > MAX_SCREENSHOT_BYTES:
            raise ValueError('截图文件不能超过 8 MB')
        att_id = f'att-{uuid4().hex[:12]}{ext}'
        write_bytes_atomic(self.attachments_dir / att_id, content)
        return {
            'attachment_id': att_id,
            'filename': Path(filename or att_id).name,
            'size': len(content),
            'url': f'/api/feedback/screenshots/{att_id}',
        }

    def resolve_screenshot_path(self, attachment_id: str) -> Path:
        safe_name = Path(str(attachment_id or '')).name
        target = (self.attachments_dir / safe_name).resolve()
        if not target.is_relative_to(self.attachments_dir.resolve()) or not target.is_file():
            raise FileNotFoundError('截图附件不存在')
        return target

    def find_similar(self, exam_id: str, category: str, part_key: str | None = None) -> list[dict[str, Any]]:
        status_doc = self.repo.get_official_domain('feedback_status')
        upvoted = self._read_upvotes()
        out: list[dict[str, Any]] = []
        for item in status_doc.get('items') or []:
            if not isinstance(item, dict):
                continue
            if item.get('exam_id') != exam_id or item.get('category') != category:
                continue
            if item.get('status') not in ('pending', 'in_progress'):
                continue
            details = item.get('details') or {}
            if part_key and details.get('part_key') and details.get('part_key') != part_key:
                continue
            tid = str(item.get('id') or '')
            out.append({
                'id': tid,
                'exam_id': exam_id,
                'category': category,
                'category_label': FEEDBACK_CATEGORIES.get(category, {}).get('label', category),
                'subtype_code': item.get('subtype_code') or '',
                'subtype': item.get('subtype') or '',
                'part_label': details.get('part_label') or '',
                'question_no': details.get('question_no') or '',
                'summary': details.get('description') or details.get('suggested_text') or details.get('original_text') or '',
                'status': item.get('status'),
                'status_label': STATUS_LABELS.get(str(item.get('status')), str(item.get('status'))),
                'upvotes': int(item.get('upvotes') or 0) + (1 if tid in upvoted else 0),
                'upvoted_by_me': tid in upvoted,
                'created_at': item.get('created_at'),
            })
        return out

    def upvote(self, ticket_id: str) -> dict[str, Any]:
        tid = str(ticket_id or '').strip()
        if not tid:
            raise ValueError('工单编号不能为空')
        client_id = self.config_store.get_client_id()
        with self.lock:
            upvotes = self._read_upvotes()
            if tid in upvotes:
                return {'ticket_id': tid, 'upvoted': True, 'duplicate': True, 'message': '您已附议过该报错'}
            transport = build_configured_transport(self.config_store)
            transport.push_feedback_upvote(tid, client_id)
            upvotes[tid] = _utc_now()
            write_json(self.upvotes_path, upvotes)
        return {'ticket_id': tid, 'upvoted': True, 'duplicate': False, 'message': '已成功 +1 附议'}

    def submit_feedback(
        self,
        *,
        exam_id: str,
        category: str,
        subtype_code: str,
        details: dict[str, Any],
        screenshot_attachment_id: str | None = None,
        reporter: str = '',
    ) -> dict[str, Any]:
        cat_def = FEEDBACK_CATEGORIES.get(category)
        if not cat_def:
            raise ValueError(f'无效的报错板块分类：{category}')
        sub_def = next((s for s in cat_def['subtypes'] if s['code'] == subtype_code), None)
        if not sub_def:
            raise ValueError(f'无效的问题小类代码：{subtype_code}')

        eff = self.repo.get_effective_exam(exam_id)
        clean_details = deep_desensitize(deepcopy(details or {}))

        # Validate dynamic fields strictly matching admin_platform rules
        part_key = str(clean_details.get('part_key') or '').strip()
        if category in ('content', 'answer'):
            if part_key:
                if part_key not in PART_LABELS:
                    raise ValueError(f'无效的具体模块：{part_key}')
                clean_details['part_label'] = PART_LABELS[part_key]
            elif category == 'content':
                raise ValueError('试题正文报错请选择具体模块')
            if not (str(clean_details.get('suggested_text') or '').strip() or str(clean_details.get('description') or '').strip()):
                raise ValueError('请填写建议修改内容或问题描述')
        elif category == 'metadata':
            if part_key and part_key in META_FIELD_LABELS:
                clean_details['part_label'] = META_FIELD_LABELS[part_key]
            if not str(clean_details.get('description') or '').strip():
                raise ValueError('试卷元信息报错必须填写问题描述')
        elif category == 'audio':
            if not part_key:
                clean_details['part_key'] = 'listening'
                clean_details['part_label'] = PART_LABELS['listening']
            elif part_key in PART_LABELS:
                clean_details['part_label'] = PART_LABELS[part_key]
            if sub_def.get('require_note') and not str(clean_details.get('description') or '').strip():
                raise ValueError(f'选择「{sub_def["label"]}」时必须填写补充说明')
        elif category in ('exam_pdf', 'answer_pdf'):
            if part_key:
                if part_key not in PART_LABELS:
                    raise ValueError(f'无效的具体模块：{part_key}')
                clean_details['part_label'] = PART_LABELS[part_key]
            if sub_def.get('require_note') and not str(clean_details.get('description') or '').strip():
                raise ValueError(f'选择「{sub_def["label"]}」时必须填写补充说明')
        elif sub_def.get('require_note'):
            if not str(clean_details.get('description') or '').strip():
                raise ValueError(f'选择「{sub_def["label"]}」时必须填写补充说明')

        screenshot_bytes: bytes | None = None
        screenshot_name: str | None = None
        if screenshot_attachment_id:
            att_path = self.resolve_screenshot_path(screenshot_attachment_id)
            screenshot_bytes = att_path.read_bytes()
            screenshot_name = att_path.name

        now = _utc_now()
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d')
        ticket_id = f'fb-{stamp}-{uuid4().hex[:8]}'
        client_id = self.config_store.get_client_id()

        record: dict[str, Any] = {
            'id': ticket_id,
            'exam_id': exam_id,
            'exam_title': eff['metadata'].get('title') or exam_id,
            'revision': int(eff['official_revision'] or 0),
            'exam_version': eff.get('official_version') or '',
            'local_modified': bool(eff['local_modified']),
            'category': category,
            'category_code': cat_def['code'],
            'category_label': cat_def['label'],
            'subtype_code': sub_def['code'],
            'subtype': sub_def['label'],
            'details': clean_details,
            'status': 'pending',
            'status_label': STATUS_LABELS['pending'],
            'reporter': str(reporter or '').strip() or client_id,
            'client_id': client_id,
            'created_at': now,
            'updated_at': now,
        }

        transport = build_configured_transport(self.config_store)
        delivery = transport.push_feedback(record, screenshot_bytes=screenshot_bytes, screenshot_name=screenshot_name)

        local_entry = {
            **record,
            'id': str(delivery.get('id') or ticket_id),
            'delivered': bool(delivery.get('delivered')),
            'delivery_channel': delivery.get('channel'),
            'local_screenshot_id': screenshot_attachment_id,
        }
        with self.lock:
            mine = self._read_mine()
            mine.insert(0, local_entry)
            self._write_mine(mine)
        return local_entry

    def list_mine(self) -> list[dict[str, Any]]:
        mine = self._read_mine()
        official_doc = self.repo.get_official_domain('feedback_status')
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
                item['resolution_note'] = remote.get('resolution_note') or remote.get('admin_note') or ''
                item['close_reason_code'] = remote.get('close_reason_code')
                item['close_reason_label'] = remote.get('close_reason_label')
                item['fixed_revision'] = remote.get('fixed_revision')
                item['fixed_version'] = remote.get('fixed_version')
                item['updated_at'] = remote.get('updated_at') or item.get('updated_at')
                item['synced_from_official'] = True
            else:
                item['synced_from_official'] = False
            merged.append(item)
        return merged

    def withdraw_feedback(self, ticket_id: str) -> dict[str, Any]:
        tid = str(ticket_id or '').strip()
        if not tid:
            raise ValueError('工单编号不能为空')
        with self.lock:
            merged = self.list_mine()
            target = next((item for item in merged if str(item.get('id')) == tid), None)
            if target is None:
                raise FileNotFoundError(f'报错工单不存在：{tid}')
            if str(target.get('status') or 'pending') != 'pending':
                raise ValueError('仅待处理状态的报错工单支持撤回')
            client_id = self.config_store.get_client_id()
            transport = build_configured_transport(self.config_store)
            transport.withdraw_feedback(tid, client_id)
            remaining = [entry for entry in self._read_mine() if str(entry.get('id')) != tid]
            self._write_mine(remaining)
        return {'ticket_id': tid, 'withdrawn': True}

    def sync_from_official(self) -> dict[str, Any]:
        """Pull latest feedback_status.json from remote and reconcile local feedback records."""
        transport = build_configured_transport(self.config_store)
        res = self.repo.sync_official_domains(transport, ['feedback_status'])
        if res['errors'] and not res['synced_domains']:
            raise RuntimeError('; '.join(res['errors']))
        items = self.list_mine()
        return {
            'synced_domains': res['synced_domains'],
            'pruned': int(res['pruned'].get('feedback_status', 0)),
            'errors': res['errors'],
            'count': len(items),
            'items': items,
        }
