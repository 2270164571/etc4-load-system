"""Comprehensive automated tests for the refactored user-facing Exam Workbench (Stages 0-5 + cross-end E2E)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import fitz
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from exam_workbench.app import create_app
from exam_workbench.exam_parts import sha256_bytes


def _sample_exam_doc(writing_dir: str = 'Write an essay about technology.', trans_text: str = '中国高铁发展迅速。') -> dict:
    return {
        'writing': {
            'part_prefix': 'Part I',
            'part_title': 'Writing',
            'time_info': '(30 minutes)',
            'directions': writing_dir,
            'figures': [],
        },
        'listening': {
            'part_prefix': 'Part II',
            'part_title': 'Listening Comprehension',
            'time_info': '(25 minutes)',
            'section_a': {'title': 'Section A', 'directions': 'Listen carefully.', 'questions': []},
            'section_b': {'title': 'Section B', 'directions': '', 'questions': []},
            'section_c': {'title': 'Section C', 'directions': '', 'questions': []},
        },
        'reading': {
            'part_prefix': 'Part III',
            'part_title': 'Reading Comprehension',
            'time_info': '(40 minutes)',
            'section_a': {
                'title': 'Section A',
                'directions': 'Fill in the blanks.',
                'paragraphs': ['Sample paragraph 26 ____.'],
                'blanks': [26],
                'word_bank': [{'label': 'A', 'content': 'example'}],
            },
            'section_b': {
                'title': 'Section B',
                'directions': 'Match statements.',
                'passage_title': 'Sample Passage',
                'paragraphs': [{'label': 'A', 'content': 'Paragraph A.'}],
                'statements': [{'number': 36, 'content': 'Statement 36.'}],
            },
            'section_c': {
                'title': 'Section C',
                'directions': 'Read passages.',
                'passages': [
                    {
                        'label': 'Passage One',
                        'intro': '',
                        'title': '',
                        'paragraphs': ['Reading C paragraph one.'],
                        'questions': [
                            {
                                'number': 46,
                                'text': 'What is the main idea?',
                                'options': [
                                    {'label': 'A', 'content': 'Option A'},
                                    {'label': 'B', 'content': 'Option B'},
                                    {'label': 'C', 'content': 'Option C'},
                                    {'label': 'D', 'content': 'Option D'},
                                ],
                            }
                        ],
                    }
                ],
            },
        },
        'translation': {
            'part_prefix': 'Part IV',
            'part_title': 'Translation',
            'time_info': '(30 minutes)',
            'directions': 'Translate into English.',
            'content': [trans_text],
        },
    }


def _make_sample_pdf_bytes(text: str = 'CET-4 2025.06 Set 1') -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _write_upstream_release(
    releases_dir: Path,
    *,
    release_id: str,
    exams: dict[str, dict],
    community_patches: list[dict] | None = None,
    feedback_status: list[dict] | None = None,
    submissions_status: list[dict] | None = None,
) -> dict:
    releases_dir.mkdir(parents=True, exist_ok=True)
    (releases_dir / 'patches').mkdir(parents=True, exist_ok=True)
    manifest_exams = []
    for eid, info in sorted(exams.items()):
        payload = {
            'exam_id': eid,
            'revision': info['revision'],
            'updated_at': '2026-11-27T10:00:00Z',
            'changelog': info.get('changelog', f"Release {release_id}"),
            'metadata': {
                'id': eid,
                'level': eid.split('-')[0],
                'year': int(eid.split('-')[1]),
                'month': int(eid.split('-')[2]),
                'set_number': int(eid.split('-')[3]),
                'title': info.get('title', f'{eid} 真题'),
            },
            'official': info['official'],
            'omission_specs': info.get('omission_specs', []),
            'assets': info.get('assets', {}),
            'answers': info.get('answers', {}),
        }
        raw = json.dumps(payload, ensure_ascii=False, indent=2).encode('utf-8')
        sha = sha256_bytes(raw)
        (releases_dir / 'patches' / f'{eid}.json').write_bytes(raw)
        manifest_exams.append({
            'exam_id': eid,
            'title': payload['metadata']['title'],
            'level': payload['metadata']['level'],
            'year': payload['metadata']['year'],
            'month': payload['metadata']['month'],
            'set_number': payload['metadata']['set_number'],
            'revision': info['revision'],
            'updated_at': payload['updated_at'],
            'content_sha256': sha,
            'changelog': payload['changelog'],
            'changed_parts': info.get('changed_parts', []),
            'patch_rel_path': f'patches/{eid}.json',
            'assets': payload['assets'],
        })

    domains = {}
    for dname, fname, items in (
        ('community_patches', 'community_patches.json', community_patches or []),
        ('feedback_status', 'feedback_status.json', feedback_status or []),
        ('submissions_status', 'submissions_status.json', submissions_status or []),
    ):
        raw = json.dumps({'release_id': release_id, 'updated_at': '2026-11-27T10:00:00Z', 'items': items}, ensure_ascii=False, indent=2).encode('utf-8')
        (releases_dir / fname).write_bytes(raw)
        domains[dname] = {'rel_path': fname, 'count': len(items), 'sha256': sha256_bytes(raw), 'size': len(raw)}

    manifest = {
        'release_id': release_id,
        'published_at': '2026-11-27T10:00:00Z',
        'strategy': 'once_pull_multi_overwrite',
        'note': f'Test release {release_id}',
        'exam_count': len(manifest_exams),
        'domains': domains,
        'exams': manifest_exams,
    }
    (releases_dir / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return manifest


class UserClientRefactorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data_dir = self.root / 'workbench_data'
        self.releases_dir = self.root / 'upstream_releases'
        self.inbox_dir = self.root / 'upstream_inbox'

        self.exam_id = 'cet4-2025-06-1'
        self.exam_id_2 = 'cet4-2025-06-2'
        _write_upstream_release(
            self.releases_dir,
            release_id='rel-v1',
            exams={
                self.exam_id: {
                    'revision': 1,
                    'title': '2025.06 四级 · 第 1 套',
                    'official': _sample_exam_doc(),
                    'answers': {
                        'writing': {
                            'unit_id': 'writing',
                            'source_hash': 'official-hash',
                            'model': 'official-curated',
                            'result': {'essay': 'Official curated sample essay.'},
                        }
                    },
                },
                self.exam_id_2: {
                    'revision': 1,
                    'title': '2025.06 四级 · 第 2 套',
                    'official': _sample_exam_doc('Write an essay about reading.'),
                },
            },
            feedback_status=[
                {
                    'id': 'fb-existing-01',
                    'exam_id': self.exam_id,
                    'category': 'content',
                    'subtype_code': 'CONTENT_TYPO_OCR',
                    'subtype': '文字错漏 / OCR 识别错误',
                    'details': {'part_key': 'writing', 'part_label': '作文', 'description': '首句单词拼写疑似错误'},
                    'status': 'pending',
                    'upvotes': 2,
                    'created_at': '2026-11-26T08:00:00Z',
                }
            ],
        )

        self.app = create_app(data_dir=self.data_dir, auto_bootstrap=False)
        self.client = TestClient(self.app)
        resp = self.client.put(
            '/api/settings/sync',
            json={
                'mode': 'local_dir',
                'releases_dir': str(self.releases_dir),
                'inbox_dir': str(self.inbox_dir),
                'telemetry_enabled': True,
            },
        )
        self.assertEqual(resp.status_code, 200)

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def test_stage0_legacy_admin_removed_and_health_lightweight(self):
        self.assertEqual(self.client.get('/api/admin/exams').status_code, 404)
        self.assertEqual(self.client.post('/api/extractions', json={'exam_ids': [self.exam_id]}).status_code, 404)
        health = self.client.get('/api/health').json()
        self.assertTrue(health['lightweight_mode'])
        self.assertEqual(health['service'], 'exam-workbench')
        ans_cfg = self.client.get('/api/answers/settings').json()
        self.assertIn('has_key', ans_cfg)

    def test_stage1_and_stage2_sync_sha_guard_three_way_merge_and_conflicts(self):
        # Test connection & initial check
        conn = self.client.post('/api/settings/sync/test').json()
        self.assertTrue(conn['ok'])
        self.assertEqual(conn['upstream_release_id'], 'rel-v1')

        chk = self.client.post('/api/sync/check').json()
        self.assertTrue(chk['has_updates'])
        self.assertEqual(chk['added_count'], 2)

        # Pull v1
        pull1 = self.client.post('/api/sync/pull').json()
        self.assertEqual(pull1['counts']['added'], 2)
        self.assertEqual(pull1['release_id'], 'rel-v1')

        cat = self.client.get('/api/catalogue').json()
        self.assertEqual(len(cat['items']), 2)
        self.assertEqual(cat['items'][0]['official_revision'], 1)
        self.assertTrue(any(i['id'] == self.exam_id and i['has_official_answers'] for i in cat['items']))

        # SHA256 tamper protection test: corrupt upstream patch file without updating manifest
        patch_file = self.releases_dir / 'patches' / f'{self.exam_id}.json'
        orig_bytes = patch_file.read_bytes()
        # Update manifest revision to force re-pull but tamper file content
        manifest = json.loads((self.releases_dir / 'manifest.json').read_text(encoding='utf-8'))
        manifest['release_id'] = 'rel-tampered'
        manifest['exams'][0]['revision'] = 99
        (self.releases_dir / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        patch_file.write_bytes(orig_bytes + b' ')
        bad_pull = self.client.post('/api/sync/pull').json()
        self.assertEqual(bad_pull['counts']['errors'], 1)
        # Local official baseline must remain intact at rev 1
        self.assertEqual(self.app.state.repo.get_official_package(self.exam_id)['revision'], 1)

        # User edits ONLY writing locally on v1
        ws = self.client.get(f'/api/exams/{self.exam_id}/local-override').json()
        self.assertIn('quality', ws)
        self.assertIn('has_exam_pdf', ws)
        edited_writing = dict(ws['parts']['writing']['effective'])
        edited_writing['directions'] = 'LOCAL USER EDIT: Write about green energy.'
        # In-memory draft preview reflects unsaved edits without mutating disk
        draft_preview = self.client.post(
            f'/api/exams/{self.exam_id}/local-override/preview',
            json={'parts_data': {'writing': edited_writing}},
        )
        self.assertEqual(draft_preview.status_code, 200)
        self.assertTrue(
            any('LOCAL USER EDIT: Write about green energy.' in b.get('text', '') for b in draft_preview.json()['blocks'])
        )
        self.assertFalse(self.app.state.repo.get_effective_exam(self.exam_id)['local_modified'])
        save_res = self.client.put(
            f'/api/exams/{self.exam_id}/local-override',
            json={'parts_data': {'writing': edited_writing}, 'base_revision': 1, 'note': '修正作文题干'},
        )
        self.assertEqual(save_res.status_code, 200)
        self.assertEqual(save_res.json()['modified_parts'], ['writing'])

        # Official releases v2 modifying ONLY translation (disjoint part -> auto-merge!)
        _write_upstream_release(
            self.releases_dir,
            release_id='rel-v2',
            exams={
                self.exam_id: {
                    'revision': 2,
                    'title': '2025.06 四级 · 第 1 套',
                    'official': _sample_exam_doc(trans_text='中国高速铁路网络四通八达。'),
                    'changed_parts': ['translation'],
                },
                self.exam_id_2: {
                    'revision': 2,
                    'title': '2025.06 四级 · 第 2 套',
                    'official': _sample_exam_doc('Updated reading prompt.'),
                    'changed_parts': ['writing'],
                },
            },
        )
        pull2 = self.client.post('/api/sync/pull').json()
        self.assertIn(self.exam_id, pull2['auto_merged'])
        self.assertIn(self.exam_id_2, pull2['updated'])
        eff1 = self.app.state.repo.get_effective_exam(self.exam_id)
        self.assertEqual(eff1['official_revision'], 2)
        self.assertEqual(eff1['base_revision'], 2)
        self.assertEqual(eff1['sync_status'], 'local_ahead')
        self.assertEqual(eff1['effective_data']['writing']['directions'], 'LOCAL USER EDIT: Write about green energy.')
        self.assertEqual(eff1['effective_data']['translation']['content'], ['中国高速铁路网络四通八达。'])

        # Official releases v3 modifying writing differently -> CONFLICT!
        _write_upstream_release(
            self.releases_dir,
            release_id='rel-v3',
            exams={
                self.exam_id: {
                    'revision': 3,
                    'title': '2025.06 四级 · 第 1 套',
                    'official': _sample_exam_doc('OFFICIAL V3: Write about AI ethics.', '中国高速铁路网络四通八达。'),
                    'changed_parts': ['writing'],
                },
                self.exam_id_2: {
                    'revision': 2,
                    'title': '2025.06 四级 · 第 2 套',
                    'official': _sample_exam_doc('Updated reading prompt.'),
                },
            },
        )
        pull3 = self.client.post('/api/sync/pull').json()
        self.assertIn(self.exam_id, pull3['conflicts'])
        conflicts = self.client.get('/api/sync/conflicts').json()
        self.assertEqual(conflicts['count'], 1)
        cdetail = self.client.get(f'/api/sync/conflicts/{self.exam_id}').json()
        self.assertEqual(cdetail['conflict_parts'], ['writing'])
        # Local override was NOT overwritten
        self.assertEqual(
            self.app.state.repo.get_effective_exam(self.exam_id)['effective_data']['writing']['directions'],
            'LOCAL USER EDIT: Write about green energy.',
        )

        # Resolve with keep_local first
        r_keep = self.client.post(f'/api/sync/conflicts/{self.exam_id}/resolve', json={'action': 'keep_local'}).json()
        self.assertEqual(r_keep['sync_status'], 'local_ahead')
        self.assertEqual(r_keep['ignored_official_revision'], 3)

        # Resolve with manual_merge
        merged_w = dict(edited_writing)
        merged_w['directions'] = 'MERGED V3 + LOCAL'
        r_merge = self.client.post(
            f'/api/sync/conflicts/{self.exam_id}/resolve',
            json={'action': 'manual_merge', 'merged_parts': {'writing': merged_w}},
        ).json()
        self.assertEqual(r_merge['sync_status'], 'local_ahead')
        self.assertEqual(r_merge['base_revision'], 3)

        # Resolve with use_official
        r_off = self.client.post(f'/api/sync/conflicts/{self.exam_id}/resolve', json={'action': 'use_official'}).json()
        self.assertEqual(r_off['sync_status'], 'up_to_date')
        self.assertEqual(
            self.app.state.repo.get_effective_exam(self.exam_id)['effective_data']['writing']['directions'],
            'OFFICIAL V3: Write about AI ethics.',
        )

    def test_stage3_local_override_export_and_community_patches(self):
        self.client.post('/api/sync/pull')

        # Build a community patch modifying writing + translation
        patched_doc = _sample_exam_doc('COMMUNITY PATCH WRITING', '社区修正译文。')
        _write_upstream_release(
            self.releases_dir,
            release_id='rel-v1-patch',
            exams={
                self.exam_id: {
                    'revision': 1,
                    'title': '2025.06 四级 · 第 1 套',
                    'official': _sample_exam_doc(),
                },
            },
            community_patches=[
                {
                    'patch_id': 'pat-20261127-abc12345',
                    'submission_id': 'sub-20261127-abc12345',
                    'exam_id': self.exam_id,
                    'exam_title': '2025.06 四级 · 第 1 套',
                    'badge': '未审核 · 社区贡献',
                    'base_revision': 1,
                    'status': 'available',
                    'status_label': '适配最新 v1 可用',
                    'adoption_count': 7,
                    'note': '修正作文与翻译两处错漏',
                    'changed_parts': ['writing', 'translation'],
                    'summary_items': [{'part': 'writing', 'summary': '[作文] 修改题干'}],
                    'summary_text': '[作文] 修改题干；[翻译] 修改段落',
                    'patch_data': patched_doc,
                }
            ],
        )
        self.client.post('/api/sync/pull')

        plist = self.client.get('/api/community-patches').json()
        self.assertEqual(plist['count'], 1)
        self.assertEqual(plist['items'][0]['adoption_count'], 7)

        pdetail = self.client.get('/api/community-patches/pat-20261127-abc12345').json()
        self.assertEqual(len(pdetail['diffs']), 2)

        # Partial apply ONLY translation
        applied = self.client.post(
            '/api/community-patches/pat-20261127-abc12345/apply',
            json={'parts': ['translation']},
        )
        self.assertEqual(applied.status_code, 200)
        self.assertEqual(applied.json()['applied_parts'], ['translation'])
        eff = self.app.state.repo.get_effective_exam(self.exam_id)
        self.assertEqual(eff['effective_data']['translation']['content'], ['社区修正译文。'])
        self.assertEqual(eff['effective_data']['writing']['directions'], 'Write an essay about technology.')

        # Export desensitized patch (zero host paths)
        exp = self.client.get(f'/api/exams/{self.exam_id}/local-override/export-patch')
        self.assertEqual(exp.status_code, 200)
        self.assertNotIn(':\\', exp.text)

        # When official merges the patch, sync produces merged notice
        _write_upstream_release(
            self.releases_dir,
            release_id='rel-v2-merged',
            exams={
                self.exam_id: {
                    'revision': 2,
                    'title': '2025.06 四级 · 第 1 套',
                    'official': _sample_exam_doc('Write an essay about technology.', '社区修正译文。'),
                    'changed_parts': ['translation'],
                },
            },
            community_patches=[
                {
                    'patch_id': 'pat-20261127-abc12345',
                    'submission_id': 'sub-20261127-abc12345',
                    'exam_id': self.exam_id,
                    'exam_title': '2025.06 四级 · 第 1 套',
                    'base_revision': 2,
                    'status': 'merged_official',
                    'adoption_count': 8,
                    'changed_parts': ['translation'],
                    'patch_data': patched_doc,
                }
            ],
        )
        pull_merged = self.client.post('/api/sync/pull').json()
        # Because official now matches local translation, local override is seamlessly auto-absorbed!
        self.assertIn(self.exam_id, pull_merged['auto_absorbed'])
        self.assertFalse(self.app.state.repo.get_effective_exam(self.exam_id)['local_modified'])

    def test_stage4_and_stage5_feedback_submissions_media_answers_telemetry_and_admin_ingest(self):
        self.client.post('/api/sync/pull')

        # 1. Dual-layer answers: official bundled answer readable without API key
        ans_ws = self.client.get(f'/api/exams/{self.exam_id}/answers').json()
        self.assertEqual(ans_ws['documents']['writing']['answer_layer'], 'official')
        self.assertEqual(ans_ws['documents']['writing']['result']['essay'], 'Official curated sample essay.')

        # 2. Local media upload (exam_pdf, answer_pdf, audio) & PDF pagination
        pdf_bytes = _make_sample_pdf_bytes('Original CET4 Page 1')
        ans_pdf_bytes = _make_sample_pdf_bytes('Answer PDF Page 1')
        up_pdf = self.client.post(
            f'/api/media/exams/{self.exam_id}',
            data={'media_type': 'exam_pdf'},
            files={'file': ('cet4-orig.pdf', pdf_bytes, 'application/pdf')},
        )
        self.assertEqual(up_pdf.status_code, 201)
        up_apdf = self.client.post(
            f'/api/media/exams/{self.exam_id}',
            data={'media_type': 'answer_pdf'},
            files={'file': ('cet4-ans.pdf', ans_pdf_bytes, 'application/pdf')},
        )
        self.assertEqual(up_apdf.status_code, 201)
        up_audio = self.client.post(
            f'/api/media/exams/{self.exam_id}',
            data={'media_type': 'audio'},
            files={'file': ('cet4-2025-06-1.mp3', b'ID3FAKEAUDIOBYTES', 'audio/mpeg')},
        )
        self.assertEqual(up_audio.status_code, 201)

        self.assertEqual(len(self.client.get(f'/api/exams/{self.exam_id}/source/info').json()['pages']), 1)
        self.assertEqual(self.client.get(f'/api/exams/{self.exam_id}/source/pages/1').status_code, 200)
        # Region extraction on mounted original PDF (pymupdf strategy)
        reg = self.client.post(
            f'/api/exams/{self.exam_id}/local-override/extract-regions',
            json={
                'part': 'writing',
                'regions': [{'page': 1, 'bbox': [50, 40, 400, 140]}],
                'strategy': 'pymupdf',
            },
        )
        self.assertEqual(reg.status_code, 200)
        reg_json = reg.json()
        self.assertEqual(reg_json['part'], 'writing')
        self.assertEqual(reg_json['regions_count'], 1)
        self.assertIn('Original CET4 Page 1', reg_json['raw_text'])
        self.assertEqual(len(self.client.get(f'/api/exams/{self.exam_id}/answer-pdf/info').json()['pages']), 1)
        self.assertEqual(self.client.get(f'/api/exams/{self.exam_id}/answer-pdf/pages/1').status_code, 200)
        self.assertEqual(self.client.get(f'/api/exams/{self.exam_id}/audio').status_code, 200)

        # 3. Standardized feedback taxonomy, similar check, upvote, screenshot, submit
        tax = self.client.get('/api/feedback/taxonomy').json()
        self.assertEqual(tax['categories']['content']['label'], '试题正文')
        self.assertEqual(tax['categories']['exam_pdf']['label'], '原卷 PDF 文件')
        self.assertNotIn('错误', tax['categories']['content']['label'])

        sim = self.client.get('/api/feedback/similar', params={'exam_id': self.exam_id, 'category': 'content'}).json()
        self.assertEqual(sim['count'], 1)
        upv1 = self.client.post('/api/feedback/fb-existing-01/upvote').json()
        self.assertTrue(upv1['upvoted'])
        self.assertFalse(upv1['duplicate'])
        upv2 = self.client.post('/api/feedback/fb-existing-01/upvote').json()
        self.assertTrue(upv2['duplicate'])

        # Upload screenshot & submit exam_pdf feedback
        page_png = self.client.get(f'/api/exams/{self.exam_id}/source/pages/1').content
        ss = self.client.post('/api/feedback/screenshots', files={'file': ('crop.png', page_png, 'image/png')}).json()
        fb = self.client.post(
            '/api/feedback',
            json={
                'exam_id': self.exam_id,
                'category': 'exam_pdf',
                'subtype_code': 'EXAM_PDF_LOW_QUALITY',
                'details': {'page_number': 1, 'bbox': [10, 20, 200, 120], 'description': '第1页底部文字模糊'},
                'screenshot_attachment_id': ss['attachment_id'],
            },
        )
        self.assertEqual(fb.status_code, 201)
        fb_id = fb.json()['id']
        self.assertTrue((self.inbox_dir / 'feedback' / f'{fb_id}.json').is_file())

        # 4. Standardized submissions taxonomy + direct local override exam_patch submission
        sub_tax = self.client.get('/api/submissions/taxonomy').json()
        self.assertEqual(sub_tax['submission_types']['answer_json']['label'], '答案与解析')
        self.assertEqual(sub_tax['submission_types']['exam_patch']['label'], '试卷正文与题目')

        # Create a local edit and submit directly via use_local_source=True
        ws = self.client.get(f'/api/exams/{self.exam_id}/local-override').json()
        w = dict(ws['parts']['writing']['effective'])
        w['directions'] = 'Fixed typo in writing prompt.'
        self.client.put(f'/api/exams/{self.exam_id}/local-override', json={'parts_data': {'writing': w}})
        sub = self.client.post(
            '/api/submissions',
            data={
                'submission_type': 'exam_patch',
                'scenario': 'replace',
                'exam_id': self.exam_id,
                'use_local_source': 'true',
                'note': '修复作文拼写',
            },
        )
        self.assertEqual(sub.status_code, 201)
        sub_id = sub.json()['id']
        self.assertTrue((self.inbox_dir / 'submissions' / f'{sub_id}.json').is_file())

        # Duplicate submission with same content is rejected!
        dup = self.client.post(
            '/api/submissions',
            data={
                'submission_type': 'exam_patch',
                'scenario': 'replace',
                'exam_id': self.exam_id,
                'use_local_source': 'true',
            },
        )
        self.assertEqual(dup.status_code, 422)

        # 5. Telemetry flush & opt-out privacy check
        self.client.post('/api/telemetry/heartbeat')
        self.client.post('/api/telemetry/events', json={'type': 'exam_view', 'exam_id': self.exam_id})
        self.app.state.telemetry.flush()
        ev_file = self.inbox_dir / 'analytics' / 'events.jsonl'
        self.assertTrue(ev_file.is_file())
        count_before = len([ln for ln in ev_file.read_text(encoding='utf-8').splitlines() if ln.strip()])
        self.assertGreaterEqual(count_before, 2)

        # Turn off telemetry -> zero new events written
        self.client.put('/api/settings/sync', json={'telemetry_enabled': False})
        self.client.post('/api/telemetry/heartbeat')
        self.app.state.telemetry.flush()
        count_after = len([ln for ln in ev_file.read_text(encoding='utf-8').splitlines() if ln.strip()])
        self.assertEqual(count_after, count_before)

        # 6. Status backflow: simulate admin_platform publishing updated feedback_status & submissions_status
        _write_upstream_release(
            self.releases_dir,
            release_id='rel-v2-status',
            exams={
                self.exam_id: {
                    'revision': 2,
                    'title': '2025.06 四级 · 第 1 套',
                    'official': _sample_exam_doc('Fixed typo in writing prompt.'),
                    'changed_parts': ['writing'],
                },
            },
            feedback_status=[
                {
                    'id': fb_id,
                    'exam_id': self.exam_id,
                    'status': 'resolved',
                    'resolution_note': '已替换高清原卷 PDF',
                    'fixed_revision': 2,
                }
            ],
            submissions_status=[
                {
                    'id': sub_id,
                    'status': 'accepted',
                    'review_note': '感谢纠错，已合入 v2',
                }
            ],
        )
        self.client.post('/api/sync/pull')
        my_fb = self.client.get('/api/feedback/mine').json()['items']
        self.assertEqual(my_fb[0]['status'], 'resolved')
        self.assertEqual(my_fb[0]['fixed_revision'], 2)
        my_sub = self.client.get('/api/submissions/mine').json()['items']
        self.assertEqual(my_sub[0]['status'], 'accepted')

        # 7. Real cross-end schema compatibility test with admin_platform SyncService!
        admin_data = self.root / 'admin_test_data'
        (admin_data / 'remote_inbox').mkdir(parents=True, exist_ok=True)
        import shutil
        shutil.copytree(self.inbox_dir, admin_data / 'remote_inbox', dirs_exist_ok=True)

        admin_backend_root = ROOT / 'admin_platform'
        if str(admin_backend_root) not in sys.path:
            sys.path.insert(0, str(admin_backend_root))
        import dataclasses
        from backend.config import load_settings
        from backend.storage.local_json import LocalJsonRepository
        from backend.services.patches import PatchService
        from backend.services.sync import SyncService as AdminSyncService

        settings = dataclasses.replace(
            load_settings(),
            data_dir=admin_data,
            enable_backup_scheduler=False,
        )
        admin_repo = LocalJsonRepository(admin_data)
        admin_patches = PatchService(admin_repo)
        admin_sync = AdminSyncService(settings, admin_repo, patch_service=admin_patches)
        pulled = admin_sync.pull_from_remote()
        self.assertEqual(pulled['pulled_feedback'], 1)
        self.assertEqual(pulled['pulled_submissions'], 1)
        self.assertGreaterEqual(pulled['pulled_analytics_events'], 2)
        self.assertEqual(pulled['registered_patches'], 1)

    def test_semantic_version_sync_across_major_release(self):
        """When admin publishes v1 -> v2 with 1 modified exam and 1 untouched exam aligned to v2.0, client sync sees only 1 modified exam and aligns both to v2.0."""
        import hashlib
        def _write_semver_release(rel_id: str, rel_major: int, exams_spec: dict[str, dict]):
            patches_dir = self.releases_dir / 'patches'
            patches_dir.mkdir(parents=True, exist_ok=True)
            manifest_exams = []
            for eid, cfg in sorted(exams_spec.items()):
                payload = {
                    'exam_id': eid,
                    'revision': cfg['revision'],
                    'version': f'v{rel_major}.0',
                    'version_major': rel_major,
                    'version_minor': 0,
                    'release_version': f'v{rel_major}',
                    'updated_at': '2026-11-28T00:00:00Z',
                    'changelog': cfg.get('changelog', ''),
                    'metadata': {
                        'id': eid, 'level': 'cet4', 'year': 2025, 'month': 6,
                        'set_number': int(eid.rsplit('-', 1)[-1]),
                        'title': cfg['title'], 'page_start': 1, 'page_end': 8,
                    },
                    'official': cfg['official'],
                    'omission_specs': [],
                    'assets': {'exam_pdf': None, 'answer_pdf': None, 'audio': None, 'answers_units': []},
                    'answers': {},
                }
                raw = json.dumps(payload, ensure_ascii=False, indent=2).encode('utf-8')
                (patches_dir / f'{eid}.json').write_bytes(raw)
                body = {k: payload[k] for k in ('exam_id', 'metadata', 'official', 'omission_specs', 'assets', 'answers')}
                body_sha = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()
                manifest_exams.append({
                    'exam_id': eid, 'title': cfg['title'], 'level': 'cet4', 'year': 2025, 'month': 6,
                    'set_number': int(eid.rsplit('-', 1)[-1]), 'revision': cfg['revision'],
                    'version': f'v{rel_major}.0', 'version_major': rel_major, 'version_minor': 0,
                    'updated_at': '2026-11-28T00:00:00Z',
                    'content_sha256': hashlib.sha256(raw).hexdigest(),
                    'body_sha256': body_sha,
                    'changelog': cfg.get('changelog', ''),
                    'changed_parts': cfg.get('changed_parts', []),
                    'patch_rel_path': f'patches/{eid}.json',
                    'assets': payload['assets'],
                })
            manifest = {
                'release_id': rel_id, 'release_major': rel_major, 'release_version': f'v{rel_major}',
                'aligned_exam_version': f'v{rel_major}.0', 'published_at': '2026-11-28T00:00:00Z',
                'note': f'Release v{rel_major}', 'exam_count': len(manifest_exams),
                'domains': {}, 'exams': manifest_exams,
            }
            (self.releases_dir / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

        doc1 = _sample_exam_doc('Set 1 writing v1.')
        doc2 = _sample_exam_doc('Set 2 writing v1.')
        _write_semver_release('rel-1', 1, {
            self.exam_id: {'revision': 1, 'title': '2025.06 四级 · 第 1 套', 'official': doc1},
            self.exam_id_2: {'revision': 1, 'title': '2025.06 四级 · 第 2 套', 'official': doc2},
        })
        p1 = self.client.post('/api/sync/pull').json()
        self.assertEqual(p1['release_version'], 'v1')
        st1 = self.client.get('/api/sync/status').json()
        self.assertEqual(st1['official_release_version'], 'v1')

        # Publish v2: only exam 1 changed, exam 2 untouched (only aligned v1.0 -> v2.0)
        doc1_v2 = _sample_exam_doc('Set 1 writing v2 updated.')
        _write_semver_release('rel-2', 2, {
            self.exam_id: {'revision': 2, 'title': '2025.06 四级 · 第 1 套', 'official': doc1_v2, 'changed_parts': ['writing']},
            self.exam_id_2: {'revision': 1, 'title': '2025.06 四级 · 第 2 套', 'official': doc2},
        })
        chk = self.client.post('/api/sync/check').json()
        self.assertTrue(chk['has_updates'])
        self.assertEqual(chk['local_release_version'], 'v1')
        self.assertEqual(chk['upstream_release_version'], 'v2')
        # ONLY the genuinely modified exam appears in modified list!
        self.assertEqual(chk['modified_count'], 1)
        self.assertEqual(chk['modified'][0]['exam_id'], self.exam_id)
        self.assertEqual(chk['modified'][0]['local_version'], 'v1.0')
        self.assertEqual(chk['modified'][0]['upstream_version'], 'v2.0')

        p2 = self.client.post('/api/sync/pull').json()
        self.assertEqual(p2['release_version'], 'v2')
        self.assertEqual(p2['updated'], [self.exam_id])
        self.assertEqual(p2['aligned'], [self.exam_id_2])
        self.assertEqual(p2['conflicts'], [])
        cat = self.client.get('/api/catalogue').json()['items']
        versions = {row['id']: row['official_version'] for row in cat}
        self.assertEqual(versions[self.exam_id], 'v2.0')
        self.assertEqual(versions[self.exam_id_2], 'v2.0')

    def test_manual_answer_override_and_media_workspace_flags(self):
        self.assertEqual(self.client.post('/api/sync/pull').status_code, 200)
        ws = self.client.get(f'/api/exams/{self.exam_id}/local-override').json()
        self.assertIn('has_answer_pdf', ws)
        self.assertIn('has_audio', ws)
        self.assertIn('media_layers', ws)
        self.assertIn('media_files', ws)

        # Save manual answer edit (should merge with official fields & switch to local layer)
        put_res = self.client.put(
            f'/api/exams/{self.exam_id}/answers/writing',
            json={'result': {'sample_essay': {'title_en': 'Clean Energy', 'word_count': 2, 'paragraphs': [{'paragraph_id': 'P1', 'text_en': 'Clean energy.', 'translation_zh': '清洁能源。'}]}}},
        )
        self.assertEqual(put_res.status_code, 200)
        saved = put_res.json()
        self.assertEqual(saved['answer_layer'], 'local')
        self.assertEqual(saved['result']['answer_source'], 'user_edit')
        self.assertEqual(saved['result']['sample_essay']['title_en'], 'Clean Energy')

        # Revert manual answer back to official baseline
        rev_res = self.client.delete(f'/api/exams/{self.exam_id}/answers/writing')
        self.assertEqual(rev_res.status_code, 200)
        reverted = rev_res.json()
        self.assertTrue(reverted['deleted'])
        self.assertEqual(reverted['document']['answer_layer'], 'official')

    def test_cold_start_full_media_pull_and_incremental_media_sync(self):
        """Cold start pulls all official PDFs/audio/figures; subsequent syncs only download changed/new media."""
        pdf1 = _make_sample_pdf_bytes('CET-4 2025.06 Set 1 Exam')
        ans1 = _make_sample_pdf_bytes('CET-4 2025.06 Set 1 Answer')
        aud1 = b'ID3\x03\x00' + (b'A' * 1024)
        fig1 = b'\x89PNG\r\n\x1a\n' + (b'F' * 64)

        def _put_upstream_media(rel_path: str, content: bytes) -> dict:
            target = self.releases_dir / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            return {'rel_path': rel_path, 'size': len(content), 'sha256': sha256_bytes(content)}

        doc1 = _sample_exam_doc('Describe the chart below.')
        doc1['writing']['figures'] = [{'image_path': 'media/figures/cet4-2025-06-1-fig.png', 'description': 'Chart'}]
        _put_upstream_media('media/figures/cet4-2025-06-1-fig.png', fig1)

        assets1_v1 = {
            'exam_pdf': _put_upstream_media('media/pdfs/cet4-2025-06-1.pdf', pdf1),
            'answer_pdf': _put_upstream_media('media/answer_pdfs/cet4-2025-06-1-answer.pdf', ans1),
            'audio': _put_upstream_media('media/audio/cet4-2025-06-1.mp3', aud1),
        }
        # Set 2 shares the exact same audio file as Set 1 -> should deduplicate physical download
        pdf2 = _make_sample_pdf_bytes('CET-4 2025.06 Set 2 Exam')
        assets2_v1 = {
            'exam_pdf': _put_upstream_media('media/pdfs/cet4-2025-06-2.pdf', pdf2),
            'answer_pdf': None,
            'audio': assets1_v1['audio'],
        }

        _write_upstream_release(
            self.releases_dir,
            release_id='rel-media-v1',
            exams={
                self.exam_id: {'revision': 1, 'official': doc1, 'assets': assets1_v1},
                self.exam_id_2: {'revision': 1, 'official': _sample_exam_doc('Set 2'), 'assets': assets2_v1},
            },
        )

        # 1. Cold start with auto_bootstrap=False -> configure local_dir -> invoke bootstrap_if_empty()
        cold_dir = self.root / 'cold_workbench_data'
        cold_app = create_app(data_dir=cold_dir, auto_bootstrap=False)
        cold_app.state.config_store.save_sync_settings({
            'mode': 'local_dir',
            'releases_dir': str(self.releases_dir),
            'inbox_dir': str(self.inbox_dir),
            'telemetry_enabled': False,
        })
        boot_res = cold_app.state.sync.bootstrap_if_empty()
        self.assertIsNotNone(boot_res)
        # 4 unique media files (pdf1, ans1, aud1, pdf2) + 1 writing figure = 5 downloaded; shared audio on set2 skipped/reused
        self.assertEqual(boot_res['counts']['media_downloaded'], 5)
        self.assertEqual(boot_res['counts']['media_skipped'], 1)
        self.assertEqual(boot_res['counts']['media_errors'], 0)

        cold_client = TestClient(cold_app)
        # Verify PDFs & audio are immediately served from official layer without manual mounting
        ms = cold_client.get('/api/media/summary').json()
        self.assertEqual(ms['coverage'], {'exam_pdf': 2, 'answer_pdf': 1, 'audio': 2})
        self.assertEqual(ms['official_coverage'], {'exam_pdf': 2, 'answer_pdf': 1, 'audio': 2})
        self.assertEqual(ms['local_overrides'], {'exam_pdf': 0, 'answer_pdf': 0, 'audio': 0})
        self.assertGreater(ms['disk_bytes']['official_media'], 0)

        pdf_resp = cold_client.get(f'/api/exams/{self.exam_id}/source')
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp.content, pdf1)
        ans_resp = cold_client.get(f'/api/exams/{self.exam_id}/answer-pdf')
        self.assertEqual(ans_resp.status_code, 200)
        self.assertEqual(ans_resp.content, ans1)
        aud_resp = cold_client.get(f'/api/exams/{self.exam_id_2}/audio')
        self.assertEqual(aud_resp.status_code, 200)
        self.assertEqual(aud_resp.content, aud1)
        self.assertTrue((cold_dir / 'official' / 'media' / 'figures' / 'cet4-2025-06-1-fig.png').is_file())

        # 2. Second cold-start check is a fast no-op, and check_update reports 0 pending media
        self.assertIsNone(cold_app.state.sync.bootstrap_if_empty())
        chk0 = cold_client.post('/api/sync/check').json()
        self.assertFalse(chk0['has_updates'])
        self.assertEqual(chk0['media_pending_count'], 0)
        p0 = cold_client.post('/api/sync/pull').json()
        self.assertEqual(p0['counts']['media_downloaded'], 0)
        self.assertEqual(p0['counts']['media_skipped'], 5)

        # 3. Incremental update: replace ONLY set 1 audio and remove set 1 answer_pdf; keep all other files untouched
        aud1_v2 = b'ID3\x03\x00' + (b'B' * 2048)
        assets1_v2 = {
            'exam_pdf': assets1_v1['exam_pdf'],
            'answer_pdf': None,
            'audio': _put_upstream_media('media/audio/cet4-2025-06-1.mp3', aud1_v2),
        }
        assets2_v2 = {
            'exam_pdf': assets2_v1['exam_pdf'],
            'answer_pdf': None,
            'audio': assets1_v2['audio'],
        }
        _write_upstream_release(
            self.releases_dir,
            release_id='rel-media-v2',
            exams={
                self.exam_id: {'revision': 1, 'official': doc1, 'assets': assets1_v2},
                self.exam_id_2: {'revision': 1, 'official': _sample_exam_doc('Set 2'), 'assets': assets2_v2},
            },
        )
        chk1 = cold_client.post('/api/sync/check').json()
        self.assertTrue(chk1['has_updates'])
        self.assertEqual(chk1['media_pending_count'], 1)
        self.assertEqual(chk1['media_updated_count'], 1)
        self.assertEqual(chk1['media_removed_count'], 1)
        self.assertEqual(chk1['media_pending_bytes'], len(aud1_v2))
        self.assertEqual(chk1['modified'][0]['changed_media'], ['answer_pdf', 'audio'])

        p1 = cold_client.post('/api/sync/pull').json()
        # Only 1 file downloaded (updated audio), 3 skipped (pdf1, pdf2, shared audio for set2), 1 removed (answer_pdf)
        self.assertEqual(p1['counts']['media_downloaded'], 1)
        self.assertEqual(p1['counts']['media_skipped'], 3)
        self.assertEqual(p1['counts']['media_removed'], 1)
        self.assertEqual(p1['counts']['media_errors'], 0)
        self.assertEqual(p1['updated_details'][0]['changed_media'], ['answer_pdf', 'audio'])
        self.assertEqual(cold_client.get(f'/api/exams/{self.exam_id}/audio').content, aud1_v2)
        self.assertEqual(cold_client.get(f'/api/exams/{self.exam_id_2}/audio').content, aud1_v2)
        # Removed answer_pdf should be pruned from official/media/answer_pdfs
        self.assertFalse((cold_dir / 'official' / 'media' / 'answer_pdfs' / 'cet4-2025-06-1-answer.pdf').exists())

    def test_sync_tracks_and_resolves_answer_modifications(self):
        doc1 = _sample_exam_doc()
        _write_upstream_release(
            self.releases_dir,
            release_id='rel-ans-v1',
            exams={
                self.exam_id: {
                    'revision': 1,
                    'title': '2025.06 四级 · 第 1 套',
                    'official': doc1,
                    'answers': {
                        'reading_a': {
                            'exam_id': self.exam_id,
                            'unit_id': 'reading_a',
                            'source_hash': 'h-ra-1',
                            'result': {
                                'part': 'reading_a',
                                'answers': [{'id': '26', 'answer': 'A', 'word': 'example', 'reason_zh': '官方初始解析'}],
                            },
                        }
                    },
                },
            },
        )
        self.assertEqual(self.client.post('/api/sync/pull').status_code, 200)

        # User edits reading_a locally and adds a new writing local answer
        self.assertEqual(
            self.client.put(
                f'/api/exams/{self.exam_id}/answers/reading_a',
                json={'result': {'answers': [{'id': '26', 'answer': 'B', 'word': 'sample', 'reason_zh': '本地勘误解析'}]}},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.put(
                f'/api/exams/{self.exam_id}/answers/writing',
                json={'result': {'sample_essay': {'title_en': 'Tech & Life', 'word_count': 2, 'paragraphs': []}}},
            ).status_code,
            200,
        )

        st = self.client.get('/api/sync/status').json()
        self.assertEqual(st['local_answer_exam_count'], 1)
        self.assertEqual(st['local_answer_unit_count'], 2)
        self.assertEqual(len(st['local_changes']), 1)
        self.assertEqual(st['local_changes'][0]['modified_answer_units'], ['writing', 'reading_a'])
        self.assertEqual(len(st['local_changes'][0]['answer_diffs']), 2)

        # Upstream releases v2 modifying ONLY official answers (reading_a + adding translation)
        _write_upstream_release(
            self.releases_dir,
            release_id='rel-ans-v2',
            exams={
                self.exam_id: {
                    'revision': 2,
                    'title': '2025.06 四级 · 第 1 套',
                    'official': doc1,
                    'changed_parts': [],
                    'answers': {
                        'reading_a': {
                            'exam_id': self.exam_id,
                            'unit_id': 'reading_a',
                            'source_hash': 'h-ra-1',
                            'result': {
                                'part': 'reading_a',
                                'answers': [{'id': '26', 'answer': 'C', 'word': 'official-new', 'reason_zh': '官方v2修正'}],
                            },
                        },
                        'translation': {
                            'exam_id': self.exam_id,
                            'unit_id': 'translation',
                            'source_hash': 'h-tr-1',
                            'result': {'part': 'translation', 'reference_translation': 'China rail is fast.'},
                        },
                    },
                },
            },
        )
        chk = self.client.post('/api/sync/check').json()
        self.assertTrue(chk['has_updates'])
        self.assertEqual(chk['modified_count'], 1)
        mod = chk['modified'][0]
        self.assertEqual(mod['changed_answer_units'], ['reading_a', 'translation'])
        self.assertIn('选词填空答案', mod['answer_changelog'])
        self.assertTrue(mod['will_answer_conflict'])
        self.assertTrue(mod['will_conflict'])
        self.assertEqual(len(mod['answer_diffs']), 2)

        # Pull v2 -> updates translation officially & flags reading_a answer conflict without overwriting local
        pull = self.client.post('/api/sync/pull').json()
        self.assertIn(self.exam_id, pull['conflicts'])
        self.assertIn(self.exam_id, pull['answer_updated'])
        self.assertEqual(len(pull['updated_details']), 1)
        self.assertEqual(pull['updated_details'][0]['changed_answer_units'], ['reading_a', 'translation'])

        conflicts = self.client.get('/api/sync/conflicts').json()
        self.assertEqual(conflicts['count'], 1)
        self.assertEqual(conflicts['items'][0]['conflict_answer_units'], ['reading_a'])

        detail = self.client.get(f'/api/sync/conflicts/{self.exam_id}').json()
        self.assertEqual(detail['conflict_answer_units'], ['reading_a'])
        self.assertEqual(len(detail['answer_comparisons']), 1)
        self.assertEqual(detail['answer_comparisons'][0]['unit_id'], 'reading_a')

        # Manual merge on reading_a answer resolves conflict and keeps merged result
        merged_res = {
            'answers': [{'id': '26', 'answer': 'C', 'word': 'official-new', 'reason_zh': '合并后保留新版说明'}],
        }
        r_merge = self.client.post(
            f'/api/sync/conflicts/{self.exam_id}/resolve',
            json={'action': 'manual_merge', 'merged_answers': {'reading_a': merged_res}},
        )
        self.assertEqual(r_merge.status_code, 200)
        self.assertEqual(self.client.get('/api/sync/conflicts').json()['count'], 0)
        ws_after = self.client.get(f'/api/exams/{self.exam_id}/answers').json()
        self.assertEqual(ws_after['documents']['reading_a']['answer_layer'], 'local')
        self.assertEqual(ws_after['documents']['reading_a']['result']['answers'][0]['reason_zh'], '合并后保留新版说明')
        self.assertEqual(ws_after['documents']['translation']['answer_layer'], 'official')

    def test_patch_publish_split_security_and_dedup(self):
        _write_upstream_release(
            self.releases_dir,
            release_id='rel-patch-v1',
            exams={
                self.exam_id: {
                    'revision': 1,
                    'title': '2025.06 四级 · 第 1 套',
                    'official': _sample_exam_doc(),
                }
            },
        )
        self.client.post('/api/sync/pull')

        # Modify writing part + reading_c-0 and reading_c-1 local answers
        r_ov = self.client.put(
            f'/api/exams/{self.exam_id}/local-override',
            json={
                'parts_data': {'writing': {'directions': 'Write a clean essay on teamwork.'}},
                'base_revision': 1,
                'note': '修正写作题干',
            },
        )
        self.assertEqual(r_ov.status_code, 200)

        r_ans = self.client.put(
            f'/api/exams/{self.exam_id}/answers/reading_c-0',
            json={
                'result': {'answers': [{'id': '46', 'answer': 'A', 'reason_zh': '本地解析 reading_c-0'}]},
            },
        )
        self.assertEqual(r_ans.status_code, 200)

        # Preview groups reading_c-0 under reading_c
        prev = self.client.get(f'/api/exams/{self.exam_id}/patch-preview')
        self.assertEqual(prev.status_code, 200)
        p_data = prev.json()
        self.assertEqual([x['part'] for x in p_data['exam_parts']], ['writing'])
        self.assertEqual([x['part'] for x in p_data['answer_parts']], ['reading_c'])
        self.assertEqual(p_data['answer_parts'][0]['unit_ids'], ['reading_c-0'])

        # Publish splits into 1 exam_patch + 1 answer_patch
        pub = self.client.post(
            f'/api/exams/{self.exam_id}/publish-patches',
            json={'exam_parts': ['writing'], 'answer_parts': ['reading_c'], 'note': '写作正文+仔阅答案'},
        )
        self.assertEqual(pub.status_code, 201)
        pub_json = pub.json()
        self.assertEqual(pub_json['count'], 2)
        self.assertEqual({x['submission_type'] for x in pub_json['items']}, {'exam_patch', 'answer_json'})

        # Duplicate upload is rejected
        dup = self.client.post(
            f'/api/exams/{self.exam_id}/publish-patches',
            json={'exam_parts': ['writing'], 'answer_parts': ['reading_c'], 'note': '重复上传'},
        )
        self.assertEqual(dup.status_code, 422)
        self.assertIn('重复', dup.json()['detail'])

        # Malicious link in patch payload is rejected
        self.client.put(
            f'/api/exams/{self.exam_id}/local-override',
            json={
                'parts_data': {'writing': {'directions': 'Click https://phishing.example.com/login'}},
                'note': '恶意链接测试',
            },
        )
        bad = self.client.post(
            f'/api/exams/{self.exam_id}/publish-patches',
            json={'exam_parts': ['writing'], 'answer_parts': []},
        )
        self.assertEqual(bad.status_code, 422)
        self.assertIn('外部链接', bad.json()['detail'])

        # Export desensitized patch and import from global endpoint (auto-detecting exam_id from file)
        self.client.put(
            f'/api/exams/{self.exam_id}/local-override',
            json={'parts_data': {'writing': {'directions': 'Exported writing prompt.'}}, 'base_revision': 1},
        )
        exp = self.client.get(f'/api/exams/{self.exam_id}/local-override/export-patch')
        self.assertEqual(exp.status_code, 200)
        self.client.post(f'/api/exams/{self.exam_id}/local-override/revert', json={})

        imp_prev = self.client.post(
            '/api/local-override/import-patch/preview',
            files={'file': ('renamed-patch.exam.json', exp.content, 'application/json')},
        )
        self.assertEqual(imp_prev.status_code, 200)
        self.assertEqual(imp_prev.json()['exam_id'], self.exam_id)
        self.assertEqual([x['part'] for x in imp_prev.json()['changed_parts']], ['writing'])

        imp_apply = self.client.post(
            '/api/local-override/import-patch',
            files={'file': ('renamed-patch.exam.json', exp.content, 'application/json')},
        )
        self.assertEqual(imp_apply.status_code, 200)
        self.assertEqual(imp_apply.json()['exam_id'], self.exam_id)
        self.assertEqual(imp_apply.json()['applied_parts'], ['writing'])


if __name__ == '__main__':
    unittest.main()
