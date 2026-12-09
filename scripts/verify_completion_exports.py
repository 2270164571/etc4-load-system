"""Verify real HTTP exports, OOXML and Word-rendered PDFs for five completion cases."""
from contextlib import redirect_stdout,redirect_stderr
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import argparse
import io
import json
import re
import sys
import tempfile
import time
import unicodedata
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.append('D:/Application/anaconda3/Lib/site-packages')
sys.path.insert(0,'C:/Users/xhx/.agents/skills/docx/scripts/office')
from validators import DOCXSchemaValidator
from exam_workbench.config import ROOT,write_json
from cet4_pdf2word_v3.word_generator import sanitize_text
import httpx
import fitz

OUT=ROOT/'output/workbench-qa/omissions'
NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}


def compact(value):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',sanitize_text(value))).replace('_','')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--case',help='Run one named case and update that case in the existing report')
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    paths=list((ROOT/'output/cet4').glob('*.exam.json'))+list((ROOT/'output/library/cet6').glob('*.exam.json'))
    before={str(path):sha256(path.read_bytes()).hexdigest() for path in paths}
    client=httpx.Client(base_url='http://127.0.0.1:8765',timeout=45,trust_env=False)
    catalogue={row['id']:row for row in client.get('/api/catalogue').json()['items']}
    cases=[('original-notices','cet6-2021-12-3',['listening','reading_a'],False),
           ('reading-exact-listening-practice','cet6-2021-12-3',['listening','reading_a'],True),
           ('chain-to-complete-source','cet4-2022-06-3',['listening','reading_a','reading_b','reading_c'],True),
           ('historically-copied-sections','cet4-2023-03-3',['listening','reading_a'],True),
           ('not-provided-practice','cet6-2023-03-2',['reading_a'],True)]
    results=[]
    for name,key,parts,fill in cases:
        if args.case and args.case!=name:continue
        row=catalogue[key]
        choices=[]
        if fill:
            for omission in row['omissions']:
                if omission['part'] not in parts:continue
                candidate=omission['candidates'][0]
                choices.append({'exam_id':key,'part':omission['part'],'source_id':candidate['source_id'],
                                'source_hash':candidate['source_hash'],'accept_practice':candidate['kind']=='practice'})
        payload={'exam_ids':[key],'parts':parts,'format':'pdf','completion_mode':'fill' if fill else 'original',
                 'completion_choices':choices,'layout':{'space_after':7,'line_spacing':1.35,'margin_left':2.2,'margin_right':2.2}}
        preview_response=client.post(f'/api/exams/{key}/preview',json=payload);preview_response.raise_for_status()
        preview=preview_response.json()
        response=client.post('/api/exports',json=payload);response.raise_for_status();job=response.json()
        for _ in range(150):
            job=client.get('/api/jobs/'+job['id']).json()
            if job['status'] not in ('queued','running'):break
            time.sleep(.5)
        assert job['status']=='completed',job
        assert job['provenance']==preview['provenance']
        folder=ROOT/'output/exports'/job['id']
        pdf=folder/job['download_file'];word=pdf.with_suffix('.docx')
        logs=io.StringIO()
        with tempfile.TemporaryDirectory(dir=ROOT/'temp') as temp:
            with ZipFile(word) as archive:
                assert archive.testzip() is None
                archive.extractall(temp)
                xml=ET.fromstring(archive.read('word/document.xml'))
            with redirect_stdout(logs),redirect_stderr(logs):
                valid=DOCXSchemaValidator(Path(temp)).validate()
            assert valid,logs.getvalue()
        (OUT/(name+'.schema.log')).write_text(logs.getvalue(),encoding='utf-8')
        word_text=compact(''.join(xml.itertext()))
        choices_xml=[t for t in xml.findall('.//w:tbl',NS) if t.find('.//w:vMerge',NS) is not None]
        banks_xml=[t for t in xml.findall('.//w:tbl',NS)
                   if len(t.findall('w:tblGrid/w:gridCol',NS))==3 and len(t.findall('w:tr',NS))>1]
        for block in preview['layout_blocks']:
            texts=[]
            if block['kind'] in ('paragraph','subheading','notice'):texts=[block['text']]
            elif block['kind']=='question':texts=[block['text']]+[o['label']+') '+o['content'] for o in block['options']]
            elif block['kind']=='word_bank':texts=[o['label']+') '+o['content'] for o in block['items']]
            elif block['kind']=='statements':texts=[str(o['number'])+'. '+o['content'] for o in block['items']]
            for text in texts:
                if text.strip():assert compact(text) in word_text,(name,'Word missing text',text[:90])
        with fitz.open(pdf) as document:
            page_texts=[compact(p.get_text()) for p in document]
            combined=''.join(page_texts)
            for block in preview['layout_blocks']:
                if block['kind']=='notice':assert compact(block['text']) in combined,(name,'PDF missing notice')
            for table in choices_xml:
                text=compact(''.join(table.itertext()))
                assert any(text in page for page in page_texts),(name,'Question splits across pages',text[:90])
            for table in banks_xml:
                text=compact(''.join(table.itertext()))
                assert any(text in page for page in page_texts),(name,'Word bank splits across pages')
            for index,page in enumerate(document):
                for block in page.get_text('dict')['blocks']:
                    for line in block.get('lines',[]):
                        for span in line['spans']:
                            if span['text'].strip():assert page.rect.contains(fitz.Rect(span['bbox'])),(name,index,'Text outside page')
            pages=len(document)
            # Compact contact sheets for visual inspection of every generated page.
            columns=3;rows=(pages+columns-1)//columns
            sheet=fitz.open();sheet_page=sheet.new_page(width=columns*230,height=rows*330)
            for index,page in enumerate(document):
                x=(index%columns)*230;y=(index//columns)*330
                sheet_page.insert_text((x+8,y+12),f'{name} - {index+1}',fontsize=8)
                pix=page.get_pixmap(dpi=90)
                sheet_page.insert_image(fitz.Rect(x+5,y+18,x+225,y+325),stream=pix.tobytes('png'),keep_proportion=True)
            sheet_page.get_pixmap(matrix=fitz.Matrix(1.5,1.5)).save(OUT/(name+'-pages.png'))
            sheet.close()
            document[0].get_pixmap(dpi=120).save(OUT/(name+'-first-page.png'))
        # The TXT variant uses exactly the same resolution and provenance snapshot.
        payload['format']='txt'
        response=client.post('/api/exports',json=payload);response.raise_for_status();txt_job=response.json()
        for _ in range(50):
            txt_job=client.get('/api/jobs/'+txt_job['id']).json()
            if txt_job['status'] not in ('queued','running'):break
            time.sleep(.1)
        assert txt_job['status']=='completed'
        txt=client.get('/api/jobs/'+txt_job['id']+'/download').text
        for block in preview['layout_blocks']:
            if block['kind']=='notice':assert block['text'] in txt
        (OUT/(name+'.txt')).write_text(txt,encoding='utf-8')
        result={'case':name,'exam_id':key,'pdf_job_id':job['id'],'txt_job_id':txt_job['id'],
                'word_path':str(word),'pdf_path':str(pdf),'pages':pages,'schema_valid':valid,
                'choice_tables':len(choices_xml),'provenance':job['provenance'],'passed':True}
        results.append(result)
        print(name,'pages',pages,'choice_tables',len(choices_xml),'PASS',flush=True)
    unchanged=all(sha256(Path(path).read_bytes()).hexdigest()==digest for path,digest in before.items())
    assert unchanged,'Raw exam JSON unexpectedly modified'
    if args.case:
        assert results,'Unknown case'
        from exam_workbench.config import read_json
        prior=read_json(OUT/'export-verification.json')['cases']
        by_name={row['case']:row for row in prior}
        by_name.update({row['case']:row for row in results})
        results=list(by_name.values())
    write_json(OUT/'export-verification.json',{'passed':True,'raw_json_unchanged':unchanged,'cases':results})
    client.close()


if __name__=='__main__':main()
