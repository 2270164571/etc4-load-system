"""Audio delivery contract: browser seeking, MIME types, missing data, and confinement."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / '.runtime/python'))
from fastapi import FastAPI
from fastapi.testclient import TestClient
from exam_workbench.audio import install_audio, audio_metadata
from exam_workbench.config import ROOT, write_json


class AudioTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(dir=ROOT / 'temp')
        self.root = Path(self.folder.name)
        self.audio = self.root / 'audio'
        self.audio.mkdir()
        self.content = b'ID3' + bytes(range(256)) * 8
        (self.audio / 'recording.mp3').write_bytes(self.content)
        (self.audio / 'recording.m4a').write_bytes(self.content)
        (self.root / 'outside.mp3').write_bytes(b'private')
        records = {'paper': {'file': 'recording.mp3', 'shared_with': ['同一录音']},
                   'm4a': {'file': 'recording.m4a'}, 'escape': {'file': '../outside.mp3'},
                   'removed': {'file': 'removed.mp3'}}
        write_json(self.audio / 'index.json', {'exams': records})
        self.patch = patch('exam_workbench.audio.AUDIO', self.audio)
        self.patch.start()

        class Catalogue:
            def get(self, key):
                if key not in {*records, 'missing'}:
                    raise ValueError('试卷不存在')
                return {'id': key}

        app = FastAPI()
        install_audio(app, Catalogue())
        self.client = TestClient(app)
        self.records = records

    def tearDown(self):
        self.client.close()
        self.patch.stop()
        self.folder.cleanup()

    def test_partial_requests_support_forward_and_suffix_seeking(self):
        response = self.client.get('/api/exams/paper/audio', headers={'Range': 'bytes=128-511'})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.content, self.content[128:512])
        self.assertEqual(response.headers['content-range'], f'bytes 128-511/{len(self.content)}')
        self.assertEqual(response.headers['accept-ranges'], 'bytes')
        suffix = self.client.get('/api/exams/paper/audio', headers={'Range': 'bytes=-32'})
        self.assertEqual(suffix.content, self.content[-32:])
        self.assertEqual(self.client.get('/api/exams/paper/audio', headers={'Range': 'bytes=99999-'}).status_code, 416)

    def test_audio_types_inline_delivery_and_revalidation(self):
        for key, media_type in (('paper', 'audio/mpeg'), ('m4a', 'audio/mp4')):
            response = self.client.get(f'/api/exams/{key}/audio')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, self.content)
            self.assertEqual(response.headers['content-type'], media_type)
            self.assertTrue(response.headers['content-disposition'].startswith('inline'))
            self.assertIn('no-cache', response.headers['cache-control'])

    def test_missing_unknown_and_escaping_paths_are_unavailable(self):
        for key in ('missing', 'unknown', 'removed', 'escape'):
            self.assertEqual(self.client.get(f'/api/exams/{key}/audio').status_code, 404)
            self.assertIsNone(audio_metadata(key, self.records))

    def test_catalogue_metadata_exposes_media_without_source_paths(self):
        result = audio_metadata('paper', self.records)
        self.assertEqual(result, {'url': '/api/exams/paper/audio', 'filename': 'recording.mp3',
                                 'size': len(self.content), 'shared_with': ['同一录音']})


if __name__ == '__main__':
    unittest.main()
