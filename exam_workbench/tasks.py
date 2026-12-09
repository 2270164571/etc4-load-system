"""Unified task center aggregation for user-side asynchronous tasks."""
from __future__ import annotations

from typing import Any


EXPORT_FORMAT_LABELS = {
    'docx': 'Word 导出',
    'pdf': 'PDF 导出',
    'source_pdf': '原卷 PDF 导出',
    'txt': 'TXT 导出',
}

EXPORT_STATUS_LABELS = {
    'queued': '等待处理',
    'running': '正在生成',
    'completed': '已完成',
    'partial': '部分完成',
    'failed': '未完成',
}

EL_STATUS_MAP = {
    'preparing': 'running',
    'importing': 'running',
    'ready': 'ready',
    'paused': 'paused',
    'completed': 'completed',
    'partial': 'partial',
    'failed': 'failed',
    'cancelled': 'cancelled',
}

ANSWER_SCOPE_LABELS = {
    'unit': '整篇生成',
    'question': '单题生成',
    'module': '模块生成',
    'batch': '批量生成',
}

ACTIVE_STATUSES = {'queued', 'running', 'ready', 'paused'}
TERMINAL_STATUSES = {'completed', 'partial', 'failed', 'cancelled'}


def _pct(completed: int, total: int, status: str) -> int:
    if total > 0:
        return max(0, min(100, round((completed / total) * 100)))
    return 100 if status == 'completed' else 0


