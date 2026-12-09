"""Shared 6-part exam document helpers, fingerprinting, diffing, and path desensitization."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from copy import deepcopy
from typing import Any

PART_KEYS: tuple[str, ...] = (
    'writing',
    'listening',
    'reading_a',
    'reading_b',
    'reading_c',
    'translation',
)

PART_LABELS: dict[str, str] = {
    'writing': '作文',
    'listening': '听力',
    'reading_a': '选词填空',
    'reading_b': '段落匹配',
    'reading_c': '仔细阅读',
    'translation': '翻译',
}

ANSWER_UNIT_ORDER: tuple[str, ...] = (
    'writing',
    'reading_a',
    'reading_b',
    'reading_c-0',
    'reading_c-1',
    'translation',
)

ANSWER_UNIT_LABELS: dict[str, str] = {
    'writing': '写作答案',
    'reading_a': '选词填空答案',
    'reading_b': '段落匹配答案',
    'reading_c-0': '仔细阅读 第1篇答案',
    'reading_c-1': '仔细阅读 第2篇答案',
    'translation': '翻译答案',
}

_VOLATILE_ANSWER_META = {'created_at', 'updated_at', 'source_hash', 'model', 'prompt_version'}
_SOURCE_ANSWER_META = {'answer_source', 'review_status', 'schema_version', 'exam_id', 'part'}


def answer_unit_label(unit_id: str) -> str:
    if unit_id in ANSWER_UNIT_LABELS:
        return ANSWER_UNIT_LABELS[unit_id]
    if unit_id.startswith('reading_c-'):
        tail = unit_id.split('-', 1)[1]
        if tail.isdigit():
            return f'仔细阅读 第{int(tail) + 1}篇答案'
    return f'{unit_id}答案'


def sort_answer_units(unit_ids: list[str] | set[str]) -> list[str]:
    order = {u: idx for idx, u in enumerate(ANSWER_UNIT_ORDER)}
    return sorted(unit_ids, key=lambda u: (order.get(u, 99), u))


def answer_comparable_result(doc: Any, *, ignore_source_meta: bool = False) -> Any:
    if not isinstance(doc, dict):
        return None
    base = doc.get('result') if isinstance(doc.get('result'), dict) else doc
    skip = _VOLATILE_ANSWER_META | (_SOURCE_ANSWER_META if ignore_source_meta else set())
    return {k: deepcopy(v) for k, v in base.items() if k not in skip}

_ABS_WIN_RE = re.compile(r'^[A-Za-z]:[\\/]')
_ABS_POSIX_RE = re.compile(r'^/(?:Users|home|var|tmp|opt|etc|mnt|root)/')
_PRIVATE_TOP_KEYS = {'source_pdf', 'pdf_path', 'raw_path', 'local_path', 'abs_path'}


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_value(value: Any) -> str:
    return sha256_bytes(canonical_json_bytes(value))


def get_part_data(doc: dict[str, Any] | None, part: str) -> Any:
    if not isinstance(doc, dict):
        return None
    if part.startswith('reading_'):
        sec_key = 'section_' + part.split('_', 1)[1]
        reading = doc.get('reading')
        return deepcopy(reading.get(sec_key)) if isinstance(reading, dict) else None
    return deepcopy(doc.get(part))


def set_part_data(doc: dict[str, Any], part: str, value: Any) -> dict[str, Any]:
    if part.startswith('reading_'):
        sec_key = 'section_' + part.split('_', 1)[1]
        if not isinstance(doc.get('reading'), dict):
            doc['reading'] = {
                'part_prefix': 'Part III',
                'part_title': 'Reading Comprehension',
                'time_info': '(40 minutes)',
            }
        doc['reading'][sec_key] = deepcopy(value)
    else:
        doc[part] = deepcopy(value)
    return doc


def part_fingerprint(doc: dict[str, Any] | None, part: str) -> str:
    return sha256_value(get_part_data(doc, part))


def exam_fingerprint(doc: dict[str, Any] | None) -> str:
    return sha256_value({p: get_part_data(doc, p) for p in PART_KEYS})


def diff_part_fields(before: Any, after: Any, prefix: str = '', limit: int = 80) -> list[dict[str, Any]]:
    """Compute a concise list of field-level differences between two part values."""
    changes: list[dict[str, Any]] = []

    def _walk(a: Any, b: Any, path: str) -> None:
        if len(changes) >= limit:
            return
        if a == b:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            keys = sorted(set(a.keys()) | set(b.keys()))
            for k in keys:
                sub = f'{path}.{k}' if path else str(k)
                _walk(a.get(k), b.get(k), sub)
            return
        if isinstance(a, list) and isinstance(b, list):
            max_len = max(len(a), len(b))
            for idx in range(max_len):
                sub = f'{path}[{idx}]'
                av = a[idx] if idx < len(a) else None
                bv = b[idx] if idx < len(b) else None
                _walk(av, bv, sub)
            return
        changes.append({'path': path or '(root)', 'before': a, 'after': b})

    _walk(before, after, prefix)
    return changes


def diff_exam_parts(base_doc: dict[str, Any] | None, target_doc: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Return structured per-part diff entries for only the parts that actually changed."""
    diffs: list[dict[str, Any]] = []
    for part in PART_KEYS:
        before = get_part_data(base_doc, part)
        after = get_part_data(target_doc, part)
        if before == after:
            continue
        fields = diff_part_fields(before, after, prefix=part)
        diffs.append(
            {
                'part': part,
                'label': PART_LABELS[part],
                'before_sha256': sha256_value(before),
                'after_sha256': sha256_value(after),
                'change_count': len(fields),
                'fields': fields,
                'before': before,
                'after': after,
            }
        )
    return diffs


