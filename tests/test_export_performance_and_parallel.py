import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from exam_workbench.catalogue import Catalogue
from exam_workbench.jobs import JobManager
from exam_workbench.pdf import convert_pdfs
from exam_workbench.schemas import ExportRequest, Layout


class _FakeMedia:
    def __init__(self, audio_path: Path | None = None):
        self.audio_path = audio_path

    def resolve_media(self, eid, kind, assets=None):
        if kind == 'audio' and self.audio_path is not None:
            return (self.audio_path, None, {})
        return None


class _FakeCatalogue:
    def __init__(self, count: int, audio_path: Path | None = None):
        self.media = _FakeMedia(audio_path)
        self.rows = {}
        for idx in range(count):
            eid = f'cet4_2025_06_set{idx + 1}'
            self.rows[eid] = {
                'id': eid,
                'title': f'2025.06 四级 · 第 {idx + 1} 套',
                '_data': {'writing': {'title': 'Writing', 'prompt': f'Essay {idx + 1}'}},
                'parts': {'writing': {'available': True, 'issues': [], 'label': '作文'}},
                'omissions': [],
            }

    def get(self, eid):
        return self.rows[eid]

    def selection(self, request):
        return [(self.rows[eid]['title'], self.rows[eid]['_data']) for eid in request.exam_ids], []


