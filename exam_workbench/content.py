"""Select complete semantic sections before any format is rendered."""
from copy import deepcopy
from .schemas import PART_LABELS


def select_content(data, parts):
    result = {'source_pdf': data.get('source_pdf', '')}
    for part in ('writing', 'listening', 'translation'):
        result[part] = deepcopy(data.get(part)) if part in parts else None
    reading = data.get('reading') or {}
    selected = [p for p in PART_LABELS if p.startswith('reading_') and p in parts]
    result['reading'] = deepcopy(reading) if selected else None
    if selected:
        for suffix in 'abc':
            if f'reading_{suffix}' not in parts:
                result['reading'][f'section_{suffix}'] = None
    return result


def iter_blocks(data):
    """Yield semantic text blocks, shared by TXT and the on-screen preview."""
    writing = data.get('writing')
    if writing:
        yield 'heading', 'Part I · Writing'
        if writing.get('availability_notice'):
            yield 'notice', writing['availability_notice']['text']
        yield 'paragraph', writing.get('directions', '')
        for figure in writing.get('figures',[]):
            yield 'paragraph',figure.get('description','作文图表')+'（图像见原始 PDF 或 Word/PDF 导出）'
    listening = data.get('listening')
    if listening:
        yield 'heading', 'Part II · Listening Comprehension'
        if listening.get('availability_notice'):
            yield 'notice', listening['availability_notice']['text']
        if listening.get('omitted_note'):
            yield 'paragraph', listening['omitted_note']
        for key in ('section_a', 'section_b', 'section_c'):
            section = listening.get(key) or {}
            if not section:
                continue
            yield 'subheading', section.get('title', '')
            yield 'paragraph', section.get('directions', '')
            for group in section.get('questions', []):
                yield 'paragraph', group.get('intro', '')
                yield from question_blocks(group.get('items', []))
    reading = data.get('reading') or {}
    if reading:
        yield 'heading', 'Part III · Reading Comprehension'
        for suffix, label in (('a','选词填空'), ('b','段落匹配'), ('c','仔细阅读')):
            section = reading.get(f'section_{suffix}') or {}
            if not section:
                continue
            yield 'subheading', f'Section {suffix.upper()} · {label}'
            if section.get('availability_notice'):
                yield 'notice', section['availability_notice']['text']
            yield 'paragraph', section.get('directions', '')
            if suffix == 'a':
                for paragraph in section.get('paragraphs', []):
                    yield 'paragraph', paragraph
                for word in section.get('word_bank', []):
                    yield 'paragraph', f"{word['label']}) {word['content']}"
            elif suffix == 'b':
                if section.get('passage_title'):
                    yield 'subheading', section['passage_title']
                for paragraph in section.get('paragraphs', []):
                    yield 'paragraph', f"[{paragraph['label']}] {paragraph['content']}"
                for statement in section.get('statements', []):
                    yield 'paragraph', f"{statement['number']}. {statement['content']}"
            else:
                for passage in section.get('passages', []):
                    yield 'subheading', passage.get('label', '')
                    yield 'paragraph', passage.get('intro', '')
                    if passage.get('title'):
                        yield 'subheading', passage['title']
                    for paragraph in passage.get('paragraphs', []):
                        yield 'paragraph', paragraph
                    yield from question_blocks(passage.get('questions', []))
    translation = data.get('translation')
    if translation:
        yield 'heading', 'Part IV · Translation'
        if translation.get('availability_notice'):
            yield 'notice', translation['availability_notice']['text']
        yield 'paragraph', translation.get('directions', '')
        for paragraph in translation.get('content', []):
            yield 'paragraph', paragraph


def question_blocks(questions):
    for question in questions:
        yield 'question', f"{question['number']}. {question.get('text','')}".strip()
        for option in question.get('options', []):
            yield 'option', f"{option['label']}) {option['content']}"


def text_document(items):
    return '\n\n'.join(title+'\n\n'+'\n\n'.join(text for _,text in iter_blocks(data) if text.strip())
                        for title,data in items) + '\n'
