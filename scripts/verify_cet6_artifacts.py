"""Check all formal CET6 JSON/Word pairs and their actual Word rendering."""
import argparse
from contextlib import redirect_stdout,redirect_stderr
import io
from pathlib import Path
import re
import sys
import tempfile
import time
import unicodedata
from zipfile import ZipFile
from xml.etree import ElementTree as ET

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.append('D:/Application/anaconda3/Lib/site-packages')
sys.path.insert(0,'C:/Users/xhx/.agents/skills/docx/scripts/office')
from validators import DOCXSchemaValidator
from exam_workbench.config import ROOT,read_json,write_json
from exam_workbench.pdf import convert_pdf
from cet4_pdf2word_v3.validators import iter_exam_strings
from cet4_pdf2word_v3.word_generator import sanitize_text
import fitz

OUT=ROOT/'output/workbench-qa/cet6-word'
NAMESPACE={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}


def compact(value):
    return re.sub(r'[\s_]+','',unicodedata.normalize('NFKC',sanitize_text(value)))


def verify(row):
    folder=ROOT/'output/cet6'
    source=folder/row['word'];data=read_json(folder/row['json'])
    modified=source.stat().st_mtime_ns
    issues=[]
    logs=io.StringIO()
    with tempfile.TemporaryDirectory(dir=ROOT/'temp') as unpacked:
        with ZipFile(source) as archive:
            if archive.testzip():issues.append('ZIP CRC failure')
            archive.extractall(unpacked)
            xml=ET.fromstring(archive.read('word/document.xml'))
            images=[archive.read(name) for name in archive.namelist() if name.startswith('word/media/')]
            from exam_workbench.figures import figure_path
            for figure in (data.get('writing') or {}).get('figures',[]):
                if figure_path(figure).read_bytes() not in images:
                    issues.append('Original writing figure missing or modified')
        with redirect_stdout(logs),redirect_stderr(logs):
            valid=DOCXSchemaValidator(Path(unpacked)).validate()
        if not valid:issues.append('OOXML schema validation failed')
    (OUT/(source.stem+'.schema.log')).write_text(logs.getvalue(),encoding='utf-8')
    word_text=compact(''.join(xml.itertext()))
    if compact(source.stem) not in word_text:issues.append('Per-paper title missing')
    for text in iter_exam_strings(data,skip_keys={'source_pdf','extraction','figures'}):
        text=re.sub(r'</?\s*u\s*>','',text)
        if text.strip() and compact(text) not in word_text:
            issues.append('Word content missing: '+text[:90])
    tables=xml.findall('.//w:tbl',NAMESPACE)
    choices=[table for table in tables if len(table.findall('w:tblGrid/w:gridCol',NAMESPACE))==2
             and table.find('.//w:vMerge',NAMESPACE) is not None]
    for table in choices:
        rows=table.findall('w:tr',NAMESPACE)
        for index,row_xml in enumerate(rows):
            paragraph=row_xml.findall('w:tc',NAMESPACE)[1].find('w:p',NAMESPACE)
            keep=paragraph.find('w:pPr/w:keepNext',NAMESPACE)
            enabled=keep is not None and keep.get('{'+NAMESPACE['w']+'}val')!='0'
            if enabled!=(index<len(rows)-1):issues.append('Question pagination flags inconsistent')
    rendered=OUT/(source.stem+'.pdf')
    convert_pdf(source,rendered)
    with fitz.open(rendered) as document:
        page_texts=[compact(page.get_text()) for page in document]
        for number,page in enumerate(document,1):
            for picture in page.get_image_info():
                box=fitz.Rect(picture['bbox'])
                if not page.rect.contains(box):issues.append(f'Figure outside page {number}')
            for block in page.get_text('dict')['blocks']:
                for line in block.get('lines',[]):
                    for span in line['spans']:
                        if span['text'].strip() and (span['bbox'][0]<-1 or span['bbox'][1]<-1
                                or span['bbox'][2]>page.rect.width+1 or span['bbox'][3]>page.rect.height+1):
                            issues.append(f'Text outside page {number}')
        for table in choices:
            text=compact(''.join(table.itertext()))
            if not any(text in page for page in page_texts):
                issues.append('Choice question splits across pages or loses rendered text: '+text[:60])
        # Yearly samples include older duplicated text layers and recent scans.
        if row['id'].endswith('-1') and (data['extraction']['source_page_start']<35 or row['id'][10:12]=='06'):
            for number in sorted({0,len(document)-1}):
                document[number].get_pixmap(dpi=90).save(OUT/f'{source.stem}-page-{number+1}.png')
        count=len(document)
    result={'id':row['id'],'word':row['word'],'modified':modified,'schema_valid':valid,
            'choice_tables':len(choices),'rendered_pages':count,'issues':list(dict.fromkeys(issues))}
    print('WORD_QA',row['id'],'pages',count,'issues',len(result['issues']),flush=True)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--watch',action='store_true')
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    path=OUT/'verification.json'
    previous=read_json(path) if path.exists() else {}
    results={row['id']:row for row in previous.get('papers',[])} if previous.get('verification_version')==2 else {}
    result=previous if results else {'passed':False}
    while True:
        report=read_json(ROOT/'output/cet6/batch-report.json')
        for row in report['papers']:
            if 'word' not in row:continue
            source=ROOT/'output/cet6'/row['word']
            if results.get(row['id'],{}).get('modified')==source.stat().st_mtime_ns:continue
            try:
                results[row['id']]=verify(row)
            except Exception as exc:
                results[row['id']]={'id':row['id'],'issues':[str(exc)]}
                print('WORD_QA_ERROR',row['id'],str(exc),flush=True)
            result={'verification_version':2,'processed':len(results),'passed':all(not row['issues'] for row in results.values()),
                    'rendered_pages':sum(row.get('rendered_pages',0) for row in results.values()),'papers':list(results.values())}
            write_json(path,result)
        if not args.watch or report['status']!='running':break
        time.sleep(5)
    return 0 if result['passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
