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


if __name__ == '__main__':
    unittest.main()
