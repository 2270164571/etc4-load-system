"""Reading-only article conversion; never render examination questions as prose."""
from copy import deepcopy
from hashlib import sha256
from html import unescape
import re

from .answer_materials import fingerprint, completed_paragraphs

READING_PARTS = ('reading_a', 'reading_b', 'reading_c')
PART_NAMES = {'reading_a': '选词填空', 'reading_b': '段落匹配', 'reading_c': '仔细阅读'}


def plain_text(value):
    text = str(value or '')
    text = re.sub(r'<(?:br\s*/?|/p|/div)>', '\n', text, flags=re.I)
    text = unescape(re.sub(r'<[^>]+>', '', text))
    text = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'(?m)^\s{0,3}#{1,6}\s+', '', text)
    text = text.replace('**', '')
    return '\n'.join(re.sub(r'[\t \u00a0]+', ' ', line).strip() for line in text.splitlines()).strip()


def source_for(row, unit_id):
    reading = (row.get('_data') or {}).get('reading') or {}
    if unit_id in ('reading_a', 'reading_b'):
        source = reading.get('section_' + unit_id[-1]) or {}
    elif re.fullmatch(r'reading_c-\d+', unit_id):
        passages = (reading.get('section_c') or {}).get('passages') or []
        index = int(unit_id.split('-')[1])
        source = passages[index] if index < len(passages) else {}
    else:
        raise ValueError('只能导入阅读 A、B、C')
    return source


def source_stamp(row, unit_id):
    part = unit_id.split('-')[0]
    source = source_for(row, unit_id)
    # B/C question extraction has no bearing on article availability or identity.
    relevant = {key: source.get(key) for key in
                ('paragraphs', 'passage_title', 'title', 'omitted_note')}
    if part == 'reading_a':
        relevant.update(blanks=source.get('blanks'), word_bank=source.get('word_bank'))
    reading = (row.get('_data') or {}).get('reading') or {}
    section_note = (reading.get('section_' + part[-1]) or {}).get('omitted_note')
    return fingerprint({'exam_id': row['id'], 'title': row['title'], 'level': row['level'], 'section_note': section_note,
                        'source': relevant, 'omissions': [o for o in row.get('omissions', []) if o['part'] == part]})


def article_units(row, parts):
    for part in READING_PARTS:
        if part not in parts:
            continue
        if part == 'reading_c':
            passages = (((row.get('_data') or {}).get('reading') or {}).get('section_c') or {}).get('passages') or [{}]
            yield from (f'reading_c-{index}' for index in range(len(passages)))
        else:
            yield part


def word_bank_source(unit):
    source = unit['source']
    blanks = source.get('blanks') or []
    markers = re.findall(r'__(\d+)__', '\n'.join(p['text'] for p in unit['paragraphs']))
    expected = [int(n) for n in blanks]
    if not expected or len(set(expected)) != len(expected) or sorted(map(int, markers)) != sorted(expected):
        raise ValueError('选词填空的空位编号与正文不一致，请先校对')
    bank = source.get('word_bank') or []
    words = {o['label']: o['content'] for o in bank}
    if not words or len(words) != len(bank) or any(not plain_text(w) for w in words.values()):
        raise ValueError('选词填空词库不完整，请先校对')
    return expected, words


def validated_choices(unit, answers):
    expected, words = word_bank_source(unit)
    if len(answers) != len(expected) or sorted(a.get('number', -1) for a in answers) != sorted(expected):
        raise ValueError('选词填空答案不齐全，请先补齐答案')
    selected = []
    for answer in answers:
        label = answer.get('option_label')
        if label not in words or answer.get('word', words.get(label)) != words[label]:
            raise ValueError('选词填空仍有未确定或与词库不符的答案，请核对')
        selected.append(label)
    if len(set(selected)) != len(selected):
        raise ValueError('选词填空答案重复使用了同一词库选项，请核对')
    return deepcopy(answers)


def choice_stamp(answers):
    return fingerprint(sorted((int(a['number']), a['option_label']) for a in answers))


def convert_article(row, unit_id, unit=None, answers=None):
    part = unit_id.split('-')[0]
    source = source_for(row, unit_id)
    section = (((row.get('_data') or {}).get('reading') or {}).get('section_' + part[-1]) or {})
    if (source.get('omitted_note') or section.get('omitted_note') or
            any(o['part'] == part for o in row.get('omissions', []))):
        raise ValueError('本套原卷省略了该阅读材料，请先补充并发布正文')
    if part == 'reading_a':
        paragraphs = [p['text'] for p in completed_paragraphs(unit, validated_choices(unit, answers or []))]
    else:
        paragraphs = [p.get('content', '') if isinstance(p, dict) else p for p in source.get('paragraphs', [])]
    text = '\n\n'.join(value for p in paragraphs if (value := plain_text(p)))
    if not text:
        raise ValueError('阅读正文为空，请先补充并发布正文')
    if re.search(r'__\d+__|_{2,}', text):
        raise ValueError('正文仍有未填空位，请先核对')
    if len(text) > 100000:
        raise ValueError('文章超过 EL 的 100000 字符限制，请先拆分正文')
    suffix = ' · 第 ' + str(int(unit_id.split('-')[1]) + 1) + ' 篇' if part == 'reading_c' else ''
    title = plain_text(source.get('passage_title') or source.get('title'))
    if re.fullmatch(r'(?:Section\s+[ABC](?:\s*[·:：—-].*)?|Passage\s+(?:One|Two|[12])|选词填空|段落匹配|长篇阅读|仔细阅读)', title, re.I):
        title = ''
    title = title or f"{row['title']} · {PART_NAMES[part]}{suffix}"
    if len(title) > 500:
        raise ValueError('文章标题超过 EL 的 500 字符限制')
    return {'title': title, 'originalText': text,
            'examTags': '["英语四级"]' if row['level'] == 'cet4' else '["英语六级"]'}


def body_hash(article):
    return sha256(article['originalText'].encode('utf-8')).hexdigest()
