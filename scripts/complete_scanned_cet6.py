import httpx,time,json
from pathlib import Path
client=httpx.Client(base_url='http://127.0.0.1:8765',timeout=30,trust_env=False)
items=client.get('/api/catalogue').json()['items']
ids=[r['id'] for r in items if r['level']=='cet6' and not any(x['available'] for x in r['parts'].values())]
print('SCANNED_PAPERS',ids,flush=True)
if ids:
    response=client.post('/api/extractions',json={'exam_ids':ids})
    response.raise_for_status()
    job=response.json()
    Path('output/workbench-qa/scanned-cet6-job.json').write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding='utf-8')
    previous=None
    while job['status'] in ('queued','running'):
        job=client.get('/api/jobs/'+job['id']).json()
        state=(job['status'],job['completed'])
        if state!=previous:
            print('OCR_PROGRESS',job['status'],job['completed'],job['total'],job['errors'],flush=True)
            previous=state
        time.sleep(3)
    print('OCR_COMPLETE',job['status'],job['errors'],flush=True)
