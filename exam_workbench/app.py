"""FastAPI application factory for the refactored, open-source-ready CET Exam Workbench."""
from __future__ import annotations

from contextlib import asynccontextmanager
import os
from pathlib import Path
import threading

import fitz
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response

from .app_updater import AppUpdateService
from .catalogue import Catalogue
from .community_api import install_community_apis
from .community_patches import CommunityPatchConsumer
from .config import DATA_DIR, ROOT, ensure_data_dirs
from .content import iter_blocks
from .feedback_client import FeedbackClientService
from .figures import figure_path
from .frontend import FrontendFiles
from .jobs import JobManager
from .local_override import LocalOverrideService
from .media_store import MediaStore
from .pdf import capability
from .preview import layout_blocks
from .repository import OverlayRepository
from .schemas import PART_LABELS, ExportRequest
from .submission_client import SubmissionClientService
from .sync_service import SyncService
from .system_feedback_api import install_system_feedback_apis
from .system_feedback_client import SystemFeedbackClientService
from .telemetry import TelemetryService
from .transport import SyncConfigStore
from .version import APP_VERSION


def create_app(data_dir: Path | None = None, *, auto_bootstrap: bool = True):
    base_dir = (Path(data_dir) if data_dir is not None else DATA_DIR).resolve()
    paths = ensure_data_dirs(base_dir)

    repo = OverlayRepository(base_dir)
    media = MediaStore(base_dir)
    config_store = SyncConfigStore(paths['local_config'])
    telemetry = TelemetryService(paths['local_telemetry'], config_store)
    catalogue = Catalogue(repo, media)
    sync_service = SyncService(repo, config_store, media, catalogue, telemetry=telemetry)
    override_service = LocalOverrideService(repo, catalogue)
    patch_consumer = CommunityPatchConsumer(repo, catalogue, telemetry=telemetry, media_store=media, sync_service=sync_service)
    feedback_service = FeedbackClientService(repo, config_store)
    system_feedback_service = SystemFeedbackClientService(repo, config_store)
    submission_service = SubmissionClientService(repo, config_store, override_service, patch_consumer=patch_consumer, media_store=media)
    app_updater = AppUpdateService(base_dir, config_store)

    if auto_bootstrap:
        if config_store.get_sync_settings().get('mode') == 'remote_http':
            threading.Thread(
                target=sync_service.bootstrap_if_empty,
                name='wb-cold-bootstrap',
                daemon=True,
            ).start()
        else:
            sync_service.bootstrap_if_empty()

    def _on_export_complete(exam_ids, _job):
        for eid in exam_ids:
            telemetry.record_event('exam_export', exam_id=eid)

    jobs = JobManager(catalogue, exports_dir=paths['exports'], on_export_complete=_on_export_complete)

    @asynccontextmanager
    async def lifespan(app):
        yield
        app.state.speaklab.shutdown()
        app.state.el_imports.shutdown()
        app.state.answers.shutdown()
        jobs.shutdown()
        telemetry.shutdown()

    app = FastAPI(title='四六级试卷工作台', version=APP_VERSION, lifespan=lifespan)
    app.state.data_dir = base_dir
    app.state.repo = repo
    app.state.media = media
    app.state.config_store = config_store
    app.state.telemetry = telemetry
    app.state.catalogue = catalogue
    app.state.sync = sync_service
    app.state.local_override = override_service
    app.state.community_patches = patch_consumer
    app.state.feedback = feedback_service
    app.state.system_feedback = system_feedback_service
    app.state.submissions = submission_service
    app.state.app_updater = app_updater
    app.state.jobs = jobs

    from .audio import install_audio
    install_audio(app, catalogue, media=media)
    from .answers_api import install_answers
    install_answers(app, catalogue, data_dir=base_dir, repo=repo, config_store=config_store)
    from .practice_api import install_practice
    install_practice(app, catalogue, app.state.answers, data_dir=base_dir)
    from .el_api import install_el
    install_el(app, catalogue, app.state.answers, imports_dir=paths['el_imports'])
    from .speaklab import install_speaklab
    install_speaklab(app, data_dir=base_dir)
    from .tasks import TaskCenterService
    task_center = TaskCenterService(
        jobs=jobs,
        answers=app.state.answers,
        el_imports=app.state.el_imports,
        speaklab=app.state.speaklab,
        catalogue=catalogue,
    )
    app.state.task_center = task_center

    install_community_apis(
        app,
        catalogue=catalogue,
        media=media,
        config_store=config_store,
        sync_service=sync_service,
        override_service=override_service,
        patch_consumer=patch_consumer,
        feedback_service=feedback_service,
        submission_service=submission_service,
        telemetry_service=telemetry,
        app_updater=app_updater,
    )
    install_system_feedback_apis(app, system_feedback_service)

    @app.get('/api/health')
    def health():
        manifest = repo.get_official_manifest() or {}
        settings = config_store.get_sync_settings()
        return {
            'service': 'exam-workbench',
            'version': app_updater.get_status()['app_version'],
            'status': 'ready',
            'lightweight_mode': True,
            'official_release_id': manifest.get('release_id'),
            'official_exam_count': len(repo.list_official_exam_ids()),
            'sync_mode': settings.get('mode', 'local_dir'),
        }

    @app.get('/api/catalogue')
    def list_catalogue(level: str | None = None, years: list[int] = Query(default=[])):
        if level not in (None, 'cet4', 'cet6'):
            raise HTTPException(422, '试卷类型无效')
        all_rows = catalogue.list()
        return {
            'items': catalogue.list(level, years),
            'years': sorted({r['year'] for r in all_rows if not level or r['level'] == level}, reverse=True),
            'counts': {kind: sum(r['level'] == kind for r in all_rows) for kind in ('cet4', 'cet6')},
            'parts': PART_LABELS,
            'pdf': capability(),
            'sync': sync_service.get_status(),
        }

    @app.post('/api/catalogue/refresh')
    def refresh_catalogue():
        return {'count': catalogue.refresh()}

    def preview_result(key: str, request: ExportRequest, *, mode: str = 'effective'):
        row, selected = catalogue.preview(key, request, mode=mode)
        telemetry.record_event('exam_view', exam_id=key)
        return {
            'title': row['title'],
            'blocks': [{'kind': kind, 'text': text} for kind, text in iter_blocks(selected) if text.strip()],
            'layout_blocks': layout_blocks(selected, key),
            'parts': row['parts'],
            'omissions': row['omissions'],
            'provenance': selected['provenance'],
            'version_state': {
                'official_revision': row.get('official_revision', 0),
                'base_revision': row.get('base_revision', 0),
                'local_modified': row.get('local_modified', False),
                'local_source': row.get('local_source', 'official'),
                'applied_patch_id': row.get('applied_patch_id'),
                'modified_parts': row.get('modified_parts') or [],
                'sync_status': row.get('sync_status', 'up_to_date'),
                'conflict_parts': row.get('conflict_parts') or [],
            },
        }

    @app.get('/api/exams/{key}/preview')
    def preview(key: str, parts: list[str] = Query(default=[]), mode: str = Query(default='effective')):
        try:
            if any(part not in PART_LABELS for part in parts):
                raise ValueError('板块无效')
            if mode not in ('effective', 'official'):
                raise ValueError('预览模式无效')
            return preview_result(key, ExportRequest(exam_ids=[key], parts=parts or list(PART_LABELS)), mode=mode)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post('/api/exams/{key}/preview')
    def completed_preview(key: str, request: ExportRequest, mode: str = Query(default='effective')):
        try:
            if request.exam_ids != [key]:
                raise ValueError('预览请求只能包含当前这一套试卷')
            if mode not in ('effective', 'official'):
                raise ValueError('预览模式无效')
            return preview_result(key, request, mode=mode)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get('/api/exams/{key}/figures/{number}')
    def writing_figure(key: str, number: int):
        try:
            data = catalogue.get(key)['_data'] or {}
            figures = (data.get('writing') or {}).get('figures', [])
            if number < 0 or number >= len(figures):
                raise ValueError('试卷图表不存在')
            return FileResponse(figure_path(figures[number], media_store=media), media_type='image/png')
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get('/api/exams/{key}/source')
    def original_source(key: str):
        try:
            row = catalogue.get(key)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        resolved = media.resolve_media(key, 'exam_pdf', row.get('_assets'))
        if not resolved:
            raise HTTPException(404, '这套试卷尚未挂载原卷 PDF，可导入本地文件或前往投稿补充')
        path, _, meta = resolved
        return FileResponse(
            path,
            media_type='application/pdf',
            content_disposition_type='inline',
            filename=meta.get('original_filename') or path.name,
        )

    @app.post('/api/exports', status_code=202)
    def export(request: ExportRequest):
        if request.format == 'pdf' and not capability()['available']:
            raise HTTPException(422, '未找到 PDF 转换组件，请安装 Microsoft Word 或 LibreOffice')
        try:
            return jobs.export(request)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get('/api/jobs')
    def list_jobs():
        return jobs.list()

    @app.get('/api/tasks')
    def list_tasks():
        return task_center.list_tasks()

    @app.post('/api/tasks/{category}/{task_id}/cancel')
    def cancel_unified_task(category: str, task_id: str):
        try:
            return task_center.cancel_task(category, task_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post('/api/tasks/clear')
    def clear_unified_tasks(category: str | None = None, task_id: str | None = None):
        try:
            return task_center.clear_tasks(category=category, task_id=task_id)
        except ValueError as exc:
            raise HTTPException(409 if '仍在处理中' in str(exc) else 422, str(exc)) from exc

    @app.post('/api/jobs/clear')
    def clear_job_records():
        return jobs.clear_records()

    @app.post('/api/jobs/{key}/clear')
    def clear_job_record(key: str):
        try:
            jobs.get(key)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        try:
            return jobs.clear_records(key)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get('/api/jobs/{key}')
    def get_job(key: str):
        try:
            return jobs.get(key)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get('/api/jobs/{key}/download')
    def download(key: str):
        row = get_job(key)
        name = row.get('download_file')
        if not name:
            raise HTTPException(409, '文件尚未生成')
        return FileResponse(jobs.exports_dir / key / name, filename=name)

    @app.get('/api/jobs/{key}/preview')
    def preview_pdf(key: str):
        row = get_job(key)
        pdf = next((name for name in row['files'] if name.endswith('.pdf')), None)
        if not pdf:
            raise HTTPException(409, 'PDF 尚未生成')
        return FileResponse(jobs.exports_dir / key / pdf, media_type='application/pdf', content_disposition_type='inline')

    def preview_path(key: str):
        row = get_job(key)
        name = next((name for name in row['files'] if name.endswith('.pdf')), None)
        if not name:
            raise HTTPException(409, 'PDF 尚未生成')
        path = jobs.exports_dir / key / name
        if not path.is_file():
            raise HTTPException(404, 'PDF 文件不存在')
        return path

    @app.get('/api/jobs/{key}/preview/info')
    def preview_info(key: str):
        with fitz.open(preview_path(key)) as document:
            return {
                'pages': [
                    {'number': index + 1, 'width': page.rect.width, 'height': page.rect.height}
                    for index, page in enumerate(document)
                ]
            }

    @app.get('/api/jobs/{key}/preview/pages/{number}')
    def preview_page(key: str, number: int):
        with fitz.open(preview_path(key)) as document:
            if number < 1 or number > len(document):
                raise HTTPException(404, 'PDF 页码不存在')
            pixels = document[number - 1].get_pixmap(matrix=fitz.Matrix(3, 3), alpha=False)
            return Response(
                pixels.tobytes('png'),
                media_type='image/png',
                headers={'Cache-Control': 'private, max-age=3600'},
            )

    @app.api_route('/api/{rest:path}', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'])
    def api_not_found(rest: str):
        raise HTTPException(404, f'接口不存在：/api/{rest}')

    override_dist = os.environ.get('EXAM_WORKBENCH_FRONTEND_DIR', '').strip()
    dist = Path(override_dist) if override_dist and Path(override_dist).is_dir() else (ROOT / 'web/dist')
    if dist.exists():
        app.mount('/', FrontendFiles(directory=dist, html=True), name='web')
    return app
