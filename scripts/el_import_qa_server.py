"""Isolated browser fixture with a real loopback HTTP implementation of the EL protocol."""
from contextlib import asynccontextmanager
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
from types import SimpleNamespace
from uuid import uuid4

project = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(project / '.runtime/python'), str(project / 'tests'), str(project)]
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from exam_workbench.frontend import FrontendFiles
from exam_workbench.answers_api import install_answers
from exam_workbench.el_api import install_el
from exam_workbench import answers, el_imports
from answer_fixtures import sample_row, generate_response
import uvicorn

store = project / 'output/workbench-qa/el-import/store' / uuid4().hex
answers.ANSWERS = store / 'answers'
el_imports.IMPORTS = store / 'imports'
answers.request_json = generate_response
fixture = sample_row()
fixture['title'] = '2025.06 四级 · 第 1 套'
fixture.update(parts={p: {'available': True, 'issues': [], 'label': p} for p in
                      ('writing', 'listening', 'reading_a', 'reading_b', 'reading_c', 'translation')},
               status='ready', scope='full', extractor='fixture', audio=None)
fixture['_data']['reading']['section_b']['passage_title'] = 'A place to learn'
fixture['_data']['reading']['section_c']['passages'].append({
    'label': 'Passage Two', 'title': 'Reading together', 'paragraphs': [
        'Reading gives people a shared language. A small reading group can become a place for thoughtful conversation.',
        'Each reader brings a different experience to the same book. Listening to another interpretation helps everyone understand more.'
    ], 'questions': []})


class Catalogue:
    def get(self, key):
        if key != fixture['id']:
            raise ValueError('试卷不存在')
        return deepcopy(fixture)


@asynccontextmanager
async def lifespan(app):
    yield
    app.state.el_imports.shutdown()
    app.state.answers.shutdown()


app = FastAPI(lifespan=lifespan)
app.state.proofreading = SimpleNamespace(settings=lambda public=False: {
    'provider': 'ollama', 'base_url': 'http://127.0.0.1:11434', 'model': 'fixture-model', 'timeout': 30, 'api_key': ''})
catalogue = Catalogue()
install_answers(app, catalogue)
install_el(app, catalogue, app.state.answers)
state = {'batches': [], 'seen': set(), 'failed_once': False}


def ok(data):
    return {'success': True, 'message': '处理成功', 'errorCode': None, 'data': data}


@app.get('/api/catalogue')
def listing():
    return {'items': [{k: v for k, v in fixture.items() if not k.startswith('_')}],
            'years': [2025], 'counts': {'cet4': 1, 'cet6': 0}, 'parts': {}, 'pdf': {'available': False}}


@app.get('/api/jobs')
def jobs():
    return []


@app.post('/api/exams/{key}/preview')
def preview(key: str):
    return {'title': fixture['title'], 'blocks': [], 'layout_blocks': [],
            'parts': fixture['parts'], 'omissions': [], 'provenance': []}


@app.post('/mock-el/api/users/login')
async def login(request: Request):
    body = await request.json()
    if body.get('loginIdentifier') != 'qa-user' or body.get('password') != 'qa-password':
        return JSONResponse({'success': False, 'errorCode': 'USER_4003', 'message': '账号密码错误'}, status_code=400)
    return ok({'accessToken': 'qa-access', 'refreshToken': 'qa-refresh', 'expiresIn': 3600,
               'user': {'id': '00000001', 'account': 'qa-user', 'username': '功能验证账号', 'tenantId': 1, 'roles': ['USER']}})


@app.post('/mock-el/api/users/logout')
def logout():
    return ok({})


@app.post('/mock-el/api/articles/import/batch')
async def batch(request: Request):
    assert request.headers.get('authorization') == 'Bearer qa-access'
    body = await request.json()
    assert body['analyzeMetadata'] is False
    assert 1 <= len(body['items']) <= 20
    state['batches'].append(deepcopy(body['items']))
    results = []
    for index, item in enumerate(body['items']):
        article = item['article']
        content_hash = sha256(article['originalText'].encode()).hexdigest()
        if item['sourceId'].endswith('reading_b') and not state['failed_once']:
            status = 'FAILED'; state['failed_once'] = True
        elif content_hash in state['seen']:
            status = 'SKIPPED_DUPLICATE'
        else:
            status = 'CREATED'; state['seen'].add(content_hash)
        results.append({'index': index, 'sourceId': item['sourceId'], 'status': status,
                        'contentHash': content_hash if status != 'FAILED' else None,
                        'errorCode': 'BIZ_7006' if status == 'FAILED' else None,
                        'message': '模拟单篇失败，请重试' if status == 'FAILED' else
                        '正文已存在，已跳过' if status == 'SKIPPED_DUPLICATE' else '导入成功'})
    return ok({'total': len(results), 'successCount': sum(i['status'] == 'CREATED' for i in results),
               'duplicateCount': sum(i['status'] == 'SKIPPED_DUPLICATE' for i in results),
               'failureCount': sum(i['status'] == 'FAILED' for i in results), 'items': results})


@app.get('/qa/state')
def qa_state():
    return {'batches': state['batches']}


app.mount('/', FrontendFiles(directory=project / 'web/dist', html=True))
if __name__ == '__main__':
    uvicorn.run(app, host='127.0.0.1', port=8773, log_level='warning')
