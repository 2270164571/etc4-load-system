"""Word lookup and translation helper reusing existing workbench LLM settings with local fallback."""
from __future__ import annotations

import json
from pathlib import Path
import re

from ...answer_provider import request_json
from ...core.config_store import WorkbenchConfigStore
from ...llm_provider import validate_settings
from ..lemmatizer import lemmatize_simple as _shared_lemmatize

BUILTIN_DICT: dict[str, dict] = {
    'predict': {'lemma': 'predict', 'ipa': '/prɪˈdɪkt/', 'definitions': [{'pos': 'v.', 'meaning': '预测，预言', 'is_contextual': True}, {'pos': 'v.', 'meaning': '预料，估计'}]},
    'future': {'lemma': 'future', 'ipa': '/ˈfjuːtʃər/', 'definitions': [{'pos': 'n.', 'meaning': '未来，将来；前景', 'is_contextual': True}, {'pos': 'adj.', 'meaning': '将来的'}]},
    'create': {'lemma': 'create', 'ipa': '/kriˈeɪt/', 'definitions': [{'pos': 'v.', 'meaning': '创造，创建，塑造', 'is_contextual': True}]},
    'opportunity': {'lemma': 'opportunity', 'ipa': '/ˌɒpəˈtjuːnəti/', 'definitions': [{'pos': 'n.', 'meaning': '机会，时机', 'is_contextual': True}]},
    'confidence': {'lemma': 'confidence', 'ipa': '/ˈkɒnfɪdəns/', 'definitions': [{'pos': 'n.', 'meaning': '自信，信心；信任', 'is_contextual': True}]},
    'perspective': {'lemma': 'perspective', 'ipa': '/pəˈspektɪv/', 'definitions': [{'pos': 'n.', 'meaning': '视角，观点，洞察力', 'is_contextual': True}]},
    'articulate': {'lemma': 'articulate', 'ipa': '/ɑːˈtɪkjuleɪt/', 'definitions': [{'pos': 'v.', 'meaning': '清晰地表达', 'is_contextual': True}, {'pos': 'adj.', 'meaning': '善于表达的'}]},
    'resilience': {'lemma': 'resilience', 'ipa': '/rɪˈzɪliəns/', 'definitions': [{'pos': 'n.', 'meaning': '韧性，复原力', 'is_contextual': True}]},
    'passion': {'lemma': 'passion', 'ipa': '/ˈpæʃn/', 'definitions': [{'pos': 'n.', 'meaning': '热情，热爱', 'is_contextual': True}]},
    'consistent': {'lemma': 'consistent', 'ipa': '/kənˈsɪstənt/', 'definitions': [{'pos': 'adj.', 'meaning': '一贯的，持续的，稳定的', 'is_contextual': True}]},
    'graduating': {'lemma': 'graduate', 'ipa': '/ˈɡrædʒueɪt/', 'definitions': [{'pos': 'v.', 'meaning': '毕业', 'is_contextual': True}, {'pos': 'n.', 'meaning': '毕业生'}]},
    'practical': {'lemma': 'practical', 'ipa': '/ˈpræktɪkl/', 'definitions': [{'pos': 'adj.', 'meaning': '实用的，实际的', 'is_contextual': True}]},
    'complex': {'lemma': 'complex', 'ipa': '/ˈkɒmpleks/', 'definitions': [{'pos': 'adj.', 'meaning': '复杂的，难懂的', 'is_contextual': True}]},
    'communication': {'lemma': 'communication', 'ipa': '/kəˌmjuːnɪˈkeɪʃn/', 'definitions': [{'pos': 'n.', 'meaning': '沟通，交流', 'is_contextual': True}]},
}


def load_workbench_llm_settings(config_dir: Path | None) -> dict | None:
    if not config_dir:
        return None
    store = WorkbenchConfigStore(config_dir)
    raw = store.read_ai_settings()
    if not raw or not raw.get('base_url') or not raw.get('model'):
        return None
    try:
        return validate_settings(raw)
    except Exception:
        return None


_BUILTIN_LEMMA_MAP = {k: v['lemma'] for k, v in BUILTIN_DICT.items()}


def lemmatize_simple(word: str) -> str:
    return _shared_lemmatize(word, _BUILTIN_LEMMA_MAP)


def lookup_word_fallback(raw_word: str) -> dict:
    clean = re.sub(r"^[^A-Za-z'-]+|[^A-Za-z'-]+$", '', raw_word)
    low = clean.lower()
    lemma = lemmatize_simple(clean)
    hit = BUILTIN_DICT.get(low) or BUILTIN_DICT.get(lemma)
    if hit:
        return {
            'word': clean,
            'lemma': hit['lemma'],
            'ipa': hit['ipa'],
            'definitions': hit['definitions'],
        }
    return {
        'word': clean,
        'lemma': lemma or low,
        'ipa': f'/{lemma or low}/',
        'definitions': [
            {'pos': '词条', 'meaning': '可配置工作台文本大模型以获取完整语境释义与音标', 'is_contextual': True},
        ],
    }


