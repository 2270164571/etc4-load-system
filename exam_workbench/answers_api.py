from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Literal
from fastapi import HTTPException
from fastapi.responses import FileResponse, Response
import fitz
from pydantic import BaseModel, Field
from .answer_export import build_answer_word, collect_exam_answers
from .answers import AnswerService
from .llm_provider import default_llm_settings
from .pdf import convert_pdf
from .schemas import Layout


class SaveAnswerDocumentRequest(BaseModel):
    result: dict[str, Any]


class GenerationRequest(BaseModel):
    unit_id: str
    scope: Literal['unit', 'question', 'module', 'sentence'] = 'unit'
    question_id: str | None = None
    module: Literal['answers', 'options', 'material', 'word_bank', 'sentences', 'vocabulary', 'guide'] | None = None


class GenerationItem(BaseModel):
    id: str
    modules: list[Literal['answers', 'options', 'sentences', 'vocabulary']] = Field(min_length=1, max_length=4)


class GenerationSelection(BaseModel):
    unit_id: str
    full: bool = False
    modules: list[Literal['material', 'word_bank', 'guide']] = Field(default_factory=list, max_length=3)
    items: list[GenerationItem] = Field(default_factory=list, max_length=300)


class BatchGenerationRequest(BaseModel):
    selections: list[GenerationSelection] = Field(min_length=1, max_length=32)


class AnswerSettingsRequest(BaseModel):
    provider: Literal['ollama', 'compatible']
    base_url: str
    model: str
    timeout: int = Field(default=120, ge=15, le=600)
    api_key: str | None = None
    clear_key: bool = False


def install_answers(app, catalogue, data_dir=None, *, repo=None, config_store=None):
    service = AnswerService(catalogue, default_llm_settings, data_dir=data_dir, repo=repo, config_store=config_store)
    app.state.answers = service

    def call(function, *args):
        try:
            return function(*args)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.get('/api/answers/settings')
    def settings():
        return service.settings()

    @app.put('/api/answers/settings')
    def save_settings(request: AnswerSettingsRequest):
        return call(service.save_settings, request)

    @app.post('/api/answers/settings/test')
    def test_settings():
        return call(service.test_settings)

    @app.get('/api/exams/{key}/answers')
    def workspace(key: str):
        try:
            return service.workspace(key)
        except ValueError as error:
            raise HTTPException(404, str(error)) from error

    def _rendered_answer_pdf(key: str, mode: Literal['quick', 'detailed']) -> Path:
        try:
            row = catalogue.get(key)
        except ValueError as error:
            raise HTTPException(404, str(error)) from error
        all_parts = ['writing', 'listening', 'reading_a', 'reading_b', 'reading_c', 'translation']
        units = collect_exam_answers(catalogue, key, all_parts)
        if not units:
            raise HTTPException(404, '当前试卷暂无结构化答案数据')
        digest = sha256((json.dumps(units, ensure_ascii=False, sort_keys=True) + f'|{mode}').encode('utf-8')).hexdigest()[:16]
        cache_dir = service.runs_dir.parent / 'answer_pdf_cache'
        cache_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = cache_dir / f'{key}_{mode}_{digest}.pdf'
        if not pdf_path.is_file():
            tmp_docx = cache_dir / f'{key}_{mode}_{digest}_tmp.docx'
            try:
                build_answer_word([(row['title'], units)], Layout(), tmp_docx, answer_mode=mode)
                convert_pdf(tmp_docx, pdf_path)
            except ValueError as error:
                raise HTTPException(400, str(error)) from error
            except Exception as error:
                raise HTTPException(500, f'答案 PDF 渲染失败：{error}') from error
            finally:
                tmp_docx.unlink(missing_ok=True)
        return pdf_path

    @app.get('/api/exams/{key}/answers/pdf')
    def answer_pdf_file(key: str, mode: Literal['quick', 'detailed'] = 'detailed'):
        return FileResponse(_rendered_answer_pdf(key, mode), media_type='application/pdf', content_disposition_type='inline')

    @app.get('/api/exams/{key}/answers/pdf/info')
    def answer_pdf_info(key: str, mode: Literal['quick', 'detailed'] = 'detailed'):
        with fitz.open(_rendered_answer_pdf(key, mode)) as document:
            return {
                'pages': [
                    {'number': index + 1, 'width': page.rect.width, 'height': page.rect.height}
                    for index, page in enumerate(document)
                ]
            }

    @app.get('/api/exams/{key}/answers/pdf/pages/{number}')
    def answer_pdf_page(key: str, number: int, mode: Literal['quick', 'detailed'] = 'detailed'):
        with fitz.open(_rendered_answer_pdf(key, mode)) as document:
            if number < 1 or number > len(document):
                raise HTTPException(404, 'PDF 页码不存在')
            pixels = document[number - 1].get_pixmap(matrix=fitz.Matrix(3, 3), alpha=False)
            return Response(
                pixels.tobytes('png'),
                media_type='image/png',
                headers={'Cache-Control': 'private, max-age=3600'},
            )

    @app.put('/api/exams/{key}/answers/{unit_id}')
    def save_document(key: str, unit_id: str, request: SaveAnswerDocumentRequest):
        return call(service.save_manual_document, key, unit_id, request.result)

    @app.delete('/api/exams/{key}/answers/{unit_id}')
    def revert_document(key: str, unit_id: str):
        return call(service.revert_local_document, key, unit_id)

    @app.post('/api/exams/{key}/answer-runs', status_code=202)
    def generate(key: str, request: GenerationRequest):
        return call(service.submit, key, request)

    @app.post('/api/exams/{key}/answer-batches', status_code=202)
    def generate_batch(key: str, request: BatchGenerationRequest):
        return call(service.submit_batch, key, request)

    @app.get('/api/exams/{key}/answer-runs/{run_id}')
    def run(key: str, run_id: str):
        try:
            return service.read_run(key, run_id)
        except ValueError as error:
            raise HTTPException(404, str(error)) from error

    @app.post('/api/exams/{key}/answer-runs/{run_id}/cancel')
    def cancel(key: str, run_id: str):
        return call(service.cancel, key, run_id)

    return service
