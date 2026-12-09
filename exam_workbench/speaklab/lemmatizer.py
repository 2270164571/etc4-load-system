"""Shared English morphological lemmatization and dictionary cache key resolution for SpeakLab."""
from __future__ import annotations

import re

IRREGULAR_WORD_LEMMAS: dict[str, str] = {
    'went': 'go', 'gone': 'go', 'made': 'make', 'forgot': 'forget', 'forgotten': 'forget',
    'lives': 'life', 'wives': 'wife', 'knives': 'knife', 'leaves': 'leaf',
    'better': 'good', 'best': 'good', 'worse': 'bad', 'worst': 'bad',
    'children': 'child', 'men': 'man', 'women': 'woman', 'people': 'person',
    'took': 'take', 'taken': 'take', 'gave': 'give', 'given': 'give',
    'saw': 'see', 'seen': 'see', 'came': 'come', 'became': 'become',
    'got': 'get', 'gotten': 'get', 'knew': 'know', 'known': 'know',
    'thought': 'think', 'told': 'tell', 'said': 'say', 'found': 'find',
    'kept': 'keep', 'felt': 'feel', 'left': 'leave', 'brought': 'bring',
    'bought': 'buy', 'built': 'build', 'sent': 'send', 'spent': 'spend',
    'lost': 'lose', 'won': 'win', 'ran': 'run', 'sat': 'sit',
    'stood': 'stand', 'understood': 'understand', 'wrote': 'write', 'written': 'write',
    'spoke': 'speak', 'spoken': 'speak', 'broke': 'break', 'broken': 'break',
    'chose': 'choose', 'chosen': 'choose', 'drove': 'drive', 'driven': 'drive',
    'fell': 'fall', 'fallen': 'fall', 'flew': 'fly', 'flown': 'fly',
    'grew': 'grow', 'grown': 'grow', 'held': 'hold', 'led': 'lead',
    'met': 'meet', 'paid': 'pay', 'shown': 'show', 'slept': 'sleep',
    'taught': 'teach', 'wore': 'wear', 'worn': 'wear',
}


def lemmatize_simple(word: str, builtin_lemmas: dict[str, str] | None = None) -> str:
    low = re.sub(r"^[^a-z'-]+|[^a-z'-]+$", '', word.lower())
    if builtin_lemmas and low in builtin_lemmas:
        return builtin_lemmas[low]
    if low in IRREGULAR_WORD_LEMMAS:
        return IRREGULAR_WORD_LEMMAS[low]
    if len(low) > 4 and low.endswith('ies'):
        return low[:-3] + 'y'
    if len(low) > 5 and low.endswith('ing'):
        return low[:-3]
    if len(low) > 4 and low.endswith('ed'):
        return low[:-2]
    if len(low) > 4 and low.endswith('s') and not low.endswith('ss'):
        return low[:-1]
    return low


def word_cache_candidates(surface_word: str, fallback_lemma: str = '') -> list[str]:
    """Return ordered lookup keys for a surface word, from exact match to likely lemmas."""
    key = surface_word.strip().lower()
    if not key:
        return []
    candidates: list[str] = [key]

    def _add(val: str) -> None:
        if val and val not in candidates:
            candidates.append(val)

    _add(fallback_lemma or lemmatize_simple(key))
    if key in IRREGULAR_WORD_LEMMAS:
        _add(IRREGULAR_WORD_LEMMAS[key])

    if key.endswith('ies') and len(key) > 4:
        _add(key[:-3] + 'y')
    if key.endswith('ves') and len(key) > 4:
        _add(key[:-3] + 'fe')
        _add(key[:-3] + 'f')
    if key.endswith('es') and len(key) > 3:
        _add(key[:-2])
        _add(key[:-1])
    if key.endswith('s') and len(key) > 2 and not key.endswith('ss'):
        _add(key[:-1])

    if key.endswith('ied') and len(key) > 4:
        _add(key[:-3] + 'y')
    if key.endswith('ed') and len(key) > 3:
        stem = key[:-2]
        _add(stem + 'e')
        _add(stem)
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            _add(stem[:-1])

    if key.endswith('ing') and len(key) > 4:
        stem = key[:-3]
        _add(stem)
        _add(stem + 'e')
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            _add(stem[:-1])

    if key.endswith('ier') and len(key) > 4:
        _add(key[:-3] + 'y')
    if key.endswith('er') and len(key) > 3:
        stem = key[:-2]
        _add(stem + 'e')
        _add(stem)
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            _add(stem[:-1])

    if key.endswith('iest') and len(key) > 5:
        _add(key[:-4] + 'y')
    if key.endswith('est') and len(key) > 4:
        stem = key[:-3]
        _add(stem + 'e')
        _add(stem)
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            _add(stem[:-1])

    if key.endswith('ily') and len(key) > 4:
        _add(key[:-3] + 'y')
    if key.endswith('ly') and len(key) > 3:
        _add(key[:-2])
        _add(key[:-2] + 'e')

    return candidates


def resolve_cached_word_entry(cache: dict, surface_word: str, fallback_lemma: str = '') -> dict | None:
    if not isinstance(cache, dict):
        return None
    for cand in word_cache_candidates(surface_word, fallback_lemma):
        entry = cache.get(cand)
        if not isinstance(entry, dict):
            continue
        defs = entry.get('definitions') or []
        if any('可配置工作台文本大模型' in str(d.get('meaning') or '') for d in defs if isinstance(d, dict)):
            continue
        return entry
    return None
