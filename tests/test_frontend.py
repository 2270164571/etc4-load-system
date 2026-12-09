"""Check that a browser can revalidate the local UI after it changes."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.runtime/python'))
from fastapi import FastAPI
from fastapi.testclient import TestClient
from exam_workbench.frontend import FrontendFiles


class FrontendCacheTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(dir=ROOT / 'temp')
        self.root = Path(self.folder.name)
        (self.root / 'assets').mkdir()
        (self.root / 'index.html').write_text('<html>first build</html>', encoding='utf-8')
        (self.root / 'assets/app.js').write_text('export const version = 1', encoding='utf-8')
        app = FastAPI()
        app.mount('/', FrontendFiles(directory=self.root, html=True))
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.folder.cleanup()

    def test_entry_and_modules_require_revalidation(self):
        for path in ('/', '/index.html', '/assets/app.js'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['cache-control'], 'no-cache')
                self.assertIn('etag', response.headers)

    def test_unchanged_resource_allows_conditional_reuse(self):
        first = self.client.get('/assets/app.js')
        response = self.client.get('/assets/app.js', headers={'If-None-Match': first.headers['etag']})
        self.assertEqual(response.status_code, 304)
        self.assertEqual(response.headers['cache-control'], 'no-cache')

    def test_changed_entry_replaces_cached_page(self):
        first = self.client.get('/')
        (self.root / 'index.html').write_text('<html>new build with colored states</html>', encoding='utf-8')
        response = self.client.get('/', headers={'If-None-Match': first.headers['etag']})
        self.assertEqual(response.status_code, 200)
        self.assertIn('colored states', response.text)
        self.assertNotEqual(first.headers['etag'], response.headers['etag'])


if __name__ == '__main__':
    unittest.main()