class ExportParallelAndPerformanceTests(unittest.TestCase):
    def test_parallel_export_respects_max_workers_and_single_exam_uses_one(self):
        catalogue = _FakeCatalogue(5)
        with tempfile.TemporaryDirectory() as tmp:
            manager = JobManager(catalogue, exports_dir=Path(tmp), max_workers=3)
            try:
                active = 0
                peak = 0
                counter_lock = threading.Lock()

                def fake_text_doc(group):
                    nonlocal active, peak
                    with counter_lock:
                        active += 1
                        peak = max(peak, active)
                    time.sleep(0.06)
                    with counter_lock:
                        active -= 1
                    return f'content:{group[0][0]}'

                with patch('exam_workbench.jobs.text_document', side_effect=fake_text_doc):
                    # 1. Single exam: peak concurrency should be 1
                    req_one = ExportRequest(
                        exam_ids=['cet4_2025_06_set1'],
                        parts=['writing'],
                        format='txt',
                        mode='separate',
                        layout=Layout(),
                    )
                    job_one = manager.export(req_one)
                    for _ in range(100):
                        cur = manager.get(job_one['id'])
                        if cur['status'] in ('completed', 'partial', 'failed'):
                            break
                        time.sleep(0.02)
                    self.assertEqual(cur['status'], 'completed')
                    self.assertEqual(peak, 1)

                    # 2. Five exams with max_workers=3: peak should be > 1 and <= 3
                    peak = 0
                    req_five = ExportRequest(
                        exam_ids=[f'cet4_2025_06_set{i}' for i in range(1, 6)],
                        parts=['writing'],
                        format='txt',
                        mode='separate',
                        layout=Layout(),
                    )
                    job_five = manager.export(req_five)
                    for _ in range(150):
                        cur = manager.get(job_five['id'])
                        if cur['status'] in ('completed', 'partial', 'failed'):
                            break
                        time.sleep(0.02)
                    self.assertEqual(cur['status'], 'completed')
                    self.assertEqual(cur['completed'], 5)
                    self.assertEqual(len(cur['files']), 5)
                    self.assertGreater(peak, 1)
                    self.assertLessEqual(peak, 3)
            finally:
                manager.shutdown()

    def test_batch_pdf_conversion_called_once_for_multiple_exams(self):
        catalogue = _FakeCatalogue(3)
        with tempfile.TemporaryDirectory() as tmp:
            manager = JobManager(catalogue, exports_dir=Path(tmp), max_workers=3)
            try:
                batch_calls = []

                def fake_build_word(group, layout, path, media_store=None):
                    Path(path).write_bytes(b'docx-bytes')

                def fake_convert_pdfs(pairs):
                    batch_calls.append(pairs)
                    outcomes = {}
                    for _, dst in pairs:
                        Path(dst).write_bytes(b'%PDF-1.4\n')
                        outcomes[Path(dst)] = None
                    return outcomes

                with patch('exam_workbench.jobs.build_word', side_effect=fake_build_word), \
                     patch('exam_workbench.jobs.convert_pdfs', side_effect=fake_convert_pdfs):
                    req = ExportRequest(
                        exam_ids=[f'cet4_2025_06_set{i}' for i in range(1, 4)],
                        parts=['writing'],
                        format='pdf',
                        mode='separate',
                        layout=Layout(),
                    )
                    job = manager.export(req)
                    for _ in range(150):
                        cur = manager.get(job['id'])
                        if cur['status'] in ('completed', 'partial', 'failed'):
                            break
                        time.sleep(0.02)
                self.assertEqual(cur['status'], 'completed')
                self.assertEqual(cur['completed'], 3)
                self.assertEqual(len(batch_calls), 1)
                self.assertEqual(len(batch_calls[0]), 3)
                zip_path = Path(tmp) / job['id'] / cur['download_file']
                with ZipFile(zip_path, 'r') as zf:
                    for info in zf.infolist():
                        if info.filename.endswith('.pdf'):
                            self.assertEqual(info.compress_type, ZIP_STORED)
                        else:
                            self.assertEqual(info.compress_type, ZIP_DEFLATED)
            finally:
                manager.shutdown()

    def test_zip_stores_audio_and_deflates_txt(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio_src = Path(tmp) / 'sample.mp3'
            audio_src.write_bytes(b'ID3-fake-mp3-data' * 100)
            catalogue = _FakeCatalogue(1, audio_path=audio_src)
            manager = JobManager(catalogue, exports_dir=Path(tmp) / 'exports', max_workers=2)
            try:
                with patch('exam_workbench.jobs.text_document', return_value='plain text'):
                    req = ExportRequest(
                        exam_ids=['cet4_2025_06_set1'],
                        parts=['writing'],
                        format='txt',
                        mode='separate',
                        include_audio=True,
                        layout=Layout(),
                    )
                    job = manager.export(req)
                    for _ in range(100):
                        cur = manager.get(job['id'])
                        if cur['status'] in ('completed', 'partial', 'failed'):
                            break
                        time.sleep(0.02)
                self.assertEqual(cur['status'], 'completed')
                zip_path = Path(tmp) / 'exports' / job['id'] / cur['download_file']
                with ZipFile(zip_path, 'r') as zf:
                    types = {info.filename: info.compress_type for info in zf.infolist()}
                self.assertEqual(types['2025.06 四级 · 第 1 套_听力音频.mp3'], ZIP_STORED)
                self.assertEqual(types['2025.06 四级 · 第 1 套.txt'], ZIP_DEFLATED)
            finally:
                manager.shutdown()

    def test_catalogue_selection_only_copies_selected_items(self):
        cat = Catalogue.__new__(Catalogue)
        cat.lock = threading.RLock()
        cat.items = {
            'exam_a': {
                'id': 'exam_a',
                'title': 'Exam A',
                '_data': {'writing': {'prompt': 'A'}},
                'parts': {'writing': {'available': True, 'issues': [], 'label': '作文'}},
                'omissions': [],
                'provenance': [],
            },
            'exam_b': {
                'id': 'exam_b',
                'title': 'Exam B',
                '_data': {'writing': {'prompt': 'B'}},
                'parts': {'writing': {'available': True, 'issues': [], 'label': '作文'}},
                'omissions': [],
                'provenance': [],
            },
        }
        req = SimpleNamespace(
            exam_ids=['exam_a'],
            parts=['writing'],
            completion_mode='original',
            completion_choices=[],
            allow_warnings=False,
        )
        copied_ids = []
        import copy as pycopy
        real_deepcopy = pycopy.deepcopy

        def spy_deepcopy(obj, *args, **kwargs):
            if isinstance(obj, dict) and 'id' in obj and '_data' in obj:
                copied_ids.append(obj['id'])
            return real_deepcopy(obj, *args, **kwargs)

        with patch('exam_workbench.catalogue.deepcopy', side_effect=spy_deepcopy):
            selected, warnings = cat.selection(req)
        self.assertEqual(warnings, [])
        self.assertEqual(len(selected), 1)
        self.assertEqual(copied_ids, ['exam_a'])

    def test_convert_pdfs_empty_returns_empty_dict(self):
        self.assertEqual(convert_pdfs([]), {})


if __name__ == '__main__':
    unittest.main()
