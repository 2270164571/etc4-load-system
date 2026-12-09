"""FastAPI route installer for SpeakLab (/api/speaklab/*)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from .providers.base import ProviderUnavailableError
from .service import SpeakLabService


class ImportSpeechRequest(BaseModel):
    title: str = ''
    text: str = Field(min_length=1)


class ReorderSpeechesRequest(BaseModel):
    speech_ids: list[str] = Field(default_factory=list)


class PreviewSplitRequest(BaseModel):
    text: str = Field(min_length=1)


class RenameSpeechRequest(BaseModel):
    title: str = Field(min_length=1)


class UpdateSentenceRequest(BaseModel):
    en: str = Field(min_length=1)
    zh: str = ''


class SplitSentenceRequest(BaseModel):
    char_pos: int = Field(ge=1)


class WordLookupRequest(BaseModel):
    word: str = Field(min_length=1)
    context_sentence: str = ''
    force: bool = False
    speech_id: str = ''


class WordsAudioStatusRequest(BaseModel):
    words: list[str] = Field(default_factory=list)


class RetranslateSpeechRequest(BaseModel):
    mode: str = 'all'


class GenerateSpeechTtsBatchRequest(BaseModel):
    mode: str = 'missing'


class ConfirmRecordingRequest(BaseModel):
    temp_audio_id: str = Field(min_length=1)
    report: dict[str, Any] | None = None


class ModelsConfigRequest(BaseModel):
    tts: dict[str, Any] | None = None
    asr: dict[str, Any] | None = None
    llm_advice_enabled: bool | None = None


class TtsPreviewRequest(BaseModel):
    voice: str = ''
    text: str = ''


def install_speaklab(app, data_dir: Path | None = None, *, service: SpeakLabService | None = None) -> SpeakLabService:
    svc = service or SpeakLabService(data_dir=data_dir)
    app.state.speaklab = svc

    def _run(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except KeyError as exc:
            raise HTTPException(404, str(exc).strip("'\"")) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except ProviderUnavailableError as exc:
            raise HTTPException(503, str(exc)) from exc

    # ---- Speeches ----

    @app.get('/api/speaklab/speeches')
    def list_speeches():
        return {'items': svc.list_speeches()}

    @app.put('/api/speaklab/speeches/reorder')
    def reorder_speeches(request: ReorderSpeechesRequest):
        return {'items': _run(svc.reorder_speeches, request.speech_ids)}

    @app.post('/api/speaklab/speeches/preview-split')
    def preview_split(request: PreviewSplitRequest):
        return {'sentences': _run(svc.preview_split, request.text)}

    @app.post('/api/speaklab/speeches/import')
    def import_speech(request: ImportSpeechRequest):
        return _run(svc.import_speech, request.title, request.text)

    @app.put('/api/speaklab/speeches/{speech_id}/replace-sentences')
    def replace_speech_sentences(speech_id: str, request: ImportSpeechRequest):
        return _run(svc.replace_speech_sentences, speech_id, request.title, request.text)

    @app.get('/api/speaklab/speeches/{speech_id}')
    def get_speech(speech_id: str):
        return _run(svc.get_speech, speech_id)

    @app.patch('/api/speaklab/speeches/{speech_id}')
    def rename_speech(speech_id: str, request: RenameSpeechRequest):
        return _run(svc.rename_speech, speech_id, request.title)

    @app.delete('/api/speaklab/speeches/{speech_id}')
    def delete_speech(speech_id: str):
        _run(svc.delete_speech, speech_id)
        return {'deleted': True}

    # ---- Sentence fine-tuning ----

    @app.put('/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}')
    def update_sentence(speech_id: str, sentence_id: str, request: UpdateSentenceRequest):
        return _run(svc.update_sentence, speech_id, sentence_id, request.en, request.zh)

    @app.post('/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}/merge-next')
    def merge_sentence_next(speech_id: str, sentence_id: str):
        return _run(svc.merge_sentence_next, speech_id, sentence_id)

    @app.post('/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}/split')
    def split_sentence(speech_id: str, sentence_id: str, request: SplitSentenceRequest):
        return _run(svc.split_sentence, speech_id, sentence_id, request.char_pos)

    @app.delete('/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}')
    def delete_sentence(speech_id: str, sentence_id: str):
        return _run(svc.delete_sentence, speech_id, sentence_id)

    @app.post('/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}/toggle-key')
    def toggle_key_sentence(speech_id: str, sentence_id: str):
        return _run(svc.toggle_key_sentence, speech_id, sentence_id)

    @app.post('/api/speaklab/speeches/{speech_id}/retranslate')
    def retranslate_speech(speech_id: str, request: RetranslateSpeechRequest | None = None):
        mode = request.mode if request else 'all'
        return _run(svc.retranslate_speech, speech_id, mode=mode)

    @app.post('/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}/retranslate')
    def retranslate_sentence(speech_id: str, sentence_id: str):
        return _run(svc.retranslate_sentence, speech_id, sentence_id)

    # ---- TTS & Word Lookup ----

    @app.get('/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}/tts')
    def get_sentence_tts(speech_id: str, sentence_id: str, force: bool = Query(default=False)):
        path = _run(svc.get_sentence_tts_file, speech_id, sentence_id, force=force)
        return FileResponse(path, media_type='audio/wav', headers={'Cache-Control': 'no-store'})

    @app.post('/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}/tts/generate')
    def generate_sentence_tts(speech_id: str, sentence_id: str, force: bool = Query(default=False)):
        return _run(svc.ensure_sentence_tts, speech_id, sentence_id, force=force)

    @app.post('/api/speaklab/speeches/{speech_id}/tts/generate-batch')
    def generate_speech_tts_batch(speech_id: str, request: GenerateSpeechTtsBatchRequest):
        return _run(svc.generate_speech_tts_batch, speech_id, mode=request.mode)

    @app.get('/api/speaklab/speeches/{speech_id}/tts/batch/progress')
    def get_speech_tts_batch_progress(speech_id: str):
        return _run(svc.get_tts_batch_progress, speech_id)

    @app.post('/api/speaklab/words/lookup')
    def lookup_word(request: WordLookupRequest):
        return _run(
            svc.lookup_word,
            request.word,
            request.context_sentence,
            force=request.force,
            speech_id=request.speech_id,
        )

    @app.get('/api/speaklab/speeches/{speech_id}/words/cache')
    def get_speech_words_cache(speech_id: str):
        return _run(svc.get_speech_words_cache, speech_id)

    @app.post('/api/speaklab/words/audio-status')
    def get_words_audio_status(request: WordsAudioStatusRequest):
        return _run(svc.get_words_audio_status, request.words)

    @app.get('/api/speaklab/words/audio/{word}')
    def get_word_audio(word: str, force: bool = Query(default=False)):
        path = _run(svc.get_word_audio_file, word, force=force)
        return FileResponse(path, media_type='audio/wav', headers={'Cache-Control': 'no-store'})

    @app.post('/api/speaklab/words/audio/{word}/generate')
    def generate_word_audio(word: str, force: bool = Query(default=False)):
        return _run(svc.ensure_word_audio, word, force=force)

    # ---- Recording Evaluation & Non-Mandatory Save ----

    @app.post('/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}/evaluate')
    async def evaluate_recording_endpoint(
        speech_id: str,
        sentence_id: str,
        request: Request,
        filename: str = Query(default='recording.webm'),
        client_transcript: str = Query(default=''),
        client_duration_sec: float | None = Query(default=None),
        client_avg_rms: float | None = Query(default=None),
        client_pause_count: int | None = Query(default=None),
    ):
        audio_bytes = await request.body()
        return _run(
            svc.evaluate_sentence_recording,
            speech_id,
            sentence_id,
            audio_bytes,
            filename=filename,
            client_transcript=client_transcript,
            client_duration_sec=client_duration_sec,
            client_avg_rms=client_avg_rms,
            client_pause_count=client_pause_count,
        )

    @app.get('/api/speaklab/temp-audio/{temp_audio_id}')
    def get_temp_audio(temp_audio_id: str):
        path = _run(svc.get_temp_audio_file, temp_audio_id)
        media = 'audio/wav' if path.suffix == '.wav' else 'audio/webm'
        return FileResponse(path, media_type=media)

    @app.post('/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}/recordings/confirm')
    def confirm_recording(speech_id: str, sentence_id: str, request: ConfirmRecordingRequest):
        return _run(svc.confirm_recording, speech_id, sentence_id, request.temp_audio_id, request.report)

    @app.delete('/api/speaklab/temp-audio/{temp_audio_id}')
    def discard_temp_audio(temp_audio_id: str):
        return _run(svc.discard_temp_audio, temp_audio_id)

    @app.get('/api/speaklab/speeches/{speech_id}/sentences/{sentence_id}/recording')
    def get_saved_recording(speech_id: str, sentence_id: str):
        path = _run(svc.get_saved_recording_file, speech_id, sentence_id)
        media = 'audio/wav' if path.suffix == '.wav' else 'audio/webm'
        return FileResponse(path, media_type=media)

    # ---- Model Config & Health ----

    @app.get('/api/speaklab/models/config')
    def get_models_config():
        return svc.get_models_config()

    @app.put('/api/speaklab/models/config')
    def save_models_config(request: ModelsConfigRequest):
        return _run(svc.save_models_config, request.model_dump(exclude_none=True))

    @app.post('/api/speaklab/models/test')
    def test_models():
        return svc.test_models()

    @app.post('/api/speaklab/models/tts/test-windows')
    def test_windows_tts():
        return svc.test_windows_tts()

    @app.get('/api/speaklab/models/tts/windows-voices')
    def list_windows_voices():
        return {'voices': _run(svc.list_windows_voices)}

    @app.get('/api/speaklab/models/tts/windows-sample')
    def get_windows_voice_sample(voice: str = Query(default='')):
        path = _run(svc.get_windows_voice_sample_file, voice)
        return FileResponse(path, media_type='audio/wav')

    @app.post('/api/speaklab/models/tts/preview')
    def preview_tts_voice(request: TtsPreviewRequest):
        audio_bytes = _run(svc.preview_tts_voice, request.voice, request.text)
        return Response(content=audio_bytes, media_type='audio/wav')

    @app.get('/api/speaklab/models/tts/sample/{voice}')
    def get_tts_voice_sample(voice: str):
        speaker = 'bf_emma' if voice == 'default' else voice
        if not speaker.replace('_', '').isalnum():
            raise HTTPException(400, '无效的音色名称')
        sample_path = Path(__file__).resolve().parent / 'voice_samples' / f'{speaker}.wav'
        if sample_path.is_file():
            return FileResponse(sample_path, media_type='audio/wav')
        audio_bytes = _run(svc.preview_tts_voice, speaker, '')
        return Response(content=audio_bytes, media_type='audio/wav')

    @app.get('/api/speaklab/models/status')
    def get_models_status():
        return svc.get_models_status()

    @app.post('/api/speaklab/models/{target}/start')
    def start_local_model(target: str):
        return _run(svc.start_local_model, target)

    @app.post('/api/speaklab/models/{target}/stop')
    def stop_local_model(target: str):
        return _run(svc.stop_local_model, target)

    return svc
