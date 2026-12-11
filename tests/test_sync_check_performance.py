from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from exam_workbench.core.config_store import WorkbenchConfigStore
from exam_workbench.media_store import MediaStore
from exam_workbench.repository import OverlayRepository
from exam_workbench.sync_service import SyncService
from exam_workbench.transport import LocalDirTransport


class _CountingTransport(LocalDirTransport):
    def __init__(self, releases_dir: Path, inbox_dir: Path, *, project_root: Path) -> None:
        super().__init__(releases_dir, inbox_dir, project_root=project_root)
        self.read_paths: list[str] = []

    def read_release_bytes(self, rel_path: str) -> bytes:
        self.read_paths.append(rel_path)
        return super().read_release_bytes(rel_path)


class SyncCheckPerformanceTestCase(unittest.TestCase):
    def _setup_workspace(self, root: Path) -> tuple[SyncService, _CountingTransport]:
        data_dir = root / 'workbench_data'
        releases_dir = root / 'releases'
        inbox_dir = root / 'inbox'
        (releases_dir / 'patches').mkdir(parents=True, exist_ok=True)
        inbox_dir.mkdir(parents=True, exist_ok=True)

        repo = OverlayRepository(data_dir)
        config_store = WorkbenchConfigStore(repo.local_config_dir, project_root=root)
        media = MediaStore(data_dir)
        sync_service = SyncService(repo, config_store, media, catalogue=None, telemetry=None)

        local_manifest = {
            'release_id': 'rel-v1',
            'release_version': 'v1',
            'exams': [
                {
                    'exam_id': f'cet4-2024-06-{i}',
                    'exam_uid': f'uid-{i}',
                    'title': f'2024.06 四级 · 第 {i} 套',
                    'revision': 1,
                    'version': 'v1.0',
                    'body_sha256': f'old-sha-{i}',
                }
                for i in (1, 2, 3)
            ],
        }
        repo.write_official_manifest(local_manifest)

        upstream_manifest = {
            'release_id': 'rel-v2',
            'release_version': 'v2',
            'exams': [
                {
                    'exam_id': f'cet4-2024-06-{i}',
                    'exam_uid': f'uid-{i}',
                    'title': f'2024.06 四级 · 第 {i} 套',
                    'revision': 2,
                    'version': 'v2.0',
                    'body_sha256': f'new-sha-{i}',
                    'changed_parts': ['writing'],
                    'patch_rel_path': f'patches/cet4-2024-06-{i}.json',
                }
                for i in (1, 2, 3)
            ],
        }
        (releases_dir / 'manifest.json').write_text(
            json.dumps(upstream_manifest, ensure_ascii=False),
            encoding='utf-8',
        )

        for i in (1, 2, 3):
            eid = f'cet4-2024-06-{i}'
            repo.write_official_package_bytes(
                eid,
                json.dumps(
                    {
                        'exam_id': eid,
                        'exam_uid': f'uid-{i}',
                        'metadata': {'title': f'2024.06 四级 · 第 {i} 套'},
                        'official': {'writing': {'directions': f'Old prompt {i}'}},
                        'answers': {},
                    },
                    ensure_ascii=False,
                ).encode('utf-8'),
            )
            (releases_dir / 'patches' / f'{eid}.json').write_text(
                json.dumps(
                    {
                        'exam_id': eid,
                        'exam_uid': f'uid-{i}',
                        'metadata': {'title': f'2024.06 四级 · 第 {i} 套'},
                        'official': {'writing': {'directions': f'New prompt {i}'}},
                        'answers': {},
                    },
                    ensure_ascii=False,
                ),
                encoding='utf-8',
            )

        transport = _CountingTransport(releases_dir, inbox_dir, project_root=root)
        return sync_service, transport

    def test_check_update_only_fetches_manifest_and_diff_is_lazy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sync_service, transport = self._setup_workspace(Path(tmp))

            with patch.object(sync_service, 'get_transport', return_value=transport):
                summary = sync_service.check_update(emit_telemetry=False)

            # Critical: check_update must ONLY fetch manifest.json, not N patch files!
            self.assertEqual(transport.read_paths, ['manifest.json'])
            self.assertTrue(summary['has_updates'])
            self.assertEqual(summary['modified_count'], 3)
            for item in summary['modified']:
                self.assertTrue(item['has_body_change'])
                self.assertFalse(item['diffs_loaded'])
                self.assertEqual(item['part_diffs'], [])

            # On-demand diff fetches ONLY that single exam's patch file
            transport.read_paths.clear()
            with patch.object(sync_service, 'get_transport', return_value=transport):
                diff = sync_service.get_check_exam_diff('cet4-2024-06-2')

            self.assertEqual(transport.read_paths, ['patches/cet4-2024-06-2.json'])
            self.assertTrue(diff['diffs_loaded'])
            self.assertEqual(diff['changed_parts'], ['writing'])
            self.assertEqual(len(diff['part_diffs']), 1)
            self.assertEqual(diff['part_diffs'][0]['part'], 'writing')
            self.assertEqual(diff['part_diffs'][0]['before'], {'directions': 'Old prompt 2'})
            self.assertEqual(diff['part_diffs'][0]['after'], {'directions': 'New prompt 2'})

    def test_resolve_conflict_use_official_preserves_non_conflicting_parts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sync_service, _ = self._setup_workspace(Path(tmp))
            eid = 'cet4-2024-06-1'
            sync_service.repo.save_override(
                eid,
                {
                    'exam_id': eid,
                    'base_revision': 1,
                    'sync_status': 'conflict',
                    'conflict_parts': ['writing'],
                    'parts_data': {
                        'writing': {'directions': 'Local conflicting writing'},
                        'translation': {'content': ['Local non-conflicting translation']},
                    },
                },
            )
            res = sync_service.resolve_conflict(eid, action='use_official')
            self.assertEqual(res['sync_status'], 'local_ahead')
            ov = sync_service.repo.get_override(eid)
            self.assertIsNotNone(ov)
            self.assertEqual(ov['conflict_parts'], [])
            self.assertNotIn('writing', ov['parts_data'])
            self.assertIn('translation', ov['parts_data'])

    def test_selective_media_pull_prunes_mismatched_and_supports_single_file(self) -> None:
        from exam_workbench.exam_parts import sha256_bytes

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sync_service, transport = self._setup_workspace(root)
            eid = 'cet4-2024-06-1'
            releases_dir = root / 'releases'
            (releases_dir / 'media' / 'exam_pdfs').mkdir(parents=True, exist_ok=True)
            (releases_dir / 'media' / 'audio').mkdir(parents=True, exist_ok=True)

            new_pdf = b'%PDF-new-content'
            same_audio = b'ID3-same-audio'
            (releases_dir / 'media' / 'exam_pdfs' / f'{eid}.pdf').write_bytes(new_pdf)
            (releases_dir / 'media' / 'audio' / f'{eid}.mp3').write_bytes(same_audio)

            # Local has outdated exam_pdf and up-to-date audio
            sync_service.media.save_official_media_file(eid, 'exam_pdf', f'exam_pdfs/{eid}.pdf', b'%PDF-old-outdated')
            sync_service.media.save_official_media_file(eid, 'audio', f'audio/{eid}.mp3', same_audio)

            # Update upstream manifest with assets
            up_manifest = json.loads((releases_dir / 'manifest.json').read_text(encoding='utf-8'))
            for ex in up_manifest['exams']:
                if ex['exam_id'] == eid:
                    ex['assets'] = {
                        'exam_pdf': {
                            'rel_path': f'media/exam_pdfs/{eid}.pdf',
                            'sha256': sha256_bytes(new_pdf),
                            'size': len(new_pdf),
                        },
                        'audio': {
                            'rel_path': f'media/audio/{eid}.mp3',
                            'sha256': sha256_bytes(same_audio),
                            'size': len(same_audio),
                        },
                    }
            (releases_dir / 'manifest.json').write_text(json.dumps(up_manifest, ensure_ascii=False), encoding='utf-8')

            # 1. Pull with media_types=[] -> must prune outdated exam_pdf, keep matching audio, download 0 media
            with patch.object(sync_service, 'get_transport', return_value=transport):
                res = sync_service.pull_update(include_exam_data=True, media_types=[])

            self.assertEqual(res['counts']['media_downloaded'], 0)
            self.assertGreaterEqual(res['counts']['media_removed'], 1)
            idx = sync_service.media.read_official_index()
            self.assertNotIn('exam_pdf', idx.get(eid) or {})
            self.assertIn('audio', idx.get(eid) or {})
            self.assertFalse((sync_service.media.official_media_dir / 'exam_pdfs' / f'{eid}.pdf').exists())
            self.assertTrue((sync_service.media.official_media_dir / 'audio' / f'{eid}.mp3').exists())

            # 2. Single-file media pull -> download ONLY exam_pdf
            with patch.object(sync_service, 'get_transport', return_value=transport):
                res2 = sync_service.pull_update(
                    exam_ids=[eid],
                    include_exam_data=False,
                    media_types=['exam_pdf'],
                )

            self.assertEqual(res2['counts']['media_downloaded'], 1)
            self.assertEqual(res2['counts']['updated'], 0)
            idx2 = sync_service.media.read_official_index()
            self.assertEqual(idx2[eid]['exam_pdf']['sha256'], sha256_bytes(new_pdf))
            self.assertTrue((sync_service.media.official_media_dir / 'exam_pdfs' / f'{eid}.pdf').exists())


if __name__ == '__main__':
    unittest.main()
