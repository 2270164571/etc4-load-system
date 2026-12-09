"""Persistent preparation, reviewed previews and resumable EL article submissions."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import re
from threading import RLock
from uuid import uuid4

from .config import EL_IMPORTS, read_json, write_json
from .el_client import ElError, ElSessions
from .el_materials import article_units, source_stamp, convert_article, body_hash, choice_stamp, PART_NAMES

IMPORTS = EL_IMPORTS
BUSY = ('preparing', 'importing')
RETRYABLE = ('READY', 'FAILED', 'UNKNOWN')


def now():
    return datetime.now(timezone.utc).isoformat()


class ImportStopped(Exception):
    pass


def validate_batch(data, batch):
    """Do not confirm a write unless all returned identities and counts agree."""
    results = data.get('items')
    if not isinstance(results, list) or len(results) != len(batch):
        raise ElError('EL 批次响应条数不符，本批结果待确认，可重试', code='EL_RESPONSE', uncertain=True)
    counts = {'CREATED': 0, 'SKIPPED_DUPLICATE': 0, 'FAILED': 0}
    for index, (result, item) in enumerate(zip(results, batch)):
        if (not isinstance(result, dict) or type(result.get('index')) is not int or result['index'] != index
                or result.get('sourceId') != item['id'] or result.get('status') not in counts):
            raise ElError('EL 批次响应标识不符，本批结果待确认，可重试', code='EL_RESPONSE', uncertain=True)
        if result['status'] != 'FAILED' and not re.fullmatch(r'[0-9a-fA-F]{64}', str(result.get('contentHash', ''))):
            raise ElError('EL 返回的文章标识无效，本批结果待确认，可重试', code='EL_RESPONSE', uncertain=True)
        counts[result['status']] += 1
    expected = {'total': len(batch), 'successCount': counts['CREATED'],
                'duplicateCount': counts['SKIPPED_DUPLICATE'], 'failureCount': counts['FAILED']}
    if any(type(data.get(k)) is not int or data[k] != v for k, v in expected.items()):
        raise ElError('EL 批次响应计数不符，本批结果待确认，可重试', code='EL_RESPONSE', uncertain=True)
    return results


class ElImportService:
    def __init__(self, catalogue, answers, imports_dir=None):
        self.catalogue, self.answers = catalogue, answers
        self.imports_dir = (imports_dir or IMPORTS).resolve()
        self.lock = RLock()
        self.sessions = ElSessions()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='el-import')
        for path in (self.imports_dir / 'tasks').glob('*.json'):
            task = read_json(path)
            if task['status'] in BUSY:
                for item in task['items']:
                    if item['status'] == 'SENDING':
                        item.update(status='UNKNOWN', message='服务重启前本批结果未确认，可重新登录后重试')
                task.update(status='paused', stage='服务重启，任务已暂停；请重新登录后继续或重新准备', cancel_requested=False)
                self._save(task)

    def _path(self, task_id):
        if not re.fullmatch(r'[0-9a-f]{32}', task_id):
            raise ValueError('导入任务编号无效')
        return self.imports_dir / 'tasks' / (task_id + '.json')

    def read(self, task_id):
        with self.lock:
            path = self._path(task_id)
            if not path.is_file():
                raise ValueError('导入任务不存在')
            return read_json(path)

    def _save(self, task):
        with self.lock:
            path = self._path(task['id'])
            if path.is_file() and read_json(path).get('cancel_requested'):
                task['cancel_requested'] = True
            task['updated_at'] = now()
            write_json(path, task)

    def list(self):
        with self.lock:
            tasks = [read_json(p) for p in (self.imports_dir / 'tasks').glob('*.json')]
        return [{k: v for k, v in task.items() if k != 'items'} | {'item_count': len(task['items']), 'items_summary': {'done': sum(1 for i in task['items'] if i.get('status') in ('IMPORTED', 'DUPLICATE')), 'failed': sum(1 for i in task['items'] if i.get('status') in ('FAILED', 'BLOCKED', 'UNKNOWN'))}}
                for task in sorted(tasks, key=lambda t: t['created_at'], reverse=True)
                if not task.get('cleared_at')][:30]

    def _checkpoint(self, task):
        if self.read(task['id']).get('cancel_requested'):
            raise ImportStopped()

    def prepare(self, request):
        if len(set(request.exam_ids)) != len(request.exam_ids) or len(set(request.parts)) != len(request.parts):
            raise ValueError('试卷和阅读板块不能重复选择')
        rows = {key: self.catalogue.get(key) for key in request.exam_ids}
        items = []
        for row in rows.values():
            for unit_id in article_units(row, request.parts):
                part = unit_id.split('-')[0]
                suffix = f' · 第 {int(unit_id.split("-")[1]) + 1} 篇' if part == 'reading_c' else ''
                items.append({'id': f'{row["id"]}:{unit_id}', 'exam_id': row['id'], 'unit_id': unit_id,
                              'part': part, 'exam_title': row['title'], 'label': PART_NAMES[part] + suffix,
                              'source_hash': source_stamp(row, unit_id), 'article': None, 'body_hash': None,
                              'answer_source': None, 'answer_hash': None, 'status': 'WAITING', 'message': '等待准备正文',
                              'contentHash': None, 'errorCode': None, 'attempts': 0})
        task = {'id': uuid4().hex, 'status': 'preparing', 'stage': '正在准备阅读文章',
                'created_at': now(), 'updated_at': now(), 'finished_at': None, 'error': None,
                'cancel_requested': False, 'target': None, 'request': request.model_dump(), 'items': items}
        with self.lock:
            self._save(task)
            response = deepcopy(task)
            self.executor.submit(self._prepare, task, rows, request.generate_missing)
        return response

    def _prepare(self, task, rows, generate_missing):
        try:
            for position, item in enumerate(task['items']):
                self._checkpoint(task)
                row = rows[item['exam_id']]
                prefix = f'{position + 1}/{len(task["items"])} · {item["exam_title"]} · {item["label"]}'

                def progress(stage):
                    task['stage'] = prefix + ' · ' + stage
                    self._save(task)

                progress('准备正文')
                try:
                    unit, answers, source = None, None, None
                    if item['part'] == 'reading_a':
                        unit, answers, source = self.answers.reading_a_choices(
                            row, lambda: self._checkpoint(task), progress, generate_missing)
                    article = convert_article(row, item['unit_id'], unit, answers)
                    current = self.catalogue.get(item['exam_id'])
                    if source_stamp(current, item['unit_id']) != item['source_hash']:
                        raise ValueError('原文在准备期间发生变化，请重新准备')
                    item.update(article=article, body_hash=body_hash(article), answer_source=source,
                                answer_hash=choice_stamp(answers) if answers is not None else None,
                                status='READY', message='正文已就绪')
                except ImportStopped:
                    raise
                except Exception as error:
                    item.update(status='BLOCKED', message=str(error) if isinstance(error, ValueError)
                                else '正文准备失败，请检查材料后重新准备')
                self._save(task)
            task.update(status='ready', stage='文章已准备，请预览正文并登录 EL 后导入')
        except ImportStopped:
            task.update(status='cancelled', stage='已停止准备；未完成的文章可重新准备')
        except Exception:
            task.update(status='failed', stage='准备未完成，请重新准备', error='正文准备未完成')
        self._save(task)

    def start(self, task_id, session_id, item_ids=None):
        session = self.sessions.get(session_id)
        with session.lock:
            self.sessions.ensure(session)
        with self.lock:
            task = self.read(task_id)
            if task['status'] in BUSY:
                raise ValueError('当前任务仍在处理中，请等待完成或先停止')
            target = session.target()
            if task['target'] and any(task['target'].get(k) != target.get(k)
                                      for k in ('base_url', 'user_id', 'tenant_id')):
                raise ValueError('该任务已绑定其他 EL 地址或账号，请登录原账号继续；切换目标需重新准备')
            allowed = {item['id'] for item in task['items'] if item['status'] in RETRYABLE and item['article']}
            chosen = list(allowed) if item_ids is None else item_ids
            if not chosen or len(set(chosen)) != len(chosen) or not set(chosen).issubset(allowed):
                raise ValueError('请选择已就绪、失败或结果待确认的文章；成功和重复文章无需重试')
            task.update(status='importing', stage='正在导入 EL', error=None, finished_at=None,
                        target=target, cancel_requested=False)
            # Clear an earlier stop request before starting a new worker.
            write_json(self._path(task_id), task)
            response = deepcopy(task)
            self.executor.submit(self._import, task, session_id, set(chosen))
            return response

    def _import(self, task, session_id, chosen):
        try:
            candidates = [item for item in task['items'] if item['id'] in chosen]
            for offset in range(0, len(candidates), 20):
                self._checkpoint(task)
                batch = []
                for item in candidates[offset:offset + 20]:
                    try:
                        current = self.catalogue.get(item['exam_id'])
                        if source_stamp(current, item['unit_id']) != item['source_hash']:
                            raise ValueError('原文已更新，请重新准备文章后导入')
                        if item['part'] == 'reading_a':
                            _, latest, _ = self.answers.reading_a_choices(
                                current, lambda: self._checkpoint(task), lambda stage: None, generate_missing=False)
                            if choice_stamp(latest) != item.get('answer_hash'):
                                raise ValueError('选词填空答案已更新，请重新准备并预览回填正文')
                        batch.append(item)
                    except ValueError as error:
                        item.update(status='BLOCKED', message=str(error))
                if not batch:
                    self._save(task)
                    continue
                task['stage'] = f'正在提交第 {offset // 20 + 1} 批 · 本批 {len(batch)} 篇'
                for item in batch:
                    item.update(status='SENDING', message='正在提交，等待 EL 确认', attempts=item['attempts'] + 1)
                self._save(task)
                try:
                    data = self.sessions.batch(session_id, [{'sourceId': item['id'], 'article': item['article']} for item in batch])
                    results = validate_batch(data, batch)
                except ElError as error:
                    for item in batch:
                        item.update(status='UNKNOWN' if error.uncertain else 'FAILED', message=str(error), errorCode=error.code)
                    task.update(status='paused', stage='导入已暂停，请检查提示后重试', error=str(error))
                    self._save(task)
                    return
                for item, result in zip(batch, results):
                    item.update(status=result['status'], contentHash=result.get('contentHash'),
                                errorCode=result.get('errorCode'), message=result.get('message') or result['status'])
                self._save(task)
                if any(item.get('errorCode') == 'AUTHZ_2001' for item in batch):
                    task.update(status='paused', stage='EL 上传权限已变化，请检查账号后继续', error='EL 上传权限已变化')
                    self._save(task)
                    return
            task.update(status='completed', stage='本次导入已结束', finished_at=now())
        except ImportStopped:
            task.update(status='paused', stage='已停止导入，已确认的结果已保存')
        except Exception:
            for item in task['items']:
                if item['status'] == 'SENDING':
                    item.update(status='UNKNOWN', message='本批结果未确认，可以重试')
            task.update(status='paused', stage='导入意外中断，可重试未确认文章', error='导入意外中断')
        self._save(task)

    def cancel(self, task_id):
        with self.lock:
            task = self.read(task_id)
            if task['status'] in BUSY:
                task.update(cancel_requested=True, stage='正在停止，当前请求结束后保存结果')
                self._save(task)
            return task

    def clear_records(self, task_id=None):
        with self.lock:
            if task_id is not None:
                path = self._path(task_id)
                if not path.is_file():
                    raise ValueError('导入任务不存在')
                rows = [(path, read_json(path))]
                if rows[0][1].get('status') in BUSY:
                    raise ValueError('任务仍在处理中，请等待结束后清除记录')
                allowed = ('completed', 'partial', 'failed', 'cancelled', 'ready', 'paused')
            else:
                rows = [(path, read_json(path)) for path in (self.imports_dir / 'tasks').glob('*.json')]
                allowed = ('completed', 'partial', 'failed', 'cancelled')
            cleared = []
            for path, row in rows:
                if row.get('status') not in allowed or row.get('cleared_at'):
                    continue
                row['cleared_at'] = now()
                write_json(path, row)
                cleared.append(row['id'])
            return {'cleared': len(cleared), 'cleared_ids': cleared}

    def shutdown(self):
        with self.lock:
            for task in self.list():
                if task['status'] in BUSY:
                    self.cancel(task['id'])
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.sessions.clear()
