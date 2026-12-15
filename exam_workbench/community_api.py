"""REST API installation for sync, local overrides, community patches, feedback, submissions, media & telemetry."""
from __future__ import annotations

import html
import json
from typing import Any, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field

from .core.http_multipart import parse_multipart_or_raw as _parse_multipart_or_raw
from .community_patches import PatchOverwriteRequiredError
from .local_override import RevisionConflictError
from .media_store import MediaStore


class SyncPullRequest(BaseModel):
    exam_ids: list[str] | None = None
    include_exam_data: bool = True
    media_types: list[Literal['exam_pdf', 'answer_pdf', 'audio']] | None = None


class ConflictResolveRequest(BaseModel):
    action: Literal['use_official', 'keep_local', 'manual_merge']
    merged_parts: dict[str, Any] | None = None
    merged_answers: dict[str, Any] | None = None
    note: str = ''


class SaveOverrideRequest(BaseModel):
    parts_data: dict[str, Any]
    base_revision: int | None = None
    note: str = ''


class RevertOverrideRequest(BaseModel):
    parts: list[str] | None = None


class PreviewOverrideRequest(BaseModel):
    parts_data: dict[str, Any] | None = None


class CropRegionInput(BaseModel):
    page: int = Field(ge=1)
    bbox: list[float] = Field(min_length=4, max_length=4)


class ExtractOverrideRegionsRequest(BaseModel):
    part: str
    regions: list[CropRegionInput] = Field(min_length=1, max_length=20)
    strategy: Literal['rapidocr', 'pymupdf', 'auto', 'marker'] = 'rapidocr'


class ApplyPatchRequest(BaseModel):
    parts: list[str] | None = None
    confirm_overwrite: bool = False


class PublishPatchesRequest(BaseModel):
    exam_parts: list[str] = Field(default_factory=list)
    answer_parts: list[str] = Field(default_factory=list)
    note: str = ''
    contributor: str = ''
    also_submit: bool = False


class SubmitFeedbackRequest(BaseModel):
    exam_id: str
    category: str
    subtype_code: str
    details: dict[str, Any] = Field(default_factory=dict)
    screenshot_attachment_id: str | None = None
    reporter: str = ''


class SubmissionPrecheckRequest(BaseModel):
    submission_type: str
    scenario: str = 'supplement'
    filename: str
    size: int = Field(ge=0)
    sha256: str | None = None
    exam_id: str | None = None
    level: str | None = None
    year: int | None = None
    month: int | None = None
    set_number: int | None = None


class MediaImportPackRequest(BaseModel):
    folder_path: str = Field(min_length=1, max_length=1000)


class SyncSettingsRequest(BaseModel):
    mode: Literal['local_dir', 'local_http', 'remote_http'] | None = None
    releases_dir: str | None = None
    inbox_dir: str | None = None
    admin_base_url: str | None = None
    release_base_url: str | None = None
    inbox_api_url: str | None = None
    auto_check_on_startup: bool | None = None
    telemetry_enabled: bool | None = None
    timeout_seconds: int | None = Field(default=None, ge=3, le=120)


class RemoteAuthKeyRequest(BaseModel):
    access_key: str = ''
    clear: bool = False


class PdfModelsConfigRequest(BaseModel):
    mode: Literal['builtin', 'local', 'remote_api'] | None = None
    local_engine: Literal['mineru', 'marker'] | None = None
    python_executable: str | None = None
    base_url: str | None = None
    model: str | None = None
    timeout: int | None = None
    api_key: str | None = None
    clear_key: bool | None = None


class AppUpdateConfigRequest(BaseModel):
    update_base_url: str | None = None


class TelemetryEventRequest(BaseModel):
    type: Literal['heartbeat', 'exam_view', 'exam_export', 'check_update', 'patch_apply']
    exam_id: str | None = None
    patch_id: str | None = None
    meta: dict[str, Any] | None = None


