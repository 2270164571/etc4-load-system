"""Dual-layer listening audio streaming backed by MediaStore (supports byte-range seeking)."""
from __future__ import annotations

from fastapi import HTTPException
from fastapi.responses import FileResponse

from .media_store import AUDIO_MEDIA_TYPES, MediaStore


def install_audio(app, catalogue, media: MediaStore | None = None):
    store = media or catalogue.media

    @app.get('/api/exams/{key}/audio')
    def listening_audio(key: str):
        try:
            row = catalogue.get(key)
            resolved = store.resolve_media(key, 'audio', row.get('_assets'))
            if not resolved:
                raise ValueError('这套试卷尚未挂载听力音频，可导入本地音频或前往投稿补充')
            path, _layer, meta = resolved
            media_type = AUDIO_MEDIA_TYPES.get(path.suffix.lower(), 'audio/mpeg')
            filename = meta.get('original_filename') or path.name
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        return FileResponse(
            path,
            media_type=media_type,
            content_disposition_type='inline',
            filename=filename,
            headers={'Cache-Control': 'private, no-cache'},
        )
