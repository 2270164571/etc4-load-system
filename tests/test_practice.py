import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / '.runtime/python'))

import tempfile
import unittest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

from exam_workbench.answers_api import install_answers
from exam_workbench.config import ROOT, write_json
from exam_workbench.llm_provider import default_llm_settings
from exam_workbench.practice_api import install_practice
from answer_fixtures import FixtureCatalogue


class PracticeApiTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(dir=ROOT / 'temp')
        self.root = Path(self.folder.name)
        write_json(
            self.root / 'local' / 'config' / 'ai_settings.json',
            {
                'provider': 'ollama',
                'base_url': 'http://127.0.0.1:11434',
                'model': 'fixture-grader',
                'timeout': 30,
                'api_key': 'test-key',
            },
        )
        self.catalogue = FixtureCatalogue()
        app = FastAPI()
        answer_service = install_answers(app, self.catalogue, data_dir=self.root)
        # Seed a verified reading_c answer document so objective grading can be tested
        self.exam_id = self.catalogue.row['id']
        answer_service.save_manual_document(
            self.exam_id,
            'reading_c-0',
            {
                'schema_version': '1.0',
                'exam_id': self.exam_id,
                'part': 'reading_c',
                'answer_source': 'official',
                'review_status': 'verified',
                'answers': [
                    {'number': 46, 'option_label': 'B', 'context_reason_zh': '段落明确指出原因。'},
                    {'number': 47, 'option_label': 'C', 'context_reason_zh': '作者态度为支持。'},
                ],
            },
        )
        self.service = install_practice(app, self.catalogue, answer_service, data_dir=self.root)
        self.client = TestClient(app)

    def tearDown(self):
        self.folder.cleanup()

    def test_full_practice_lifecycle_and_grading(self):
        exam_id = self.exam_id

        # 1. Load workspace
        ws_res = self.client.get(f'/api/exams/{exam_id}/practice')
        self.assertEqual(ws_res.status_code, 200)
        ws = ws_res.json()
        self.assertEqual(ws['exam']['id'], exam_id)
        self.assertIn('46', ws['standard_answers']['objective'])

        # 2. Create mock attempt
        create_res = self.client.post(
            f'/api/exams/{exam_id}/practice/attempts',
            json={
                'mode': 'mock',
                'selected_parts': ['writing', 'listening', 'reading_c', 'translation'],
                'time_limit_seconds': 7500,
            },
        )
        self.assertEqual(create_res.status_code, 201)
        attempt = create_res.json()
        attempt_id = attempt['id']
        self.assertEqual(attempt['status'], 'in_progress')

        # 3. Save progress (including listening with no answer key, reading_c, and subjective text)
        save_res = self.client.put(
            f'/api/exams/{exam_id}/practice/attempts/{attempt_id}',
            json={
                'objective_answers': {'1': 'A', '46': 'B', '47': 'D'},
                'flagged_questions': ['47'],
                'eliminated_options': {'47': ['A']},
                'subjective_answers': {
                    'writing': {'text': 'Education plays a vital role in modern society.'},
                    'translation': {'text': 'China has made remarkable progress in recent years.'},
                },
                'elapsed_seconds': 620,
                'part_durations': {'writing': 300, 'listening': 120, 'reading_c': 150, 'translation': 50},
                'last_active_part': 'translation',
            },
        )
        self.assertEqual(save_res.status_code, 200)
        saved = save_res.json()
        self.assertEqual(saved['elapsed_seconds'], 620)
        self.assertEqual(saved['subjective_answers']['writing']['word_count'], 8)

        # 4. Summary map reflects in-progress attempt
        summary_res = self.client.get('/api/practice/summary')
        self.assertEqual(summary_res.status_code, 200)
        self.assertEqual(summary_res.json()[exam_id]['in_progress_id'], attempt_id)

        # 5. Submit attempt: 46 is correct, 47 is wrong, listening 1 is preserved as no_answer_key
        sub_res = self.client.post(f'/api/exams/{exam_id}/practice/attempts/{attempt_id}/submit')
        self.assertEqual(sub_res.status_code, 200)
        submitted = sub_res.json()
        self.assertEqual(submitted['status'], 'submitted')
        self.assertIsNotNone(submitted['submitted_at'])
        obj = submitted['objective_result']
        self.assertEqual(obj['items']['46']['status'], 'correct')
        self.assertEqual(obj['items']['47']['status'], 'wrong')
        self.assertEqual(obj['items']['1']['status'], 'no_answer_key')
        self.assertEqual(obj['items']['1']['user_answer'], 'A')

        # 6. Self evaluation
        self_res = self.client.post(
            f'/api/exams/{exam_id}/practice/attempts/{attempt_id}/self-eval',
            json={
                'part': 'writing',
                'score': 11.5,
                'criteria_checks': {'relevance': True, 'coherence': True, 'language': False},
                'notes': 'Need richer vocabulary.',
            },
        )
        self.assertEqual(self_res.status_code, 200)
        self.assertEqual(self_res.json()['subjective_evaluations']['writing']['self_eval']['score'], 11.5)

        # 7. AI evaluation (mocked LLM)
        mock_ai = {
            'score': 12.0,
            'band': '11分档（10–12分）',
            'summary_zh': '译文准确流畅，基本传达原文意思。',
            'dimension_scores': [
                {'name': '忠实原意与信息完整', 'score': 4.0, 'max_score': 5, 'comment_zh': '意思准确'},
            ],
            'strengths': ['主干清晰'],
            'improvements': ['可丰富动词搭配'],
            'grammar_issues': [],
            'polished_version': 'China has achieved remarkable progress in recent years.',
        }
        with patch('exam_workbench.practice.request_json', return_value=mock_ai):
            ai_res = self.client.post(
                f'/api/exams/{exam_id}/practice/attempts/{attempt_id}/ai-eval',
                json={'part': 'translation'},
            )
        self.assertEqual(ai_res.status_code, 200)
        ai_eval = ai_res.json()['subjective_evaluations']['translation']['ai_eval']
        self.assertEqual(ai_eval['score'], 12.0)
        self.assertEqual(ai_eval['model'], 'fixture-grader')

        # 8. Delete attempt
        del_res = self.client.delete(f'/api/exams/{exam_id}/practice/attempts/{attempt_id}')
        self.assertEqual(del_res.status_code, 200)
        self.assertTrue(del_res.json()['deleted'])


if __name__ == '__main__':
    unittest.main()
