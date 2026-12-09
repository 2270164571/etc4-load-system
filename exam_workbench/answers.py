"""Persistent, source-bound answer generation with small, validated model calls."""
import base64
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
import time
from uuid import uuid4
import re
from .config import ANSWER_RUNS, LOCAL_ANSWERS, LOCAL_CONFIG, read_json, write_json
from .core.config_store import WorkbenchConfigStore
from .core.paths import ensure_data_dirs, get_data_dir
from .repository import OverlayRepository
from .answer_materials import materials, find_material, english_sentences, completed_paragraphs, fingerprint
from .answer_regeneration import validate_request, regenerate
from .answer_batches import validate_selections, generate_batch
from .answer_prompting import messages, PROMPT_VERSION
from .answer_contracts import output_contract
from .answer_provider import request_json
from .llm_provider import ModelOutputTruncated, validate_settings, sanitize_public_settings
from . import answer_validation as check

ANSWERS = LOCAL_ANSWERS
SETTINGS_PATH = LOCAL_CONFIG / 'ai_settings.json'


def now():
    return datetime.now(timezone.utc).isoformat()


class GenerationCancelled(Exception):
    pass


class BatchAborted(Exception):
    pass


class AnswerService:
    def __init__(self, catalogue, default_settings, data_dir=None, *, repo=None, config_store=None):
        self.catalogue, self.default_settings = catalogue, default_settings
        base = get_data_dir(data_dir)
        paths = ensure_data_dirs(base)
        self.repo = repo or OverlayRepository(base)
        self.config_store = config_store or WorkbenchConfigStore(paths['local_config'])
        self.answers_dir = self.repo.local_answers_dir
        self.runs_dir = paths['answer_runs']
        self.choices_cache_dir = paths['el_choices_cache']
        self.settings_path = self.config_store.ai_settings_path
        self.lock = self.repo.lock
        self.retry_delay = 1.0
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='exam-answers')
        for path in self.runs_dir.glob('*/*.json'):
            run = read_json(path)
            if run['status'] in ('queued', 'running'):
                run.update(status='failed', error='服务重启中断了生成，请重新发起。', finished_at=now())
                write_json(path, run)

    def shutdown(self):
        self.executor.shutdown(wait=False, cancel_futures=True)

    def settings(self, public=True):
        value = self.config_store.read_ai_settings(self.default_settings())
        return sanitize_public_settings(value) if public else value

    def save_settings(self, request):
        with self.lock:
            value = request.model_dump(exclude={'clear_key'})
            value['api_key'] = ('' if request.clear_key else request.api_key if request.api_key is not None
                                else self.settings(False).get('api_key', ''))
            self.config_store.write_ai_settings(validate_settings(value))
        return self.settings()

    def test_settings(self):
        result = request_json(self.settings(False), [{'role': 'system', 'content': 'Return only JSON: {"ok":true}.'},
                                                     {'role': 'user', 'content': 'Connection test.'}])
        check.need(result.get('ok') is True, '已连接模型，但没有返回有效的 JSON 测试结果')
        return {'connected': True, 'message': '模型连接正常，可以生成答案。'}

    def _key(self, key):
        check.need(bool(re.fullmatch(r'cet[46]-20\d{2}-\d{2}-[123]', key)), '试卷编号无效')
        return key

    def _run_path(self, key, run_id):
        check.need(bool(re.fullmatch(r'[a-f0-9]{32}', run_id)), '生成任务编号无效')
        return self.runs_dir / self._key(key) / (run_id + '.json')

    def _document_path(self, key, unit_id):
        check.need(bool(re.fullmatch(r'reading_[ab]|reading_c-\d+|translation|writing', unit_id)), '材料编号无效')
        return self.answers_dir / self._key(key) / (unit_id + '.json')

    def read_run(self, key, run_id):
        with self.lock:
            path = self._run_path(key, run_id)
            if not path.is_file():
                raise ValueError('生成任务不存在')
            return read_json(path)

    def runs(self, key):
        self._key(key)
        return sorted([read_json(p) for p in (self.runs_dir / key).glob('*.json')],
                      key=lambda r: r['created_at'], reverse=True)[:12]

    def list_all_runs(self, limit=30):
        with self.lock:
            rows = [read_json(p) for p in self.runs_dir.glob('*/*.json')]
        return sorted(
            (r for r in rows if not r.get('cleared_at')),
            key=lambda r: r.get('created_at', ''),
            reverse=True,
        )[:limit]

    def cancel_by_id(self, run_id):
        if not re.fullmatch(r'[a-f0-9]{32}', run_id):
            raise ValueError('生成任务不存在')
        with self.lock:
            for path in self.runs_dir.glob(f'*/{run_id}.json'):
                run = read_json(path)
                return self.cancel(run['exam_id'], run_id)
        raise ValueError('生成任务不存在')

    def clear_runs(self, run_id=None):
        with self.lock:
            if run_id is not None:
                if not re.fullmatch(r'[a-f0-9]{32}', run_id):
                    raise ValueError('生成任务不存在')
                matches = list(self.runs_dir.glob(f'*/{run_id}.json'))
                if not matches:
                    raise ValueError('生成任务不存在')
                rows = [(matches[0], read_json(matches[0]))]
                if rows[0][1].get('status') in ('queued', 'running'):
                    raise ValueError('任务仍在处理中，请等待结束后清除记录')
            else:
                rows = [(path, read_json(path)) for path in self.runs_dir.glob('*/*.json')]
            cleared = []
            for path, row in rows:
                if row.get('status') not in ('completed', 'partial', 'failed', 'cancelled') or row.get('cleared_at'):
                    continue
                row['cleared_at'] = now()
                write_json(path, row)
                cleared.append(row['id'])
            return {'cleared': len(cleared), 'cleared_ids': cleared}

    def document(self, key, unit, row=None):
        value = self.repo.get_local_answer(key, unit['id'])
        if isinstance(value, dict):
            return {**value, 'stale': value.get('source_hash') != unit['source_hash'], 'answer_layer': 'local'}
        exam_row = row if row is not None else self.catalogue.get(key)
        official_answers = (exam_row or {}).get('_official_answers') or {}
        official_doc = official_answers.get(unit['id'])
        if isinstance(official_doc, dict):
            off_hash = official_doc.get('source_hash')
            return {
                **official_doc,
                'stale': bool(off_hash and off_hash != unit['source_hash']),
                'answer_layer': 'official',
            }
        return None

    def reading_a_choices(self, row, checkpoint, progress, generate_missing=True):
        """Resolve only word-bank choices, without replacing a full learning document."""
        from .el_materials import validated_choices, word_bank_source
        key = row['id']
        unit = find_material(row, 'reading_a')
        word_bank_source(unit)
        checkpoint()
        document = self.document(key, unit, row=row)
        path = self.choices_cache_dir / self._key(key) / 'reading_a.json'
        legacy_path = self.answers_dir / 'choices' / self._key(key) / 'reading_a.json'
        cached = read_json(path) if path.is_file() else (read_json(legacy_path) if legacy_path.is_file() else None)
        for value, source in ((document, 'saved_answers'), (cached, 'model_generated')):
            if value and value.get('source_hash') == unit['source_hash']:
                try:
                    answers = validated_choices(unit, value['result'].get('answers', []))
                    return unit, answers, source
                except ValueError:
                    pass
        check.need(generate_missing, '缺少当前原文的完整答案，请勾选自动补齐或先在答案页生成')
        check.need(unit['available'], unit['unavailable_reason'])
        settings = validate_settings(self.settings(False))
        with self.lock:
            check.need(not any(r['status'] in ('queued', 'running') for r in self.runs(key)),
                       '这套试卷已有答案生成任务，请等待完成后重新准备')
            run = {'id': uuid4().hex, 'exam_id': key, 'unit_id': 'reading_a', 'scope': 'choices',
                   'question_id': None, 'module': None, 'source_hash': unit['source_hash'],
                   'status': 'running', 'stage': '为 EL 导入准备选词填空答案', 'completed': 0, 'total': 2,
                   'created_at': now(), 'finished_at': None, 'error': None, 'model': settings['model'],
                   'prompt_version': PROMPT_VERSION, 'cancel_requested': False}
            self._write(run)
        try:
            payload = {'part': 'reading_a', 'paragraphs': unit['paragraphs'],
                       'questions': [{k: v for k, v in q.items() if k != 'options'} for q in unit['questions']],
                       'word_bank': unit['source'].get('word_bank', []),
                       'directions': unit['source'].get('directions', '')}
            checkpoint(); progress('确定选词填空答案')
            solved = self._call(run, settings, 'reading_a_solve', payload,
                                lambda value: check.choices(value, unit, unit['questions']), '确定选词填空答案')
            checkpoint(); progress('复核选词填空答案')
            reviewed = self._call(run, settings, 'review', {**payload, 'proposed_answers': solved},
                                  lambda value: check.choices(value, unit, unit['questions']), '复核选词填空答案')
            checkpoint()
            answers = validated_choices(unit, reviewed)
            with self.lock:
                current = find_material(self.catalogue.get(key), 'reading_a')
                check.need(current['source_hash'] == unit['source_hash'], '原文已更新，请重新准备文章')
                write_json(path, {'source_hash': unit['source_hash'], 'model': settings['model'],
                                  'created_at': now(), 'result': {'answers': answers, 'answer_source': 'model_generated'}})
            run.update(status='completed', stage='选词填空答案已准备', finished_at=now())
            return unit, answers, 'model_generated'
        except Exception as error:
            run.update(status='failed', stage='选词填空答案未完成', finished_at=now(),
                       error=str(error) if isinstance(error, ValueError) else '答案准备已停止')
            raise
        finally:
            self._write(run)

    def workspace(self, key):
        row = self.catalogue.get(key)
        units = materials(row, media_store=getattr(self.catalogue, 'media', None))
        return {
            'exam': {k: row[k] for k in ('id', 'title', 'level', 'year', 'month', 'set_number')},
            'units': units,
            'documents': {u['id']: self.document(key, u, row=row) for u in units},
            'runs': self.runs(key),
        }

    def save_manual_document(self, key, unit_id, result_data):
        check.need(isinstance(result_data, dict), '答案数据必须为对象')
        with self.lock:
            row = self.catalogue.get(key)
            unit = find_material(row, unit_id)
            existing = self.document(key, unit, row=row)
            base_result = deepcopy((existing or {}).get('result') or {})
            merged = {**base_result, **deepcopy(result_data)}
            merged.update(
                schema_version=str(merged.get('schema_version') or '1.0'),
                exam_id=key,
                part=unit['part'],
                answer_source='user_edit',
                review_status=str(merged.get('review_status') or 'reviewed'),
            )
            doc = {
                'exam_id': key,
                'unit_id': unit['id'],
                'source_hash': unit['source_hash'],
                'model': 'user_edit',
                'created_at': (existing or {}).get('created_at') or now(),
                'updated_at': now(),
                'prompt_version': (existing or {}).get('prompt_version') or PROMPT_VERSION,
                'result': merged,
            }
            self.repo.save_local_answer(key, unit['id'], doc)
            return self.document(key, unit, row=row)

    def revert_local_document(self, key, unit_id):
        with self.lock:
            row = self.catalogue.get(key)
            unit = find_material(row, unit_id)
            deleted = self.repo.delete_local_answer(key, unit['id'])
            ov = self.repo.get_override(key)
            if ov and unit['id'] in (ov.get('conflict_answer_units') or []):
                ov['conflict_answer_units'] = [u for u in ov['conflict_answer_units'] if u != unit['id']]
                if not ov['conflict_answer_units'] and not ov.get('conflict_parts'):
                    ov['sync_status'] = 'local_ahead' if ov.get('parts_data') else 'up_to_date'
                if ov.get('parts_data') or ov.get('conflict_parts') or ov.get('conflict_answer_units'):
                    self.repo.save_override(key, ov)
                else:
                    self.repo.delete_override(key)
            return {
                'deleted': deleted,
                'unit_id': unit['id'],
                'document': self.document(key, unit, row=row),
            }

    def submit(self, key, request):
        with self.lock:
            row = self.catalogue.get(key)
            unit = find_material(row, request.unit_id)
            check.need(unit['available'], unit['unavailable_reason'])
            check.need(not any(r['status'] in ('queued', 'running') for r in self.runs(key)),
                       '这套试卷已有生成任务，请等待完成或停止当前任务。')
            if request.scope == 'question':
                check.need(unit['part'] in ('reading_b', 'reading_c'), '该题型需要整篇生成以保持答案一致')
                check.need(any(q['id'] == request.question_id for q in unit['questions']), '当前题号不存在')
            base_document_hash = validate_request(self, key, unit, request)
            settings = validate_settings(self.settings(False))
            run = {'id': uuid4().hex, 'exam_id': key, 'unit_id': unit['id'], 'scope': request.scope,
                   'question_id': request.question_id, 'module': request.module, 'source_hash': unit['source_hash'],
                   'base_document_hash': base_document_hash,
                   'parallel_workers': 1,
                   'tasks': [{'unit_id': unit['id'], 'title': unit['title'], 'part': unit['part'],
                              'status': 'queued', 'stage': '等待生成', 'completed': 0, 'total': 0,
                              'error': None, 'started_at': None, 'finished_at': None}],
                   'status': 'queued', 'stage': '等待生成', 'completed': 0, 'total': 0,
                   'created_at': now(), 'finished_at': None, 'error': None,
                   'model': settings['model'], 'prompt_version': PROMPT_VERSION, 'cancel_requested': False}
            self._write(run)
            self.executor.submit(self._generate, run, unit, row, settings)
            return run

    def cancel(self, key, run_id):
        with self.lock:
            run = self.read_run(key, run_id)
            if run['status'] in ('queued', 'running'):
                run['cancel_requested'] = True
                run['stage'] = '正在停止，当前请求结束后停止'
                self._write(run)
            return run

    def submit_batch(self, key, request):
        with self.lock:
            check.need(not any(r['status'] in ('queued','running') for r in self.runs(key)), '这套试卷已有生成任务，请等待完成或停止当前任务')
            targets = validate_selections(self,key,request)
            settings = validate_settings(self.settings(False))
            tasks = [{'unit_id': t['unit_id'], 'title': t['title'], 'part': t['part'],
                      'status': 'queued', 'stage': '等待生成', 'completed': 0, 'total': 0,
                      'error': None, 'started_at': None, 'finished_at': None} for t in targets]
            run = {'id':uuid4().hex,'exam_id':key,'unit_id':targets[0]['unit_id'],'scope':'batch','question_id':None,'module':None,
                   'selections':targets,'parallel_workers':max(1,min(len(targets),6)),'tasks':tasks,
                   'status':'queued','stage':'等待组合生成','completed':0,'total':0,'created_at':now(),
                   'finished_at':None,'error':None,'model':settings['model'],'prompt_version':PROMPT_VERSION,'cancel_requested':False}
            self._write(run)
            self.executor.submit(self._generate_batch,run,settings)
            return run

    def _generate_batch(self, run, settings):
        try:
            with self.lock:
                run['status']='running'
                run['stage']='正在启动多线程生成' if len(run.get('selections',[]))>1 else '正在准备生成'
            self._write(run)
            generate_batch(self,run,settings)
            with self.lock:
                run['finished_at']=now()
        except GenerationCancelled:
            with self.lock:
                for task in run.get('tasks', []):
                    if task['status'] in ('queued', 'running'):
                        task.update(status='cancelled', stage='已停止生成', finished_at=now())
                run.update(status='cancelled',stage='已停止组合生成',finished_at=now())
        except Exception as error:
            message = str(error) if isinstance(error, ValueError) else '组合生成未完成，请检查模型设置后重试'
            with self.lock:
                for task in run.get('tasks', []):
                    if task['status'] in ('queued', 'running'):
                        task.update(status='failed', stage='生成失败', error=message, finished_at=now())
                run.update(status='failed',stage='组合生成未完成',finished_at=now(),error=message)
        self._write(run)

    def _write(self, run):
        with self.lock:
            path = self._run_path(run['exam_id'], run['id'])
            if path.is_file() and read_json(path).get('cancel_requested'):
                run['cancel_requested'] = True
            batch = run.get('_batch')
            if batch and 'parent' in batch:
                parent = batch['parent']
                if run.get('cancel_requested'):
                    parent['cancel_requested'] = True
                unit_id = batch['unit_id']
                base = batch.get('base', 0)
                task = next((t for t in parent.get('tasks', []) if t['unit_id'] == unit_id), None)
                if task is not None:
                    task['stage'] = run['stage']
                    task['completed'] = base + run['completed']
                    task['total'] = base + max(run['total'], run['completed'])
                    if run.get('status') in ('completed', 'failed', 'cancelled'):
                        task['status'] = run['status']
                        if run.get('error') is not None:
                            task['error'] = run['error']
                        if run.get('finished_at'):
                            task['finished_at'] = run['finished_at']
                    else:
                        task['status'] = 'running'
                        if not task.get('started_at'):
                            task['started_at'] = now()
                tasks = parent.get('tasks', [])
                if tasks:
                    parent['completed'] = sum(t['completed'] for t in tasks)
                    parent['total'] = sum(t['total'] for t in tasks)
                    if parent.get('status') == 'running' and not parent.get('cancel_requested'):
                        running_tasks = [t for t in tasks if t['status'] == 'running']
                        done_count = sum(1 for t in tasks if t['status'] == 'completed')
                        if len(running_tasks) > 1:
                            parent['stage'] = f'多线程并行生成中（{len(running_tasks)} 个题型进行中，已完成 {done_count}/{len(tasks)}）'
                        elif len(running_tasks) == 1:
                            parent['stage'] = f'{running_tasks[0]["title"]} · {running_tasks[0]["stage"]}'
                value = {k: v for k, v in parent.items() if not k.startswith('_')}
                write_json(path, value)
                return
            if run.get('scope') != 'batch' and run.get('tasks'):
                task = run['tasks'][0]
                task['status'] = run['status']
                task['stage'] = run['stage']
                task['completed'] = run['completed']
                task['total'] = max(run['total'], run['completed'])
                task['error'] = run.get('error')
                if run['status'] == 'running' and not task.get('started_at'):
                    task['started_at'] = now()
                if run.get('finished_at'):
                    task['finished_at'] = run['finished_at']
            value = {k: v for k, v in run.items() if not k.startswith('_')}
            batch = value.pop('_batch', None)
            if batch:
                value.update(scope='batch', unit_id=batch['unit_id'], completed=batch['base'] + run['completed'],
                             total=batch['base'] + run['total'], stage=f'{batch["title"]} · {batch["position"]}/{batch["count"]} · {run["stage"]}')
            write_json(path, value)

    def _check_cancel(self, run):
        abort_event = run.get('_abort_event')
        if abort_event is not None and abort_event.is_set():
            raise BatchAborted()
        if self.read_run(run['exam_id'], run['id']).get('cancel_requested'):
            raise GenerationCancelled()

    def _sleep_checked(self, run, seconds):
        if seconds <= 0:
            self._check_cancel(run)
            return
        deadline = time.monotonic() + seconds
        while True:
            self._check_cancel(run)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(0.2, remaining))

    @staticmethod
    def _is_transient_error(message):
        if message.startswith('无法连接'):
            return True
        if message.startswith('模型接口返回 HTTP '):
            match = re.search(r'HTTP (\d{3})', message)
            return bool(match and int(match.group(1)) in (429, 500, 502, 503, 504))
        return False

    def _call(self, run, settings, name, payload, validate, stage, images=None):
        feedback = None
        previous_output = None
        schema = output_contract(name, payload)
        format_retries = 0
        network_retries = 0
        while True:
            self._check_cancel(run)
            if network_retries:
                run['stage'] = f'{stage} · 网络波动重试 ({network_retries}/2)'
            elif format_retries:
                run['stage'] = f'{stage} · 修正格式重试 ({format_retries}/2)'
            else:
                run['stage'] = stage
            self._write(run)
            value = None
            try:
                task = {**payload, 'previous_invalid_output': previous_output} if previous_output is not None else payload
                value = request_json(settings, messages(name, task, feedback, schema), images, schema,
                                     reasoning=name.endswith('_solve') or name == 'review')
                self._check_cancel(run)
                result = validate(value)
            except ValueError as error:
                message = str(error)
                if self._is_transient_error(message):
                    if network_retries >= 2:
                        raise
                    network_retries += 1
                    self._sleep_checked(run, self.retry_delay * network_retries)
                    continue
                if message.startswith('模型接口返回 HTTP '):
                    raise
                if format_retries >= 2:
                    raise
                format_retries += 1
                if isinstance(error, ModelOutputTruncated):
                    feedback = '上次输出因长度超出上限被截断，请大幅精简每题 reason_zh 和 translation_zh 的说明文字，只保留关键依据，确保输出完整闭合的 JSON 对象。'
                else:
                    feedback = message
                previous_output = value
                continue
            run['completed'] += 1
            self._write(run)
            return result

    def _reading(self, run, unit, settings):
        existing = self.document(run['exam_id'], unit)
        previous = deepcopy(existing['result']) if existing and not existing['stale'] else {}
        if unit['part'] == 'reading_c':
            previous = (previous.get('passages') or [{}])[0]
        questions = [q for q in unit['questions'] if run['scope'] == 'unit' or q['id'] == run['question_id']]
        reuse_material = run['scope'] == 'question' and bool(previous.get('paragraph_analysis'))
        batches = [unit['paragraphs'][i:i+2] for i in range(0, len(unit['paragraphs']), 2)]
        banks = unit['source'].get('word_bank', [])
        bank_batches = [banks[i:i+5] for i in range(0, len(banks), 5)] if unit['part'] == 'reading_a' else []
        task_questions = [{key: value for key, value in question.items() if key != 'options'}
                          for question in questions] if unit['part'] == 'reading_a' else questions
        solve_chunks = ([questions[i:i+5] for i in range(0, len(questions), 5)]
                        if unit['part'] == 'reading_b' and len(questions) > 5 else [questions])
        run['total'] = 2 * len(solve_chunks) + len(questions) + len(bank_batches) + (0 if reuse_material else len(batches))
        payload = {'part': unit['part'], 'paragraphs': unit['paragraphs'], 'questions': task_questions,
                   'word_bank': banks, 'directions': unit['source'].get('directions', '')}
        verified = []
        chunk_total = len(solve_chunks)
        for chunk_index, chunk in enumerate(solve_chunks):
            chunk_questions = ([{key: value for key, value in question.items() if key != 'options'}
                                for question in chunk] if unit['part'] == 'reading_a' else chunk)
            chunk_payload = {**payload, 'questions': chunk_questions}
            suffix = f' {chunk_index+1}/{chunk_total}' if chunk_total > 1 else ''
            solved_chunk = self._call(run, settings, unit['part'] + '_solve', chunk_payload,
                                      lambda value, q=chunk: check.choices(value, unit, q),
                                      f'先确定答案{suffix}')
            verified_chunk = self._call(run, settings, 'review', {**chunk_payload, 'proposed_answers': solved_chunk},
                                        lambda value, q=chunk: check.choices(value, unit, q),
                                        f'独立复核答案与证据{suffix}')
            verified.extend(verified_chunk)
        article = completed_paragraphs(unit, verified) if unit['part'] == 'reading_a' else unit['paragraphs']
        batches = [article[i:i+2] for i in range(0, len(article), 2)]
        content = {'answers': [], 'paragraph_analysis': [], 'passage_summary_zh': ''}
        if reuse_material:
            content['paragraph_analysis'] = previous['paragraph_analysis']
            content['passage_summary_zh'] = previous.get('passage_summary_zh', previous.get('summary_zh', ''))
        else:
            for i, batch in enumerate(batches):
                def validate(value):
                    return check.paragraphs(value, batch), value['passage_summary_zh']
                translated, summary = self._call(run, settings, 'material',
                    {'full_article': article, 'batch_paragraphs': batch}, validate,
                    f'翻译材料 {i+1} / {len(batches)}')
                content['paragraph_analysis'].extend(translated)
                content['passage_summary_zh'] = summary
        if bank_batches:
            content['word_bank_analysis'] = []
            for i, batch in enumerate(bank_batches):
                content['word_bank_analysis'].extend(self._call(run, settings, 'word_bank',
                    {'article': unit['paragraphs'], 'word_bank': batch}, lambda value: check.bank(value, batch),
                    f'解释全部词库 {i+1} / {len(bank_batches)}'))
        for i, question in enumerate(questions):
            locked = next(a for a in verified if a['number'] == question['number'])
            answer = self._call(run, settings, unit['part'] + '_explain',
                {**payload, 'questions': None, 'question': question, 'locked_answer': locked},
                lambda value: check.explanation(value, unit, question, locked),
                f'解析第 {question["number"]} 题 · {i+1} / {len(questions)}')
            content['answers'].append(answer)
        if run['scope'] == 'question':
            current = {a['number']: a for a in previous.get('answers', [])}
            current.update({a['number']: a for a in content['answers']})
            content['answers'] = [current[n] for n in sorted(current)]
        if unit['part'] == 'reading_c':
            content['passage_label'] = unit['source'].get('label', '')
            content['summary_zh'] = content.pop('passage_summary_zh')
            return {'passages': [content]}
        return content

    def _sentence_details(self, run, settings, sources, context, result):
        result['sentence_analysis'], result['vocabulary'] = [], []
        vocab = {}
        for index, source in enumerate(sources):
            item = self._call(run, settings, 'sentence', {'part': run['unit_id'], **source, 'context': context},
                             lambda value: check.sentence(value, {**source,'part':run['unit_id']}), f'逐句解析 {index+1} / {len(sources)}')
            ids = []
            for entry in item.pop('vocabulary', []):
                key = (entry['term_en'].lower(), entry['part_of_speech'], entry['meaning_in_context_zh'])
                if key not in vocab:
                    entry['id'] = f'v{len(vocab)+1}'
                    vocab[key] = entry['id']
                    result['vocabulary'].append(entry)
                ids.append(vocab[key])
            item.update({k: v for k, v in source.items() if k != 'source_text'})
            item['vocabulary_ids'] = ids
            result['sentence_analysis'].append(item)
        check.need(bool(result['vocabulary']), '缺少重点词汇释义，请重新生成')
        return result

    def _translation(self, run, unit, settings):
        payload = {'source_sentences': unit['source_sentences']}
        run['total'] = 2 + len(unit['source_sentences'])
        translated = self._call(run, settings, 'translation', payload,
            lambda value: check.translated_units(value, unit['source_sentences']), '生成完整参考译文')
        translated = self._call(run, settings, 'translation', {**payload, 'proposed_units': translated},
            lambda value: check.translated_units(value, unit['source_sentences']), '核对译文信息、数字与逻辑')
        run['total'] = 2 + len(translated)
        reference = []
        for index in range(len(unit['paragraphs'])):
            reference.append({'paragraph_index': index, 'text_en': ' '.join(t['translation_en'] for t in translated
                                                                              if t['paragraph_index'] == index)})
        source_text = {s['id']: s['text'] for s in unit['source_sentences']}
        sources = [{'sentence_id': t['unit_id'], 'unit_id': t['unit_id'], 'paragraph_index': t['paragraph_index'],
                    'source_sentence_ids': t['source_sentence_ids'], 'sentence_en': t['translation_en'],
                    'translation_en': t['translation_en'],
                    'source_text': ''.join(source_text[i] for i in t['source_sentence_ids'])} for t in translated]
        return self._sentence_details(run, settings, sources, payload, {'reference_translation': reference})

    def _writing(self, run, unit, row, settings):
        images = []
        if unit['source'].get('figures'):
            from .figures import figure_path
            media_store = getattr(self.catalogue, 'media', None)
            for figure in row['_data']['writing']['figures']:
                images.append(base64.b64encode(figure_path(figure, media_store=media_store).read_bytes()).decode())
        payload = {'directions': unit['source'].get('directions', ''), 'supplied_limits': unit['word_limit'],
                   'figures': unit['source'].get('figures', [])}
        run['total'] = 2
        draft = self._call(run, settings, 'writing', payload, lambda value: check.essay(value, unit['word_limit']),
                           '审题并生成写作思路与范文', images)
        result = self._call(run, settings, 'writing', {**payload, 'proposed_essay': draft},
                           lambda value: check.essay(value, unit['word_limit']), '复核范文题意、结构与字数', images)
        sources = []
        for p in result['sample_essay']['paragraphs']:
            for i, sentence in enumerate(english_sentences(p['text_en'])):
                sources.append({'sentence_id': f'{p["paragraph_id"]}-s{i+1}', 'paragraph_id': p['paragraph_id'],
                                'sentence_en': sentence})
        run['total'] = 2 + len(sources)
        result = self._sentence_details(run, settings, sources, {'writing_plan': result['writing_plan'],
                                                'sample_essay': result['sample_essay']}, result)
        for p in result['sample_essay']['paragraphs']:
            p['translation_zh'] = ''.join(s['translation_zh'] for s in result['sentence_analysis']
                                          if s['paragraph_id'] == p['paragraph_id'])
        return result

    def _generate(self, run, unit, row, settings):
        try:
            self._check_cancel(run)
            run['status'] = 'running'; self._write(run)
            if run['scope'] in ('module', 'sentence'):
                result = regenerate(self, run, unit, settings)
            elif unit['part'].startswith('reading_'):
                result = self._reading(run, unit, settings)
            elif unit['part'] == 'translation':
                result = self._translation(run, unit, settings)
            else:
                result = self._writing(run, unit, row, settings)
            self._check_cancel(run)
            with self.lock:
                self._check_cancel(run)
                current = find_material(self.catalogue.get(run['exam_id']), unit['id'])
                check.need(current['source_hash'] == unit['source_hash'], '原文已更新，本次结果未覆盖已保存答案，请重新生成。')
                if run.get('base_document_hash'):
                    latest = self.document(run['exam_id'], unit)
                    check.need(latest and fingerprint(latest) == run['base_document_hash'], '已保存内容发生变化，本次更新未覆盖结果，请刷新后重试')
                answer_items=result.get('answers',(result.get('passages') or [{}])[0].get('answers',[]))
                review='needs_review' if any(a.get('option_label',a.get('paragraph_label')) is None for a in answer_items) else 'pending'
                result.update(schema_version='1.0', exam_id=run['exam_id'], part=unit['part'],
                              answer_source='model_generated', review_status=review)
                self.repo.save_local_answer(run['exam_id'], unit['id'], {
                    'exam_id': run['exam_id'], 'unit_id': unit['id'], 'source_hash': unit['source_hash'],
                    'model': settings['model'], 'created_at': now(), 'prompt_version': PROMPT_VERSION, 'result': result})
                run.update(status='completed', stage='答案已生成并保存', finished_at=now())
                self._write(run)
        except GenerationCancelled:
            run.update(status='cancelled', stage='已停止生成', finished_at=now())
        except Exception as error:
            run.update(status='failed', stage='生成未完成', finished_at=now(),
                       error=str(error) if isinstance(error, ValueError) else '生成未完成，请检查模型设置后重试。')
        self._write(run)