def diff_answer_units(
    before_answers: dict[str, Any] | None,
    after_answers: dict[str, Any] | None,
    *,
    ignore_source_meta: bool = False,
    limit: int = 40,
) -> list[dict[str, Any]]:
    """Return structured per-unit diff entries for changed structured answer documents."""
    before_map = before_answers if isinstance(before_answers, dict) else {}
    after_map = after_answers if isinstance(after_answers, dict) else {}
    all_units = sort_answer_units(set(before_map.keys()) | set(after_map.keys()))
    diffs: list[dict[str, Any]] = []

    for unit_id in all_units:
        before_val = answer_comparable_result(before_map.get(unit_id), ignore_source_meta=ignore_source_meta)
        after_val = answer_comparable_result(after_map.get(unit_id), ignore_source_meta=ignore_source_meta)
        if before_val == after_val:
            continue
        label = answer_unit_label(unit_id)
        if not before_val and after_val:
            change_type = 'added'
            fields = [{'path': f'{unit_id}', 'before': None, 'after': after_val}]
            summary = f'新增{label}'
        elif before_val and not after_val:
            change_type = 'removed'
            fields = [{'path': f'{unit_id}', 'before': before_val, 'after': None}]
            summary = f'移除{label}'
        else:
            change_type = 'modified'
            fields = diff_part_fields(before_val, after_val, prefix=unit_id, limit=limit)
            summary = f'{label}修改 {len(fields)} 处字段'
        diffs.append({
            'unit_id': unit_id,
            'label': label,
            'change_type': change_type,
            'before_sha256': sha256_value(before_val),
            'after_sha256': sha256_value(after_val),
            'change_count': len(fields),
            'summary': summary,
            'fields': fields,
            'before': before_val,
            'after': after_val,
        })
    return diffs


MEDIA_TYPE_LABELS: dict[str, str] = {
    'exam_pdf': '原卷 PDF',
    'answer_pdf': '答案 PDF',
    'audio': '听力音频',
}


