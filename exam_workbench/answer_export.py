"""Structured answer collection and Word/PDF/TXT export filtered by selected parts."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from . import word_generator as renderer

from .answer_materials import materials
from .exam_parts import ANSWER_UNIT_TO_PART, PART_LABELS, PART_TO_ANSWER_UNITS, answer_unit_label
from .word import paragraphs

_QUESTION_TYPE_LABELS = {
    'detail': '细节理解',
    'inference': '推理判断',
    'main_idea': '主旨大意',
    'attitude': '观点态度',
    'vocabulary': '词义猜测',
    'purpose': '写作目的',
}

_ERROR_TYPE_LABELS = {
    'not_supported': '无中生有',
    'contradicted': '与原文相悖',
    'overgeneralization': '过度概括',
    'wrong_viewpoint': '观点归属错误',
    'scope_mismatch': '范围不符',
    'causal_reversal': '因果倒置',
    'paraphrase_distortion': '曲解原意',
}

_BORDER_COLOR = 'E2E7DC'
_HEADER_BG = 'F4F7F1'
_CALLOUT_BG = 'F7F9F5'
_STEM_BG = 'F8FAF6'
_ACCENT_COLOR = '1F4D38'
_MUTED_RGB = (82, 103, 71)
_ACCENT_RGB = (31, 77, 56)
_TITLE_RGB = (27, 56, 41)

_PART_THEMES: dict[str, dict[str, Any]] = {
    'writing': {
        'kicker': 'WRITING',
        'accent': '9A5B13',
        'accent_rgb': (154, 91, 19),
        'bg': 'FDF5E9',
        'border': 'EBD2AD',
    },
    'listening': {
        'kicker': 'LISTENING',
        'accent': '14646C',
        'accent_rgb': (20, 100, 108),
        'bg': 'ECF6F7',
        'border': 'BFE0E3',
    },
    'reading_a': {
        'kicker': 'BANKED CLOZE',
        'accent': '1F5D38',
        'accent_rgb': (31, 93, 56),
        'bg': 'EDF5EF',
        'border': 'C4DECB',
    },
    'reading_b': {
        'kicker': 'MATCHING',
        'accent': '35528C',
        'accent_rgb': (53, 82, 140),
        'bg': 'EFF3FB',
        'border': 'C6D4EE',
    },
    'reading_c': {
        'kicker': 'READING',
        'accent': '2B5E50',
        'accent_rgb': (43, 94, 80),
        'bg': 'EDF5F3',
        'border': 'C2DDD6',
    },
    'translation': {
        'kicker': 'TRANSLATION',
        'accent': '6C3E75',
        'accent_rgb': (108, 62, 117),
        'bg': 'F6EFF8',
        'border': 'DCC6E1',
    },
}


def _part_theme(part: str) -> dict[str, Any]:
    return _PART_THEMES.get(part, {
        'kicker': part.upper(),
        'accent': _ACCENT_COLOR,
        'accent_rgb': _ACCENT_RGB,
        'bg': 'EEF4EF',
        'border': 'C9D8CD',
    })


def _unwrap_answer_result(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    inner = raw.get('result') if isinstance(raw.get('result'), dict) else raw
    if not isinstance(inner, dict) or not inner:
        return None
    if isinstance(inner.get('passages'), list) and inner['passages'] and not inner.get('answers'):
        first = inner['passages'][0]
        if isinstance(first, dict):
            return first
    return inner


def collect_exam_answers(catalogue, exam_id: str, parts: list[str]) -> list[dict[str, Any]]:
    """Collect effective structured answer units for an exam filtered strictly by selected parts.

    Never reads answer_pdf; only uses structured answer data (local overrides first, then official).
    """
    row = catalogue.get(exam_id)
    local_map = catalogue.repo.list_local_answers(exam_id)
    official_map = row.get('_official_answers') or {}
    try:
        mat_map = {m['id']: m for m in materials(row, media_store=catalogue.media)}
    except Exception:
        mat_map = {}

    listening_data = (row.get('_data') or {}).get('listening') or {}
    listening_questions = []
    for sec in listening_data.get('sections') or []:
        for grp in sec.get('groups') or []:
            for q in grp.get('questions') or []:
                if isinstance(q, dict) and q.get('number') is not None:
                    listening_questions.append({
                        'number': int(q['number']),
                        'text': q.get('text', ''),
                        'options': q.get('options', []),
                    })
    if listening_questions and 'listening' not in mat_map:
        mat_map['listening'] = {'id': 'listening', 'part': 'listening', 'paragraphs': [], 'questions': listening_questions}

    allowed_units: list[str] = []
    for part in parts:
        for uid in PART_TO_ANSWER_UNITS.get(part, []):
            if uid not in allowed_units:
                allowed_units.append(uid)
        if part == 'reading_c':
            for uid in sorted(set(local_map.keys()) | set(official_map.keys())):
                if uid.startswith('reading_c-') and uid not in allowed_units:
                    allowed_units.append(uid)

    units: list[dict[str, Any]] = []
    for uid in allowed_units:
        raw = local_map.get(uid) if uid in local_map else official_map.get(uid)
        result = _unwrap_answer_result(raw)
        if not result:
            continue
        part = ANSWER_UNIT_TO_PART.get(uid, uid.split('-')[0])
        units.append({
            'unit_id': uid,
            'part': part,
            'part_label': PART_LABELS.get(part, part),
            'title': answer_unit_label(uid),
            'result': deepcopy(result),
            'material': deepcopy(mat_map.get(uid)),
        })
    return units


# ============================================================================
# Word XML & Typography Helpers
# ============================================================================
def _set_cell_shading(cell, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), fill_hex)
    tcPr.append(shd)


def _set_cell_margins(cell, top: int = 70, bottom: int = 70, left: int = 110, right: int = 110) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement('w:tcMar')
    for side, val in (('top', top), ('bottom', bottom), ('left', left), ('right', right)):
        node = OxmlElement(f'w:{side}')
        node.set(qn('w:w'), str(val))
        node.set(qn('w:type'), 'dxa')
        tcMar.append(node)
    tcPr.append(tcMar)


def _set_table_borders(
    table,
    color: str = _BORDER_COLOR,
    inside_sz: str = '4',
    outer_sz: str = '6',
    *,
    inside_h: str = 'single',
    inside_v: str = 'single',
) -> None:
    tblPr = table._tbl.tblPr
    existing = tblPr.find(qn('w:tblBorders'))
    if existing is not None:
        tblPr.remove(existing)
    borders = OxmlElement('w:tblBorders')
    for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        el = OxmlElement(f'w:{edge}')
        if edge == 'insideH':
            el.set(qn('w:val'), inside_h)
            el.set(qn('w:sz'), '0' if inside_h == 'none' else inside_sz)
        elif edge == 'insideV':
            el.set(qn('w:val'), inside_v)
            el.set(qn('w:sz'), '0' if inside_v == 'none' else inside_sz)
        else:
            el.set(qn('w:val'), 'single')
            el.set(qn('w:sz'), outer_sz)
        el.set(qn('w:space'), '0')
        el.set(qn('w:color'), color)
        borders.append(el)
    tblPr.append(borders)


def _set_row_cant_split(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn('w:cantSplit')) is None:
        trPr.append(OxmlElement('w:cantSplit'))


def _set_row_header(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn('w:tblHeader')) is None:
        trPr.append(OxmlElement('w:tblHeader'))


def _set_paragraph_shading(paragraph, fill_hex: str, *, left_border_hex: str | None = None) -> None:
    pPr = paragraph._element.get_or_add_pPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), fill_hex)
    pPr.append(shd)
    if left_border_hex:
        pBdr = OxmlElement('w:pBdr')
        left = OxmlElement('w:left')
        left.set(qn('w:val'), 'single')
        left.set(qn('w:sz'), '18')
        left.set(qn('w:space'), '6')
        left.set(qn('w:color'), left_border_hex)
        pBdr.append(left)
        pPr.append(pBdr)


def _add_table_spacer(document: Document, spacers: set[Any] | None = None) -> None:
    p = document.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.0
    run = p.add_run('')
    run.font.size = Pt(2)
    if spacers is not None:
        spacers.add(p._p)


def _create_card_table(
    document: Document,
    available_width: int,
    *,
    rows: int = 1,
    cols: int = 1,
    col_widths: list[int] | None = None,
    border_color: str = _BORDER_COLOR,
    inside_h: str = 'dashed',
    inside_v: str = 'none',
    cant_split: bool = True,
):
    table = document.add_table(rows=rows, cols=cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    widths = col_widths or [available_width // cols] * cols
    renderer.set_table_col_widths(table, widths)
    _set_table_borders(table, color=border_color, inside_sz='4', outer_sz='6', inside_h=inside_h, inside_v=inside_v)
    for row in table.rows:
        if cant_split:
            _set_row_cant_split(row)
        for cell in row.cells:
            _set_cell_margins(cell, top=95, bottom=95, left=145, right=145)
    return table


def _add_callout(
    document: Document,
    entries: list[tuple[str, str]],
    available_width: int,
    *,
    bg_hex: str = _CALLOUT_BG,
    border_hex: str = _ACCENT_COLOR,
    accent_rgb: tuple[int, int, int] = _ACCENT_RGB,
    size: float = 10.0,
    spacers: set[Any] | None = None,
) -> None:
    """Render a left-accented callout box for summaries, reference translations, and quotes."""
    clean_entries = [(prefix, text) for prefix, text in entries if text and str(text).strip()]
    if not clean_entries:
        return
    table = document.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    renderer.set_table_col_widths(table, [available_width])
    cell = table.cell(0, 0)
    _set_cell_shading(cell, bg_hex)
    _set_cell_margins(cell, top=95, bottom=95, left=160, right=145)
    _set_row_cant_split(table.rows[0])

    tcPr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement('w:tcBorders')
    left = OxmlElement('w:left')
    left.set(qn('w:val'), 'single')
    left.set(qn('w:sz'), '20')
    left.set(qn('w:space'), '0')
    left.set(qn('w:color'), border_hex)
    borders.append(left)
    for edge in ('top', 'bottom', 'right'):
        el = OxmlElement(f'w:{edge}')
        el.set(qn('w:val'), 'single')
        el.set(qn('w:sz'), '4')
        el.set(qn('w:color'), _BORDER_COLOR)
        borders.append(el)
    tcPr.append(borders)

    for idx, (prefix, text) in enumerate(clean_entries):
        p = cell.paragraphs[0] if idx == 0 else cell.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        if prefix:
            renderer.add_run(p, prefix, size=size, bold=True, color=accent_rgb)
        renderer.add_run(p, str(text).strip(), size=size)
    _add_table_spacer(document, spacers)


def _add_doc_header(
    document: Document,
    exam_title: str,
    mode_label: str,
    detailed: bool,
    *,
    page_break_before: bool = False,
    fixed_paragraphs: set[Any] | None = None,
) -> None:
    kicker = document.add_paragraph()
    kicker.alignment = WD_ALIGN_PARAGRAPH.CENTER
    kicker.paragraph_format.page_break_before = page_break_before
    kicker.paragraph_format.keep_with_next = True
    kicker.paragraph_format.space_before = Pt(0)
    kicker.paragraph_format.space_after = Pt(2)
    renderer.add_run(
        kicker,
        'ANSWER KEY · DETAILED GUIDE' if detailed else 'ANSWER KEY · QUICK CHECK',
        size=8.5,
        bold=True,
        color=_MUTED_RGB,
    )

    heading = document.add_paragraph()
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    heading.paragraph_format.keep_with_next = True
    heading.paragraph_format.space_before = Pt(0)
    heading.paragraph_format.space_after = Pt(8)
    pPr = heading._element.get_or_add_pPr()
    pBdr = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '6')
    bottom.set(qn('w:space'), '6')
    bottom.set(qn('w:color'), 'DCE2D6')
    pBdr.append(bottom)
    pPr.append(pBdr)
    renderer.add_run(heading, f'{exam_title} · {mode_label}', size=15.5, bold=True, color=_TITLE_RGB)
    if fixed_paragraphs is not None:
        fixed_paragraphs.add(kicker._p)
        fixed_paragraphs.add(heading._p)


def _add_unit_header(
    document: Document,
    title: str,
    theme: dict[str, Any],
    mode_tag: str,
    *,
    fixed_paragraphs: set[Any] | None = None,
) -> None:
    kicker_p = document.add_paragraph()
    kicker_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    kicker_p.paragraph_format.keep_with_next = True
    kicker_p.paragraph_format.space_before = Pt(8)
    kicker_p.paragraph_format.space_after = Pt(2)
    renderer.add_run(kicker_p, theme['kicker'], size=8.5, bold=True, color=theme['accent_rgb'])

    title_p = document.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_p.paragraph_format.keep_with_next = True
    title_p.paragraph_format.space_before = Pt(0)
    title_p.paragraph_format.space_after = Pt(8)
    pPr = title_p._element.get_or_add_pPr()
    pBdr = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'dashed')
    bottom.set(qn('w:sz'), '6')
    bottom.set(qn('w:space'), '5')
    bottom.set(qn('w:color'), theme['border'])
    pBdr.append(bottom)
    pPr.append(pBdr)
    renderer.add_run(title_p, title, size=13.5, bold=True, color=theme['accent_rgb'])
    renderer.add_run(title_p, f'   [{mode_tag}]', size=9.5, bold=False, color=_MUTED_RGB)
    if fixed_paragraphs is not None:
        fixed_paragraphs.add(kicker_p._p)
        fixed_paragraphs.add(title_p._p)


def _add_card_title(cell, text: str, theme: dict[str, Any], *, first: bool = True) -> Any:
    p = cell.paragraphs[0] if first else cell.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.keep_with_next = True
    renderer.add_run(p, text, size=11.0, bold=True, color=theme['accent_rgb'])
    return p


def _add_cell_line(
    cell,
    text: str,
    *,
    first: bool = False,
    bold_prefix: str = '',
    size: float = 10.0,
    indent_cm: float = 0.0,
    muted: bool = False,
    accent_rgb: tuple[int, int, int] | None = None,
    keep_with_next: bool = False,
    shade_hex: str | None = None,
    left_border_hex: str | None = None,
) -> Any:
    p = cell.paragraphs[0] if first else cell.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.keep_with_next = keep_with_next
    if indent_cm:
        p.paragraph_format.left_indent = Cm(indent_cm)
    if shade_hex:
        _set_paragraph_shading(p, shade_hex, left_border_hex=left_border_hex)
    prefix_color = accent_rgb if accent_rgb else (_MUTED_RGB if muted else None)
    if bold_prefix:
        renderer.add_run(p, bold_prefix, size=size, bold=True, color=prefix_color)
    renderer.add_run(p, text, size=size, bold=False, color=_MUTED_RGB if muted else None)
    return p


def _format_choice(ans: dict[str, Any]) -> str:
    return str(ans.get('option_label') or ans.get('paragraph_label') or '—')


def _add_answer_grid_table(
    document: Document,
    answers: list[dict[str, Any]],
    available_width: int,
    theme: dict[str, Any],
    *,
    columns: int = 5,
    show_word: bool = False,
    spacers: set[Any] | None = None,
) -> None:
    """Render a compact multi-column answer key table (5 questions per row, 3 for banked cloze)."""
    valid = [a for a in answers if isinstance(a, dict)]
    if not valid:
        return
    rows_count = (len(valid) + columns - 1) // columns
    table = document.add_table(rows=rows_count, cols=columns)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    col_w = available_width // columns
    renderer.set_table_col_widths(table, [col_w] * columns)
    _set_table_borders(table, color=theme['border'], inside_sz='4', outer_sz='6')

    for r_idx in range(rows_count):
        row = table.rows[r_idx]
        _set_row_cant_split(row)
        for c_idx in range(columns):
            cell = row.cells[c_idx]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            _set_cell_margins(cell, top=65, bottom=65, left=85, right=85)
            idx = r_idx * columns + c_idx
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if show_word else WD_ALIGN_PARAGRAPH.CENTER
            if idx >= len(valid):
                _set_cell_shading(cell, 'FAFBFA')
                continue
            ans = valid[idx]
            _set_cell_shading(cell, theme['bg'])
            num = ans.get('number', '?')
            choice = _format_choice(ans)
            renderer.add_run(p, f'{num}. ', size=10, bold=False, color=_MUTED_RGB)
            renderer.add_run(p, choice, size=10.5, bold=True, color=theme['accent_rgb'])
            if show_word and ans.get('word'):
                renderer.add_run(p, f"  {ans['word']}", size=9.5, bold=False)
    _add_table_spacer(document, spacers)


def _add_bilingual_table(
    document: Document,
    title: str,
    rows: list[tuple[str, str, str]],
    left_header: str,
    right_header: str,
    available_width: int,
    theme: dict[str, Any],
    *,
    spacers: set[Any] | None = None,
) -> None:
    """Render a card-styled 2-column bilingual comparison table with repeating header."""
    if not rows:
        return
    table = document.add_table(rows=len(rows) + 2, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    half = available_width // 2
    renderer.set_table_col_widths(table, [half, available_width - half])
    _set_table_borders(table, color=_BORDER_COLOR, inside_sz='4', outer_sz='6', inside_h='dashed', inside_v='none')

    title_row = table.rows[0]
    _set_row_cant_split(title_row)
    _set_row_header(title_row)
    title_cell = title_row.cells[0].merge(title_row.cells[1])
    _set_cell_margins(title_cell, top=85, bottom=55, left=145, right=145)
    renderer.add_run(title_cell.paragraphs[0], title, size=11.0, bold=True, color=theme['accent_rgb'])

    hdr = table.rows[1]
    _set_row_cant_split(hdr)
    _set_row_header(hdr)
    for col_idx, col_title in enumerate((left_header, right_header)):
        cell = hdr.cells[col_idx]
        _set_cell_shading(cell, _HEADER_BG)
        _set_cell_margins(cell, top=55, bottom=55, left=145, right=145)
        renderer.add_run(cell.paragraphs[0], col_title, size=9.0, bold=True, color=_MUTED_RGB)

    for r_idx, (label, left_text, right_text) in enumerate(rows, start=2):
        row = table.rows[r_idx]
        _set_row_cant_split(row)
        for col_idx, text in enumerate((left_text, right_text)):
            cell = row.cells[col_idx]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            _set_cell_margins(cell, top=75, bottom=75, left=145, right=145)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            if col_idx == 0 and label:
                renderer.add_run(p, f'[{label}] ', size=9.0, bold=True, color=_MUTED_RGB)
            renderer.add_run(p, text or '—', size=9.5, bold=False, color=_MUTED_RGB if col_idx == 1 else None)
    _add_table_spacer(document, spacers)


def _add_word_bank_table(
    document: Document,
    word_bank: list[dict[str, Any]],
    available_width: int,
    theme: dict[str, Any],
    *,
    spacers: set[Any] | None = None,
) -> None:
    valid = [w for w in word_bank if isinstance(w, dict) and w.get('word')]
    if not valid:
        return
    cols = 3
    rows_count = (len(valid) + cols - 1) // cols
    table = document.add_table(rows=rows_count + 1, cols=cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    col_w = available_width // cols
    renderer.set_table_col_widths(table, [col_w] * cols)
    _set_table_borders(table, color=_BORDER_COLOR, inside_sz='4', outer_sz='6')

    hdr = table.rows[0]
    _set_row_cant_split(hdr)
    _set_row_header(hdr)
    hdr_cell = hdr.cells[0].merge(hdr.cells[2])
    _set_cell_shading(hdr_cell, _HEADER_BG)
    _set_cell_margins(hdr_cell, top=75, bottom=65, left=145, right=145)
    renderer.add_run(hdr_cell.paragraphs[0], f'词库释义总览（{len(valid)} 词）', size=11.0, bold=True, color=theme['accent_rgb'])

    for r_idx in range(rows_count):
        row = table.rows[r_idx + 1]
        _set_row_cant_split(row)
        for c_idx in range(cols):
            cell = row.cells[c_idx]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            _set_cell_margins(cell, top=60, bottom=60, left=90, right=90)
            _set_cell_shading(cell, 'FAFBF8')
            idx = r_idx * cols + c_idx
            p = cell.paragraphs[0]
            if idx >= len(valid):
                continue
            item = valid[idx]
            label = item.get('label', '')
            word = item.get('word', '')
            pos = item.get('part_of_speech', '')
            meaning = item.get('meaning_in_context_zh', '')
            renderer.add_run(p, f'{label}. {word}', size=9.5, bold=True, color=theme['accent_rgb'])
            if pos:
                renderer.add_run(p, f' ({pos})', size=9, color=_MUTED_RGB)
            if meaning:
                renderer.add_run(p, f'\n{meaning}', size=9)
    _add_table_spacer(document, spacers)


# ============================================================================
# Section Renderers (Quick & Detailed)
# ============================================================================
def _render_writing_docx(
    document: Document,
    res: dict[str, Any],
    available_width: int,
    theme: dict[str, Any],
    material: dict[str, Any] | None = None,
    *,
    detailed: bool,
    spacers: set[Any] | None = None,
) -> None:
    if detailed and material:
        prompt_en = '\n\n'.join(
            f"[{p['label']}] {p['text']}" if p.get('label') else p['text']
            for p in (material.get('paragraphs') or [])
            if p.get('text')
        )
        prompt_zh = ((res.get('task_analysis') or {}).get('prompt_translation_zh') or '').strip()
        if prompt_en or prompt_zh:
            _add_bilingual_table(
                document,
                '原题中英文对照',
                [('写作题目', prompt_en, prompt_zh)],
                '英文题目',
                '中文译文',
                available_width,
                theme,
                spacers=spacers,
            )

    ta = res.get('task_analysis') or {}
    if isinstance(ta, dict) and (
        ta.get('genre') or ta.get('prompt_translation_zh') or ta.get('required_points_zh')
        or ta.get('required_title_en') or ta.get('required_opening_en')
    ):
        card = _create_card_table(document, available_width, cant_split=True)
        cell = card.cell(0, 0)
        _add_card_title(cell, '审题要点', theme, first=True)
        if ta.get('genre'):
            _add_cell_line(cell, str(ta['genre']), bold_prefix='体裁：')
        if ta.get('prompt_translation_zh'):
            _add_cell_line(cell, str(ta['prompt_translation_zh']), bold_prefix='题意译文：')
        for pt in ta.get('required_points_zh') or []:
            _add_cell_line(cell, f'• {pt}', indent_cm=0.3)
        if ta.get('required_title_en'):
            _add_cell_line(cell, str(ta['required_title_en']), bold_prefix='指定标题：')
        if ta.get('required_opening_en'):
            _add_cell_line(cell, str(ta['required_opening_en']), bold_prefix='指定开头：')
        _add_table_spacer(document, spacers)

    if detailed:
        plan = res.get('writing_plan') or {}
        if isinstance(plan, dict) and (plan.get('central_view_zh') or plan.get('paragraph_outline')):
            card = _create_card_table(document, available_width, cant_split=True)
            cell = card.cell(0, 0)
            _add_card_title(cell, '行文构思', theme, first=True)
            if plan.get('central_view_zh'):
                _add_cell_line(cell, str(plan['central_view_zh']), bold_prefix='中心立意：')
            for idx, item in enumerate(plan.get('paragraph_outline') or [], start=1):
                if isinstance(item, dict):
                    purpose = item.get('purpose_zh') or ''
                    points = '；'.join(str(k) for k in (item.get('key_points_zh') or []) if k)
                    line = purpose if not points else (f'{purpose}（{points}）' if purpose else points)
                    if line:
                        _add_cell_line(cell, line, bold_prefix=f'第 {idx} 段：', indent_cm=0.3)
            _add_table_spacer(document, spacers)

    essay = res.get('sample_essay') or {}
    if isinstance(essay, dict) and (essay.get('paragraphs') or essay.get('title_en')):
        wc = f"（{essay['word_count']} 词）" if essay.get('word_count') else ''
        card = _create_card_table(document, available_width, cant_split=False)
        cell = card.cell(0, 0)
        _add_card_title(cell, f'参考范文{wc}', theme, first=True)
        if essay.get('title_en'):
            _add_cell_line(cell, str(essay['title_en']), bold_prefix='题目：', accent_rgb=theme['accent_rgb'])
        for para in essay.get('paragraphs') or []:
            if isinstance(para, dict):
                if para.get('text_en'):
                    _add_cell_line(cell, str(para['text_en']))
                if detailed and para.get('translation_zh'):
                    _add_cell_line(cell, str(para['translation_zh']), bold_prefix='译文：', indent_cm=0.3, muted=True, size=9.5)
        _add_table_spacer(document, spacers)

    if detailed:
        _render_sentence_analysis_docx(
            document, res.get('sentence_analysis') or [], available_width, theme, is_translation=False, spacers=spacers,
        )


def _render_translation_docx(
    document: Document,
    res: dict[str, Any],
    available_width: int,
    theme: dict[str, Any],
    material: dict[str, Any] | None = None,
    *,
    detailed: bool,
    spacers: set[Any] | None = None,
) -> None:
    refs = res.get('reference_translation') or []
    ref_texts = [str(r['text_en']).strip() for r in refs if isinstance(r, dict) and r.get('text_en')]
    if detailed and material and material.get('paragraphs'):
        bilingual_rows = []
        for idx, p in enumerate(material['paragraphs']):
            match = next(
                (r for r in refs if isinstance(r, dict) and r.get('paragraph_index') in (p.get('index'), idx)),
                refs[idx] if idx < len(refs) and isinstance(refs[idx], dict) else None,
            )
            bilingual_rows.append((
                p.get('label') or f'第 {idx + 1} 段',
                p.get('text', ''),
                str((match or {}).get('text_en') or '').strip(),
            ))
        _add_bilingual_table(
            document, '原题与参考译文对照', bilingual_rows, '中文原文', '参考译文', available_width, theme, spacers=spacers,
        )
    elif ref_texts:
        _add_callout(
            document,
            [('参考译文\n', '')] + [('', text) for text in ref_texts],
            available_width,
            bg_hex=theme['bg'],
            border_hex=theme['accent'],
            accent_rgb=theme['accent_rgb'],
            size=10.5,
            spacers=spacers,
        )

    if detailed:
        _render_sentence_analysis_docx(
            document, res.get('sentence_analysis') or [], available_width, theme, is_translation=True, spacers=spacers,
        )


def _render_sentence_analysis_docx(
    document: Document,
    sents: list[dict[str, Any]],
    available_width: int,
    theme: dict[str, Any],
    *,
    is_translation: bool,
    spacers: set[Any] | None = None,
) -> None:
    valid = [s for s in sents if isinstance(s, dict)]
    if not valid:
        return
    table = _create_card_table(
        document,
        available_width,
        rows=len(valid) + 1,
        cols=1,
        inside_h='dashed',
        inside_v='none',
        cant_split=True,
    )
    hdr_row = table.rows[0]
    _set_row_header(hdr_row)
    hdr_cell = hdr_row.cells[0]
    _set_cell_shading(hdr_cell, _HEADER_BG)
    _set_cell_margins(hdr_cell, top=75, bottom=65, left=145, right=145)
    _add_card_title(hdr_cell, f'逐句精讲（{len(valid)} 句）', theme, first=True)

    for idx, s in enumerate(valid, start=1):
        cell = table.rows[idx].cells[0]
        first = True
        if is_translation:
            if s.get('translation_zh'):
                _add_cell_line(cell, str(s['translation_zh']), first=first, bold_prefix=f'{idx}. 原句：', keep_with_next=True)
                first = False
            en_text = s.get('translation_en') or s.get('sentence_en')
            if en_text:
                _add_cell_line(cell, str(en_text), first=first, bold_prefix='译文：', indent_cm=0.35)
                first = False
        else:
            en_text = s.get('sentence_en') or s.get('translation_en')
            if en_text:
                _add_cell_line(cell, str(en_text), first=first, bold_prefix=f'{idx}. ', keep_with_next=True)
                first = False
            if s.get('translation_zh'):
                _add_cell_line(cell, str(s['translation_zh']), first=first, bold_prefix='译文：', indent_cm=0.35, muted=True, size=9.5)
                first = False

        for note in s.get('translation_notes') or []:
            if isinstance(note, dict) and note.get('source_expression_zh') and note.get('translation_en'):
                detail = f"{note['source_expression_zh']} → {note['translation_en']}"
                if note.get('explanation_zh'):
                    detail += f"（{note['explanation_zh']}）"
                _add_cell_line(cell, detail, first=first, bold_prefix='翻译要点：', indent_cm=0.35, size=9.5)
                first = False
        for note in s.get('grammar_notes') or []:
            if isinstance(note, dict) and note.get('point_zh'):
                detail = str(note['point_zh'])
                if note.get('explanation_zh'):
                    detail += f"：{note['explanation_zh']}"
                _add_cell_line(cell, detail, first=first, bold_prefix='语法：', indent_cm=0.35, size=9.5)
                first = False
        for expr in s.get('expression_notes') or []:
            if isinstance(expr, dict) and expr.get('expression_en'):
                detail = f"{expr['expression_en']}（{expr.get('meaning_zh', '')}）"
                if expr.get('usage_zh'):
                    detail += f" — {expr['usage_zh']}"
                _add_cell_line(cell, detail, first=first, bold_prefix='亮点表达：', indent_cm=0.35, size=9.5)
                first = False
    _add_table_spacer(document, spacers)


def _render_objective_docx(
    document: Document,
    part: str,
    res: dict[str, Any],
    available_width: int,
    theme: dict[str, Any],
    material: dict[str, Any] | None = None,
    *,
    detailed: bool,
    spacers: set[Any] | None = None,
) -> None:
    answers = [a for a in (res.get('answers') or []) if isinstance(a, dict)]
    if answers:
        _add_answer_grid_table(
            document,
            answers,
            available_width,
            theme,
            columns=3 if part == 'reading_a' else 5,
            show_word=(part == 'reading_a'),
            spacers=spacers,
        )

    if not detailed:
        return

    summary = (res.get('passage_summary_zh') or res.get('summary_zh') or '').strip()
    if summary:
        _add_callout(
            document,
            [('篇目大意：', summary)],
            available_width,
            bg_hex=theme['bg'],
            border_hex=theme['accent'],
            accent_rgb=theme['accent_rgb'],
            size=10,
            spacers=spacers,
        )

    if material and material.get('paragraphs'):
        analyses = res.get('paragraph_analysis') or []
        bilingual_rows = []
        for idx, p in enumerate(material['paragraphs']):
            match = next(
                (a for a in analyses if isinstance(a, dict) and (
                    a.get('paragraph_index') == p.get('index')
                    or (p.get('label') and a.get('label') == p.get('label'))
                )),
                analyses[idx] if idx < len(analyses) and isinstance(analyses[idx], dict) else None,
            )
            bilingual_rows.append((
                p.get('label') or f'第 {idx + 1} 段',
                p.get('text', ''),
                str((match or {}).get('translation_zh') or '').strip(),
            ))
        _add_bilingual_table(
            document, '原文中英文对照', bilingual_rows, '英文原文', '中文译文', available_width, theme, spacers=spacers,
        )

    question_map = {
        int(q['number']): q
        for q in ((material or {}).get('questions') or [])
        if isinstance(q, dict) and q.get('number') is not None
    }

    if part == 'reading_a' and res.get('word_bank_analysis'):
        _add_word_bank_table(document, res['word_bank_analysis'], available_width, theme, spacers=spacers)

    for ans in answers:
        num = ans.get('number', '?')
        q_mat = question_map.get(int(num)) if isinstance(num, int) or str(num).isdigit() else None
        choice = _format_choice(ans)
        word = f" · {ans['word']}" if ans.get('word') else ''
        q_type = _QUESTION_TYPE_LABELS.get(ans.get('question_type') or '', '')
        type_suffix = f'  [{q_type}]' if q_type else ''

        card = _create_card_table(document, available_width, cant_split=True)
        cell = card.cell(0, 0)
        _add_card_title(cell, f'第 {num} 题 · 答案：{choice}{word}{type_suffix}', theme, first=True)

        if q_mat and q_mat.get('text'):
            _add_cell_line(cell, str(q_mat['text']), bold_prefix='原题：', shade_hex=_STEM_BG)

        q_zh = ans.get('question_translation_zh') or ans.get('statement_translation_zh')
        if q_zh:
            _add_cell_line(cell, str(q_zh), bold_prefix='译文：', muted=True, shade_hex=_STEM_BG, size=9.5)

        if ans.get('word') and ans.get('meaning_in_context_zh'):
            _add_cell_line(cell, str(ans['meaning_in_context_zh']), bold_prefix='语境词义：')

        grammar = ans.get('grammar') or {}
        if isinstance(grammar, dict) and (grammar.get('required_part_of_speech') or grammar.get('reason_zh')):
            pos = ' · '.join(str(x) for x in (grammar.get('required_part_of_speech'), grammar.get('required_form')) if x)
            g_text = f'[{pos}] ' if pos else ''
            g_text += str(grammar.get('reason_zh') or '')
            if g_text.strip():
                _add_cell_line(cell, g_text.strip(), bold_prefix='语法线索：')

        explain = ans.get('explanation_zh') or ans.get('context_reason_zh')
        if explain:
            _add_cell_line(cell, str(explain), bold_prefix='解析：')

        for match in ans.get('paraphrase_matches') or []:
            if isinstance(match, dict) and match.get('statement_phrase') and match.get('paragraph_phrase'):
                line = f"{match['statement_phrase']} ↔ {match['paragraph_phrase']}"
                if match.get('meaning_zh'):
                    line += f"（{match['meaning_zh']}）"
                _add_cell_line(cell, line, bold_prefix='同义替换：', size=9.5)

        for ev in ans.get('evidence') or []:
            if isinstance(ev, dict) and ev.get('quote'):
                _add_cell_line(
                    cell,
                    str(ev['quote']),
                    bold_prefix='原文依据：',
                    size=9.5,
                    indent_cm=0.2,
                    accent_rgb=theme['accent_rgb'],
                    shade_hex=theme['bg'],
                    left_border_hex=theme['accent'],
                )
                if ev.get('translation_zh'):
                    _add_cell_line(
                        cell,
                        str(ev['translation_zh']),
                        size=9.0,
                        indent_cm=0.2,
                        muted=True,
                        shade_hex=theme['bg'],
                        left_border_hex=theme['accent'],
                    )

        options_analysis = ans.get('options_analysis') or []
        if options_analysis:
            q_opt_map = {
                str(o.get('label')): str(o.get('content') or '')
                for o in ((q_mat or {}).get('options') or [])
                if isinstance(o, dict)
            }
            for opt in options_analysis:
                if not isinstance(opt, dict):
                    continue
                lbl = opt.get('label', '?')
                err = _ERROR_TYPE_LABELS.get(opt.get('error_type') or '', '')
                tag = '✓ 正确' if opt.get('error_type') is None else (f'✗ {err}' if err else '✗ 干扰')
                parts_str = []
                if q_opt_map.get(str(lbl)):
                    parts_str.append(q_opt_map[str(lbl)])
                if opt.get('translation_zh'):
                    parts_str.append(str(opt['translation_zh']))
                if opt.get('reason_zh'):
                    parts_str.append(str(opt['reason_zh']))
                _add_cell_line(cell, ' — '.join(parts_str), bold_prefix=f'{lbl} ({tag})：', indent_cm=0.2, size=9.5)
        else:
            for dist in ans.get('distractors') or []:
                if isinstance(dist, dict) and dist.get('reason_zh'):
                    lbl = ' '.join(str(x) for x in (dist.get('option_label') or dist.get('paragraph_label'), dist.get('word')) if x)
                    prefix = f'易混项 {lbl}：' if lbl else '易混项：'
                    _add_cell_line(cell, str(dist['reason_zh']), bold_prefix=prefix, indent_cm=0.2, size=9.5)
        _add_table_spacer(document, spacers)


def _render_answer_unit_docx(
    document: Document,
    unit: dict[str, Any],
    available_width: int,
    *,
    answer_mode: str = 'detailed',
    fixed_paragraphs: set[Any] | None = None,
    spacers: set[Any] | None = None,
) -> None:
    part = unit['part']
    res = unit['result']
    material = unit.get('material')
    detailed = answer_mode != 'quick'
    theme = _part_theme(part)
    _add_unit_header(
        document,
        unit['title'],
        theme,
        '精讲' if detailed else '速查',
        fixed_paragraphs=fixed_paragraphs,
    )

    if part == 'writing':
        _render_writing_docx(document, res, available_width, theme, material, detailed=detailed, spacers=spacers)
    elif part == 'translation':
        _render_translation_docx(document, res, available_width, theme, material, detailed=detailed, spacers=spacers)
    else:
        _render_objective_docx(document, part, res, available_width, theme, material, detailed=detailed, spacers=spacers)


def build_answer_word(
    answer_items: list[tuple[str, list[dict[str, Any]]]],
    layout,
    path: Path,
    *,
    answer_mode: str = 'detailed',
) -> None:
    """Render structured answers into a styled Word document matching AnswerFullPreviewPane."""
    document = Document()
    zoom = document.settings.element.find(qn('w:zoom'))
    if zoom is not None:
        zoom.set(qn('w:percent'), '100')
    width, height = {'A4': (21, 29.7), 'A5': (14.8, 21), 'Letter': (21.59, 27.94)}[layout.paper]
    if layout.orientation == 'landscape':
        width, height = height, width
    section = document.sections[0]
    section.page_width, section.page_height = Cm(width), Cm(height)
    section.top_margin, section.bottom_margin = Cm(layout.margin_top), Cm(layout.margin_bottom)
    section.left_margin, section.right_margin = Cm(layout.margin_left), Cm(layout.margin_right)
    available_width = int(Cm(width - layout.margin_left - layout.margin_right))
    normal = document.styles['Normal']
    normal.font.name = layout.font_western
    normal.font.size = Pt(layout.font_size)
    normal.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), layout.font_chinese)

    detailed = answer_mode != 'quick'
    mode_label = '参考答案与精讲' if detailed else '参考答案速查'
    fixed_paragraphs: set[Any] = set()
    spacers: set[Any] = set()

    for index, (exam_title, units) in enumerate(answer_items):
        _add_doc_header(
            document,
            exam_title,
            mode_label,
            detailed,
            page_break_before=bool(index and layout.new_page_per_exam),
            fixed_paragraphs=fixed_paragraphs,
        )

        for u_idx, unit in enumerate(units):
            if layout.new_page_per_part and u_idx > 0:
                p = document.add_paragraph()
                p.paragraph_format.page_break_before = True
                fixed_paragraphs.add(p._p)
            _render_answer_unit_docx(
                document,
                unit,
                available_width,
                answer_mode=answer_mode,
                fixed_paragraphs=fixed_paragraphs,
                spacers=spacers,
            )

    table_paragraphs = {
        p._p
        for table in document.tables
        for row in table.rows
        for cell in row.cells
        for p in cell.paragraphs
    }
    for paragraph in paragraphs(document):
        fmt = paragraph.paragraph_format
        if paragraph._p in spacers:
            fmt.space_before = Pt(0)
            fmt.space_after = Pt(4)
            fmt.line_spacing = 1.0
            continue
        if paragraph._p in fixed_paragraphs:
            fmt.widow_control = True
        elif paragraph._p in table_paragraphs:
            fmt.space_before = Pt(2)
            fmt.space_after = Pt(2)
            fmt.line_spacing = 1.2
            fmt.widow_control = True
        else:
            fmt.space_before = Pt(layout.space_before)
            fmt.space_after = Pt(layout.space_after)
            fmt.line_spacing = layout.line_spacing
            fmt.widow_control = True
        for run in paragraph.runs:
            existing = run.font.size.pt if run.font.size else 11
            run.font.size = Pt(layout.font_size * (existing / 11))
            run.font.name = layout.font_western
            run._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'), layout.font_chinese)

    document.save(path)


def build_answer_text(
    answer_items: list[tuple[str, list[dict[str, Any]]]],
    *,
    answer_mode: str = 'detailed',
) -> str:
    """Render structured answers into clean plain text in quick or detailed mode."""
    detailed = answer_mode != 'quick'
    mode_label = '参考答案与精讲' if detailed else '参考答案速查'
    lines: list[str] = []
    for exam_title, units in answer_items:
        lines.append(f'=== {exam_title} · {mode_label} ===')
        lines.append('')
        for unit in units:
            lines.append(f'【{unit["title"]}】')
            part = unit['part']
            res = unit['result']
            if part == 'writing':
                ta = res.get('task_analysis') or {}
                if ta.get('genre'):
                    lines.append(f'体裁：{ta["genre"]}')
                if detailed and ta.get('prompt_translation_zh'):
                    lines.append(f'题意译文：{ta["prompt_translation_zh"]}')
                for pt in ta.get('required_points_zh') or []:
                    lines.append(f'- {pt}')
                essay = res.get('sample_essay') or {}
                if essay.get('title_en'):
                    lines.append(f'参考范文题目：{essay["title_en"]}')
                for para in essay.get('paragraphs') or []:
                    if isinstance(para, dict):
                        if para.get('text_en'):
                            lines.append(str(para['text_en']))
                        if detailed and para.get('translation_zh'):
                            lines.append(f'译文：{para["translation_zh"]}')
            elif part == 'translation':
                for r in res.get('reference_translation') or []:
                    if isinstance(r, dict) and r.get('text_en'):
                        lines.append(str(r['text_en']))
                if detailed:
                    for idx, s in enumerate(res.get('sentence_analysis') or [], start=1):
                        if isinstance(s, dict):
                            if s.get('translation_zh'):
                                lines.append(f'{idx}. 原句：{s["translation_zh"]}')
                            en_text = s.get('translation_en') or s.get('sentence_en')
                            if en_text:
                                lines.append(f'   译文：{en_text}')
            else:
                answers = [a for a in (res.get('answers') or []) if isinstance(a, dict)]
                if not detailed:
                    row_items = [
                        f"{a.get('number', '?')}.{_format_choice(a)}{' ' + a['word'] if a.get('word') else ''}"
                        for a in answers
                    ]
                    for i in range(0, len(row_items), 5):
                        lines.append('  '.join(row_items[i:i + 5]))
                else:
                    summary = (res.get('passage_summary_zh') or res.get('summary_zh') or '').strip()
                    if summary:
                        lines.append(f'篇目大意：{summary}')
                    for ans in answers:
                        choice = _format_choice(ans)
                        word = f" · {ans['word']}" if ans.get('word') else ''
                        lines.append(f'第 {ans.get("number", "?")} 题：{choice}{word}')
                        q_zh = ans.get('question_translation_zh') or ans.get('statement_translation_zh')
                        if q_zh:
                            lines.append(f'  题干译文：{q_zh}')
                        explain = ans.get('explanation_zh') or ans.get('context_reason_zh')
                        if explain:
                            lines.append(f'  解析：{explain}')
                        for ev in ans.get('evidence') or []:
                            if isinstance(ev, dict) and ev.get('quote'):
                                lines.append(f'  依据：{ev["quote"]}')
            lines.append('')
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'
