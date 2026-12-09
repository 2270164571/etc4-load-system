from typing import Literal
from pydantic import BaseModel, Field, model_validator

Part = Literal['writing', 'listening', 'reading_a', 'reading_b', 'reading_c', 'translation']
PART_LABELS = {'writing': '作文', 'listening': '听力', 'reading_a': '选词填空',
               'reading_b': '段落匹配', 'reading_c': '仔细阅读', 'translation': '翻译'}


class Layout(BaseModel):
    paper: Literal['A4', 'A5', 'Letter'] = 'A4'
    orientation: Literal['portrait', 'landscape'] = 'portrait'
    margin_top: float = Field(default=2.0, ge=.5, le=6)
    margin_bottom: float = Field(default=2.0, ge=.5, le=6)
    margin_left: float = Field(default=2.0, ge=.5, le=6)
    margin_right: float = Field(default=2.0, ge=.5, le=6)
    space_before: float = Field(default=0, ge=0, le=36)
    space_after: float = Field(default=6, ge=0, le=36)
    line_spacing: float = Field(default=1.3, ge=1, le=2.5)
    font_size: float = Field(default=11, ge=8, le=20)
    font_western: Literal['Times New Roman', 'Arial', 'Calibri'] = 'Times New Roman'
    font_chinese: Literal['宋体', '微软雅黑', '黑体'] = '宋体'
    new_page_per_exam: bool = True
    new_page_per_part: bool = False

    @model_validator(mode='after')
    def printable_area(self):
        width, height = {'A4': (21,29.7), 'A5': (14.8,21), 'Letter': (21.59,27.94)}[self.paper]
        if self.orientation == 'landscape':
            width, height = height, width
        if width-self.margin_left-self.margin_right < 7 or height-self.margin_top-self.margin_bottom < 8:
            raise ValueError('页边距过大，请保留足够的正文区域')
        return self


class CompletionChoice(BaseModel):
    exam_id: str
    part: Part
    source_id: str
    source_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    accept_practice: bool = False


class ExportRequest(BaseModel):
    exam_ids: list[str] = Field(min_length=1, max_length=150)
    parts: list[Part] = Field(min_length=1)
    format: Literal['txt', 'docx', 'pdf', 'source_pdf'] = 'docx'
    mode: Literal['separate', 'merged'] = 'separate'
    allow_warnings: bool = False
    include_audio: bool = False
    include_answers: bool = False
    answer_mode: Literal['quick', 'detailed'] = 'detailed'
    completion_mode: Literal['original', 'fill'] = 'original'
    completion_choices: list[CompletionChoice] = Field(default_factory=list, max_length=600)
    layout: Layout = Field(default_factory=Layout)

    @model_validator(mode='after')
    def unique_selection(self):
        self.exam_ids = list(dict.fromkeys(self.exam_ids))
        self.parts = list(dict.fromkeys(self.parts))
        return self
