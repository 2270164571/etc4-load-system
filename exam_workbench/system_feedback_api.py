"""User-side FastAPI routes for System Bug Reports, Improvement Suggestions, Roadmap & Changelog.

Uses Python stdlib email.parser.BytesParser for multipart/form-data so exam_workbench
stays lightweight without requiring python-multipart.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from .core.http_multipart import parse_multipart_or_raw
from .system_feedback_client import SystemFeedbackClientService


async def _parse_multipart_multi(request: Request) -> tuple[dict[str, str], list[tuple[str, bytes]]]:
    fields, _ = await parse_multipart_or_raw(request)
    raw_files = [
        (fname or 'image.png', payload)
        for fname, payload in getattr(request.state, 'multipart_all_files', [])
        if payload
    ]
    return fields, raw_files


def _parse_bool(val: str | None, default: bool = True) -> bool:
    if val is None or val == '':
        return default
    return str(val).strip().lower() not in ('0', 'false', 'no', 'off')


def install_system_feedback_apis(app: FastAPI, service: SystemFeedbackClientService) -> None:
    @app.get('/api/system-feedback/taxonomy')
    def get_system_feedback_taxonomy():
        return service.get_taxonomy()

    @app.get('/api/system-feedback/roadmap')
    def get_system_roadmap(module: str | None = None, status: str | None = None):
        return service.get_roadmap(module=module, status=status)

    @app.get('/api/system-feedback/changelog')
    def get_system_changelog(
        change_type: str | None = None,
        module: str | None = None,
        q: str | None = None,
    ):
        return service.get_changelog(change_type=change_type, module=module, q=q)

    @app.get('/api/system-feedback/mine')
    def get_my_system_feedback(kind: str | None = None, status: str | None = None):
        return service.list_my_feedback(kind=kind, status=status)

    @app.post('/api/system-feedback/sync')
    def sync_system_feedback():
        try:
            return service.sync_system_feedback()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post('/api/system-feedback/bugs')
    async def submit_system_bug(request: Request):
        fields, raw_files = await _parse_multipart_multi(request)
        parsed_env: dict[str, Any] | None = None
        env_raw = (fields.get('env_snapshot') or '').strip()
        if env_raw:
            try:
                val = json.loads(env_raw)
                if isinstance(val, dict):
                    parsed_env = val
            except Exception:
                parsed_env = None
        try:
            return service.submit_bug(
                module=fields.get('module', ''),
                severity=fields.get('severity', 'major') or 'major',
                title=fields.get('title', ''),
                description=fields.get('description', ''),
                expected_result=fields.get('expected_result', ''),
                include_env=_parse_bool(fields.get('include_env'), True),
                env_snapshot=parsed_env,
                files=raw_files,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post('/api/system-feedback/suggestions')
    async def submit_system_suggestion(request: Request):
        fields, raw_files = await _parse_multipart_multi(request)
        try:
            return service.submit_suggestion(
                module=fields.get('module', ''),
                category=fields.get('category', 'feature') or 'feature',
                priority=fields.get('priority', 'medium') or 'medium',
                title=fields.get('title', ''),
                pain_point=fields.get('pain_point', ''),
                proposal=fields.get('proposal', ''),
                files=raw_files,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post('/api/system-feedback/mine/{item_id}/retry')
    def retry_system_feedback_item(item_id: str):
        try:
            return service.retry_item(item_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get('/api/system-feedback/attachments/{filename}')
    def get_system_feedback_attachment(filename: str):
        try:
            fp = service.get_attachment_path(filename)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return FileResponse(fp)
