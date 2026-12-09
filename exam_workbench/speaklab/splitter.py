"""Smart English sentence splitter, bilingual import parser, and scoring text normalizer."""
from __future__ import annotations

import re
from typing import Any

ABBREVIATIONS = {
    'mr', 'mrs', 'ms', 'dr', 'prof', 'sr', 'jr', 'st', 'vs', 'etc', 'eg', 'ie',
    'inc', 'ltd', 'co', 'corp', 'dept', 'est', 'approx', 'vol', 'no', 'fig',
    'jan', 'feb', 'mar', 'apr', 'jun', 'jul', 'aug', 'sep', 'sept', 'oct', 'nov', 'dec',
}

DOTTED_ABBR_RE = re.compile(r'\b(?:p\.m\.|a\.m\.|e\.g\.|i\.e\.|u\.s\.|u\.k\.|ph\.d\.)', re.IGNORECASE)
TITLE_ABBR_RE = re.compile(r'\b([A-Za-z]{1,5})\.')
DECIMAL_RE = re.compile(r'\b(\d+)\.(\d+)\b')
CHINESE_RE = re.compile(r'[\u4e00-\u9fff]')

ABBR_EXPANSIONS = {
    'mr': 'mister',
    'mrs': 'missus',
    'ms': 'miss',
    'dr': 'doctor',
    'prof': 'professor',
    'p.m': 'pm',
    'a.m': 'am',
    'u.s': 'us',
    'u.k': 'uk',
    'vs': 'versus',
    'etc': 'etcetera',
}

CONTRACTIONS = {
    "don't": 'do not',
    "doesn't": 'does not',
    "didn't": 'did not',
    "can't": 'cannot',
    "won't": 'will not',
    "isn't": 'is not',
    "aren't": 'are not',
    "wasn't": 'was not',
    "weren't": 'were not',
    "i'm": 'i am',
    "you're": 'you are',
    "we're": 'we are',
    "they're": 'they are',
    "it's": 'it is',
    "that's": 'that is',
    "there's": 'there is',
    "i've": 'i have',
    "we've": 'we have',
    "they've": 'they have',
    "i'll": 'i will',
    "we'll": 'we will',
    "you'll": 'you will',
    "i'd": 'i would',
}


