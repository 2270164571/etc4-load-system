"""Persistent, serial document jobs. Conversion and OCR never block HTTP requests."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from threading import RLock
from uuid import uuid4
from zipfile import ZipFile,ZIP_DEFLATED
import re
import shutil
import fitz
from .answer_export import build_answer_text, build_answer_word, collect_exam_answers
from .config import EXPORTS,read_json,write_json
from .word import build_word
from .content import text_document
from .pdf import convert_pdf


class JobManager:
    def __init__(self,catalogue,exports_dir: Path | None = None,on_export_complete=None):
        self.catalogue=catalogue
        self.exports_dir=(exports_dir or EXPORTS).resolve()
        self.on_export_complete=on_export_complete
        self.record_lock=RLock()
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='exam-export')
        self.exports_dir.mkdir(parents=True,exist_ok=True)
        for path in self.exports_dir.glob('*/job.json'):
            row=read_json(path)
            if row['status'] in ('queued','running'):
                row.update(status='failed',error='服务重启中断了任务，请重新提交')
                write_json(path,row)

    def get(self,key):
        if not re.fullmatch(r'[a-f0-9]{32}',key):
            raise ValueError('任务不存在')
        path=self.exports_dir/key/'job.json'
        if not path.exists():
            raise ValueError('任务不存在')
        return read_json(path)

    def list(self):
        rows=[read_json(path) for path in self.exports_dir.glob('*/job.json')]
        return sorted((row for row in rows if not row.get('cleared_at')),
                      key=lambda x:x['created_at'],reverse=True)[:30]

    def clear_records(self,key=None):
        with self.record_lock:
            rows=[(self.exports_dir/key/'job.json',self.get(key))] if key is not None else [(path,read_json(path)) for path in self.exports_dir.glob('*/job.json')]
            if key is not None and rows[0][1]['status'] in ('queued','running'):
                raise ValueError('任务仍在处理中，请等待结束后清除记录')
            cleared=[]
            for path,row in rows:
                if row['status'] not in ('completed','partial','failed') or row.get('cleared_at'):
                    continue
                # Retain artifacts and the metadata needed for existing download
                # and PDF preview links; only remove the entry from the list.
                row['cleared_at']=datetime.now().astimezone().isoformat()
                write_json(path,row)
                cleared.append(row['id'])
            return {'cleared':len(cleared),'cleared_ids':cleared}

    def _start(self,kind,request):
        key=uuid4().hex
        folder=self.exports_dir/key
        folder.mkdir()
        job={'id':key,'kind':kind,'status':'queued','completed':0,'total':len(request.exam_ids),
             'created_at':datetime.now().astimezone().isoformat(),'request':request.model_dump(),
             'files':[],'errors':[],'warnings':[],'download_file':None}
        write_json(folder/'job.json',job)
        return job

    def export(self,request):
        if request.format=='source_pdf':
            job=self._start('export',request)
            source_items=[]
            for eid in request.exam_ids:
                row=self.catalogue.get(eid)
                resolved=self.catalogue.media.resolve_media(eid,'exam_pdf',row.get('_assets'))
                source_items.append((row['title'],resolved[0] if resolved else None))
            write_json(self.exports_dir/job['id']/'job.json',job)
            self.executor.submit(self._export_source_pdf,job,request,source_items)
            return job
        items,warnings=self.catalogue.selection(request)
        job=self._start('export',request)
        job['warnings']=warnings
        job['provenance']=[record for _,data in items for record in data.get('provenance',[])]
        write_json(self.exports_dir/job['id']/'job.json',job)
        self.executor.submit(self._export,job,request,items)
        return job

    def _append_extra_artifacts(self, folder, job, request):
        if getattr(request, 'include_answers', False):
            ans_ext = 'pdf' if request.format == 'source_pdf' else request.format
            collected = []
            for eid in request.exam_ids:
                row = self.catalogue.get(eid)
                units = collect_exam_answers(self.catalogue, eid, list(request.parts))
                if not units:
                    job['warnings'].append(f"{row['title']} 所选模块暂无结构化答案数据，已跳过答案导出")
                    continue
                collected.append((row['title'], units))
            if collected:
                answer_mode = getattr(request, 'answer_mode', 'detailed')
                suffix = '答案速查' if answer_mode == 'quick' else '答案解析'
                groups = [('试卷合集', collected)] if request.mode == 'merged' else [(t, [(t, u)]) for t, u in collected]
                for title, group in groups:
                    try:
                        stem = re.sub(r'[<>:"/\\|?*]', '_', title)
                        artifact = folder / f'{stem}_{suffix}.{ans_ext}'
                        if ans_ext == 'txt':
                            artifact.write_text(build_answer_text(group, answer_mode=answer_mode), encoding='utf-8')
                        elif ans_ext == 'docx':
                            build_answer_word(group, request.layout, artifact, answer_mode=answer_mode)
                        else:
                            tmp_docx = folder / f'{stem}_{suffix}_tmp.docx'
                            build_answer_word(group, request.layout, tmp_docx, answer_mode=answer_mode)
                            convert_pdf(tmp_docx, artifact)
                            tmp_docx.unlink(missing_ok=True)
                        job['files'].append(artifact.name)
                    except Exception as exc:
                        job['errors'].append({'title': f'{title}（答案导出）', 'message': str(exc)})

        if getattr(request, 'include_audio', False):
            seen_names = set(job['files'])
            for eid in request.exam_ids:
                row = self.catalogue.get(eid)
                resolved = self.catalogue.media.resolve_media(eid, 'audio', row.get('_assets'))
                if not resolved or not resolved[0].exists():
                    job['warnings'].append(f"{row['title']} 尚未关联听力音频，已跳过音频导出")
                    continue
                src_path = resolved[0]
                stem = re.sub(r'[<>:"/\\|?*]', '_', row['title'])
                name = f'{stem}_听力音频{src_path.suffix.lower()}'
                if name in seen_names:
                    name = f'{stem}_{eid}_听力音频{src_path.suffix.lower()}'
                try:
                    shutil.copy2(src_path, folder / name)
                    job['files'].append(name)
                    seen_names.add(name)
                except Exception as exc:
                    job['errors'].append({'title': f"{row['title']}（音频导出）", 'message': str(exc)})

    def _finalize_job(self,folder,job,request):
        job['status']='completed' if not job['errors'] else ('partial' if job['files'] else 'failed')
        if job['files']:
            if len(job['files'])==1:
                job['download_file']=job['files'][0]
            else:
                package=folder/'试卷导出.zip'
                with ZipFile(package,'w',ZIP_DEFLATED) as archive:
                    for name in job['files']:
                        archive.write(folder/name,name)
                    default_note='原始 PDF 直接导出，未修改原卷内容。' if request.format=='source_pdf' else '所选内容通过结构检查，仍建议核对识别文字。'
                    archive.writestr('导出说明.txt','\n'.join(job['warnings'] or [default_note]))
                    if job['errors']:
                        archive.writestr('未成功导出.txt','\n'.join(f"{r['title']}：{r['message']}" for r in job['errors']))
                job['download_file']=package.name
        job['finished_at']=datetime.now().astimezone().isoformat()
        write_json(folder/'job.json',job)
        if self.on_export_complete and job['status'] in ('completed', 'partial'):
            try:
                self.on_export_complete(request.exam_ids, job)
            except Exception:
                pass

    def _export_source_pdf(self,job,request,source_items):
        folder=self.exports_dir/job['id']
        job['status']='running'
        job['total']=1 if request.mode=='merged' else len(source_items)
        write_json(folder/'job.json',job)
        if request.mode=='merged':
            merged=fitz.open()
            try:
                for title,path in source_items:
                    if not path or not path.exists():
                        job['errors'].append({'title':title,'message':'尚未挂载原卷 PDF'})
                        continue
                    with fitz.open(path) as src:
                        merged.insert_pdf(src)
                if merged.page_count>0:
                    artifact=folder/'试卷合集_原卷.pdf'
                    merged.save(artifact)
                    job['files'].append(artifact.name)
            except Exception as exc:
                job['errors'].append({'title':'试卷合集','message':str(exc)})
            finally:
                merged.close()
            job['completed']=1
            write_json(folder/'job.json',job)
        else:
            for title,path in source_items:
                try:
                    if not path or not path.exists():
                        raise ValueError('尚未挂载原卷 PDF')
                    stem=re.sub(r'[<>:"/\\|?*]','_',title)
                    artifact=folder/f'{stem}_原卷.pdf'
                    shutil.copy2(path,artifact)
                    job['files'].append(artifact.name)
                except Exception as exc:
                    job['errors'].append({'title':title,'message':str(exc)})
                job['completed']+=1
                write_json(folder/'job.json',job)
        self._append_extra_artifacts(folder,job,request)
        self._finalize_job(folder,job,request)

    def _export(self,job,request,items):
        folder=self.exports_dir/job['id']
        job['status']='running'
        write_json(folder/'job.json',job)
        groups=[('试卷合集',items)] if request.mode=='merged' else [(title,[(title,data)]) for title,data in items]
        job['total']=len(groups)
        for title,group in groups:
            try:
                stem=re.sub(r'[<>:"/\\|?*]','_',title)
                artifact=folder/f'{stem}.{request.format}'
                if request.format=='txt':
                    artifact.write_text(text_document(group),encoding='utf-8')
                else:
                    docx=folder/f'{stem}.docx'
                    build_word(group,request.layout,docx,media_store=getattr(self.catalogue,'media',None))
                    if request.format=='pdf':
                        convert_pdf(docx,artifact)
                job['files'].append(artifact.name)
            except Exception as exc:
                job['errors'].append({'title':title,'message':str(exc)})
            job['completed']+=1
            write_json(folder/'job.json',job)
        self._append_extra_artifacts(folder,job,request)
        self._finalize_job(folder,job,request)

    def shutdown(self):
        self.executor.shutdown(wait=False,cancel_futures=True)
