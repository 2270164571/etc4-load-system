"""Reading transformation and the EL protocol, using isolated storage and mock services."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / '.runtime/python'))
from fastapi import FastAPI
from fastapi.testclient import TestClient
from exam_workbench.answers_api import install_answers
from exam_workbench.el_api import install_el
from exam_workbench.el_client import ElError, normalize_base
from exam_workbench.el_materials import convert_article, source_stamp
from exam_workbench.config import ROOT, read_json, write_json
from answer_fixtures import FixtureCatalogue, sample_row, generate_response


class FakeEl:
    def __init__(self):
        self.batches = []
        self.roles = ['USER']
        self.user_id = '00000001'
        self.expiry = 3600
        self.seen = set()
        self.fail_ids = set()
        self.error = None
        self.refreshes = 0
        self.entered = threading.Event()
        self.release = None

    def __call__(self, base, path, body, token=None):
        if path in ('/api/users/login', '/api/users/refresh'):
            if path.endswith('refresh'):
                self.refreshes += 1
                self.assert_token(token)
            return {'accessToken': 'private-access', 'refreshToken': 'private-refresh', 'expiresIn': self.expiry,
                    'user': {'id': self.user_id, 'account': 'fixture', 'username': '测试账号', 'tenantId': 1, 'roles': self.roles}}
        if path.endswith('logout'):
            return {}
        self.assert_token(token)
        assert path == '/api/articles/import/batch'
        assert body['analyzeMetadata'] is False
        assert 1 <= len(body['items']) <= 20
        self.batches.append(deepcopy(body['items']))
        self.entered.set()
        if self.release:
            self.release.wait(5)
        if self.error:
            raise self.error
        items = []
        for index, item in enumerate(body['items']):
            content_hash = sha256(item['article']['originalText'].encode()).hexdigest()
            status = ('FAILED' if item['sourceId'] in self.fail_ids else
                      'SKIPPED_DUPLICATE' if content_hash in self.seen else 'CREATED')
            if status == 'CREATED':
                self.seen.add(content_hash)
            items.append({'index': index, 'sourceId': item['sourceId'], 'status': status,
                          'contentHash': content_hash if status != 'FAILED' else None,
                          'errorCode': 'BIZ_7006' if status == 'FAILED' else None, 'message': status})
        return {'total': len(items), 'successCount': sum(i['status'] == 'CREATED' for i in items),
                'duplicateCount': sum(i['status'] == 'SKIPPED_DUPLICATE' for i in items),
                'failureCount': sum(i['status'] == 'FAILED' for i in items), 'items': items}

    @staticmethod
    def assert_token(token):
        assert token == 'private-access'


class ElImportTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(dir=ROOT / 'temp')
        self.root = Path(self.folder.name)
        self.patches = [patch('exam_workbench.answers.ANSWERS', self.root / 'answers'),
                        patch('exam_workbench.el_imports.IMPORTS', self.root / 'imports')]
        for item in self.patches:
            item.start()
        self.catalogue = FixtureCatalogue()
        row = self.catalogue.row
        row['_data']['reading']['section_b']['passage_title'] = 'School life'
        row['_data']['reading']['section_c']['passages'].append(
            {'label': 'Passage Two', 'title': 'Another day', 'paragraphs': ['Books open doors.'], 'questions': []})
        app = FastAPI()
        app.state.proofreading = type('Settings', (), {'settings': lambda _, public=False: {
            'provider': 'ollama', 'base_url': 'http://127.0.0.1:11434', 'model': 'fixture', 'timeout': 30, 'api_key': ''}})()
        self.answers = install_answers(app, self.catalogue)
        self.service = install_el(app, self.catalogue, self.answers)
        self.client = TestClient(app)
        self.fake = FakeEl()
        self.transport = patch('exam_workbench.el_client.post_json', side_effect=self.fake)
        self.transport.start()
        self.model = patch('exam_workbench.answers.request_json', side_effect=generate_response)
        self.model_mock = self.model.start()
        self.key = row['id']

    def tearDown(self):
        if self.fake.release:
            self.fake.release.set()
        self.service.executor.shutdown(wait=True, cancel_futures=True)
        self.answers.executor.shutdown(wait=True, cancel_futures=True)
        self.client.close()
        self.model.stop(); self.transport.stop()
        for item in reversed(self.patches):
            item.stop()
        self.folder.cleanup()

    def login(self, **changes):
        response = self.client.post('/api/el/login', json={
            'base_url': 'http://localhost:9090', 'login_identifier': 'fixture', 'password': 'private-password', **changes})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def wait(self, task_id):
        for _ in range(500):
            task = self.client.get('/api/el/imports/' + task_id).json()
            if task['status'] not in ('preparing', 'importing'):
                return task
            time.sleep(.01)
        self.fail('EL task did not finish')

    def prepare(self, parts=None, generate=True):
        response = self.client.post('/api/el/imports', json={'exam_ids': [self.key],
            'parts': parts or ['reading_a', 'reading_b', 'reading_c'], 'generate_missing': generate})
        self.assertEqual(response.status_code, 202, response.text)
        return self.wait(response.json()['id'])

    def submit(self, task, session=None):
        session = session or self.login()
        response = self.client.post(f'/api/el/imports/{task["id"]}/submit', json={'session_id': session['session_id']})
        self.assertEqual(response.status_code, 202, response.text)
        return self.wait(task['id'])

    def test_reading_only_conversion_four_articles_and_answer_only_generation(self):
        before = deepcopy(self.catalogue.row['_data'])
        task = self.prepare()
        self.assertEqual([i['status'] for i in task['items']], ['READY'] * 4)
        self.assertEqual(task['items'][0]['article']['originalText'], 'Students study every day and work carefully.')
        self.assertEqual(task['items'][1]['article']['title'], 'School life')
        self.assertEqual(task['items'][1]['article']['originalText'],
                         'Teachers receive training. Students receive support.\n\nThe school has a library.')
        self.assertEqual(task['items'][2]['article']['originalText'], 'Students benefit from reading.')
        self.assertEqual(task['items'][3]['article']['originalText'], 'Books open doors.')
        self.assertEqual(self.model_mock.call_count, 2, 'Only solve and independent review should run')
        self.assertEqual(self.catalogue.row['_data'], before)
        self.assertIsNone(self.answers.document(self.key, __import__('exam_workbench.answer_materials', fromlist=['find_material']).find_material(self.catalogue.row, 'reading_a')))
        self.model_mock.reset_mock()
        again = self.prepare(['reading_a'])
        self.assertEqual(again['items'][0]['status'], 'READY')
        self.model_mock.assert_not_called()

    def test_missing_answers_do_not_block_b_and_c_or_require_their_questions(self):
        reading = self.catalogue.row['_data']['reading']
        reading['section_b']['statements'] = []
        for passage in reading['section_c']['passages']:
            passage['questions'] = []
        task = self.prepare(generate=False)
        self.assertEqual([i['status'] for i in task['items']], ['BLOCKED', 'READY', 'READY', 'READY'])
        self.model_mock.assert_not_called()
        task = self.submit(task)
        self.assertEqual([i['status'] for i in task['items']], ['BLOCKED', 'CREATED', 'CREATED', 'CREATED'])

    def test_changed_source_invalidates_cached_choices_and_prepared_article(self):
        task = self.prepare(['reading_a'])
        self.catalogue.row['_data']['reading']['section_a']['paragraphs'][0] += ' New content.'
        task = self.submit(task)
        self.assertEqual(task['items'][0]['status'], 'BLOCKED')
        self.assertEqual(self.fake.batches, [])
        self.assertEqual(self.prepare(['reading_a'], generate=False)['items'][0]['status'], 'BLOCKED')

    def test_uncertain_and_missing_answers_are_never_exported(self):
        def uncertain(*args, **kwargs):
            value = generate_response(*args, **kwargs)
            for answer in value['answers']:
                answer['word'] = None; answer['option_label'] = None
            return value
        self.model_mock.side_effect = uncertain
        task = self.prepare(['reading_a'])
        self.assertEqual(task['items'][0]['status'], 'BLOCKED')
        self.assertIsNone(task['items'][0]['article'])

    def test_generic_section_titles_fall_back_to_exam_identity(self):
        self.catalogue.row['_data']['reading']['section_a']['title'] = 'Section A'
        self.catalogue.row['_data']['reading']['section_b'].update(title='Section B', passage_title='')
        task = self.prepare(['reading_a', 'reading_b'])
        self.assertEqual(task['items'][0]['article']['title'], '2025.06 四级 · 第 1 套 · 选词填空')
        self.assertEqual(task['items'][1]['article']['title'], '2025.06 四级 · 第 1 套 · 段落匹配')

    def test_changed_answers_require_previewing_a_new_completed_article(self):
        from exam_workbench.answer_materials import find_material
        task = self.prepare(['reading_a'])
        unit = find_material(self.catalogue.row, 'reading_a')
        write_json(self.answers._document_path(self.key, 'reading_a'), {
            'source_hash': unit['source_hash'], 'result': {'answers': [
                {'number': 26, 'option_label': 'C', 'word': 'difficult'},
                {'number': 27, 'option_label': 'B', 'word': 'carefully'}]}})
        task = self.submit(task)
        self.assertEqual(task['items'][0]['status'], 'BLOCKED')
        self.assertIn('答案已更新', task['items'][0]['message'])
        self.assertEqual(self.fake.batches, [])

    def test_malformed_blank_structure_is_blocked_before_model_calls(self):
        self.catalogue.row['_data']['reading']['section_a']['paragraphs'][0] += ' __28__'
        task = self.prepare(['reading_a'])
        self.assertEqual(task['items'][0]['status'], 'BLOCKED')
        self.model_mock.assert_not_called()

    def test_existing_full_answer_document_is_reused_without_overwrite(self):
        from exam_workbench.answer_materials import find_material
        unit = find_material(self.catalogue.row, 'reading_a')
        document = {'source_hash': unit['source_hash'], 'result': {'answers': [
            {'number': 26, 'option_label': 'A', 'word': 'study'},
            {'number': 27, 'option_label': 'B', 'word': 'carefully'}], 'paragraph_analysis': ['preserve me']}}
        path = self.answers._document_path(self.key, 'reading_a')
        write_json(path, document)
        task = self.prepare(['reading_a'])
        self.assertEqual(task['items'][0]['answer_source'], 'saved_answers')
        self.assertEqual(read_json(path), document)
        self.model_mock.assert_not_called()

    def test_batch_results_retry_and_no_credential_persistence(self):
        task = self.prepare()
        failed = task['items'][1]['id']
        self.fake.fail_ids.add(failed)
        self.fake.seen.add(sha256(task['items'][2]['article']['originalText'].encode()).hexdigest())
        session = self.login()
        self.assertEqual(session['user']['id'], '00000001')
        self.assertNotIn('accessToken', json.dumps(session))
        task = self.submit(task, session)
        self.assertEqual([i['status'] for i in task['items']], ['CREATED', 'FAILED', 'SKIPPED_DUPLICATE', 'CREATED'])
        self.fake.fail_ids.clear()
        task = self.submit(task, session)
        self.assertEqual(len(self.fake.batches[1]), 1)
        self.assertEqual(self.fake.batches[1][0]['sourceId'], failed)
        self.assertEqual(sum(i['status'] == 'CREATED' for i in task['items']), 3)
        for path in self.root.rglob('*.json'):
            value = path.read_text(encoding='utf-8')
            for secret in ('private-password', 'private-access', 'private-refresh', session['session_id']):
                self.assertNotIn(secret, value)

    def test_network_uncertainty_can_be_retried_as_duplicate(self):
        task = self.prepare(['reading_b'])
        self.fake.error = ElError('timeout', code='EL_CONNECTION', uncertain=True)
        task = self.submit(task)
        self.assertEqual(task['status'], 'paused')
        self.assertEqual(task['items'][0]['status'], 'UNKNOWN')
        self.fake.seen.add(sha256(task['items'][0]['article']['originalText'].encode()).hexdigest())
        self.fake.error = None
        task = self.submit(task)
        self.assertEqual(task['items'][0]['status'], 'SKIPPED_DUPLICATE')

    def test_invalid_response_keeps_whole_batch_unconfirmed(self):
        task = self.prepare(['reading_b', 'reading_c'])
        original = self.fake.__call__
        def broken(base, path, body, token=None):
            value = original(base, path, body, token)
            if path.endswith('/batch'):
                value['items'][0]['sourceId'] = 'wrong-source'
            return value
        with patch('exam_workbench.el_client.post_json', side_effect=broken):
            task = self.submit(task)
        self.assertEqual([i['status'] for i in task['items']], ['UNKNOWN'] * 3)

    def test_permission_errors_pause_and_target_account_cannot_change(self):
        task = self.prepare(['reading_b'])
        self.fake.error = ElError('permission denied', code='AUTHZ_2001', status=403)
        task = self.submit(task)
        self.assertEqual(task['status'], 'paused')
        self.fake.user_id = '00000002'
        session = self.login()
        response = self.client.post(f'/api/el/imports/{task["id"]}/submit', json={'session_id': session['session_id']})
        self.assertEqual(response.status_code, 422)
        self.assertIn('绑定其他', response.text)

    def test_expiry_refresh_and_expired_session_requires_relogin(self):
        task = self.prepare(['reading_b'])
        session = self.login()
        stored = self.service.sessions.get(session['session_id'])
        stored.expires_at = time.time() + 200
        self.submit(task, session)
        self.assertEqual(self.fake.refreshes, 1)
        stored.expires_at = time.time() - 1
        fresh = self.prepare(['reading_c'])
        response = self.client.post(f'/api/el/imports/{fresh["id"]}/submit', json={'session_id': session['session_id']})
        self.assertEqual(response.status_code, 422)
        self.assertIn('EL_LOGIN_REQUIRED', response.text)

    def test_unsupported_roles_and_non_reading_parts_are_rejected(self):
        for roles in (['ADMIN'], ['USER', 'TEACHER'], [], ['STUDENT']):
            self.fake.roles = roles
            response = self.client.post('/api/el/login', json={'base_url': 'http://localhost:9090',
                'login_identifier': 'fixture', 'password': 'secret'})
            self.assertEqual(response.status_code, 422)
        self.fake.roles = ['USER', 'SUPER_ADMIN']
        self.assertEqual(self.login()['destination'], '全局文库')
        for parts in (['writing'], ['listening'], ['translation'], []):
            self.assertEqual(self.client.post('/api/el/imports', json={'exam_ids': [self.key], 'parts': parts}).status_code, 422)

    def test_stop_records_inflight_result_before_pausing(self):
        task = self.prepare(['reading_b'])
        session = self.login()
        self.fake.release = threading.Event()
        response = self.client.post(f'/api/el/imports/{task["id"]}/submit', json={'session_id': session['session_id']})
        self.assertEqual(response.status_code, 202)
        self.assertTrue(self.fake.entered.wait(2))
        self.client.post(f'/api/el/imports/{task["id"]}/cancel')
        self.fake.release.set()
        task = self.wait(task['id'])
        self.assertEqual(task['items'][0]['status'], 'CREATED')
        self.assertNotEqual(task['status'], 'importing')

    def test_batches_of_at_most_twenty_and_restart_recovery(self):
        from exam_workbench.el_imports import ElImportService
        template = self.prepare(['reading_b'])
        many = deepcopy(template)
        many['items'] = [dict(deepcopy(template['items'][0]), id=f'row-{i}') for i in range(43)]
        write_json(self.service._path(many['id']), many)
        task = self.submit(many)
        self.assertEqual([len(batch) for batch in self.fake.batches], [20, 20, 3])
        task.update(status='importing')
        task['items'][0]['status'] = 'SENDING'
        write_json(self.service._path(task['id']), task)
        other = ElImportService(self.catalogue, self.answers)
        try:
            recovered = other.read(task['id'])
            self.assertEqual(recovered['status'], 'paused')
            self.assertEqual(recovered['items'][0]['status'], 'UNKNOWN')
            self.assertEqual(recovered['items'][1]['status'], task['items'][1]['status'])
        finally:
            other.shutdown()

    def test_plain_text_title_and_source_identity_ignore_b_questions(self):
        row = deepcopy(self.catalogue.row)
        source = row['_data']['reading']['section_b']
        source['paragraphs'] = [{'label': 'A', 'content': '<p>Reading &amp; learning.</p><p>Next.</p>'}]
        source['passage_title'] = '**[School](https://example.com)**'
        first = source_stamp(row, 'reading_b')
        source['statements'] = []
        self.assertEqual(first, source_stamp(row, 'reading_b'))
        article = convert_article(row, 'reading_b')
        self.assertEqual(article['title'], 'School')
        self.assertEqual(article['originalText'], 'Reading & learning.\nNext.')
        self.assertEqual(json.loads(article['examTags']), ['英语四级'])
        source['paragraphs'] = ['x' * 100001]
        with self.assertRaisesRegex(ValueError, '100000'):
            convert_article(row, 'reading_b')

    def test_base_urls_reject_credentials_and_non_http_schemes(self):
        self.assertEqual(normalize_base(' HTTP://LOCALHOST:9090/ '), 'http://localhost:9090')
        for url in ('file:///C:/x', 'https://user:secret@example.com', 'http://localhost:9090?token=x', 'http://localhost:bad'):
            with self.assertRaises(ElError):
                normalize_base(url)


if __name__ == '__main__':
    unittest.main()
