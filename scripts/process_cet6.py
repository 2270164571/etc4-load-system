"""Formal per-paper CET6 extraction with bounded recovery and resumable OCR."""
import argparse
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import sys
import time
import traceback
import re
from copy import deepcopy

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from exam_workbench.config import ROOT,LIBRARY,read_json,write_json
from exam_workbench.quality import part_quality
from exam_workbench.extraction import write_source_range
from exam_workbench.figures import preserve_writing_figures
from cet4_pdf2word_v3.loaders.marker import load_marker_json,_shared_models
from cet4_pdf2word_v3.marker_adapter import marker_json_to_document_ir
from cet4_pdf2word_v3.pipeline import parse_document_exams
from cet4_pdf2word_v3.validators import validate_exam_data
from cet4_pdf2word_v3.word_generator import generate_word_from_exam
from cet4_pdf2word_v3.normalizer import normalize_document
import fitz


def process(record,document,source_hash,work,output):
    start=time.monotonic()
    folder=work/record['id'];folder.mkdir(parents=True,exist_ok=True)
    subset=folder/'source-range.pdf'
    marker=folder/'marker.json'
    provenance={'source_sha256':source_hash,'page_start':record['page_start'],'page_end':record['page_end']}
    for key in ('first_page_clip','last_page_clip'):
        if record.get(key):provenance[key]=record[key]
    meta=folder/'source.json'
    reusable=meta.exists() and read_json(meta)==provenance and marker.exists() and subset.exists()
    if not reusable:
        write_source_range(document,record,subset)
        print('OCR',record['id'],'pages',record['page_end']-record['page_start']+1,flush=True)
        write_json(marker,load_marker_json(str(subset),marker_force_ocr=True))
        write_json(meta,provenance)
    else:
        print('REPLAY',record['id'],flush=True)
    ir=marker_json_to_document_ir(read_json(marker))
    exams=parse_document_exams(ir,source_pdf=str(subset),allow_ocr_recovery=True)
    if len(exams)!=1:
        raise ValueError(f"One indexed paper produced {len(exams)} parser groups; review source boundaries")
    exam=exams[0]
    if {part.kind for part in normalize_document(ir).parts}=={'Part I','Part IV'}:
        exam.metadata.update(profile='writing_translation',notes=[
            '本套来源页只提供作文和翻译；未补写听力和阅读。'])
    exam.source_pdf=str(ROOT/record['source_pdf'])
    exam.metadata.update(level='cet6',extractor='marker',set_number=record['set_number'],
        title=record['title'],source_page_start=record['page_start'],source_page_end=record['page_end'],
        source_sha256=source_hash,verification='structure_only',recovery_page_reference='within_source_range')
    for key in ('first_page_clip','last_page_clip'):
        if record.get(key):exam.metadata[key]=record[key]
    data=exam.to_dict()
    preserve_writing_figures(data,record,subset)
    name=f"{record['year']}.{record['month']:02d}六级真题第{record['set_number']}套"
    validation,passed=validate_exam_data(subset,data,ir_data=ir.to_dict(),stem=name)
    quality=part_quality(data)
    problems={key:part['issues'] for key,part in quality.items() if part['available'] and part['issues']}
    omitted={key:part['issues'] for key,part in quality.items() if not part['available']}
    status='ready' if passed and not problems else 'review'
    data['extraction']['formal_validation']={'passed':status=='ready','report':validation,'part_issues':problems}
    write_json(output/f'{name}.exam.json',data)
    generate_word_from_exam(data,output/f'{name}.docx',verbose=False,title=name)
    write_json(LIBRARY/'cet6'/f"{record['id']}.exam.json",data)
    result={'id':record['id'],'title':record['title'],'page_start':record['page_start'],'page_end':record['page_end'],
            'status':status,'validation':validation,'part_issues':problems,'omitted_parts':omitted,
            'json':f'{name}.exam.json','word':f'{name}.docx',
            'recoveries':data['extraction'].get('recoveries',[]),'seconds':round(time.monotonic()-start,1)}
    print('DONE',record['id'],status,'seconds',result['seconds'],flush=True)
    return result


