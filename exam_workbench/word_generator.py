#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
CET4 真题 Word 文档生成器 v3 — 从 exam.json 生成格式化 .docx。

用法:
  python -m cet4_pdf2word_v3 word <exam.json>
  python -m cet4_pdf2word_v3 word <directory>
  python -m cet4_pdf2word_v3 word <path> -o output.docx
"""

import re
import json
import sys
from pathlib import Path

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE
from docx.oxml.ns import qn
from docx.oxml import OxmlElement


# ============================================================================
# 字体常量
# ============================================================================
DEFAULT_WESTERN_FONT = 'Times New Roman'
DEFAULT_EAST_ASIA_FONT = '宋体'


# ============================================================================
# 文本工具
# ============================================================================
def sanitize_text(text):
    """移除 XML 不兼容的控制字符。"""
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)


def strip_directions_prefix(text):
    """去掉 Directions 前缀，保留正文。"""
    if text.startswith('Directions:'):
        return text[len('Directions:'):].strip()
    if text.lower().startswith('directions:'):
        return text[len('directions:'):].strip()
    return text.strip()


# ============================================================================
# Run / Paragraph 样式工具
# ============================================================================
def apply_run_font(run, size=11, bold=False, italic=False, color=None, underline=False):
    """统一设置 Word run 的中英文字体和常用样式。"""
    run.bold = bold
    if italic:
        run.italic = True
    run.underline = underline
    run.font.size = Pt(size)
    run.font.name = DEFAULT_WESTERN_FONT
    run.element.rPr.rFonts.set(qn('w:eastAsia'), DEFAULT_EAST_ASIA_FONT)
    if color:
        run.font.color.rgb = RGBColor(*color)
    return run


def add_run(paragraph, text, size=11, bold=False, italic=False, color=None, underline=False):
    """添加文本并应用统一字体样式。"""
    return apply_run_font(
        paragraph.add_run(sanitize_text(text)),
        size=size, bold=bold, italic=italic, color=color, underline=underline,
    )


def set_outline_level(paragraph, level):
    """设置 Word 大纲级别，0 为一级标题。"""
    pPr = paragraph._element.get_or_add_pPr()
    outlineLvl = OxmlElement('w:outlineLvl')
    outlineLvl.set(qn('w:val'), str(level))
    pPr.append(outlineLvl)


def add_directions_paragraph(doc, directions):
    """添加统一格式的 Directions 段落。"""
    if not directions:
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_before = Pt(6)
    add_run(p, 'Directions:', bold=True)
    rest = strip_directions_prefix(directions)
    if rest:
        add_run(p, ' ' + rest)


def add_section_title(doc, title):
    """添加 Section 标题。"""
    if not title:
        return
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.keep_with_next = True
    add_run(p, title, size=12, bold=True, color=(0, 0, 0))


def add_plain_paragraph(
    doc,
    text,
    bold=False,
    size=11,
    space_before=None,
    space_after=None,
    first_line_indent=False,
):
    """添加普通段落，统一字体。"""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.keep_with_next = bool(bold)
    if space_before is not None:
        p.paragraph_format.space_before = Pt(space_before)
    if space_after is not None:
        p.paragraph_format.space_after = Pt(space_after)
    if first_line_indent:
        p.paragraph_format.first_line_indent = Cm(0.74)
    add_run(p, text, size=size, bold=bold)
    return p


def add_fill_blank_paragraph(doc, text):
    """添加带 __26__ 填空标记的段落，并将编号渲染为下划线。"""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.first_line_indent = Cm(0.74)
    # 兼容 __26__、<u>26</u>、<u>  __26__  </u> 等填空标记；
    # Word 中只保留带下划线的数字，不输出 HTML 标签。
    text = re.sub(r'<\s*u\s*>\s*__\s*(\d{1,2})\s*__\s*<\s*/\s*u\s*>', r'__\1__', text)
    text = re.sub(r'<\s*u\s*>\s*(\d{1,2})\s*<\s*/\s*u\s*>', r'__\1__', text)
    text = re.sub(r'</?\s*u\s*>', '', text)
    parts = re.split(r'__(\d{1,2})__', sanitize_text(text))
    for idx, part in enumerate(parts):
        if not part:
            continue
        if idx % 2 == 0:
            add_run(p, part)
        else:
            add_run(p, '  ' + part + '  ', underline=True)
    return p


# ============================================================================
# 表格工具
# ============================================================================
def set_table_col_widths(table, widths):
    """通过 tblGrid/gridCol + 单元格 width 设置列宽。"""
    tbl = table._tbl
    tblPr = tbl.tblPr if tbl.tblPr is not None else OxmlElement('w:tblPr')

    layout = tblPr.get_or_add_tblLayout()
    layout.set(qn('w:type'), 'fixed')

    tblGrid = tbl.find(qn('w:tblGrid'))
    if tblGrid is None:
        tblGrid = OxmlElement('w:tblGrid')
        tblPr.addnext(tblGrid)

    for gc in tblGrid.findall(qn('w:gridCol')):
        tblGrid.remove(gc)

    for width in widths:
        gc = OxmlElement('w:gridCol')
        gc.set(qn('w:w'), str(int(width / 635)))
        tblGrid.append(gc)

    for row in table.rows:
        for col_idx in range(min(len(widths), len(row.cells))):
            row.cells[col_idx].width = widths[col_idx]


def remove_table_borders(table):
    """移除表格所有框线。"""
    tbl = table._tbl
    tblPr = tbl.tblPr if tbl.tblPr is not None else OxmlElement('w:tblPr')
    borders = OxmlElement('w:tblBorders')
    for name in ['top', 'left', 'bottom', 'right', 'insideH', 'insideV']:
        border = OxmlElement(f'w:{name}')
        border.set(qn('w:val'), 'none')
        border.set(qn('w:sz'), '0')
        border.set(qn('w:space'), '0')
        border.set(qn('w:color'), 'auto')
        borders.append(border)

    existing = tblPr.find(qn('w:tblBorders'))
    if existing is not None:
        tblPr.remove(existing)
    tblPr.insert_element_before(borders, 'w:shd', 'w:tblLayout', 'w:tblCellMar',
                                'w:tblLook', 'w:tblCaption', 'w:tblDescription', 'w:tblPrChange')


def set_table_cell_margins(table, top=0, left=0, bottom=0, right=0):
    """设置表格单元格内边距，默认全部为 0。"""
    tbl = table._tbl
    tblPr = tbl.tblPr if tbl.tblPr is not None else OxmlElement('w:tblPr')
    cell_mar = OxmlElement('w:tblCellMar')

    for side, value in [('top', top), ('left', left), ('bottom', bottom), ('right', right)]:
        el = OxmlElement(f'w:{side}')
        el.set(qn('w:w'), str(value))
        el.set(qn('w:type'), 'dxa')
        cell_mar.append(el)

    existing = tblPr.find(qn('w:tblCellMar'))
    if existing is not None:
        tblPr.remove(existing)
    tblPr.insert_element_before(cell_mar, 'w:tblLook', 'w:tblCaption', 'w:tblDescription', 'w:tblPrChange')


def create_clean_table(doc, rows, cols, alignment=WD_TABLE_ALIGNMENT.LEFT):
    """创建无边框、零内边距表格。"""
    table = doc.add_table(rows=rows, cols=cols)
    table.alignment = alignment
    remove_table_borders(table)
    set_table_cell_margins(table)
    return table


def set_paragraph_spacing(paragraph, before=3, after=3):
    """设置表格内段落间距。"""
    paragraph.paragraph_format.space_before = Pt(before)
    paragraph.paragraph_format.space_after = Pt(after)


def add_part_header(doc, texts, available_width):
    """添加 Part 三列表头。"""
    table = create_clean_table(doc, rows=1, cols=3, alignment=WD_TABLE_ALIGNMENT.CENTER)
    table.rows[0].height = Cm(0.7)
    table.rows[0].height_rule = WD_ROW_HEIGHT_RULE.EXACTLY
    set_table_col_widths(table, [
        int(available_width * 0.25),
        int(available_width * 0.50),
        int(available_width * 0.25),
    ])

    for idx, text in enumerate(texts):
        cell = table.rows[0].cells[idx]
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.keep_with_next = True
        set_outline_level(p, 1)
        add_run(p, text, size=14, bold=True, color=(0, 0, 0))

    return table


# ============================================================================
# 选择题表格渲染（听力和阅读 Section C 共用）
# ============================================================================
def render_choice_table(doc, number, options, available_width, question_text=None):
    """
    渲染一道选择题：2列表格，左列题号（0.55cm 合并），右列选项。
    如有 question_text（题干），占右列首行。
    """
    num_opts = len(options)
    has_q = bool(question_text and question_text.strip())
    num_rows = max(num_opts + (1 if has_q else 0), 1)

    q_table = create_clean_table(doc, rows=num_rows, cols=2)

    num_w = Cm(0.55)
    opt_w = available_width - num_w

    # 序号列合并
    cell_num_top = q_table.rows[0].cells[0]
    if num_rows > 1:
        cell_num_bot = q_table.rows[num_rows - 1].cells[0]
        cell_num_top.merge(cell_num_bot)

    set_table_col_widths(q_table, [num_w, opt_w])

    # 题号
    p_num = cell_num_top.paragraphs[0]
    set_paragraph_spacing(p_num)
    add_run(p_num, f"{number}.")

    option_start_row = 0
    if has_q:
        p_question = q_table.rows[0].cells[1].paragraphs[0]
        set_paragraph_spacing(p_question)
        add_run(p_question, question_text)
        option_start_row = 1

    # 选项
    for opt_idx, opt in enumerate(options):
        row_idx = option_start_row + opt_idx
        if row_idx < num_rows:
            p_opt = q_table.rows[row_idx].cells[1].paragraphs[0]
            set_paragraph_spacing(p_opt)
            add_run(p_opt, f"{opt['label']}) {opt['content']}")

    # Keep one question together without joining it to the next table.
    from docx.text.paragraph import Paragraph
    for row_index, row_xml in enumerate(q_table._tbl.tr_lst):
        # Include hidden continuation cells of the vertically merged number
        # column. Word otherwise breaks the keep-next chain at those cells.
        for cell_xml in row_xml.tc_lst:
            for paragraph_xml in cell_xml.p_lst:
                paragraph = Paragraph(paragraph_xml, q_table)
                paragraph.paragraph_format.keep_together = True
                paragraph.paragraph_format.keep_with_next = row_index < num_rows - 1


# ============================================================================
# Part 渲染函数
# ============================================================================

def render_writing(doc, data, available_width, *, media_store=None):
    """渲染 Part I Writing。"""
    if not data:
        return
    add_part_header(doc, [data['part_prefix'], data['part_title'], data['time_info']], available_width)
    add_directions_paragraph(doc, data.get('directions'))
    if data.get('figures'):
        from exam_workbench.figures import figure_path
        for figure in data['figures']:
            paragraph=doc.add_paragraph()
            paragraph.alignment=WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.keep_together=True
            paragraph.add_run().add_picture(str(figure_path(figure, media_store=media_store)),width=available_width)


def render_translation(doc, data, available_width):
    """渲染 Part IV Translation。"""
    if not data:
        return
    add_part_header(doc, [data['part_prefix'], data['part_title'], data['time_info']], available_width)
    add_directions_paragraph(doc, data.get('directions'))
    for line in data.get('content', []):
        add_plain_paragraph(doc, line)


def render_listening(doc, data, available_width):
    """渲染 Part II Listening Comprehension。"""
    if not data:
        return

    add_part_header(doc, [data['part_prefix'], data['part_title'], data['time_info']], available_width)

    if data.get('availability_notice'):
        add_plain_paragraph(doc, data['availability_notice']['text'], size=10, bold=True)

    # omitted_note（如"本套听力与前2套相同"）
    if data.get('omitted_note'):
        add_plain_paragraph(doc, data['omitted_note'], size=10, bold=True)

    for sec_key in ['section_a', 'section_b', 'section_c']:
        sec = data.get(sec_key)
        if not sec:
            continue

        add_section_title(doc, sec['title'])
        add_directions_paragraph(doc, sec.get('directions'))

        for qg in sec.get('questions', []):
            # intro 行（加粗）
            if qg.get('intro'):
                add_plain_paragraph(doc, qg['intro'], bold=True, space_after=0)

            # 每道题
            for item in qg.get('items', []):
                render_choice_table(
                    doc, item['number'], item.get('options', []),
                    available_width, question_text=item.get('text'),
                )


def render_reading(doc, data, available_width):
    """渲染 Part III Reading Comprehension。"""
    if not data:
        return

    add_part_header(doc, [data['part_prefix'], data['part_title'], data['time_info']], available_width)

    # Section A（选词填空）
    sa = data.get('section_a')
    if sa:
        render_reading_section_a(doc, sa, available_width)

    # Section B（段落匹配）
    sb = data.get('section_b')
    if sb:
        render_reading_section_b(doc, sb, available_width)

    # Section C（仔细阅读）
    sc = data.get('section_c')
    if sc:
        render_reading_section_c(doc, sc, available_width)


def render_reading_section_a(doc, sa, available_width):
    """渲染 Reading Section A（选词填空）。"""
    add_section_title(doc, sa.get('title', 'Section A'))
    if sa.get('availability_notice'):
        add_plain_paragraph(doc, sa['availability_notice']['text'], size=10, bold=True)
    add_directions_paragraph(doc, sa.get('directions'))

    # 正文段落（带 __26__ 填空）
    last_paragraph = None
    for para in sa.get('paragraphs', []):
        last_paragraph = add_fill_blank_paragraph(doc, para)

    # 词库表格
    word_bank = sa.get('word_bank', [])
    if word_bank:
        if last_paragraph is not None:
            last_paragraph.paragraph_format.keep_with_next = True
        # 词库 A-O 固定三列，避免一行过密影响可读性。
        num_cols = 3
        num_rows = (len(word_bank) + num_cols - 1) // num_cols

        wb_table_width = int(available_width * 0.70)
        wb_table = create_clean_table(doc, rows=num_rows, cols=num_cols, alignment=WD_TABLE_ALIGNMENT.CENTER)
        col_w = wb_table_width // num_cols
        set_table_col_widths(wb_table, [col_w] * num_cols)

        for row_idx in range(num_rows):
            for col_idx in range(num_cols):
                word_idx = row_idx * num_cols + col_idx
                if word_idx < len(word_bank):
                    w = word_bank[word_idx]
                    p = wb_table.rows[row_idx].cells[col_idx].paragraphs[0]
                    set_paragraph_spacing(p)
                    add_run(p, f"{w['label']}) {w['content']}")

        # Word applies keep-next at row boundaries. Every cell in the last row
        # must end the chain, or the bank pulls the next section onto its page.
        for row_index, row in enumerate(wb_table.rows):
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.keep_together = True
                    paragraph.paragraph_format.keep_with_next = row_index < num_rows - 1


def render_reading_section_b(doc, sb, available_width):
    """渲染 Reading Section B（段落匹配）。"""
    add_section_title(doc, sb.get('title', 'Section B'))
    if sb.get('availability_notice'):
        add_plain_paragraph(doc, sb['availability_notice']['text'], size=10, bold=True)
    add_directions_paragraph(doc, sb.get('directions'))

    # 文章标题
    if sb.get('passage_title'):
        add_plain_paragraph(doc, sb['passage_title'], bold=True)

    # 段落 A)-J)
    for para in sb.get('paragraphs', []):
        if isinstance(para, dict):
            add_plain_paragraph(doc, f"[{para.get('label', '')}] {para.get('content', '')}")
        elif isinstance(para, str):
            add_plain_paragraph(doc, para)

    # 陈述 36-45
    statements = sb.get('statements', [])
    if statements:
        s_table = create_clean_table(doc, rows=len(statements), cols=2)
        num_w = Cm(0.55)
        content_w = available_width - num_w
        set_table_col_widths(s_table, [num_w, content_w])

        for row_idx, stmt in enumerate(statements):
            if isinstance(stmt, dict):
                num_text = f"{stmt.get('number', '')}."
                content_text = stmt.get('content', '')
            else:
                # fallback: "36. text..."
                parts = str(stmt).split('.', 1)
                num_text = parts[0] + '.' if len(parts) > 1 else str(stmt)
                content_text = parts[1].strip() if len(parts) > 1 else ''

            p_num = s_table.rows[row_idx].cells[0].paragraphs[0]
            set_paragraph_spacing(p_num)
            add_run(p_num, num_text)
            p_content = s_table.rows[row_idx].cells[1].paragraphs[0]
            set_paragraph_spacing(p_content)
            add_run(p_content, content_text)
            # Keep each numbered statement intact, while allowing page breaks
            # between statements instead of moving all ten as one large block.
            s_table.rows[row_idx]._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
            for paragraph in (p_num, p_content):
                paragraph.paragraph_format.keep_together = True
                paragraph.paragraph_format.keep_with_next = False


def render_reading_section_c(doc, sc, available_width):
    """渲染 Reading Section C（仔细阅读）。"""
    add_section_title(doc, sc.get('title', 'Section C'))
    if sc.get('availability_notice'):
        add_plain_paragraph(doc, sc['availability_notice']['text'], size=10, bold=True)
    add_directions_paragraph(doc, sc.get('directions'))

    for psg in sc.get('passages', []):
        # Passage 标签
        if psg.get('label'):
            add_plain_paragraph(doc, psg['label'], bold=True)

        # Questions intro
        if psg.get('intro'):
            add_plain_paragraph(doc, psg['intro'], bold=True, space_after=0)

        # 正文段落
        for para in psg.get('paragraphs', []):
            add_plain_paragraph(doc, para, space_before=0, space_after=0, first_line_indent=True)

        # 题目
        for item in psg.get('questions', []):
            render_choice_table(
                doc, item['number'], item.get('options', []),
                available_width, question_text=item.get('text'),
            )


# CLI batch helpers removed during user-client refactoring; web exports use word.build_word().
