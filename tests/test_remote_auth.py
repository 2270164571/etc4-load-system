from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from exam_workbench.app import create_app
from exam_workbench.core.config_store import WorkbenchConfigStore
from exam_workbench.transport import RemoteHttpTransport, build_configured_transport, build_transport


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class _FakeOpener:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload
        self.last_request = None

    def open(self, req, timeout=20):
        self.last_request = req
        return _FakeResponse(self.payload)


class RemoteAuthTestCase(unittest.TestCase):
    def test_config_store_remote_auth_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = WorkbenchConfigStore(root / 'config', project_root=root)

            empty = store.get_remote_auth_info()
            self.assertFalse(empty['has_access_key'])
            self.assertEqual(store.get_remote_access_key(), '')

            future = int(time.time()) + 30 * 86400
            saved = store.set_remote_access_key(
                'etc46.v1.ivpart.cipherpart',
                github_login='octocat',
                expires_at=future,
            )
            self.assertTrue(saved['has_access_key'])
            self.assertEqual(saved['github_login'], 'octocat')
            self.assertGreaterEqual(saved['days_left'], 29)
            self.assertFalse(saved['expired'])
            self.assertNotIn('cipherpart', saved['access_key_masked'])

            cleared = store.clear_remote_access_key()
            self.assertFalse(cleared['has_access_key'])

            adm = store.set_remote_access_key('etc46.adm.v1.iv.cipher', github_login='管理端测试机')
            self.assertTrue(adm['has_access_key'])
            self.assertTrue(adm['permanent'])
            self.assertEqual(adm['key_type'], 'admin')
            self.assertFalse(adm['expired'])
            self.assertEqual(adm['expires_at'], 0)

    def test_remote_transport_sends_auth_headers_and_verifies(self) -> None:
        transport = build_transport(
            {'mode': 'remote_http', 'release_base_url': 'https://gw.example.workers.dev'},
            client_id='wb-test-123',
            access_key='etc46.v1.abc.def',
        )
        self.assertIsInstance(transport, RemoteHttpTransport)

        opener = _FakeOpener(
            json.dumps({'ok': True, 'login': 'octocat', 'exp': 1999999999, 'days_left': 30}).encode('utf-8')
        )
        with patch('exam_workbench.transport._http_opener', return_value=opener):
            res = transport.verify_access_key()

        self.assertTrue(res['ok'])
        self.assertEqual(res['github_login'], 'octocat')
        self.assertIsNotNone(opener.last_request)
        headers = {k.lower(): v for k, v in opener.last_request.header_items()}
        self.assertEqual(headers.get('authorization'), 'Bearer etc46.v1.abc.def')
        self.assertEqual(headers.get('x-client-id'), 'wb-test-123')

    def test_remote_inbox_push_sends_auth_headers_and_attachments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = WorkbenchConfigStore(root / 'config', project_root=root)
            store.set_remote_access_key('etc46.adm.v1.iv.cipher', github_login='管理员')
            transport = build_configured_transport(store)
            self.assertIsInstance(transport, RemoteHttpTransport)

            opener = _FakeOpener(json.dumps({'ok': True, 'id': 'fb-1'}).encode('utf-8'))
            with patch('exam_workbench.transport._http_opener', return_value=opener):
                res = transport.push_feedback(
                    {'id': 'fb-1', 'exam_id': 'cet4-2025-06-1'},
                    screenshot_bytes=b'pngdata',
                    screenshot_name='shot.png',
                )
            self.assertTrue(res['delivered'])
            self.assertIsNotNone(opener.last_request)
            self.assertTrue(opener.last_request.full_url.endswith('/inbox/feedback'))
            headers = {k.lower(): v for k, v in opener.last_request.header_items()}
            self.assertEqual(headers.get('authorization'), 'Bearer etc46.adm.v1.iv.cipher')
            body = json.loads(opener.last_request.data.decode('utf-8'))
            self.assertEqual(body['screenshot_name'], 'shot.png')
            self.assertIn('screenshot_b64', body)

    def test_remote_auth_api_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / 'data'
            app = create_app(data_dir=data_dir, auto_bootstrap=False)
            client = TestClient(app)

            r_put = client.put(
                '/api/settings/sync',
                json={'mode': 'remote_http', 'release_base_url': 'https://gw.example.workers.dev'},
            )
            self.assertEqual(r_put.status_code, 200)

            r_login = client.get('/api/settings/sync/auth/login-url')
            self.assertEqual(r_login.status_code, 200)
            login_url = r_login.json()['login_url']
            self.assertTrue(login_url.startswith('https://gw.example.workers.dev/auth/login?'))
            self.assertIn('cid=', login_url)

            future = int(time.time()) + 30 * 86400
            r_cb = client.get(
                f'/api/settings/sync/auth/callback?key=etc46.v1.test.token&login=octocat&expires_at={future}'
            )
            self.assertEqual(r_cb.status_code, 200)
            self.assertIn('octocat', r_cb.text)

            r_status = client.get('/api/settings/sync/auth/status?verify=false')
            self.assertEqual(r_status.status_code, 200)
            status_json = r_status.json()
            self.assertTrue(status_json['has_access_key'])
            self.assertEqual(status_json['github_login'], 'octocat')
            self.assertGreaterEqual(status_json['days_left'], 29)

    def test_sync_mode_restricted_when_local_admin_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            project_root = tmp_path / 'etc4-load-system'
            data_dir = project_root / 'workbench_data'
            cfg_dir = project_root / 'config'
            cfg_dir.mkdir(parents=True, exist_ok=True)
            (cfg_dir / 'sync_profile.json').write_text(
                json.dumps(
                    {
                        'allow_local_sync': False,
                        'mode': 'remote_http',
                        'release_base_url': 'https://api.2270164.xyz',
                        'inbox_api_url': 'https://api.2270164.xyz/inbox',
                    }
                ),
                encoding='utf-8',
            )

            app = create_app(data_dir=data_dir, auto_bootstrap=False)
            app.state.config_store.project_root = project_root.resolve()
            client = TestClient(app)

            # Even if sibling dir exists, without sync_profile.local.json local mode is blocked
            (tmp_path / '四六级试卷管理系统').mkdir()
            r_get = client.get('/api/settings/sync')
            self.assertEqual(r_get.status_code, 200)
            self.assertFalse(r_get.json()['local_sync_available'])
            self.assertEqual(r_get.json()['mode'], 'remote_http')

            r_local_dir = client.put('/api/settings/sync', json={'mode': 'local_dir'})
            self.assertEqual(r_local_dir.status_code, 403)

            r_local_http = client.put('/api/settings/sync', json={'mode': 'local_http'})
            self.assertEqual(r_local_http.status_code, 403)

            # Stale local_dir in sync_channel.json is forced back to remote_http
            app.state.config_store.sync_path.write_text(
                json.dumps({'mode': 'local_dir', 'release_base_url': ''}),
                encoding='utf-8',
            )
            r_forced = client.get('/api/settings/sync')
            self.assertEqual(r_forced.status_code, 200)
            self.assertEqual(r_forced.json()['mode'], 'remote_http')
            self.assertEqual(r_forced.json()['release_base_url'], 'https://api.2270164.xyz')

            # Add sync_profile.local.json -> local modes become available & UI can switch
            (cfg_dir / 'sync_profile.local.json').write_text(
                json.dumps({'allow_local_sync': True, 'mode': 'local_dir'}),
                encoding='utf-8',
            )
            r_get2 = client.get('/api/settings/sync')
            self.assertEqual(r_get2.status_code, 200)
            self.assertTrue(r_get2.json()['local_sync_available'])

            r_local_dir2 = client.put('/api/settings/sync', json={'mode': 'local_dir'})
            self.assertEqual(r_local_dir2.status_code, 200)
            self.assertEqual(r_local_dir2.json()['mode'], 'local_dir')

            r_remote = client.put(
                '/api/settings/sync',
                json={'mode': 'remote_http', 'release_base_url': 'https://api.2270164.xyz'},
            )
            self.assertEqual(r_remote.status_code, 200)
            self.assertEqual(r_remote.json()['mode'], 'remote_http')

    def test_pdf_models_settings_and_detect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / 'data'
            app = create_app(data_dir=data_dir, auto_bootstrap=False)
            client = TestClient(app)

            r_get = client.get('/api/settings/pdf-models')
            self.assertEqual(r_get.status_code, 200)
            body = r_get.json()
            self.assertIn('rapidocr', body)
            self.assertIn('marker', body)
            self.assertIn('mineru', body)
            self.assertEqual(body['config']['python_executable'], '')
            self.assertTrue(body['resolved_python'])

            r_put = client.put(
                '/api/settings/pdf-models',
                json={'python_executable': 'Z:/nonexistent/python.exe'},
            )
            self.assertEqual(r_put.status_code, 200)
            updated = r_put.json()
            self.assertEqual(updated['config']['python_executable'], 'Z:/nonexistent/python.exe')
            self.assertFalse(updated['rapidocr']['available'])
            self.assertFalse(updated['marker']['available'])
            self.assertFalse(updated['mineru']['available'])

            r_reset = client.put('/api/settings/pdf-models', json={'python_executable': ''})
            self.assertEqual(r_reset.status_code, 200)
            r_detect = client.post('/api/settings/pdf-models/detect')
            self.assertEqual(r_detect.status_code, 200)
            self.assertTrue(r_detect.json()['resolved_python'])

            r_api = client.put(
                '/api/settings/pdf-models',
                json={
                    'mode': 'remote_api',
                    'local_engine': 'marker',
                    'base_url': 'https://mineru.example.com/api/v4',
                    'model': 'mineru-v2',
                    'timeout': 90,
                    'api_key': 'secret-pdf-key',
                },
            )
            self.assertEqual(r_api.status_code, 200)
            api_cfg = r_api.json()['config']
            self.assertEqual(api_cfg['mode'], 'remote_api')
            self.assertEqual(api_cfg['local_engine'], 'marker')
            self.assertEqual(api_cfg['base_url'], 'https://mineru.example.com/api/v4')
            self.assertEqual(api_cfg['model'], 'mineru-v2')
            self.assertEqual(api_cfg['timeout'], 90)
            self.assertTrue(api_cfg['has_key'])
            self.assertNotIn('api_key', api_cfg)

            r_clear = client.put('/api/settings/pdf-models', json={'base_url': '', 'clear_key': True})
            self.assertEqual(r_clear.status_code, 200)
            self.assertFalse(r_clear.json()['config']['has_key'])

            r_test_empty = client.post('/api/settings/pdf-models/test')
            self.assertEqual(r_test_empty.status_code, 200)
            self.assertFalse(r_test_empty.json()['ok'])


if __name__ == '__main__':
    unittest.main()