def resolve_shared_reading(index,results,output,work):
    """Follow only an explicit, unambiguous same-session source notice."""
    records={row['id']:row for row in index['papers']}
    for pid,row in results.items():
        if 'json' not in row:
            continue
        data=read_json(output/row['json'])
        current=(data.get('reading') or {}).get('section_a') or {}
        if current.get('word_bank') or current.get('blanks'):
            continue
        note=' '.join(current.get('paragraphs') or [])
        match=re.search(r'与第\s*([123一二三])\s*套内容完全一样',note)
        if not match or not re.search(r'不再重复|未重复',note):
            continue
        record=records[pid]
        set_number=int(match[1]) if match[1].isdigit() else '一二三'.index(match[1])+1
        source_id=f"cet6-{record['year']}-{record['month']:02d}-{set_number}"
        source_row=results.get(source_id,{})
        if source_id==pid or 'json' not in source_row:
            continue
        source=read_json(output/source_row['json'])
        if source['extraction'].get('source_sha256')!=data['extraction'].get('source_sha256'):
            continue
        quality=part_quality(source)['reading_a']
        if not quality['available'] or quality['issues']:
            continue
        data['reading']['section_a']=deepcopy(source['reading']['section_a'])
        data['extraction'].setdefault('shared_reading_sections',{})['section_a']={
            'source_id':source_id,'source_page_start':source_row['page_start'],
            'source_page_end':source_row['page_end'],'source_notice':note}
        recovery={'field':'reading.section_a','source':'explicit_shared_source',
                  'source_id':source_id,'reason':note}
        data['extraction'].setdefault('recoveries',[]).append(recovery)
        name=Path(row['json']).name.removesuffix('.exam.json')
        validation,passed=validate_exam_data(work/pid/'source-range.pdf',data,stem=name)
        quality=part_quality(data)
        problems={key:part['issues'] for key,part in quality.items() if part['available'] and part['issues']}
        row.update(status='ready' if passed and not problems else 'review',validation=validation,
                   part_issues=problems,recoveries=data['extraction']['recoveries'])
        data['extraction']['formal_validation']={'passed':row['status']=='ready','report':validation,'part_issues':problems}
        write_json(output/row['json'],data)
        write_json(LIBRARY/'cet6'/f'{pid}.exam.json',data)
        generate_word_from_exam(data,output/row['word'],False,title=name)
        print('SHARED_SOURCE',pid,'reading A from',source_id,flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ids',nargs='*',help='Optional pilot/replay subset of indexed paper IDs')
    parser.add_argument('--render-only',action='store_true',help='Rebuild Word files from existing formal JSON without OCR')
    args=parser.parse_args()
    output=ROOT/'output/cet6';output.mkdir(parents=True,exist_ok=True)
    work=ROOT/'temp/cet6-formal-20261009';work.mkdir(parents=True,exist_ok=True)
    index=read_json(LIBRARY/'cet6-index.json')
    records=[record for record in index['papers'] if not args.ids or record['id'] in args.ids]
    if args.ids and set(args.ids)!={record['id'] for record in records}:
        raise ValueError('Unknown CET6 paper ID')
    if args.render_only:
        for record in records:
            name=f"{record['year']}.{record['month']:02d}六级真题第{record['set_number']}套"
            path=output/f'{name}.exam.json'
            if path.exists():
                generate_word_from_exam(read_json(path),output/f'{name}.docx',False,title=name)
                print('RENDERED',record['id'],flush=True)
        return 0
    source=ROOT/index['source_pdf']
    source_hash=sha256(source.read_bytes()).hexdigest()
    report_path=output/'batch-report.json'
    previous=read_json(report_path) if report_path.exists() else {}
    if previous and previous.get('source_sha256')!=source_hash:
        raise ValueError('Source changed; use a new processing folder before reusing OCR')
    results={row['id']:row for row in previous.get('papers',[])}
    report={'started_at':datetime.now().isoformat(timespec='seconds'),'status':'running',
            'source':str(source.relative_to(ROOT)),'source_sha256':source_hash,'total':len(index['papers']),
            'verification':'Structural validation, not character accuracy measurement',
            'excluded_non_cet6_from_page':index['excluded_non_cet6_from_page'],'papers':list(results.values())}
    write_json(report_path,report)
    # Recovery and primary OCR must share predictors even when replaying a cache.
    _shared_models()
    with fitz.open(source) as document:
        for position,record in enumerate(records,1):
            print('PAPER',position,'/',len(records),record['id'],flush=True)
            try:
                results[record['id']]=process(record,document,source_hash,work,output)
            except Exception as exc:
                traceback.print_exc()
                results[record['id']]={'id':record['id'],'title':record['title'],'status':'failed','error':str(exc)}
            report['papers']=[results[record['id']] for record in index['papers'] if record['id'] in results]
            report['processed']=len(results)
            report['counts']={state:sum(row['status']==state for row in results.values()) for state in ('ready','review','failed')}
            write_json(report_path,report)
    resolve_shared_reading(index,results,output,work)
    report['papers']=[results[record['id']] for record in index['papers'] if record['id'] in results]
    report['counts']={state:sum(row['status']==state for row in results.values()) for state in ('ready','review','failed')}
    report.update(status='completed' if len(results)==len(index['papers']) else 'partial',
                  completed_at=datetime.now().isoformat(timespec='seconds'))
    write_json(report_path,report)
    (output/'exam.validate_report.txt').write_text('\n'.join(row.get('validation',row.get('error','')) for row in report['papers'])+'\n',encoding='utf-8')
    print('BATCH_FINISHED',report['status'],report.get('counts'),flush=True)
    if report.get('counts',{}).get('failed'):
        return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
