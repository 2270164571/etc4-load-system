"""FastAPI endpoints for the online exam practice & grading workspace."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .practice import PracticeService


class CreatePracticeAttemptRequest(BaseModel):
    mode: Literal['mock', 'free'] = 'free'
    selected_parts: list[Literal['writing', 'listening', 'reading_a', 'reading_b', 'reading_c', 'translation']] = Field(
        min_length=1, max_length=6
    )
    time_limit_seconds: int | None = Field(default=None, ge=60, le=14400)


class SavePracticeProgressRequest(BaseModel):
    objective_answers: dict[str, str] | None = None
    flagged_questions: list[str] | None = None
    eliminated_options: dict[str, list[str]] | None = None
    subjective_answers: dict[str, dict[str, Any]] | None = None
    elapsed_seconds: int | None = Field(default=None, ge=0)
    part_durations: dict[str, int] | None = None
    last_active_part: Literal['writing', 'listening', 'reading_a', 'reading_b', 'reading_c', 'translation'] | None = None
    timeline_events: list[dict[str, Any]] | None = None
    answer_revealed: bool | None = None
    revealed_parts: list[Literal['writing', 'listening', 'reading_a', 'reading_b', 'reading_c', 'translation']] | None = None


class SelfEvalRequest(BaseModel):
    part: Literal['writing', 'translation']
    score: float | None = Field(default=None, ge=0, le=15)
    criteria_checks: dict[str, bool] = Field(default_factory=dict)
    notes: str = ''


class AiEvalRequest(BaseModel):
    part: Literal['writing', 'translation']


def install_practice(app, catalogue, answer_service, data_dir=None):
    service = PracticeService(catalogue, answer_service, data_dir=data_dir)
    app.state.practice = service

    def call(fn, *args, status_code=422, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ValueError as error:
            raise HTTPException(status_code, str(error)) from error

    @app.get('/api/practice/summary')
    def practice_summary():
        return service.summary_map()

    @app.get('/api/exams/{key}/practice')
    def practice_workspace(key: str):
        return call(service.workspace, key, status_code=404)

    @app.post('/api/exams/{key}/practice/attempts', status_code=201)
    def create_attempt(key: str, request: CreatePracticeAttemptRequest):
        return call(
            service.create_attempt,
            key,
            mode=request.mode,
            selected_parts=list(request.selected_parts),
            time_limit_seconds=request.time_limit_seconds,
        )

    @app.put('/api/exams/{key}/practice/attempts/{attempt_id}')
    def save_attempt(key: str, attempt_id: str, request: SavePracticeProgressRequest):
        return call(service.save_progress, key, attempt_id, request.model_dump(exclude_none=True))

    @app.post('/api/exams/{key}/practice/attempts/{attempt_id}/submit')
    def submit_attempt(key: str, attempt_id: str, request: SavePracticeProgressRequest | None = None):
        payload = request.model_dump(exclude_none=True) if request is not None else None
        return call(service.submit_attempt, key, attempt_id, payload)

    @app.post('/api/exams/{key}/practice/attempts/{attempt_id}/self-eval')
    def self_eval(key: str, attempt_id: str, request: SelfEvalRequest):
        return call(
            service.save_self_eval,
            key,
            attempt_id,
            part=request.part,
            score=request.score,
            criteria_checks=request.criteria_checks,
            notes=request.notes,
        )

    @app.post('/api/exams/{key}/practice/attempts/{attempt_id}/ai-eval')
    def ai_eval(key: str, attempt_id: str, request: AiEvalRequest):
        return call(service.ai_eval, key, attempt_id, part=request.part)

    @app.delete('/api/exams/{key}/practice/attempts/{attempt_id}')
    def delete_attempt(key: str, attempt_id: str):
        return call(service.delete_attempt, key, attempt_id, status_code=404)

    return service
