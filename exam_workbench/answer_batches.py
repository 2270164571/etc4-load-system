"""Validate an explicit question/module matrix and publish its results together."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from datetime import datetime, timezone
from threading import Event
from . import answer_validation as check
from .answer_materials import find_material, fingerprint
from .answer_regeneration import content_of, regenerate
from .config import read_json, write_json


def _now():
    return datetime.now(timezone.utc).isoformat()


def validate_selections(service, key, request):
    row = service.catalogue.get(key)
    seen = set()
    targets = []
    for selection in request.selections:
        check.need(selection.unit_id not in seen, '同一材料只能提交一次，请合并选择')
        seen.add(selection.unit_id)
        unit = find_material(row, selection.unit_id)
        check.need(unit['available'], unit['unavailable_reason'])
        existing = service.document(key, unit)
        ready = existing and not existing['stale']
        content = content_of(existing['result'], unit['part']) if ready else {}
        reading = unit['part'].startswith('reading_')
        shared = {'material', 'word_bank'} if unit['part']=='reading_a' else {'material'} if reading else {'guide'} if unit['part']=='writing' else set()
        item_modules = {'answers', 'options'} if unit['part']=='reading_c' else {'answers'} if reading else {'sentences', 'vocabulary'}
        lookup = {q['id']: q for q in unit['questions']} if reading else {s['sentence_id']: s for s in content.get('sentence_analysis', [])}
        answers = {a['number']: a for a in content.get('answers', [])}
        check.need(len(selection.modules)==len(set(selection.modules)) and set(selection.modules)<=shared, '材料共享模块选择无效或重复')
        ids = set()
        for item in selection.items:
            check.need(item.id not in ids and item.id in lookup, '题目或句子编号无效或重复')
            ids.add(item.id)
            check.need(len(item.modules)==len(set(item.modules)) and set(item.modules)<=item_modules, '题目或句子模块选择无效或重复')
            if not selection.full:
                if reading:
                    has_answer = lookup[item.id]['number'] in answers
                    check.need(unit['part']!='reading_a' or has_answer, '选词填空需要先整篇确定答案，再更新单题解析')
                    check.need('options' not in item.modules or has_answer or 'answers' in item.modules, '生成选项释义需要已有答案，或同时选择该题答案解析')
                else:
                    check.need(ready, '逐句更新需要已有且未过期的参考译文或范文')
        if not selection.full:
            check.need(not existing or ready, '原文已更新，请选择整篇重新生成')
            if 'material' in selection.modules and unit['part']=='reading_a':
                check.need(all(q['number'] in answers for q in unit['questions']), '选词填空译文需要先确定全部填空答案')
            if 'guide' in selection.modules:
                check.need(bool(content.get('sample_essay', {}).get('paragraphs')), '审题与思路需要已有参考范文')
        check.need(selection.full or selection.modules or selection.items, '每篇材料至少选择一个生成内容')
        targets.append({**selection.model_dump(), 'title': unit['title'], 'part': unit['part'],
                        'source_hash': unit['source_hash'],
                        'base_document_hash': fingerprint(existing) if existing else None})
    return targets


def partial_result(service, run, unit, settings, target, result):
    by_module = {}
    for item in target['items']:
        for module in item['modules']:
            by_module.setdefault(module, set()).add(item['id'])
    actions = []
    for module in target['modules']:
        if module=='guide': actions.append((module, None, False))
    both = by_module.get('answers', set()) & by_module.get('options', set())
    for module, ids, include in [('answers', by_module.get('answers',set())-both,False),('answers',both,True),('options',by_module.get('options',set())-both,False)]:
        if ids: actions.append((module, ids, include))
    for module in target['modules']:
        if module!='guide': actions.append((module, None, False))
    for module in ('sentences','vocabulary'):
        if by_module.get(module): actions.append((module,by_module[module],False))
    completed = 0
    batch_meta = run.get('_batch') or {}
    for module, ids, include in actions:
        local = dict(run, scope='module', module=module, completed=0, total=0, include_options=include)
        local['_batch'] = {**batch_meta, 'base': batch_meta.get('base', 0) + completed}
        result = regenerate(service, local, unit, settings, result, ids)
        completed += local['completed']
    run['completed'] = completed
    run['total'] = completed
    return result


def generate_batch(service, run, settings):
    from .answers import BatchAborted, GenerationCancelled

    row = service.catalogue.get(run['exam_id'])
    work_items = []
    for index, target in enumerate(run['selections']):
        service._check_cancel(run)
        unit = find_material(row, target['unit_id'])
        check.need(unit['source_hash'] == target['source_hash'], '原文发生变化，请刷新选择表后重试')
        existing = service.document(run['exam_id'], unit)
        check.need((fingerprint(existing) if existing else None) == target['base_document_hash'], '已保存内容发生变化，请刷新后重试')
        work_items.append((index, target, unit, existing))

    with service.lock:
        if not run.get('tasks'):
            run['tasks'] = [
                {
                    'unit_id': unit['id'],
                    'title': unit['title'],
                    'part': unit['part'],
                    'status': 'queued',
                    'stage': '等待生成',
                    'completed': 0,
                    'total': 0,
                    'error': None,
                    'started_at': None,
                    'finished_at': None,
                }
                for _, _, unit, _ in work_items
            ]
        worker_count = max(1, min(len(work_items), 6))
        run['parallel_workers'] = worker_count
    service._write(run)

    abort_event = Event()

    def run_one(index, target, unit, existing):
        local = {
            'id': run['id'],
            'exam_id': run['exam_id'],
            'unit_id': unit['id'],
            'scope': 'unit',
            'question_id': None,
            'module': None,
            'source_hash': unit['source_hash'],
            'status': 'running',
            'stage': '正在准备材料',
            'completed': 0,
            'total': 0,
            'model': run['model'],
            'prompt_version': run['prompt_version'],
            'cancel_requested': False,
            '_abort_event': abort_event,
            '_batch': {'parent': run, 'unit_id': unit['id'], 'base': 0},
        }
        service._check_cancel(local)
        service._write(local)
        try:
            if target['full']:
                if unit['part'].startswith('reading_'):
                    result = service._reading(local, unit, settings)
                elif unit['part'] == 'translation':
                    result = service._translation(local, unit, settings)
                else:
                    result = service._writing(local, unit, row, settings)
            else:
                result = deepcopy(existing['result']) if existing else ({'passages': [{}]} if unit['part'] == 'reading_c' else {})
                result = partial_result(service, local, unit, settings, target, result)
            service._check_cancel(local)
            local['status'] = 'completed'
            local['stage'] = '已生成待保存'
            local['total'] = max(local['total'], local['completed'])
            local['finished_at'] = _now()
            service._write(local)
            return index, target, unit, result, None
        except GenerationCancelled:
            local['status'] = 'cancelled'
            local['stage'] = '已停止生成'
            local['finished_at'] = _now()
            service._write(local)
            raise
        except BatchAborted:
            local['status'] = 'cancelled'
            local['stage'] = '已中止'
            local['finished_at'] = _now()
            service._write(local)
            raise
        except Exception as exc:
            err_msg = str(exc) if isinstance(exc, ValueError) else '生成未完成，请检查模型设置后重试'
            local['status'] = 'failed'
            local['stage'] = '生成失败'
            local['error'] = err_msg
            local['finished_at'] = _now()
            service._write(local)
            return index, target, unit, None, err_msg

    results_by_index = {}
    cancelled_error = None
    with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix='exam-answer-unit') as pool:
        futures = [pool.submit(run_one, index, target, unit, existing) for index, target, unit, existing in work_items]
        for future in as_completed(futures):
            try:
                index, target, unit, result, err_msg = future.result()
                results_by_index[index] = (target, unit, result, err_msg)
            except GenerationCancelled as exc:
                abort_event.set()
                cancelled_error = exc
            except BatchAborted:
                pass

    if cancelled_error is not None:
        raise cancelled_error

    service._check_cancel(run)
    ordered = [results_by_index[i] for i in sorted(results_by_index)]
    succeeded = [(target, unit, result) for target, unit, result, err_msg in ordered if result is not None]
    failed = [(target, unit, err_msg) for target, unit, result, err_msg in ordered if result is None]

    if succeeded:
        with service.lock:
            for target, unit, result in succeeded:
                service._check_cancel(run)
                current = find_material(service.catalogue.get(run['exam_id']), unit['id'])
                check.need(current['source_hash'] == target['source_hash'], '原文发生变化，本次组合生成未覆盖结果')
                existing = service.document(run['exam_id'], current)
                check.need((fingerprint(existing) if existing else None) == target['base_document_hash'], '已保存内容发生变化，本次组合生成未覆盖结果')
            written = []
            try:
                for target, unit, result in succeeded:
                    previous = service.repo.get_local_answer(run['exam_id'], unit['id'])
                    content = content_of(result, unit['part'])
                    answers = content.get('answers', [])
                    result.update(schema_version='1.0', exam_id=run['exam_id'], part=unit['part'], answer_source='model_generated',
                                  review_status='needs_review' if any(a.get('option_label', a.get('paragraph_label')) is None for a in answers) else 'pending')
                    document = {'exam_id': run['exam_id'], 'unit_id': unit['id'], 'source_hash': unit['source_hash'],
                                'model': settings['model'], 'created_at': run['created_at'], 'prompt_version': run['prompt_version'], 'result': result}
                    service.repo.save_local_answer(run['exam_id'], unit['id'], document)
                    written.append((unit['id'], previous))
            except Exception:
                for uid, previous in reversed(written):
                    if previous is None:
                        service.repo.delete_local_answer(run['exam_id'], uid)
                    else:
                        service.repo.save_local_answer(run['exam_id'], uid, previous)
                raise
            for task in run.get('tasks', []):
                if task['status'] == 'completed':
                    task['stage'] = '已生成并保存'

    with service.lock:
        run['completed'] = sum(t['completed'] for t in run.get('tasks', []))
        run['total'] = sum(t['total'] for t in run.get('tasks', []))
        if failed and succeeded:
            run['status'] = 'partial'
            run['stage'] = f'部分完成（{len(succeeded)} 项已保存，{len(failed)} 项失败）'
            run['error'] = '；'.join(f"{unit['title']}：{err_msg}" for _, unit, err_msg in failed)
        elif failed:
            run['status'] = 'failed'
            run['stage'] = '组合生成未完成'
            run['error'] = '；'.join(f"{unit['title']}：{err_msg}" for _, unit, err_msg in failed)
        else:
            run['status'] = 'completed'
            run['stage'] = '所选内容已生成并保存'
            run['error'] = None
