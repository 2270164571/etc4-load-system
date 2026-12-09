"""Read-only original material + isolated synthetic answer generation for browser QA."""
from contextlib import asynccontextmanager
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json
import sys
import asyncio
project=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(project/'.runtime/python'),str(project/'tests'),str(project)]
from fastapi import FastAPI,Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from exam_workbench.catalogue import Catalogue
from exam_workbench.quality import part_quality
from exam_workbench.answers_api import install_answers
from exam_workbench import answers
from answer_fixtures import sample_row,generate_response
import uvicorn

original=Catalogue()
fixture=sample_row()
fixture.update(id='cet4-2098-06-1',title='2098.06 功能验证试卷',year=2098)
fixture.update(parts=part_quality(fixture['_data']),status='ready',scope='full',extractor='fixture',audio=None)
class CatalogueView:
    def get(self,key):return deepcopy(fixture) if key==fixture['id'] else original.get(key)
    def list(self):return [{k:v for k,v in fixture.items() if not k.startswith('_')}]+original.list()
catalogue=CatalogueView()
answers.ANSWERS=project/'output/workbench-qa/answers/store'
@asynccontextmanager
async def lifespan(app):
    yield
    app.state.answers.shutdown()
app=FastAPI(lifespan=lifespan)
app.state.proofreading=SimpleNamespace(settings=lambda public=False:{'provider':'compatible',
    'base_url':'http://127.0.0.1:8769/mock-model','model':'fixture-model','timeout':30,'api_key':''})
install_answers(app,catalogue)
@app.get('/api/catalogue')
def listing():
    rows=catalogue.list()
    return {'items':rows,'years':sorted({r['year'] for r in rows},reverse=True),
            'counts':{kind:sum(r['level']==kind for r in rows) for kind in ['cet4','cet6']},'parts':{},'pdf':{'available':False}}
@app.get('/api/jobs')
def jobs():return []
@app.post('/api/exams/{key}/preview')
def preview(key:str):
    row=catalogue.get(key)
    return {'title':row['title'],'blocks':[],'layout_blocks':[],'parts':row['parts'],'omissions':row['omissions'],'provenance':[]}
@app.post('/mock-model/chat/completions')
async def model(request:Request):
    payload=await request.json()
    if payload['model']=='offline-test':return JSONResponse({'error':'Synthetic failure'},status_code=503)
    if payload['model']=='slow-fixture':await asyncio.sleep(.6)
    messages=payload['messages']
    value=generate_response({},messages) if '以下 JSON 是当前任务数据：\n' in messages[-1]['content'] else {'ok':True}
    return {'choices':[{'message':{'content':json.dumps(value,ensure_ascii=False)},'finish_reason':'stop'}]}
app.mount('/',StaticFiles(directory=project/'web/dist',html=True))
if __name__=='__main__':uvicorn.run(app,host='127.0.0.1',port=8769,log_level='warning')
