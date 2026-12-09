"""Render selected parts with one validated layout, reusing established part renderers."""
from docx import Document
from docx.shared import Cm,Pt
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_ROW_HEIGHT_RULE
from . import word_generator as renderer


def paragraphs(document):
    yield from document.paragraphs
    for table in document.tables:
        seen=set()
        for row in table.rows:
            for cell in row.cells:
                if cell._tc in seen:
                    continue
                seen.add(cell._tc)
                yield from cell.paragraphs


def build_word(items,layout,path,*,media_store=None):
    document=Document()
    zoom=document.settings.element.find(qn('w:zoom'))
    if zoom is not None:zoom.set(qn('w:percent'),'100')
    width,height={'A4':(21,29.7),'A5':(14.8,21),'Letter':(21.59,27.94)}[layout.paper]
    if layout.orientation=='landscape':
        width,height=height,width
    section=document.sections[0]
    section.page_width,section.page_height=Cm(width),Cm(height)
    section.top_margin,section.bottom_margin=Cm(layout.margin_top),Cm(layout.margin_bottom)
    section.left_margin,section.right_margin=Cm(layout.margin_left),Cm(layout.margin_right)
    available=Cm(width-layout.margin_left-layout.margin_right)
    normal=document.styles['Normal']
    normal.font.name=layout.font_western
    normal.font.size=Pt(layout.font_size)
    normal.element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),layout.font_chinese)
    for index,(title,data) in enumerate(items):
        heading=document.add_paragraph()
        heading.alignment=WD_ALIGN_PARAGRAPH.CENTER
        heading.paragraph_format.page_break_before=bool(index and layout.new_page_per_exam)
        heading.paragraph_format.keep_with_next=True
        renderer.add_run(heading,title,size=16,bold=True)
        functions=(('writing',lambda d,p,w: renderer.render_writing(d,p,w,media_store=media_store)),
                   ('listening',renderer.render_listening),
                   ('reading',renderer.render_reading),('translation',renderer.render_translation))
        first_part=True
        for key,function in functions:
            if data.get(key):
                if layout.new_page_per_part and not first_part:
                    p=document.add_paragraph()
                    p.paragraph_format.page_break_before=True
                function(document,data[key],available)
                first_part=False
    for paragraph in paragraphs(document):
        fmt=paragraph.paragraph_format
        fmt.space_before=Pt(layout.space_before)
        fmt.space_after=Pt(layout.space_after)
        fmt.line_spacing=layout.line_spacing
        fmt.widow_control=True
        for run in paragraph.runs:
            existing=run.font.size.pt if run.font.size else 11
            run.font.size=Pt(layout.font_size*(existing/11))
            run.font.name=layout.font_western
            run._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),layout.font_chinese)
    # Fixed-height headers would clip when users enlarge fonts or paragraph spacing.
    for table in document.tables:
        for row in table.rows:
            row.height_rule=WD_ROW_HEIGHT_RULE.AT_LEAST
        if len(table.columns)==2:
            number_width=Cm(.55*max(1,layout.font_size/11))
            renderer.set_table_col_widths(table,[number_width,available-number_width])
            # Pagination belongs to each renderer: choice tables keep one
            # question together; the statement list may break between rows.
    document.save(path)
