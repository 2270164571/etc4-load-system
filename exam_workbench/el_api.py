from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .el_client import ElError
from .el_imports import ElImportService


class ElRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ElLoginRequest(ElRequest):
    base_url: str = Field(min_length=1, max_length=2000)
    login_identifier: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=1000)


class ElSessionRequest(ElRequest):
    session_id: str = Field(pattern=r'^[a-f0-9]{32}$')


class ElPreparationRequest(ElRequest):
    exam_ids: list[str] = Field(min_length=1, max_length=500)
    parts: list[Literal['reading_a', 'reading_b', 'reading_c']] = Field(min_length=1, max_length=3)
    generate_missing: bool = True


class ElSubmitRequest(ElSessionRequest):
    item_ids: list[str] | None = Field(default=None, min_length=1, max_length=2000)


def install_el(app, catalogue, answers, imports_dir=None):
    service = ElImportService(catalogue, answers, imports_dir=imports_dir)
    app.state.el_imports = service

    def call(function, *args):
        try:
            return function(*args)
        except ElError as error:
            raise HTTPException(422, {'message': str(error), 'errorCode': error.code,
                                      'elStatus': error.status}) from error
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.post('/api/el/login')
    def login(request: ElLoginRequest):
        return call(service.sessions.login, request.base_url, request.login_identifier, request.password)

    @app.post('/api/el/session')
    def session(request: ElSessionRequest):
        return call(lambda: service.sessions.get(request.session_id).public())

    @app.post('/api/el/logout')
    def logout(request: ElSessionRequest):
        return call(service.sessions.logout, request.session_id)

    @app.post('/api/el/imports', status_code=202)
    def prepare(request: ElPreparationRequest):
        return call(service.prepare, request)

    @app.get('/api/el/imports')
    def listing():
        return service.list()

    @app.get('/api/el/imports/{task_id}')
    def read(task_id: str):
        return call(service.read, task_id)

    @app.post('/api/el/imports/{task_id}/submit', status_code=202)
    def submit(task_id: str, request: ElSubmitRequest):
        return call(service.start, task_id, request.session_id, request.item_ids)

    @app.post('/api/el/imports/{task_id}/cancel')
    def cancel(task_id: str):
        return call(service.cancel, task_id)

    return service