def install_community_apis(
    app,
    *,
    catalogue,
    media: MediaStore,
    config_store,
    sync_service,
    override_service,
    patch_consumer,
    feedback_service,
    submission_service,
    telemetry_service,
    app_updater=None,
) -> None:
    router = APIRouter(prefix='/api')

    # ------------------------------------------------------------------
    # A. Exam PDF & Answer PDF pagination endpoints (for feedback box-capture & viewing)
    # ------------------------------------------------------------------
    def _resolve_pdf_or_404(key: str, media_type: str):
        try:
            row = catalogue.get(key)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        resolved = media.resolve_media(key, media_type, row.get('_assets'))
        if not resolved:
            label = '原卷 PDF' if media_type == 'exam_pdf' else '答案 PDF'
            raise HTTPException(404, f'这套试卷尚未挂载{label}，可导入本地文件或前往投稿补充')
        return resolved

    @router.get('/exams/{key}/source/info')
    def exam_source_info(key: str):
        path, layer, meta = _resolve_pdf_or_404(key, 'exam_pdf')
        return {**media.pdf_info(path), 'source_layer': layer, 'filename': meta.get('original_filename') or path.name}

    @router.get('/exams/{key}/source/pages/{number}')
    def exam_source_page(key: str, number: int):
        path, _, _ = _resolve_pdf_or_404(key, 'exam_pdf')
        try:
            png = media.pdf_page_png(path, number)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        return Response(png, media_type='image/png', headers={'Cache-Control': 'private, max-age=3600'})

    @router.get('/exams/{key}/answer-pdf')
    def exam_answer_pdf(key: str):
        path, _, meta = _resolve_pdf_or_404(key, 'answer_pdf')
        return FileResponse(
            path,
            media_type='application/pdf',
            content_disposition_type='inline',
            filename=meta.get('original_filename') or path.name,
        )

    @router.get('/exams/{key}/answer-pdf/info')
    def exam_answer_pdf_info(key: str):
        path, layer, meta = _resolve_pdf_or_404(key, 'answer_pdf')
        return {**media.pdf_info(path), 'source_layer': layer, 'filename': meta.get('original_filename') or path.name}

    @router.get('/exams/{key}/answer-pdf/pages/{number}')
    def exam_answer_pdf_page(key: str, number: int):
        path, _, _ = _resolve_pdf_or_404(key, 'answer_pdf')
        try:
            png = media.pdf_page_png(path, number)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        return Response(png, media_type='image/png', headers={'Cache-Control': 'private, max-age=3600'})

    # ------------------------------------------------------------------
    # B. Official version sync & conflict resolution
    # ------------------------------------------------------------------
    @router.get('/sync/status')
    def sync_status():
        return sync_service.get_status()

    @router.post('/sync/check')
    def sync_check():
        try:
            return sync_service.check_update(emit_telemetry=True)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get('/sync/check/{key}/diff')
    def sync_check_exam_diff(key: str):
        try:
            return sync_service.get_check_exam_diff(key)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post('/sync/pull')
    def sync_pull(body: SyncPullRequest | None = None):
        try:
            return sync_service.pull_update(
                exam_ids=body.exam_ids if body else None,
                include_exam_data=body.include_exam_data if body else True,
                media_types=list(body.media_types) if (body and body.media_types is not None) else None,
            )
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get('/sync/conflicts')
    def sync_conflicts():
        items = sync_service.list_conflicts()
        return {'count': len(items), 'items': items}

    @router.get('/sync/conflicts/{key}')
    def sync_conflict_detail(key: str):
        try:
            return sync_service.get_conflict_detail(key)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.post('/sync/conflicts/{key}/resolve')
    def sync_conflict_resolve(key: str, body: ConflictResolveRequest):
        try:
            return sync_service.resolve_conflict(
                key,
                action=body.action,
                merged_parts=body.merged_parts,
                merged_answers=body.merged_answers,
                note=body.note,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    # ------------------------------------------------------------------
    # C. User local lightweight override & desensitized patch export
    # ------------------------------------------------------------------
    @router.get('/exams/{key}/local-override')
    def get_local_override(key: str):
        try:
            return override_service.get_workspace(key)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.get('/exams/{key}/patch-preview')
    def get_patch_publish_preview(key: str):
        try:
            return submission_service.get_patch_publish_preview(key)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.post('/exams/{key}/publish-patches', status_code=201)
    def publish_exam_patches(key: str, body: PublishPatchesRequest):
        try:
            return submission_service.publish_patches(
                key,
                exam_parts=body.exam_parts,
                answer_parts=body.answer_parts,
                note=body.note,
                contributor=body.contributor,
                also_submit=body.also_submit,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.put('/exams/{key}/local-override')
    def save_local_override(key: str, body: SaveOverrideRequest):
        try:
            return override_service.save_override(
                key,
                parts_data=body.parts_data,
                base_revision=body.base_revision,
                note=body.note,
            )
        except RevisionConflictError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post('/exams/{key}/local-override/revert')
    def revert_local_override(key: str, body: RevertOverrideRequest | None = None):
        try:
            return override_service.revert_override(key, parts=body.parts if body else None)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post('/exams/{key}/local-override/preview')
    def preview_local_override(key: str, body: PreviewOverrideRequest | None = None):
        try:
            return override_service.preview_draft(key, parts_data=body.parts_data if body else None)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post('/exams/{key}/local-override/extract-regions')
    def extract_override_regions(key: str, body: ExtractOverrideRegionsRequest):
        try:
            return override_service.extract_regions(
                key,
                part=body.part,
                regions=[r.model_dump() for r in body.regions],
                strategy=body.strategy,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get('/exams/{key}/local-override/export-patch')
    def export_local_patch(key: str):
        try:
            _, raw, filename = override_service.build_desensitized_patch(key)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        return Response(
            raw,
            media_type='application/json; charset=utf-8',
            headers={'Content-Disposition': f'attachment; filename="{filename}"'},
        )

    @router.post('/local-override/import-patch/preview')
    async def preview_import_local_patch(request: Request):
        try:
            fields, files = await _parse_multipart_or_raw(request)
            if 'file' in files:
                filename, content = files['file']
            else:
                filename = fields.get('filename') or 'import.exam.json'
                content = (fields.get('content') or '').encode('utf-8')
            return override_service.preview_import_patch(filename, content)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post('/local-override/import-patch')
    async def import_local_patch(request: Request):
        try:
            fields, files = await _parse_multipart_or_raw(request)
            if 'file' in files:
                filename, content = files['file']
            else:
                filename = fields.get('filename') or 'import.exam.json'
                content = (fields.get('content') or '').encode('utf-8')
            raw_parts = fields.get('parts')
            parts = json.loads(raw_parts) if raw_parts else None
            confirm_overwrite = str(fields.get('confirm_overwrite', '')).lower() in ('1', 'true', 'yes', 'on')
            return override_service.import_desensitized_patch(
                filename,
                content,
                parts=parts,
                confirm_overwrite=confirm_overwrite,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    # ------------------------------------------------------------------
    # D. Standardized Feedback & Upvote
    # ------------------------------------------------------------------
    @router.get('/feedback/taxonomy')
    def feedback_taxonomy():
        return feedback_service.get_taxonomy()

    @router.get('/feedback/similar')
    def feedback_similar(exam_id: str = Query(...), category: str = Query(...), part_key: str | None = Query(default=None)):
        items = feedback_service.find_similar(exam_id, category, part_key=part_key)
        return {'count': len(items), 'items': items}

    @router.post('/feedback/screenshots', status_code=201)
    async def upload_feedback_screenshot(request: Request):
        try:
            fields, files = await _parse_multipart_or_raw(request)
            if 'file' not in files:
                raise ValueError('请上传截图文件')
            filename, content = files['file']
            return feedback_service.save_screenshot(fields.get('filename') or filename or 'screenshot.png', content)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get('/feedback/screenshots/{attachment_id}')
    def get_feedback_screenshot(attachment_id: str):
        try:
            path = feedback_service.resolve_screenshot_path(attachment_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        return FileResponse(path)

    @router.post('/feedback', status_code=201)
    def submit_feedback(body: SubmitFeedbackRequest):
        try:
            return feedback_service.submit_feedback(
                exam_id=body.exam_id,
                category=body.category,
                subtype_code=body.subtype_code,
                details=body.details,
                screenshot_attachment_id=body.screenshot_attachment_id,
                reporter=body.reporter,
            )
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post('/feedback/{ticket_id}/upvote')
    def upvote_feedback(ticket_id: str):
        try:
            return feedback_service.upvote(ticket_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get('/feedback/mine')
    def list_my_feedback():
        items = feedback_service.list_mine()
        return {'count': len(items), 'items': items}

    @router.post('/feedback/sync')
    def sync_my_feedback():
        try:
            return feedback_service.sync_from_official()
        except Exception as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post('/feedback/{ticket_id}/withdraw')
    def withdraw_feedback(ticket_id: str):
        try:
            return feedback_service.withdraw_feedback(ticket_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    # ------------------------------------------------------------------
    # E. Standardized Submissions
    # ------------------------------------------------------------------
    @router.get('/submissions/taxonomy')
    def submissions_taxonomy():
        return submission_service.get_taxonomy()

    @router.post('/submissions/precheck')
    def precheck_submission(body: SubmissionPrecheckRequest):
        return submission_service.precheck(
            submission_type=body.submission_type,
            scenario=body.scenario,
            filename=body.filename,
            size=body.size,
            sha256=body.sha256,
            exam_id=body.exam_id,
            level=body.level,
            year=body.year,
            month=body.month,
            set_number=body.set_number,
        )

    @router.post('/submissions', status_code=201)
    async def create_submission(request: Request):
        try:
            fields, files = await _parse_multipart_or_raw(request)
            submission_type = fields.get('submission_type', '').strip()
            scenario = fields.get('scenario', 'supplement').strip() or 'supplement'
            exam_id = fields.get('exam_id') or None
            level = fields.get('level') or None
            year = int(fields['year']) if fields.get('year') else None
            month = int(fields['month']) if fields.get('month') else None
            set_number = int(fields['set_number']) if fields.get('set_number') else None
            use_local_source = str(fields.get('use_local_source', '')).lower() in ('1', 'true', 'yes', 'on')
            note = fields.get('note', '')
            contributor = fields.get('contributor', '')
            filename, content = files['file'] if 'file' in files else (None, None)
            return submission_service.submit(
                submission_type=submission_type,
                scenario=scenario,
                exam_id=exam_id,
                level=level,
                year=year,
                month=month,
                set_number=set_number,
                filename=filename,
                content=content,
                use_local_source=use_local_source,
                note=note,
                contributor=contributor,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get('/submissions/mine')
    def list_my_submissions():
        items = submission_service.list_mine()
        return {'count': len(items), 'items': items}

    @router.post('/submissions/sync')
    def sync_my_submissions():
        try:
            return submission_service.sync_from_official()
        except Exception as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.post('/submissions/{submission_id}/withdraw')
    def withdraw_submission(submission_id: str):
        try:
            return submission_service.withdraw_submission(submission_id)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    # ------------------------------------------------------------------
    # F. Community Unreviewed Patches Consumer
    # ------------------------------------------------------------------
    @router.get('/community-patches')
    def list_community_patches(
        exam_id: str | None = Query(default=None),
        status: str | None = Query(default=None),
        patch_kind: str | None = Query(default=None),
        q: str | None = Query(default=None),
    ):
        return patch_consumer.list_patches(exam_id=exam_id, status=status, patch_kind=patch_kind, q=q)

    @router.post('/community-patches/refresh')
    def refresh_community_patches():
        try:
            return patch_consumer.refresh_from_upstream()
        except Exception as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get('/community-patches/mine')
    def list_my_community_patches():
        items = patch_consumer.list_my_patches()
        return {'count': len(items), 'items': items}

    @router.post('/community-patches/{patch_id}/withdraw')
    def withdraw_my_community_patch(patch_id: str):
        try:
            return patch_consumer.withdraw_my_patch(patch_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get('/community-patches/{patch_id}')
    def get_community_patch(patch_id: str):
        try:
            return patch_consumer.get_patch_detail(patch_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.post('/community-patches/{patch_id}/apply')
    def apply_community_patch(patch_id: str, body: ApplyPatchRequest | None = None):
        try:
            return patch_consumer.apply_patch(
                patch_id,
                parts=body.parts if body else None,
                confirm_overwrite=bool(body.confirm_overwrite) if body else False,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except PatchOverwriteRequiredError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post('/community-patches/{patch_id}/revert')
    def revert_community_patch(patch_id: str):
        try:
            return patch_consumer.revert_patch(patch_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    # ------------------------------------------------------------------
    # G. Local Media Management, Sync Settings & Anonymous Telemetry
    # ------------------------------------------------------------------
    @router.get('/media/summary')
    def media_summary():
        exam_ids = [row['id'] for row in catalogue.list()]
        return media.summary(exam_ids)

    @router.post('/media/exams/{key}', status_code=201)
    async def upload_local_exam_media(key: str, request: Request):
        try:
            fields, files = await _parse_multipart_or_raw(request)
            media_type = fields.get('media_type', '').strip()
            if media_type not in ('exam_pdf', 'answer_pdf', 'audio'):
                raise ValueError(f'不支持的媒体类型：{media_type}')
            if 'file' not in files:
                raise ValueError('请上传媒体文件')
            filename, content = files['file']
            saved = media.import_local_media(key, media_type, fields.get('filename') or filename or f'{key}.bin', content)
            catalogue.refresh()
            return saved
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.delete('/media/exams/{key}/{media_type}')
    def delete_local_exam_media(key: str, media_type: Literal['exam_pdf', 'answer_pdf', 'audio']):
        try:
            deleted = media.delete_local_media(key, media_type)
            catalogue.refresh()
            return {'deleted': deleted, 'exam_id': key, 'media_type': media_type}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post('/media/import-pack')
    def import_media_pack(body: MediaImportPackRequest):
        try:
            return media.import_media_pack(body.folder_path)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get('/settings/sync')
    def get_sync_settings():
        return {
            **config_store.get_sync_settings(),
            'client_id': config_store.get_client_id(),
            'local_sync_available': config_store.is_local_sync_available(),
        }

    @router.put('/settings/sync')
    def update_sync_settings(body: SyncSettingsRequest):
        if body.mode in ('local_dir', 'local_http') and not config_store.is_local_sync_available():
            raise HTTPException(403, '当前环境未检测到本地管理端，仅支持云端开源分发模式（remote_http）。')
        try:
            saved = config_store.save_sync_settings(body.model_dump(exclude_none=True))
            return {
                **saved,
                'client_id': config_store.get_client_id(),
                'local_sync_available': config_store.is_local_sync_available(),
            }
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post('/settings/sync/test')
    def test_sync_settings():
        return sync_service.get_transport().test_connection()

    @router.get('/settings/pdf-models')
    def get_pdf_models():
        from .pdf_models import get_pdf_models_status
        return get_pdf_models_status(config_store)

    @router.put('/settings/pdf-models')
    def update_pdf_models(body: PdfModelsConfigRequest):
        from .pdf_models import get_pdf_models_status, write_pdf_models_config
        try:
            write_pdf_models_config(config_store, body.model_dump(exclude_none=True))
            return get_pdf_models_status(config_store)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post('/settings/pdf-models/detect')
    def detect_pdf_models():
        from .pdf_models import get_pdf_models_status
        return get_pdf_models_status(config_store)

    @router.post('/settings/pdf-models/test')
    def test_pdf_models():
        from .pdf_models import test_pdf_model_api
        return test_pdf_model_api(config_store)

    @router.get('/app-update/status')
    def get_app_update_status():
        if app_updater is None:
            raise HTTPException(503, '软件更新服务未启用')
        return app_updater.get_status()

    @router.put('/app-update/config')
    def save_app_update_config(body: AppUpdateConfigRequest):
        if app_updater is None:
            raise HTTPException(503, '软件更新服务未启用')
        try:
            return app_updater.save_config(body.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.post('/app-update/check')
    def check_app_update():
        if app_updater is None:
            raise HTTPException(503, '软件更新服务未启用')
        try:
            return app_updater.check_update()
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc

    @router.post('/app-update/apply')
    def apply_app_update():
        if app_updater is None:
            raise HTTPException(503, '软件更新服务未启用')
        try:
            return app_updater.apply_incremental_update()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc

    @router.post('/app-update/rollback')
    def rollback_app_update():
        if app_updater is None:
            raise HTTPException(503, '软件更新服务未启用')
        return app_updater.rollback_update()

    @router.get('/settings/sync/auth/status')
    def get_remote_auth_status(verify: bool = Query(default=False)):
        settings = config_store.get_sync_settings()
        info = config_store.get_remote_auth_info()
        result: dict[str, Any] = {
            **info,
            'mode': settings.get('mode'),
            'remote_configured': bool(settings.get('release_base_url')),
            'verified': None,
        }
        if verify and settings.get('mode') == 'remote_http' and settings.get('release_base_url'):
            transport = sync_service.get_transport()
            if hasattr(transport, 'verify_access_key'):
                v = transport.verify_access_key()
                result['verified'] = v
                if v.get('ok') and info.get('has_access_key'):
                    updated = config_store.set_remote_access_key(
                        config_store.get_remote_access_key(),
                        github_login=v.get('github_login') or info.get('github_login') or '',
                        expires_at=int(v.get('expires_at') or info.get('expires_at') or 0),
                        key_type=str(v.get('key_type') or info.get('key_type') or ''),
                        permanent=bool(v.get('permanent')),
                    )
                    result.update(updated)
        return result

    @router.post('/settings/sync/auth/key')
    def save_remote_auth_key(body: RemoteAuthKeyRequest):
        if body.clear:
            return {**config_store.clear_remote_access_key(), 'verified': None}
        try:
            saved = config_store.set_remote_access_key(body.access_key)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        settings = config_store.get_sync_settings()
        verified = None
        if settings.get('mode') == 'remote_http' and settings.get('release_base_url'):
            transport = sync_service.get_transport()
            if hasattr(transport, 'verify_access_key'):
                verified = transport.verify_access_key()
                if verified.get('ok'):
                    saved = config_store.set_remote_access_key(
                        body.access_key,
                        github_login=verified.get('github_login') or '',
                        expires_at=int(verified.get('expires_at') or 0),
                        key_type=str(verified.get('key_type') or ''),
                        permanent=bool(verified.get('permanent')),
                    )
        return {**saved, 'verified': verified}

    @router.get('/settings/sync/auth/login-url')
    def get_remote_auth_login_url(request: Request):
        settings = config_store.get_sync_settings()
        base_url = str(settings.get('release_base_url') or '').strip().rstrip('/')
        if not base_url:
            raise HTTPException(422, '请先填写并保存远端发布清单基址 URL（Worker 地址）。')
        cid = config_store.get_client_id()
        callback = f"{str(request.base_url).rstrip('/')}/api/settings/sync/auth/callback"
        query = urlencode({'cid': cid, 'redirect': callback})
        return {'login_url': f'{base_url}/auth/login?{query}'}

    @router.get('/settings/sync/auth/callback', response_class=HTMLResponse)
    def remote_auth_callback(
        key: str = Query(default=''),
        login: str = Query(default=''),
        expires_at: int = Query(default=0),
        permanent: int = Query(default=0),
    ):
        if not key.strip():
            return HTMLResponse(
                '<h3>未收到有效的访问密钥，请返回工作台重试。</h3>',
                status_code=400,
            )
        is_permanent = bool(permanent) or int(expires_at or 0) <= 0
        try:
            info = config_store.set_remote_access_key(
                key,
                github_login=login,
                expires_at=0 if is_permanent else expires_at,
                key_type='star',
                permanent=is_permanent,
            )
        except ValueError as exc:
            return HTMLResponse(f'<h3>密钥保存失败：{html.escape(str(exc))}</h3>', status_code=400)
        safe_login = html.escape(info.get('github_login') or 'GitHub 用户')
        if info.get('permanent'):
            desc = f'欢迎 <strong>{safe_login}</strong>！你的专属设备访问密钥（永久有效）已保存到本地工作台。'
        else:
            days_left = int(info.get('days_left') or 30)
            desc = f'欢迎 <strong>{safe_login}</strong>！你的专属设备密钥已保存到本地工作台（剩余 {days_left} 天）。'
        return HTMLResponse(
            f"""<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>GitHub 验证成功</title>
<style>body{{font-family:system-ui,sans-serif;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;background:#f8fafc;color:#0f172a}}.card{{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:28px;max-width:440px;text-align:center;box-shadow:0 10px 30px rgba(15,23,42,.06)}}</style>
</head>
<body>
  <div class="card">
    <h2>验证成功，密钥已自动保存</h2>
    <p>{desc}</p>
    <p>现在可以关闭此页面并返回工作台使用云端题库。</p>
  </div>
  <script>try{{if(window.opener){{window.opener.postMessage({{type:'etc46-auth-ok'}},'*');}}}}catch(e){{}}</script>
</body>
</html>"""
        )

    @router.post('/telemetry/heartbeat')
    def post_telemetry_heartbeat():
        ev = telemetry_service.record_heartbeat()
        return {'enabled': telemetry_service.is_enabled(), 'recorded': ev is not None}

    @router.post('/telemetry/events')
    def post_telemetry_event(body: TelemetryEventRequest):
        try:
            ev = telemetry_service.record_event(
                body.type,
                exam_id=body.exam_id,
                patch_id=body.patch_id,
                meta=body.meta,
            )
            return {'enabled': telemetry_service.is_enabled(), 'recorded': ev is not None}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    app.include_router(router)