def split_english_sentences(raw_text: str) -> list[str]:
    cleaned = raw_text.replace('\r\n', '\n').strip()
    if not cleaned:
        return []

    placeholders: list[str] = []
    terminal_abbr_indices: set[int] = set()

    def _mask(match: re.Match[str]) -> str:
        idx = len(placeholders)
        val = match.group(0)
        placeholders.append(val)
        if val.lower() in ('p.m.', 'a.m.', 'etc.', 'u.s.', 'u.k.', 'ph.d.'):
            terminal_abbr_indices.add(idx)
        return f'__ABBR_{idx}__'

    masked = DOTTED_ABBR_RE.sub(_mask, cleaned)

    def _mask_title(match: re.Match[str]) -> str:
        word = match.group(1)
        if word.lower() in ABBREVIATIONS:
            idx = len(placeholders)
            placeholders.append(match.group(0))
            if word.lower() in ('etc', 'jr', 'sr', 'inc', 'ltd'):
                terminal_abbr_indices.add(idx)
            return f'__ABBR_{idx}__'
        return match.group(0)

    masked = TITLE_ABBR_RE.sub(_mask_title, masked)
    masked = DECIMAL_RE.sub(_mask, masked)

    # Allow sentence break after terminal abbreviations (e.g., "3:30 p.m. He said..." or "U.S.Thank")
    for idx in terminal_abbr_indices:
        token = f'__ABBR_{idx}__'
        masked = re.sub(rf'({re.escape(token)})(?=(?:\s+[A-Z"“]|[A-Z](?!\.)))', r'\1\n', masked)

    raw_sentences: list[str] = []
    current = ''
    in_quote = False
    i = 0
    n = len(masked)

    while i < n:
        ch = masked[i]
        nxt = masked[i + 1] if i + 1 < n else ''
        current += ch

        if ch in ('"', '“', '”'):
            in_quote = not in_quote

        if ch == '\n':
            trimmed = current.strip()
            if trimmed:
                raw_sentences.append(trimmed)
            current = ''
            in_quote = False
            i += 1
            continue

        # Ellipsis ...
        if ch == '.' and masked[i:i + 3] == '...':
            current += '..'
            i += 3
            if not in_quote and (i >= n or masked[i].isspace()):
                trimmed = current.strip()
                if trimmed:
                    raw_sentences.append(trimmed)
                current = ''
            continue

        # Sentence ending inside closing quote: `...ready?" Yes!`
        if in_quote and ch in ('.', '?', '!') and nxt in ('"', '”'):
            current += nxt
            in_quote = False
            i += 1
            after = masked[i + 1] if i + 1 < n else ''
            if not after or after.isspace():
                trimmed = current.strip()
                if trimmed:
                    raw_sentences.append(trimmed)
                current = ''
            i += 1
            continue

        if not in_quote and ch in ('.', '?', '!'):
            if nxt in ('"', '”', "'"):
                current += nxt
                i += 1
            after = masked[i + 1] if i + 1 < n else ''
            after2 = masked[i + 2] if i + 2 < n else ''
            is_acronym_part = (
                ch == '.'
                and len(current) >= 2
                and current[-2].isalpha()
                and after.isalpha()
                and after2 == '.'
            )
            missing_space_break = (
                (ch in ('?', '!') and after.isalpha())
                or (ch == '.' and after.isupper() and not is_acronym_part)
            )
            if not after or after.isspace() or missing_space_break:
                trimmed = current.strip()
                if trimmed:
                    raw_sentences.append(trimmed)
                current = ''
        i += 1

    if current.strip():
        raw_sentences.append(current.strip())

    # Restore placeholders and apply comma fallback for overly long unpunctuated clauses
    result: list[str] = []
    for item in raw_sentences:
        restored = re.sub(r'__ABBR_(\d+)__', lambda m: placeholders[int(m.group(1))], item)
        words = restored.split()
        if len(words) > 34 and ',' in restored:
            parts = re.split(r'(?<=,)\s+', restored)
            buf = ''
            for part in parts:
                candidate = f'{buf} {part}'.strip() if buf else part
                if len(candidate.split()) > 24 and buf:
                    result.append(buf.strip())
                    buf = part
                else:
                    buf = candidate
            if buf.strip():
                result.append(buf.strip())
        else:
            result.append(restored)

    return [s for s in result if s]


def parse_imported_text(raw_text: str) -> list[dict[str, Any]]:
    """Parse pasted or uploaded text into [{en, zh, paragraph_idx}] items, detecting alternating EN/ZH lines."""
    normalized = raw_text.replace('\r\n', '\n').strip()
    if not normalized:
        return []
    lines = [line.strip() for line in normalized.split('\n') if line.strip()]
    if not lines:
        return []

    has_zh = lambda s: bool(CHINESE_RE.search(s))

    if len(lines) >= 2 and not has_zh(lines[0]) and has_zh(lines[1]):
        pairs: list[dict[str, Any]] = []
        idx = 0
        para_idx = 0
        while idx < len(lines):
            en_line = lines[idx]
            zh_line = ''
            if idx + 1 < len(lines) and has_zh(lines[idx + 1]):
                zh_line = lines[idx + 1]
                idx += 2
            else:
                idx += 1
            sub = split_english_sentences(en_line)
            if len(sub) <= 1:
                pairs.append({'en': en_line, 'zh': zh_line, 'paragraph_idx': para_idx})
            else:
                for sub_idx, seg in enumerate(sub):
                    pairs.append({'en': seg, 'zh': zh_line if sub_idx == 0 else '', 'paragraph_idx': para_idx})
            para_idx += 1
        return pairs

    # Preserve natural paragraphs (blank-line separated if present, otherwise non-empty lines)
    if re.search(r'\n\s*\n', normalized):
        raw_paras = [p.strip() for p in re.split(r'\n\s*\n+', normalized) if p.strip()]
    else:
        raw_paras = lines

    out: list[dict[str, Any]] = []
    for para_idx, para_text in enumerate(raw_paras):
        for en in split_english_sentences(para_text):
            out.append({'en': en, 'zh': '', 'paragraph_idx': para_idx})
    return out


