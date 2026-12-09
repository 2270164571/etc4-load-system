import httpx,json,time,argparse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/workbench-qa'
OUT.mkdir(exist_ok=True)
client=httpx.Client(base_url='http://127.0.0.1:8765',timeout=30,trust_env=False)
parser=argparse.ArgumentParser()
parser.add_argument('--exam-id',default='cet4-2024-12-1')
parser.add_argument('--full',action='store_true')
args=parser.parse_args()
catalogue=client.get('/api/catalogue').json()
print('CATALOGUE',catalogue['counts'],flush=True)
payload={'exam_ids':[args.exam_id],'parts':['writing','listening','reading_a','reading_b','reading_c','translation'] if args.full else ['writing','translation'],'format':'pdf',
         'layout':{'margin_top':2.4,'margin_bottom':2.4,'margin_left':2.2,'margin_right':2.2,'space_after':9,'line_spacing':1.5,'font_size':12}}
response=client.post('/api/exports',json=payload)
response.raise_for_status()
job=response.json()
print('PDF_JOB',job['id'],flush=True)
for _ in range(100):
    job=client.get('/api/jobs/'+job['id']).json()
    if job['status'] not in ('queued','running'):break
    time.sleep(1)
print('PDF_RESULT',job['status'],job['errors'],flush=True)
assert job['status']=='completed'
prefix=args.exam_id if args.full else 'writing-translation'
pdf=OUT/f'{prefix}.pdf'
pdf.write_bytes(client.get('/api/jobs/'+job['id']+'/download').content)
import fitz
with fitz.open(pdf) as doc:
    print('PDF_PAGES',len(doc), 'TEXT_CHARS',sum(len(p.get_text()) for p in doc),flush=True)
    for i in sorted({0,min(1,len(doc)-1),len(doc)-1}):
        doc[i].get_pixmap(dpi=100).save(OUT/f'{prefix}-preview-{i+1}.png')
write=OUT/f'{prefix}-pdf-job.json'
write.write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding='utf-8')
print('VERIFIED',pdf,flush=True)