def lookup_word_with_llm(raw_word: str, context_sentence: str = '', config_dir: Path | None = None) -> tuple[dict, str]:
    base = lookup_word_fallback(raw_word)
    settings = load_workbench_llm_settings(config_dir)
    if not settings or not base['word']:
        return base, 'fallback'

    prompt = (
        f"请分析英文单词 \"{base['word']}\"。\n"
        + (f"所在文章上下文：{context_sentence}\n" if context_sentence else '')
        + '请严格区分“语境词义”（该词在当前上下文中的最贴切含义）与“单词词义”（该词常见的通用词典释义），严格返回 JSON 对象：\n'
        '{"lemma":"词元小写","ipa":"/国际音标/",'
        '"contextual_meaning":{"pos":"词性如n./v./adj.","meaning":"结合上下文语境的精准中文释义"},'
        '"word_meanings":[{"pos":"词性","meaning":"常见通用中文词义"}]}'
    )
    try:
        res = request_json(
            settings,
            [
                {'role': 'system', 'content': '你是精简双语词典助手，只输出合法 JSON 对象。'},
                {'role': 'user', 'content': prompt},
            ],
        )
        lemma = str(res.get('lemma') or base['lemma']).strip().lower() or base['lemma']
        ipa = str(res.get('ipa') or base['ipa']).strip() or base['ipa']

        contextual_meaning: dict | None = None
        raw_ctx = res.get('contextual_meaning')
        if isinstance(raw_ctx, dict) and str(raw_ctx.get('meaning') or '').strip():
            contextual_meaning = {
                'pos': str(raw_ctx.get('pos') or '语境').strip(),
                'meaning': str(raw_ctx.get('meaning')).strip(),
                'is_contextual': True,
            }

        word_meanings: list[dict] = []
        raw_general = res.get('word_meanings')
        if isinstance(raw_general, list):
            for item in raw_general[:3]:
                if isinstance(item, dict) and str(item.get('meaning') or '').strip():
                    word_meanings.append({
                        'pos': str(item.get('pos') or '释义').strip(),
                        'meaning': str(item.get('meaning')).strip(),
                        'is_contextual': False,
                    })

        # Fallback if model returned legacy `definitions` list
        if contextual_meaning is None and not word_meanings and isinstance(res.get('definitions'), list):
            for item in res['definitions'][:4]:
                if isinstance(item, dict) and str(item.get('meaning') or '').strip():
                    entry = {
                        'pos': str(item.get('pos') or '释义').strip(),
                        'meaning': str(item.get('meaning')).strip(),
                        'is_contextual': bool(item.get('is_contextual')),
                    }
                    if entry['is_contextual'] and contextual_meaning is None:
                        contextual_meaning = entry
                    else:
                        word_meanings.append({**entry, 'is_contextual': False})

        defs: list[dict] = []
        if contextual_meaning is not None:
            defs.append(contextual_meaning)
        defs.extend(word_meanings)
        if not defs:
            defs = base['definitions']
            contextual_meaning = defs[0]

        return {
            'word': base['word'],
            'lemma': lemma,
            'ipa': ipa,
            'contextual_meaning': contextual_meaning,
            'word_meanings': word_meanings,
            'definitions': defs,
        }, 'llm'
    except Exception:
        return base, 'fallback'


def translate_sentence_with_llm(
    en: str,
    context_text: str = '',
    config_dir: Path | None = None,
) -> tuple[str | None, str, str]:
    """Translate one English sentence into Chinese. Returns (zh_or_none, source, message)."""
    settings = load_workbench_llm_settings(config_dir)
    if not settings:
        return None, 'unconfigured', '未配置工作台文本大模型，当前保留原有译文（可先在设置中配置模型或直接手动修改）'

    prompt = (
        '请将下面这句英语翻译成自然、流畅、准确且适合口语练习对照阅读的中文。\n'
        + (f'上下文参考：{context_text}\n' if context_text else '')
        + f'待翻译英文：{en}\n'
        + '只返回 JSON 对象：{"zh": "中文翻译"}'
    )
    try:
        res = request_json(
            settings,
            [
                {'role': 'system', 'content': '你是专业英汉口语翻译助手，只输出合法 JSON 对象。'},
                {'role': 'user', 'content': prompt},
            ],
        )
        zh = str(res.get('zh') or '').strip()
        if not zh:
            return None, 'error', '模型未返回有效中文译文'
        return zh, 'llm', '已完成本句重新翻译'
    except Exception as exc:
        return None, 'error', f'翻译请求失败：{exc}'


def translate_batch_with_llm(
    sentences: list[dict],
    config_dir: Path | None = None,
) -> tuple[dict[str, str], str, str]:
    """Translate all sentences in a speech with shared context. Returns ({id: zh}, source, message)."""
    settings = load_workbench_llm_settings(config_dir)
    if not settings:
        return {}, 'unconfigured', '未配置工作台文本大模型，无法自动重译全文，请先配置模型或逐句手动编辑'

    translated: dict[str, str] = {}
    chunk_size = 15
    try:
        for start in range(0, len(sentences), chunk_size):
            chunk = [{'id': s['id'], 'en': s['en']} for s in sentences[start : start + chunk_size]]
            prompt = (
                '请将下列按顺序排列的英文口语句子逐句翻译为自然流畅的中文，保持上下句语境一致。\n'
                f'输入数组：{json.dumps(chunk, ensure_ascii=False)}\n'
                '严格返回 JSON 对象：{"items": [{"id": "原句子id", "zh": "中文翻译"}]}'
            )
            res = request_json(
                settings,
                [
                    {'role': 'system', 'content': '你是专业英汉同传翻译助手，只输出合法 JSON 对象。'},
                    {'role': 'user', 'content': prompt},
                ],
            )
            rows = res.get('items') if isinstance(res, dict) else None
            if isinstance(rows, list):
                for row in rows:
                    if isinstance(row, dict):
                        sid = str(row.get('id') or '').strip()
                        zh = str(row.get('zh') or '').strip()
                        if sid and zh:
                            translated[sid] = zh
        if not translated:
            return {}, 'error', '模型未返回有效翻译结果'
        return translated, 'llm', f'已完成整篇共 {len(translated)} 句的重新翻译'
    except Exception as exc:
        return translated, 'error', f'整篇翻译部分或全部失败：{exc}'