def _count_words(text: str) -> int:
    return len(str(text or '').split())


def plan_tts_chunks(
    sentences: list[dict[str, Any]],
    *,
    min_words: int = 100,
    max_words: int = 500,
) -> list[list[dict[str, Any]]]:
    """Group sentences into coherent TTS chunks of [min_words, max_words] words.

    1. Group by natural paragraph (paragraph_idx).
    2. Merge any paragraph < min_words with the next paragraph until >= min_words.
    3. Split any merged group > max_words at sentence boundaries (rebalancing tail if < min_words).
    """
    if not sentences:
        return []

    para_groups: list[list[dict[str, Any]]] = []
    current_key: Any = object()
    for idx, sent in enumerate(sentences):
        p_idx = sent.get('paragraph_idx')
        key = ('p', p_idx) if p_idx is not None else ('s', idx)
        if key != current_key or not para_groups:
            para_groups.append([sent])
            current_key = key
        else:
            para_groups[-1].append(sent)

    merged_groups: list[list[dict[str, Any]]] = []
    buf: list[dict[str, Any]] = []
    buf_words = 0
    for para in para_groups:
        p_words = sum(_count_words(s.get('en', '')) for s in para)
        buf.extend(para)
        buf_words += p_words
        if buf_words >= min_words:
            merged_groups.append(buf)
            buf = []
            buf_words = 0
    if buf:
        if merged_groups and buf_words < min_words:
            merged_groups[-1].extend(buf)
        else:
            merged_groups.append(buf)

    final_chunks: list[list[dict[str, Any]]] = []
    for group in merged_groups:
        total_w = sum(_count_words(s.get('en', '')) for s in group)
        if total_w <= max_words:
            final_chunks.append(group)
            continue

        sub_chunks: list[list[dict[str, Any]]] = []
        cur: list[dict[str, Any]] = []
        cur_w = 0
        for s in group:
            sw = _count_words(s.get('en', ''))
            if cur and cur_w + sw > max_words:
                sub_chunks.append(cur)
                cur = [s]
                cur_w = sw
            else:
                cur.append(s)
                cur_w += sw
        if cur:
            sub_chunks.append(cur)

        if len(sub_chunks) >= 2:
            last_w = sum(_count_words(s.get('en', '')) for s in sub_chunks[-1])
            while last_w < min_words and len(sub_chunks[-2]) > 1:
                donor = sub_chunks[-2][-1]
                dw = _count_words(donor.get('en', ''))
                if last_w + dw > max_words:
                    break
                sub_chunks[-2].pop()
                sub_chunks[-1].insert(0, donor)
                last_w += dw

        final_chunks.extend(sub_chunks)

    return final_chunks


def normalize_token(token: str) -> str:
    """Normalize a single English token for resilient ASR-to-reference comparison."""
    cleaned = token.lower().strip()
    cleaned = re.sub(r"^[^a-z0-9'.]+|[^a-z0-9'.]+$", '', cleaned)
    cleaned = cleaned.rstrip('.')
    if cleaned in ABBR_EXPANSIONS:
        return ABBR_EXPANSIONS[cleaned]
    if cleaned.endswith("'s") and len(cleaned) > 2:
        cleaned = cleaned[:-2]
    cleaned = re.sub(r"[^a-z0-9']", '', cleaned)
    return cleaned


def normalize_for_alignment(text: str) -> list[tuple[str, str]]:
    """Return list of (raw_token, normalized_token) expanding common contractions."""
    out: list[tuple[str, str]] = []
    spaced = re.sub(r'([A-Za-z0-9]{2,}[.,!?;:/]+)([A-Za-z])', r'\1 \2', str(text or ''))
    spaced = re.sub(r'([!?]+)([A-Za-z])', r'\1 \2', spaced)
    for raw in spaced.split():
        low = raw.lower().strip('.,!?;:"()[]{}')
        if low in CONTRACTIONS:
            parts = CONTRACTIONS[low].split()
            for p in parts:
                out.append((raw, p))
            continue
        norm = normalize_token(raw)
        if norm:
            out.append((raw, norm))
    return out
