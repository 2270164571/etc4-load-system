import gzip
import hashlib
import http.server
import json
import socketserver
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from exam_workbench.core.config_store import SyncConfigStore
from exam_workbench.media_store import MediaStore
from exam_workbench.repository import DOMAIN_FILES, OverlayRepository
from exam_workbench.sync_service import SyncService
from exam_workbench.transport import RemoteHttpTransport


class _KeepAliveHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    connection_count = 0
    count_lock = threading.Lock()

    def setup(self):
        super().setup()
        with self.count_lock:
            _KeepAliveHandler.connection_count += 1

    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == '/missing.json':
            body = b'{"error":"not found"}'
            self.send_response(404)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == '/gzip.json':
            raw = gzip.compress(json.dumps({'ok': True, 'gzip': True}).encode('utf-8'))
            self.send_response(200)
            self.send_header('Content-Encoding', 'gzip')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        body = json.dumps({'path': self.path}).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


class SyncSpeedOptimizationTests(unittest.TestCase):
    def test_keepalive_pool_reuses_connection_and_handles_gzip_and_404(self):
        _KeepAliveHandler.connection_count = 0
        server = _ThreadingHTTPServer(('127.0.0.1', 0), _KeepAliveHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            transport = RemoteHttpTransport(
                f'http://127.0.0.1:{port}',
                access_key='test-key',
                client_id='test-client',
            )
            for i in range(5):
                data = transport.read_release_json(f'item_{i}.json')
                self.assertEqual(data['path'], f'/item_{i}.json')
            self.assertEqual(_KeepAliveHandler.connection_count, 1)

            gz_data = transport.read_release_json('gzip.json')
            self.assertEqual(gz_data, {'ok': True, 'gzip': True})

            with self.assertRaises(FileNotFoundError):
                transport.read_release_bytes('missing.json')
        finally:
            server.shutdown()
            server.server_close()

    def test_pull_update_concurrent_exams_and_skip_unchanged_domains(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / 'workbench_data'
            repo = OverlayRepository(data_dir=data_dir)
            media = MediaStore(data_dir=data_dir)

            unchanged_domain_bytes = b'{"items": []}'
            unchanged_sha = hashlib.sha256(unchanged_domain_bytes).hexdigest()
            repo.write_official_domain_bytes('community_patches', unchanged_domain_bytes, expected_sha256=unchanged_sha)

            changed_domain_bytes = b'{"items": [{"id": "fb1"}]}'
            changed_sha = hashlib.sha256(changed_domain_bytes).hexdigest()

            repo.write_official_manifest({
                'release_id': 'r1',
                'release_version': 'v1.0',
                'exams': [],
                'domains': {
                    'community_patches': {'rel_path': DOMAIN_FILES['community_patches'], 'sha256': unchanged_sha},
                },
            })

            exam_payloads = {}
            upstream_exams = []
            exam_ids = ['cet4-2024-12-1', 'cet4-2024-12-2', 'cet4-2024-12-3', 'cet4-2025-06-1']
            for i, eid in enumerate(exam_ids, start=1):
                pkg = {
                    'exam_id': eid,
                    'exam_uid': f'uid-{i}',
                    'revision': 1,
                    'version': 'v1.0',
                    'metadata': {'title': f'Exam {i}'},
                    'official': {'writing': {'prompt': f'P{i}'}},
                    'answers': {},
                    'assets': {},
                }
                raw = json.dumps(pkg).encode('utf-8')
                sha = hashlib.sha256(raw).hexdigest()
                exam_payloads[f'patches/{eid}.json'] = raw
                upstream_exams.append({
                    'exam_id': eid,
                    'exam_uid': f'uid-{i}',
                    'revision': 1,
                    'version': 'v1.0',
                    'title': f'Exam {i}',
                    'content_sha256': sha,
                    'patch_rel_path': f'patches/{eid}.json',
                    'assets': {},
                })

            upstream_manifest = {
                'release_id': 'r2',
                'release_version': 'v2.0',
                'exam_count': 4,
                'exams': upstream_exams,
                'domains': {
                    'community_patches': {'rel_path': DOMAIN_FILES['community_patches'], 'sha256': unchanged_sha},
                    'feedback_status': {'rel_path': DOMAIN_FILES['feedback_status'], 'sha256': changed_sha},
                },
            }

            active = 0
            peak = 0
            requested_paths = []
            lock = threading.Lock()

            def read_release_bytes(rel_path: str) -> bytes:
                nonlocal active, peak
                with lock:
                    requested_paths.append(rel_path)
                    if rel_path.startswith('patches/'):
                        active += 1
                        peak = max(peak, active)
                if rel_path.startswith('patches/'):
                    time.sleep(0.05)
                try:
                    if rel_path == 'manifest.json':
                        return json.dumps(upstream_manifest).encode('utf-8')
                    if rel_path in exam_payloads:
                        return exam_payloads[rel_path]
                    if rel_path == DOMAIN_FILES['feedback_status']:
                        return changed_domain_bytes
                    raise FileNotFoundError(rel_path)
                finally:
                    if rel_path.startswith('patches/'):
                        with lock:
                            active -= 1

            transport = MagicMock()
            transport.read_release_bytes.side_effect = read_release_bytes
            transport.read_release_json.side_effect = lambda rel: json.loads(read_release_bytes(rel).decode('utf-8'))

            svc = SyncService(
                repo=repo,
                config_store=MagicMock(),
                media=media,
                catalogue=MagicMock(),
            )
            svc.get_transport = lambda: transport
            res = svc.pull_update()

            self.assertEqual(res['counts']['added'], 4)
            self.assertEqual(res['errors'], [])
            self.assertGreater(peak, 1)
            self.assertNotIn(DOMAIN_FILES['community_patches'], requested_paths)
            self.assertIn(DOMAIN_FILES['feedback_status'], requested_paths)

    def test_check_update_with_include_diffs_fetches_concurrently(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / 'workbench_data'
            repo = OverlayRepository(data_dir=data_dir)
            media = MediaStore(data_dir=data_dir)

            local_exams = []
            upstream_exams = []
            upstream_pkgs = {}
            exam_ids = ['cet4-2024-12-1', 'cet4-2024-12-2', 'cet4-2024-12-3', 'cet4-2025-06-1']
            for i, eid in enumerate(exam_ids, start=1):
                old_pkg = {
                    'exam_id': eid,
                    'exam_uid': f'uid-{i}',
                    'revision': 1,
                    'version': 'v1.0',
                    'official': {'writing': {'prompt': f'Old {i}'}},
                    'answers': {},
                }
                repo.write_official_package_bytes(eid, json.dumps(old_pkg).encode('utf-8'))
                local_exams.append({
                    'exam_id': eid,
                    'exam_uid': f'uid-{i}',
                    'revision': 1,
                    'version': 'v1.0',
                    'content_sha256': f'old-sha-{i}',
                })
                new_pkg = {
                    'exam_id': eid,
                    'exam_uid': f'uid-{i}',
                    'revision': 2,
                    'version': 'v1.1',
                    'official': {'writing': {'prompt': f'New {i}'}},
                    'answers': {},
                }
                upstream_pkgs[f'patches/{eid}.json'] = new_pkg
                upstream_exams.append({
                    'exam_id': eid,
                    'exam_uid': f'uid-{i}',
                    'revision': 2,
                    'version': 'v1.1',
                    'title': f'Exam {i}',
                    'content_sha256': f'new-sha-{i}',
                    'patch_rel_path': f'patches/{eid}.json',
                })

            repo.write_official_manifest({'release_id': 'r1', 'release_version': 'v1.0', 'exams': local_exams})
            upstream_manifest = {'release_id': 'r2', 'release_version': 'v1.1', 'exams': upstream_exams}

            active = 0
            peak = 0
            lock = threading.Lock()

            def read_release_json(rel_path: str):
                nonlocal active, peak
                if rel_path == 'manifest.json':
                    return upstream_manifest
                with lock:
                    active += 1
                    peak = max(peak, active)
                time.sleep(0.05)
                try:
                    return upstream_pkgs[rel_path]
                finally:
                    with lock:
                        active -= 1

            transport = MagicMock()
            transport.read_release_json.side_effect = read_release_json
            svc = SyncService(
                repo=repo,
                config_store=MagicMock(),
                media=media,
                catalogue=MagicMock(),
            )
            svc.get_transport = lambda: transport
            result = svc.check_update(emit_telemetry=False, include_diffs=True)

            self.assertEqual(result['modified_count'], 4)
            self.assertGreater(peak, 1)


if __name__ == '__main__':
    unittest.main()