def diff_exam_media(
    before_assets: dict[str, Any] | None,
    after_assets: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Compute per-media-type diff entries between two exam media maps."""
    b_map = before_assets if isinstance(before_assets, dict) else {}
    a_map = after_assets if isinstance(after_assets, dict) else {}
    diffs: list[dict[str, Any]] = []
    for mtype, label in MEDIA_TYPE_LABELS.items():
        b = b_map.get(mtype) if isinstance(b_map.get(mtype), dict) else None
        a = a_map.get(mtype) if isinstance(a_map.get(mtype), dict) else None
        b_rel = str(b.get('rel_path') or '').replace('\\', '/').lstrip('/') if b else ''
        a_rel = str(a.get('rel_path') or '').replace('\\', '/').lstrip('/') if a else ''
        b_sig = (b_rel, str(b.get('sha256') or ''), int(b.get('size') or 0)) if b_rel else None
        a_sig = (a_rel, str(a.get('sha256') or ''), int(a.get('size') or 0)) if a_rel else None
        if b_sig == a_sig:
            continue
        if b_sig is None:
            ctype = 'added'
            summary = f'新增{label}'
        elif a_sig is None:
            ctype = 'removed'
            summary = f'移除{label}'
        else:
            ctype = 'modified'
            summary = f'替换{label}'
        diffs.append({
            'media_type': mtype,
            'label': label,
            'change_type': ctype,
            'summary': summary,
            'before': {'filename': b.get('original_filename') or Path(b_rel).name, 'size': int(b.get('size') or 0), 'sha256': str(b.get('sha256') or '')[:12]} if b_sig else None,
            'after': {'filename': a.get('original_filename') or Path(a_rel).name, 'size': int(a.get('size') or 0), 'sha256': str(a.get('sha256') or '')[:12]} if a_sig else None,
        })
    return diffs


def _is_abs_host_path(text: str) -> bool:
    s = text.strip()
    return bool(_ABS_WIN_RE.match(s) or _ABS_POSIX_RE.match(s) or s.startswith('\\\\'))


def deep_desensitize(obj: Any) -> Any:
    """Recursively strip host absolute paths from exported/uploaded payloads."""
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k in _PRIVATE_TOP_KEYS and isinstance(v, str) and _is_abs_host_path(v):
                continue
            cleaned = deep_desensitize(v)
            out[k] = cleaned
        return out
    if isinstance(obj, list):
        return [deep_desensitize(item) for item in obj]
    if isinstance(obj, str) and _is_abs_host_path(obj):
        # Preserve only safe basename if someone placed a local path inside a string field
        normalized = obj.replace('\\', '/')
        return normalized.rsplit('/', 1)[-1]
    return obj


def sanitize_exam_content(doc: dict[str, Any]) -> dict[str, Any]:
    """Return a clean, desensitized copy of a 6-part exam document."""
    if not isinstance(doc, dict):
        return {}
    cleaned = deepcopy(doc)
    for key in list(cleaned.keys()):
        if key in _PRIVATE_TOP_KEYS:
            cleaned.pop(key, None)
    return deep_desensitize(cleaned)


def validate_part_structure(part: str, value: Any) -> None:
    """Lightweight structural guard before saving local edits or submitting patches."""
    if part not in PART_KEYS:
        raise ValueError(f'无效的试卷板块：{part}')
    if value is None:
        return
    if not isinstance(value, dict):
        raise ValueError(f'板块 {PART_LABELS[part]} 必须为 JSON 对象或 null')
    if part == 'reading_a':
        for list_key in ('paragraphs', 'word_bank'):
            if list_key in value and value[list_key] is not None and not isinstance(value[list_key], list):
                raise ValueError(f'选词填空的 {list_key} 必须为数组')
    elif part == 'reading_b':
        for list_key in ('paragraphs', 'statements'):
            if list_key in value and value[list_key] is not None and not isinstance(value[list_key], list):
                raise ValueError(f'段落匹配的 {list_key} 必须为数组')
    elif part == 'reading_c':
        if 'passages' in value and value['passages'] is not None and not isinstance(value['passages'], list):
            raise ValueError('仔细阅读的 passages 必须为数组')
    elif part == 'translation':
        if 'content' in value and value['content'] is not None and not isinstance(value['content'], list):
            raise ValueError('翻译的 content 必须为段落数组')


PART_TO_ANSWER_UNITS: dict[str, list[str]] = {
    'writing': ['writing'],
    'listening': ['listening'],
    'reading_a': ['reading_a'],
    'reading_b': ['reading_b'],
    'reading_c': ['reading_c-0', 'reading_c-1'],
    'translation': ['translation'],
}

ANSWER_UNIT_TO_PART: dict[str, str] = {
    unit: part
    for part, units in PART_TO_ANSWER_UNITS.items()
    for unit in units
}

_MALICIOUS_LINK_RE = re.compile(
    r'(?:https?://|ftp://|javascript\s*:|vbscript\s*:|data\s*:\s*text/html)',
    re.IGNORECASE,
)
_MALICIOUS_HTML_RE = re.compile(
    r'<\s*/?\s*(?:script|iframe|object|embed|svg|link|meta)\b|\bon(?:error|load|click|mouseover|focus)\s*=',
    re.IGNORECASE,
)


def validate_patch_payload_security(payload: Any, *, label: str = '补丁内容') -> None:
    """Reject malicious URLs, script tags, or inline event handlers inside patch payloads."""
    def _walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                key_str = str(k)
                if _MALICIOUS_HTML_RE.search(key_str):
                    raise ValueError(f'{label}存在不安全的字段名（{path}.{key_str}），已拦截')
                _walk(v, f'{path}.{key_str}' if path else key_str)
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                _walk(item, f'{path}[{idx}]')
        elif isinstance(node, str):
            if _MALICIOUS_HTML_RE.search(node):
                raise ValueError(f'{label}在 {path or "字段"} 中包含疑似脚本/标签注入内容，已拦截')
            if _MALICIOUS_LINK_RE.search(node):
                raise ValueError(f'{label}在 {path or "字段"} 中包含外部链接或危险协议，已拦截')

    _walk(payload, '')


def compute_patch_fingerprint(exam_id: str, patch_kind: str, payload: Any) -> str:
    """Compute canonical SHA256 fingerprint for deduplicating identical patches."""
    canonical = json.dumps(
        {'exam_id': str(exam_id), 'patch_kind': str(patch_kind), 'payload': payload},
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':'),
    ).encode('utf-8')
    return sha256_bytes(canonical)

