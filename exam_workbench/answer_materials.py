"""Stable, source-bound material and question identities for the answer workspace."""
from copy import deepcopy
from hashlib import sha256
import json
import re

PART_NAMES = {'reading_a': '选词填空', 'reading_b': '段落匹配', 'reading_c': '仔细阅读',
              'translation': '翻译', 'writing': '作文'}


def fingerprint(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def chinese_sentences(paragraphs):
    result = []
    for index, text in enumerate(paragraphs):
        pieces = re.findall(r'[^。！？]+[。！？]?', text)
        for number, piece in enumerate(pieces):
            if piece.strip():
                result.append({'id': f'p{index}-s{number}', 'paragraph_index': index, 'text': piece.strip()})
    return result


def english_sentences(text):
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+(?=[A-Z“"])', text) if s.strip()]


def word_count(text):
    return len(re.findall(r"[A-Za-z]+(?:[-’'][A-Za-z]+)*", text))


def completed_paragraphs(unit, answers):
    """Fill verified word-bank choices in a copy, preserving unresolved blanks."""
    words = {option['label']: option['content'] for option in unit['source'].get('word_bank', [])}
    replacements = {str(answer['number']): words[answer['option_label']]
                    for answer in answers if answer.get('option_label') in words}
    return [{**paragraph, 'text': re.sub(r'__(\d+)__',
                lambda match: replacements.get(match[1], match[0]), paragraph['text'])}
            for paragraph in unit['paragraphs']]


def writing_limits(directions):
    lower = re.search(r'(?:at least|no fewer than)\s+(\d+)\s+words', directions, re.I)
    upper = re.search(r'(?:no more than|at most)\s+(\d+)\s+words', directions, re.I)
    title = re.search(r'(?:titled|entitled)\s+["“]([^"”]+)["”]', directions, re.I)
    opening = re.search(r'(?:begin|start)\s+(?:your essay\s+)?with[^"“]*["“]([^"”]+)["”]', directions, re.I)
    return {'min': int(lower[1]) if lower else None, 'max': int(upper[1]) if upper else None,
            'required_title_en': title[1] if title else None, 'required_opening_en': opening[1] if opening else None}


def _paragraphs(values):
    return [{'index': i, 'label': item.get('label', '') if isinstance(item, dict) else '',
             'text': item.get('content', '') if isinstance(item, dict) else item}
            for i, item in enumerate(values)]


def materials(row, media_store=None):
    data = row.get('_data') or {}
    units = []
    reading = data.get('reading') or {}
    for part in ('reading_a', 'reading_b'):
        source = deepcopy(reading.get('section_' + part[-1]) or {})
        paragraphs = _paragraphs(source.get('paragraphs', []))
        if part == 'reading_a':
            questions = []
            for number in source.get('blanks', []):
                marker = f'__{number}__'
                context = next((p['text'] for p in paragraphs if marker in p['text']), '')
                sentence = next((s for s in english_sentences(context) if marker in s), context)
                questions.append({'id': str(number), 'number': int(number), 'text': sentence,
                                  'options': source.get('word_bank', [])})
        else:
            questions = [{'id': str(q['number']), 'number': int(q['number']), 'text': q.get('content', ''),
                          'options': []} for q in source.get('statements', [])]
        units.append({'id': part, 'part': part, 'title': PART_NAMES[part], 'source': source,
                      'paragraphs': paragraphs, 'questions': questions})
    section = reading.get('section_c') or {}
    for index, source in enumerate(section.get('passages') or [{}]):
        source = deepcopy(source)
        units.append({'id': f'reading_c-{index}', 'part': 'reading_c', 'title': f'仔细阅读 · 第 {index+1} 篇',
                      'source': source, 'paragraphs': _paragraphs(source.get('paragraphs', [])),
                      'questions': [{'id': str(q['number']), 'number': int(q['number']), 'text': q.get('text', ''),
                                     'options': q.get('options', [])} for q in source.get('questions', [])]})
    source = deepcopy(data.get('translation') or {})
    paragraphs = source.get('content', [])
    sentences = chinese_sentences(paragraphs)
    units.append({'id': 'translation', 'part': 'translation', 'title': '翻译', 'source': source,
                  'paragraphs': _paragraphs(paragraphs),
                  'questions': [{'id': s['id'], 'number': i+1, 'text': s['text'], 'options': []}
                                for i, s in enumerate(sentences)], 'source_sentences': sentences})
    source = deepcopy(data.get('writing') or {})
    figures=[]
    for i, figure in enumerate(source.get('figures', [])):
        from .figures import figure_path
        try:
            image_hash=sha256(figure_path(figure, media_store=media_store).read_bytes()).hexdigest()
        except (ValueError, OSError):
            image_hash='missing'
        figures.append({'url': f'/api/exams/{row["id"]}/figures/{i}',
                        'description': figure.get('description', '作文图表'), 'sha256':image_hash})
    source['figures']=figures
    units.append({'id': 'writing', 'part': 'writing', 'title': '作文', 'source': source,
                  'paragraphs': _paragraphs([source.get('directions', '')]),
                  'questions': [{'id': 'task', 'number': 1, 'text': source.get('directions', ''), 'options': []}],
                  'word_limit': writing_limits(source.get('directions', ''))})
    for unit in units:
        omission = next((o for o in row.get('omissions', []) if o['part'] == unit['part']), None)
        provided = any(p['text'].strip() for p in unit['paragraphs']) and bool(unit['questions'])
        unit['available'] = bool(provided and not omission and not unit['source'].get('omitted_note'))
        if unit['part']=='writing' and any(f['sha256']=='missing' for f in unit['source']['figures']):
            unit['available']=False
        unit['unavailable_reason'] = ('本套原卷省略或未提供该板块，请先补充并发布正文。' if omission
                                      else '该材料缺少正文或题目，请先在数据管理中核对。') if not unit['available'] else ''
        unit['source_hash'] = fingerprint({'exam_id': row['id'], 'metadata': {k: row.get(k) for k in
                                                ('source_pdf', 'page_start', 'page_end', 'data_version')},
                                           'unit': unit})
    return units


def find_material(row, unit_id, media_store=None):
    unit = next((u for u in materials(row, media_store=media_store) if u['id'] == unit_id), None)
    if not unit:
        raise ValueError('答案材料不存在')
    return unit
