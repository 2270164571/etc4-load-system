"""End-to-end tests for software update checking, incremental hot-update apply, and rollback."""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
import zipfile

from fastapi.testclient import TestClient

from exam_workbench.app import create_app


def _make_bundle_zip(path: Path, version_text: str = '2.1.0') -> tuple[int, str]:
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('exam_workbench/__init__.py', f"__version__ = '{version_text}'\n")
        zf.writestr('web/dist/index.html', f'<!doctype html><title>v{version_text}</title>')
    data = path.read_bytes()
    return len(data), hashlib.sha256(data).hexdigest()


class AppUpdaterTestCase(unittest.TestCase):
    def test_check_apply_and_rollback_incremental_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bundle_path = tmp_path / 'app-bundle-v2.1.0.zip'
            bundle_size, bundle_sha = _make_bundle_zip(bundle_path, '2.1.0')

            state = {
                'manifest': {
                    'app_version': '2.1.0',
                    'tag': 'v2.1.0',
                    'min_runtime_version': 1,
                    'published_at': '2026-12-12T16:00:00Z',
                    'changelog': ['修复听力进度保存', '统一 PDF 模型配置卡片'],
                    'bundle': {
                        'filename': 'app-bundle-v2.1.0.zip',
                        'size': bundle_size,
                        'sha256': bundle_sha,
                    },
                    'installers': {
                        'windows': 'CET-Workbench-Setup-2.1.0.exe',
                        'macos': 'CET-Workbench-2.1.0.dmg',
                    },
                },
                'bundle_bytes': bundle_path.read_bytes(),
                'required_key': 'etc46.v1.test-token',
                'seen_auth': [],
            }

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, format, *args):  # noqa: A002
                    return

                def do_GET(self):  # noqa: N802
                    auth_header = self.headers.get('Authorization', '')
                    state['seen_auth'].append((self.path, auth_header, self.headers.get('X-Client-Id', '')))
                    if auth_header != f"Bearer {state['required_key']}":
                        payload = json.dumps({'ok': False, 'error': '缺少有效访问密钥'}).encode('utf-8')
                        self.send_response(401)
                        self.send_header('Content-Type', 'application/json')
                        self.send_header('Content-Length', str(len(payload)))
                        self.end_headers()
                        self.wfile.write(payload)
                        return
                    if self.path == '/app/manifest.json':
                        payload = json.dumps(state['manifest']).encode('utf-8')
                        self.send_response(200)
                        self.send_header('Content-Type', 'application/json')
                        self.send_header('Content-Length', str(len(payload)))
                        self.end_headers()
                        self.wfile.write(payload)
                        return
                    if self.path == '/app/releases/v2.1.0/app-bundle-v2.1.0.zip':
                        payload = state['bundle_bytes']
                        self.send_response(200)
                        self.send_header('Content-Type', 'application/octet-stream')
                        self.send_header('Content-Length', str(len(payload)))
                        self.end_headers()
                        self.wfile.write(payload)
                        return
                    self.send_response(404)
                    self.end_headers()

            server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                data_dir = tmp_path / 'data'
                app = create_app(data_dir=data_dir, auto_bootstrap=False)
                client = TestClient(app)

                base_url = f'http://127.0.0.1:{port}'
                r_cfg = client.put('/api/app-update/config', json={'update_base_url': base_url})
                self.assertEqual(r_cfg.status_code, 200)
                self.assertEqual(r_cfg.json()['effective_base_url'], base_url)

                # Without access key -> 401 surfaces friendly auth hint
                r_unauth = client.post('/api/app-update/check')
                self.assertEqual(r_unauth.status_code, 502)
                self.assertIn('鉴权失败', r_unauth.json()['detail'])

                # Configure access key in config_store and verify authenticated check/apply
                app.state.config_store.set_remote_access_key(state['required_key'])

                r_chk = client.post('/api/app-update/check')
                self.assertEqual(r_chk.status_code, 200)
                chk = r_chk.json()
                self.assertTrue(chk['update_available'])
                self.assertEqual(chk['update_type'], 'incremental')
                self.assertEqual(chk['latest_version'], '2.1.0')
                self.assertEqual(len(chk['changelog']), 2)

                r_apply = client.post('/api/app-update/apply')
                self.assertEqual(r_apply.status_code, 200)
                applied = r_apply.json()
                self.assertTrue(applied['applied'])
                self.assertTrue(applied['pending_restart'])
                self.assertEqual(applied['applied_version'], '2.1.0')

                current_dir = data_dir / 'app_updates' / 'current'
                self.assertTrue((current_dir / 'exam_workbench' / '__init__.py').is_file())
                self.assertTrue((current_dir / 'web' / 'dist' / 'index.html').is_file())
                self.assertTrue((current_dir / 'meta.json').is_file())

                r_status = client.get('/api/app-update/status')
                self.assertEqual(r_status.status_code, 200)
                self.assertTrue(r_status.json()['pending_restart'])
                self.assertEqual(r_status.json()['staged_version'], '2.1.0')

                r_rb = client.post('/api/app-update/rollback')
                self.assertEqual(r_rb.status_code, 200)
                self.assertFalse(current_dir.exists())

                # Verify runtime version gating
                state['manifest']['min_runtime_version'] = 99
                r_major = client.post('/api/app-update/check')
                self.assertEqual(r_major.status_code, 200)
                self.assertEqual(r_major.json()['update_type'], 'installer_required')

                # Verify SHA256 mismatch rejection
                state['manifest']['min_runtime_version'] = 1
                state['manifest']['bundle']['sha256'] = '0' * 64
                r_bad = client.post('/api/app-update/apply')
                self.assertEqual(r_bad.status_code, 502)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == '__main__':
    unittest.main()
