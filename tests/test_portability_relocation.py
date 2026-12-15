"""End-to-end tests verifying relative-path portability and zero-error project relocation."""
from __future__ import annotations

import json
import shutil
import sys
import unittest
from pathlib import Path

import fitz
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from exam_workbench.app import create_app
from exam_workbench.core.config_store import WorkbenchConfigStore
from exam_workbench.core.paths import resolve_portable_path, to_portable_path
from exam_workbench.exam_parts import sha256_bytes
from exam_workbench.region_ocr import extract_part_from_regions


def _make_sample_release(releases_dir: Path, exam_id: str = 'cet4-2025-06-1') -> None:
    releases_dir.mkdir(parents=True, exist_ok=True)
    (releases_dir / 'patches').mkdir(parents=True, exist_ok=True)
    doc = {
        'exam_id': exam_id,
        'revision': 1,
        'version': 'v1.0',
        'metadata': {
            'id': exam_id,
            'level': 'cet4',
            'year': 2025,
            'month': 6,
            'set_number': 1,
            'title': '2025.06 四级 · 第 1 套',
        },
        'official': {
            'writing': {
                'part_prefix': 'Part I',
                'part_title': 'Writing',
                'time_info': '(30 minutes)',
                'directions': 'Write an essay about portability.',
                'figures': [],
            },
            'listening': {'part_prefix': 'Part II', 'part_title': 'Listening', 'time_info': '(25 minutes)'},
            'reading': {'part_prefix': 'Part III', 'part_title': 'Reading', 'time_info': '(40 minutes)'},
            'translation': {
                'part_prefix': 'Part IV',
                'part_title': 'Translation',
                'time_info': '(30 minutes)',
                'directions': 'Translate into English.',
                'content': ['相对路径让项目迁移零报错。'],
            },
        },
        'answers': {},
        'omission_specs': [],
        'assets': {},
    }
    raw = json.dumps(doc, ensure_ascii=False, indent=2).encode('utf-8')
    (releases_dir / 'patches' / f'{exam_id}.json').write_bytes(raw)
    manifest = {
        'release_id': 'rel-portable-1',
        'release_version': 'v1',
        'published_at': '2026-12-06T00:00:00Z',
        'exam_count': 1,
        'exams': [
            {
                'exam_id': exam_id,
                'revision': 1,
                'version': 'v1.0',
                'content_sha256': sha256_bytes(raw),
                'patch_path': f'patches/{exam_id}.json',
            }
        ],
        'domains': {},
    }
    (releases_dir / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')


class PortabilityRelocationTests(unittest.TestCase):
    def test_portable_path_normalization_and_auto_healing(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            project_root = Path(tmp) / 'moved_workspace'
            (project_root / 'admin_platform' / 'data' / 'releases' / 'current').mkdir(parents=True)
            (project_root / 'workbench_data' / 'models' / 'Qwen3-ASR-0.6B').mkdir(parents=True)

            # 1. Path inside project_root normalizes to POSIX relative path
            inside = project_root / 'admin_platform' / 'data' / 'releases' / 'current'
            self.assertEqual(to_portable_path(inside, base=project_root), 'admin_platform/data/releases/current')

            # 2. Stale absolute path from a moved old drive auto-heals to current project_root
            stale_old = r'Z:\old_drive\legacy_folder\admin_platform\data\releases\current'
            self.assertEqual(to_portable_path(stale_old, base=project_root), 'admin_platform/data/releases/current')
            self.assertEqual(
                resolve_portable_path(stale_old, base=project_root),
                (project_root / 'admin_platform' / 'data' / 'releases' / 'current').resolve(),
            )

            # 3. ConfigStore persists relative paths and auto-heals stale sync_channel.json on read
            cfg_dir = project_root / 'workbench_data' / 'local' / 'config'
            store = WorkbenchConfigStore(cfg_dir, project_root=project_root)
            store.sync_path.parent.mkdir(parents=True, exist_ok=True)
            store.sync_path.write_text(
                json.dumps(
                    {
                        'mode': 'local_dir',
                        'releases_dir': r'Z:\old_drive\old_name\admin_platform\data\releases\current',
                        'inbox_dir': r'Z:\old_drive\old_name\admin_platform\data\remote_inbox',
                    }
                ),
                encoding='utf-8',
            )
            loaded = store.get_sync_settings()
            self.assertEqual(loaded['releases_dir'], 'admin_platform/data/releases/current')
            self.assertEqual(loaded['inbox_dir'], 'admin_platform/data/remote_inbox')

    def test_project_directory_move_zero_errors(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            pos_a = tmp_path / 'location_A' / '四六级工作台'
            pos_b = tmp_path / 'location_B' / 'moved_workbench'
            rel_a = pos_a / 'admin_platform' / 'data' / 'releases' / 'current'
            inbox_a = pos_a / 'admin_platform' / 'data' / 'remote_inbox'
            data_a = pos_a / 'workbench_data'
            _make_sample_release(rel_a)
            inbox_a.mkdir(parents=True, exist_ok=True)

            app_a = create_app(data_dir=data_a, auto_bootstrap=False)
            app_a.state.config_store.project_root = pos_a.resolve()
            app_a.state.config_store.save_sync_settings(
                {
                    'mode': 'local_dir',
                    'releases_dir': str(rel_a),
                    'inbox_dir': str(inbox_a),
                }
            )
            saved_cfg = json.loads((data_a / 'local' / 'config' / 'sync_channel.json').read_text(encoding='utf-8'))
            self.assertEqual(saved_cfg['releases_dir'], 'admin_platform/data/releases/current')
            self.assertEqual(saved_cfg['inbox_dir'], 'admin_platform/data/remote_inbox')

            with TestClient(app_a) as client_a:
                pull = client_a.post('/api/sync/pull')
                self.assertEqual(pull.status_code, 200)
                ov = client_a.get('/api/exams/cet4-2025-06-1/local-override').json()
                writing = dict(ov['parts']['writing']['effective'])
                writing['directions'] = 'Edited before project move.'
                put = client_a.put('/api/exams/cet4-2025-06-1/local-override', json={'parts_data': {'writing': writing}})
                self.assertEqual(put.status_code, 200)

            # Physically move the entire project directory from location_A to location_B
            pos_b.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(pos_a), str(pos_b))

            data_b = pos_b / 'workbench_data'
            app_b = create_app(data_dir=data_b, auto_bootstrap=False)
            app_b.state.config_store.project_root = pos_b.resolve()
            with TestClient(app_b) as client_b:
                health = client_b.get('/api/health')
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json()['official_exam_count'], 1)

                chk = client_b.post('/api/sync/check')
                self.assertEqual(chk.status_code, 200)
                self.assertFalse(chk.json()['has_updates'])

                cat = client_b.get('/api/catalogue')
                self.assertEqual(cat.status_code, 200)
                items = cat.json()['items']
                self.assertEqual(len(items), 1)
                self.assertTrue(items[0]['local_modified'])

                preview = client_b.get('/api/exams/cet4-2025-06-1/preview')
                self.assertEqual(preview.status_code, 200)
                self.assertIn('Edited before project move.', json.dumps(preview.json()))

                ans_ws = client_b.get('/api/exams/cet4-2025-06-1/answers')
                self.assertEqual(ans_ws.status_code, 200)

                models = client_b.get('/api/speaklab/models/config')
                self.assertEqual(models.status_code, 200)

    def test_region_ocr_standalone_pymupdf_fallback(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / 'sample.pdf'
            with fitz.open() as doc:
                page = doc.new_page()
                page.insert_text((72, 72), 'Standalone Region Text Check')
                doc.save(pdf_path)

            res = extract_part_from_regions(pdf_path, part='writing', level='cet4', strategy='pymupdf')
            self.assertIn('Standalone Region Text Check', res.raw_text)

    def test_windows_frozen_defaults_to_sibling_portable_dir_with_fallback(self) -> None:
        import os
        import sys
        import tempfile
        from unittest.mock import patch
        from exam_workbench.core import paths as core_paths

        with tempfile.TemporaryDirectory() as tmp:
            exe_dir = Path(tmp) / 'portable_bundle'
            exe_dir.mkdir(parents=True, exist_ok=True)
            fake_exe = exe_dir / 'CET-Workbench.exe'
            fake_exe.write_bytes(b'')
            fake_localappdata = Path(tmp) / 'LocalAppData'

            # 1. Windows writable exe_dir -> creates and uses sibling workbench_data
            with patch.object(sys, 'executable', str(fake_exe)), \
                 patch.object(os, 'name', 'nt'), \
                 patch.dict(os.environ, {'LOCALAPPDATA': str(fake_localappdata)}):
                resolved = core_paths._default_frozen_data_dir()
                self.assertEqual(resolved, (exe_dir / 'workbench_data').resolve())
                self.assertTrue(resolved.is_dir())

            # 2. Windows read-only exe_dir -> falls back to %LOCALAPPDATA%
            shutil.rmtree(exe_dir / 'workbench_data')
            with patch.object(sys, 'executable', str(fake_exe)), \
                 patch.object(os, 'name', 'nt'), \
                 patch.object(core_paths, '_try_prepare_portable_dir', return_value=False), \
                 patch.dict(os.environ, {'LOCALAPPDATA': str(fake_localappdata)}):
                resolved = core_paths._default_frozen_data_dir()
                self.assertEqual(
                    resolved,
                    (fake_localappdata / core_paths.APP_DATA_FOLDER_NAME / 'workbench_data').resolve(),
                )

            # 3. Existing sibling workbench_data is always used directly (portable mode)
            (exe_dir / 'workbench_data').mkdir(parents=True, exist_ok=True)
            with patch.object(sys, 'executable', str(fake_exe)), \
                 patch.object(core_paths, '_try_prepare_portable_dir') as spy_probe:
                resolved = core_paths._default_frozen_data_dir()
                self.assertEqual(resolved, (exe_dir / 'workbench_data').resolve())
                spy_probe.assert_not_called()



if __name__ == '__main__':
    unittest.main()