class TaskCenterService:
    """Aggregates user-side export, answer generation, EL import, and SpeakLab TTS tasks."""

    def __init__(self, *, jobs, answers, el_imports, speaklab, catalogue):
        self.jobs = jobs
        self.answers = answers
        self.el_imports = el_imports
        self.speaklab = speaklab
        self.catalogue = catalogue

    def _exam_title(self, exam_id: str) -> str:
        try:
            return str(self.catalogue.get(exam_id).get('title') or exam_id)
        except Exception:
            return exam_id

    def _export_items(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for job in self.jobs.list():
            req = job.get('request') or {}
            fmt = str(req.get('format') or '')
            mode = '合集' if req.get('mode') == 'merged' else '分卷'
            exam_ids = req.get('exam_ids') or []
            status = str(job.get('status') or 'queued')
            completed = int(job.get('completed') or 0)
            total = int(job.get('total') or 0)
            errors = [
                f"{err.get('title')}：{err.get('message')}"
                for err in (job.get('errors') or [])
                if err.get('message')
            ]
            items.append({
                'id': job['id'],
                'category': 'export',
                'title': EXPORT_FORMAT_LABELS.get(fmt, f'{fmt.upper()} 导出' if fmt else '文件导出'),
                'subtitle': f'{mode} · {len(exam_ids)} 份试卷',
                'status': status,
                'stage': EXPORT_STATUS_LABELS.get(status, status),
                'completed': completed,
                'total': total,
                'progress_pct': _pct(completed, total, status),
                'created_at': job.get('created_at') or '',
                'finished_at': job.get('finished_at'),
                'error': job.get('error'),
                'errors': errors,
                'download_url': f"/api/jobs/{job['id']}/download" if job.get('download_file') else None,
                'route': '/export' if status in ('queued', 'running') else None,
                'can_cancel': False,
                'can_clear': status in TERMINAL_STATUSES,
            })
        return items

    def _answer_items(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for run in self.answers.list_all_runs(limit=30):
            status = str(run.get('status') or 'queued')
            exam_id = str(run.get('exam_id') or '')
            scope = str(run.get('scope') or 'unit')
            completed = int(run.get('completed') or 0)
            total = int(run.get('total') or 0)
            model = str(run.get('model') or '')
            scope_label = ANSWER_SCOPE_LABELS.get(scope, scope)
            subtitle = f'{scope_label} · {model}' if model else scope_label
            errors = [
                f"{t.get('title')}：{t.get('error')}"
                for t in (run.get('tasks') or [])
                if t.get('error')
            ]
            items.append({
                'id': run['id'],
                'category': 'answer',
                'title': f'{self._exam_title(exam_id)} · AI 答案',
                'subtitle': subtitle,
                'status': status,
                'stage': str(run.get('stage') or ''),
                'completed': completed,
                'total': total,
                'progress_pct': _pct(completed, total, status),
                'created_at': run.get('created_at') or '',
                'finished_at': run.get('finished_at'),
                'error': run.get('error'),
                'errors': errors,
                'download_url': None,
                'route': f'/answers/{exam_id}' if exam_id else None,
                'can_cancel': status in ('queued', 'running') and not run.get('cancel_requested'),
                'can_clear': status in TERMINAL_STATUSES,
            })
        return items

    def _el_import_items(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for task in self.el_imports.list():
            raw_status = str(task.get('status') or 'preparing')
            status = EL_STATUS_MAP.get(raw_status, 'running')
            total = int(task.get('item_count') or 0)
            summary = task.get('items_summary') or {}
            completed = int(summary.get('done') or 0)
            req = task.get('request') or {}
            exam_count = len(req.get('exam_ids') or [])
            items.append({
                'id': task['id'],
                'category': 'el_import',
                'title': 'EL 阅读导入',
                'subtitle': f'{exam_count} 份试卷 · {total} 篇文章',
                'status': status,
                'stage': str(task.get('stage') or ''),
                'completed': completed,
                'total': total,
                'progress_pct': _pct(completed, total, status),
                'created_at': task.get('created_at') or '',
                'finished_at': task.get('finished_at'),
                'error': task.get('error'),
                'errors': [],
                'download_url': None,
                'route': None,
                'can_cancel': raw_status in ('preparing', 'importing') and not task.get('cancel_requested'),
                'can_clear': status in TERMINAL_STATUSES,
            })
        return items

    def _speaklab_tts_items(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for task in self.speaklab.list_tts_tasks():
            status = str(task.get('status') or 'running')
            done_chunks = int(task.get('done_chunks') or 0)
            total_chunks = int(task.get('total_chunks') or 0)
            pct = int(task.get('pct') or 0)
            stage = '正在分段合成语音' if status == 'running' else ('合成完成' if status == 'completed' else '合成失败')
            items.append({
                'id': task['id'],
                'category': 'speaklab_tts',
                'title': f"{task.get('speech_title') or '演讲稿'} · 批量语音",
                'subtitle': f'共 {total_chunks} 个音频分段',
                'status': status,
                'stage': stage,
                'completed': done_chunks,
                'total': total_chunks,
                'progress_pct': pct if status == 'running' else (100 if status == 'completed' else 0),
                'created_at': task.get('created_at') or '',
                'finished_at': task.get('finished_at'),
                'error': task.get('error'),
                'errors': [],
                'download_url': None,
                'route': '/speaklab',
                'can_cancel': False,
                'can_clear': status in TERMINAL_STATUSES,
            })
        return items

    def list_tasks(self) -> dict[str, Any]:
        all_items = (
            self._export_items()
            + self._answer_items()
            + self._el_import_items()
            + self._speaklab_tts_items()
        )
        all_items.sort(key=lambda item: item.get('created_at') or '', reverse=True)
        by_category = {'export': 0, 'answer': 0, 'el_import': 0, 'speaklab_tts': 0}
        active = 0
        for item in all_items:
            cat = item['category']
            if cat in by_category:
                by_category[cat] += 1
            if item['status'] in ACTIVE_STATUSES:
                active += 1
        return {
            'items': all_items,
            'counts': {
                'total': len(all_items),
                'active': active,
                'by_category': by_category,
            },
        }

    def cancel_task(self, category: str, task_id: str) -> dict[str, Any]:
        if category == 'answer':
            return self.answers.cancel_by_id(task_id)
        if category == 'el_import':
            return self.el_imports.cancel(task_id)
        raise ValueError('该类型任务不支持取消')

    def clear_tasks(self, category: str | None = None, task_id: str | None = None) -> dict[str, Any]:
        if task_id is not None and not category:
            raise ValueError('清除单条任务时必须指定任务类型')
        total_cleared = 0
        cleared_ids: list[str] = []
        if category in (None, 'export'):
            res = self.jobs.clear_records(task_id if category == 'export' else None)
            total_cleared += res['cleared']
            cleared_ids.extend(res['cleared_ids'])
        if category in (None, 'answer'):
            res = self.answers.clear_runs(task_id if category == 'answer' else None)
            total_cleared += res['cleared']
            cleared_ids.extend(res['cleared_ids'])
        if category in (None, 'el_import'):
            res = self.el_imports.clear_records(task_id if category == 'el_import' else None)
            total_cleared += res['cleared']
            cleared_ids.extend(res['cleared_ids'])
        if category in (None, 'speaklab_tts'):
            res = self.speaklab.clear_tts_tasks(task_id if category == 'speaklab_tts' else None)
            total_cleared += res['cleared']
            cleared_ids.extend(res['cleared_ids'])
        if category not in (None, 'export', 'answer', 'el_import', 'speaklab_tts'):
            raise ValueError('未知的任务类型')
        return {'cleared': total_cleared, 'cleared_ids': cleared_ids}
