import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'.runtime/python'))
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from exam_workbench.config import ROOT, write_json
from exam_workbench.answers_api import install_answers
from exam_workbench.answer_materials import materials,find_material,word_count,completed_paragraphs
from exam_workbench import answer_validation as check
from answer_fixtures import FixtureCatalogue,generate_response


class AnswersFixture(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(dir=ROOT/'temp')
        self.root=Path(self.folder.name)
        write_json(self.root/'local'/'config'/'ai_settings.json',{
            'provider':'ollama','base_url':'http://127.0.0.1:11434','model':'fixture','timeout':30,'api_key':'private-test-key'})
        self.catalogue=FixtureCatalogue()
        app=FastAPI();app.state.proofreading=SimpleNamespace(settings=lambda public=False:{
            'provider':'ollama','base_url':'http://127.0.0.1:11434','model':'fixture','timeout':30,'api_key':'private-test-key'})
        self.service=install_answers(app,self.catalogue,data_dir=self.root)
        self.service.retry_delay=0
        self.client=TestClient(app)
        self.model=patch('exam_workbench.answers.request_json',side_effect=generate_response);self.model.start()
        self.key=self.catalogue.row['id']

    def tearDown(self):
        self.service.executor.shutdown(wait=True,cancel_futures=True)
        self.client.close();self.model.stop();self.folder.cleanup()

    def generate(self,unit,scope='unit',question=None,module=None):
        response=self.client.post(f'/api/exams/{self.key}/answer-runs',json={'unit_id':unit,'scope':scope,'question_id':question,'module':module})
        self.assertEqual(response.status_code,202,response.text)
        for _ in range(250):
            run=self.client.get(f'/api/exams/{self.key}/answer-runs/{response.json()["id"]}').json()
            if run['status'] not in ('queued','running'):return run
            time.sleep(.01)
        self.fail('Generation did not finish')

    def document(self,unit):return self.client.get(f'/api/exams/{self.key}/answers').json()['documents'][unit]


class AnswersTest(AnswersFixture):
    def test_all_five_kinds_generate_persisted_structured_answers(self):
        for unit in ['reading_a','reading_b','reading_c-0','translation','writing']:
            run=self.generate(unit)
            self.assertEqual(run['status'],'completed',run)
            self.assertEqual(run['completed'],run['total'])
            doc=self.document(unit)
            self.assertFalse(doc['stale'])
            self.assertEqual(doc['result']['answer_source'],'model_generated')
        self.assertEqual(len(self.document('reading_a')['result']['word_bank_analysis']),3)
        reading=self.document('reading_c-0')['result']['passages'][0]
        self.assertEqual([o['label'] for o in reading['answers'][0]['options_analysis']],list('ABCD'))
        writing=self.document('writing')['result']
        self.assertEqual(writing['sample_essay']['word_count'],word_count(writing['sample_essay']['paragraphs'][0]['text_en']))

    def test_single_question_merges_without_discarding_other_answers(self):
        self.generate('reading_c-0')
        before=self.document('reading_c-0')['result']['passages'][0]['answers'][0]
        self.assertEqual(self.generate('reading_c-0','question','47')['status'],'completed')
        answers=self.document('reading_c-0')['result']['passages'][0]['answers']
        self.assertEqual(len(answers),2);self.assertEqual(answers[0],before)

    def test_failed_regeneration_keeps_previous_document(self):
        self.generate('reading_c-0');before=self.document('reading_c-0')
        def missing_option(settings,messages,images=None,schema=None,reasoning=False):
            response=generate_response(settings,messages,images)
            if 'answer' in response and 'options_analysis' in response['answer']:
                response['answer']['options_analysis'].pop()
            return response
        with patch('exam_workbench.answers.request_json',side_effect=missing_option):
            run=self.generate('reading_c-0')
        self.assertEqual(run['status'],'failed')
        self.assertEqual(self.document('reading_c-0'),before)

    def test_changed_source_does_not_mark_saved_answer_stale(self):
        self.generate('reading_a')
        self.catalogue.row['_data']['reading']['section_a']['paragraphs'][0]+=' New information.'
        self.assertFalse(self.document('reading_a')['stale'])

    def test_changed_source_during_generation_does_not_publish(self):
        changed=False
        def changing_model(settings,messages,images=None,schema=None,reasoning=False):
            nonlocal changed
            result=generate_response(settings,messages,images)
            if not changed:
                changed=True;self.catalogue.row['_data']['reading']['section_a']['paragraphs'][0]+=' Changed.'
            return result
        with patch('exam_workbench.answers.request_json',side_effect=changing_model):
            run=self.generate('reading_a')
        self.assertEqual(run['status'],'failed')
        self.assertIsNone(self.document('reading_a'))

    def test_settings_hide_keys_and_can_clear_them(self):
        settings=self.client.get('/api/answers/settings').json()
        self.assertNotIn('api_key',settings);self.assertTrue(settings['has_key'])
        response=self.client.put('/api/answers/settings',json={**settings,'clear_key':True}).json()
        self.assertFalse(response['has_key']);self.assertNotIn('api_key',response)

    def test_evidence_and_word_bank_constraints(self):
        a=find_material(self.catalogue.get(self.key),'reading_a')
        derived=check.choices({'answers':[{'number':26,'word':'study','reason_zh':'原因','evidence':[]},
                                         {'number':27,'word':'carefully','reason_zh':'原因','evidence':[]}]},a,a['questions'])
        self.assertEqual([answer['option_label'] for answer in derived],['A','B'])
        with self.assertRaisesRegex(ValueError,'不能重复'):
            check.choices({'answers':[{'number':26,'option_label':'A','word':'study','reason_zh':'原因','evidence':[]},
                                     {'number':27,'option_label':'A','word':'study','reason_zh':'原因','evidence':[]}]},a,a['questions'])
        with self.assertRaisesRegex(ValueError,'字母与单词不符'):
            check.choices({'answers':[{'number':26,'option_label':'A','word':'carefully','reason_zh':'原因','evidence':[]},
                                     {'number':27,'option_label':'B','word':'carefully','reason_zh':'原因','evidence':[]}]},a,a['questions'])
        b=find_material(self.catalogue.get(self.key),'reading_b')
        valid=[{'number':n,'paragraph_label':'A','reason_zh':'原因','evidence':[{'paragraph_index':0,
                     'quote':'Teachers receive training.','translation_zh':'教师接受培训。'}]} for n in [36,37]]
        self.assertEqual(len(check.choices({'answers':valid},b,b['questions'])),2)
        valid[0]['evidence'][0]['quote']='Made-up evidence.'
        with self.assertRaisesRegex(ValueError,'逐字'):check.choices({'answers':valid},b,b['questions'])

    def test_word_bank_translation_uses_reviewed_completed_article(self):
        import json
        translated_sources=[]
        def reviewed_model(settings,messages,images=None,schema=None,reasoning=False):
            payload=json.loads(messages[-1]['content'].split('以下 JSON 是当前任务数据：\n')[-1])
            result=generate_response(settings,messages,images)
            if 'proposed_answers' in payload:
                # Deliberately change the draft so translation must use the review.
                result['answers'][0].update(option_label='C',word='difficult')
            if 'batch_paragraphs' in payload:
                translated_sources.append(payload)
            return result
        with patch('exam_workbench.answers.request_json',side_effect=reviewed_model):
            run=self.generate('reading_a')
        self.assertEqual(run['status'],'completed',run)
        self.assertEqual(translated_sources[0]['full_article'][0]['text'],
                         'Students difficult every day and work carefully.')
        self.assertEqual(translated_sources[0]['batch_paragraphs'][0]['text'],
                         translated_sources[0]['full_article'][0]['text'])
        self.assertNotIn('__',self.document('reading_a')['result']['paragraph_analysis'][0]['translation_zh'])
        self.assertIn('__26__',find_material(self.catalogue.get(self.key),'reading_a')['paragraphs'][0]['text'])

    def test_completed_translation_rejects_reintroduced_blanks_and_preserves_unresolved(self):
        unit=find_material(self.catalogue.get(self.key),'reading_a')
        article=completed_paragraphs(unit,[{'number':26,'option_label':'A'},
                                          {'number':27,'option_label':None}])
        self.assertEqual(article[0]['text'],'Students study every day and work __27__.')
        result={'paragraph_analysis':[{'paragraph_index':0,'label':'',
                 'translation_zh':'学生们每天学习，并以 __27__ 的方式工作。','summary_zh':'学习。'}],
                'passage_summary_zh':'学习。'}
        check.paragraphs(result,article)
        result['paragraph_analysis'][0]['translation_zh']='学生们每天 __26__，并以 __27__ 的方式工作。'
        with self.assertRaisesRegex(ValueError,'填词后的完整文章'):
            check.paragraphs(result,article)

    def test_translation_alignment_and_numbers(self):
        unit=find_material(self.catalogue.get(self.key),'translation')
        source=unit['source_sentences']
        with self.assertRaisesRegex(ValueError,'数字'):
            check.translated_units({'units':[{'source_sentence_ids':[s['id'] for s in source],
                                              'translation_en':'Technology improves yields.'}]},source)
        with self.assertRaisesRegex(ValueError,'覆盖'):
            check.translated_units({'units':[{'source_sentence_ids':[source[0]['id']],
                                              'translation_en':'Yields can increase by 20-30%.'}]},source)
        # Month names and Chinese magnitude units (e.g. 3月 -> March, 5700万 -> 57 million)
        real_source=[{'id':'s1','paragraph_index':0,'text':'截至 2025 年 3 月底,全国民营企业数量超过 5700 万家,占企业总量的 92.3%。'}]
        units=check.translated_units({'units':[{'source_sentence_ids':['s1'],
            'translation_en':'By the end of March 2025, the number of private enterprises exceeded 57 million, accounting for 92.3%.'}]},real_source)
        self.assertEqual(len(units),1)
        with self.assertRaisesRegex(ValueError,'数字'):
            check.translated_units({'units':[{'source_sentence_ids':['s1'],
                'translation_en':'By the end of March 2025, the number of private enterprises exceeded 50 million, accounting for 92.3%.'}]},real_source)

    def test_invalid_unit_and_unavailable_source_rejected(self):
        self.assertEqual(self.client.post(f'/api/exams/{self.key}/answer-runs',json={'unit_id':'../../private'}).status_code,422)
        self.catalogue.row['_data']['reading']['section_a']['paragraphs']=[]
        self.assertEqual(self.client.post(f'/api/exams/{self.key}/answer-runs',json={'unit_id':'reading_a'}).status_code,422)
        self.assertEqual(self.client.get('/api/exams/missing/answers').status_code,404)

    def test_cancel_and_duplicate_submission(self):
        from threading import Event
        started,release=Event(),Event()
        def waiting_model(settings,messages,images=None,schema=None,reasoning=False):
            started.set();release.wait(4)
            return generate_response(settings,messages,images)
        with patch('exam_workbench.answers.request_json',side_effect=waiting_model):
            response=self.client.post(f'/api/exams/{self.key}/answer-runs',json={'unit_id':'reading_a'})
            self.assertTrue(started.wait(2))
            run_id=response.json()['id']
            duplicate=self.client.post(f'/api/exams/{self.key}/answer-runs',json={'unit_id':'reading_b'})
            self.assertEqual(duplicate.status_code,422)
            self.assertTrue(self.client.post(f'/api/exams/{self.key}/answer-runs/{run_id}/cancel').json()['cancel_requested'])
            release.set()
            for _ in range(100):
                run=self.client.get(f'/api/exams/{self.key}/answer-runs/{run_id}').json()
                if run['status']=='cancelled':break
                time.sleep(.01)
            self.assertEqual(run['status'],'cancelled')
            self.assertIsNone(self.document('reading_a'))

    def test_provider_protocol_and_secret_safe_errors(self):
        import json
        from io import BytesIO
        from urllib.error import HTTPError
        from exam_workbench.answer_provider import request_json
        captured=[]
        def transport(request,timeout):
            captured.append((request.full_url,json.loads(request.data),request.get_header('Authorization')))
            return BytesIO(json.dumps({'choices':[{'message':{'content':'{"ok":true}'},'finish_reason':'stop'}]}).encode())
        settings={'provider':'compatible','base_url':'https://fixture.example/v1','model':'small','timeout':30,'api_key':'secret'}
        with patch('exam_workbench.answer_provider.urlopen',side_effect=transport):
            self.assertTrue(request_json(settings,[{'role':'user','content':'test'}])['ok'])
        self.assertEqual(captured[0][0],'https://fixture.example/v1/chat/completions')
        self.assertEqual(captured[0][1]['temperature'],0)
        self.assertEqual(captured[0][1]['response_format'],{'type':'json_object'})
        with patch('exam_workbench.answer_provider.urlopen',side_effect=HTTPError('url',401,'secret upstream body',{},None)):
            with self.assertRaises(ValueError) as error:request_json(settings,[{'role':'user','content':'test'}])
        self.assertNotIn('secret',str(error.exception))

    def test_ollama_uses_native_output_schema(self):
        import json
        from io import BytesIO
        from exam_workbench.answer_provider import request_json
        captured=[]
        def transport(request,timeout):
            captured.append(json.loads(request.data))
            return BytesIO(b'{"message":{"content":"{\\"ok\\":true}"},"done_reason":"stop"}')
        schema={'type':'object','properties':{'ok':{'const':True}},'required':['ok'],'additionalProperties':False}
        settings={'provider':'ollama','base_url':'http://127.0.0.1:11434','model':'small','timeout':30,'api_key':''}
        with patch('exam_workbench.answer_provider.urlopen',side_effect=transport):
            self.assertTrue(request_json(settings,[{'role':'user','content':'test'}],schema=schema)['ok'])
        self.assertEqual(captured[0]['format'],schema)

    def test_repair_receives_failed_candidate_and_grounded_contract(self):
        import json
        first=True
        repaired=False
        def missing_evidence_translation(settings,messages,images=None,schema=None,reasoning=False):
            nonlocal first,repaired
            task=json.loads(messages[-1]['content'].split('以下 JSON 是当前任务数据：\n')[1])
            result=generate_response(settings,messages,images)
            if first and 'answers' in result:
                first=False
                result['answers'][0]['evidence'][0].pop('translation_zh')
            elif 'previous_invalid_output' in task:
                candidate=task['previous_invalid_output']
                self.assertNotIn('translation_zh',candidate['answers'][0]['evidence'][0])
                self.assertIn('evidence.translation_zh',messages[-1]['content'])
                variants=schema['properties']['answers']['items']['properties']['evidence']['items']['anyOf']
                self.assertIn('Students benefit from reading.',variants[0]['properties']['quote']['enum'])
                repaired=True
            return result
        with patch('exam_workbench.answers.request_json',side_effect=missing_evidence_translation):
            run=self.generate('reading_c-0')
        self.assertEqual(run['status'],'completed',run)
        self.assertTrue(repaired)

    def test_reading_b_chunks_large_question_sets_and_omits_output_token_cap(self):
        import json
        from io import BytesIO
        from exam_workbench.answer_provider import request_json
        captured=[]
        def transport(request,timeout):
            captured.append(json.loads(request.data))
            return BytesIO(json.dumps({'choices':[{'message':{'content':'{"ok":true}'},'finish_reason':'stop'}]}).encode())
        settings={'provider':'compatible','base_url':'https://fixture.example/v1','model':'deepseek-flash','timeout':30,'api_key':'secret'}
        with patch('exam_workbench.answer_provider.urlopen',side_effect=transport):
            request_json(settings,[{'role':'user','content':'test'}],reasoning=True)
            request_json(settings,[{'role':'user','content':'test'}],reasoning=False)
        self.assertNotIn('max_tokens',captured[0])
        self.assertNotIn('max_tokens',captured[1])

        self.catalogue.row['_data']['reading']['section_b']['statements']=[
            {'number':str(36+i),'content':'Teachers receive training.' if i%2==0 else 'Students receive support.'}
            for i in range(10)
        ]
        solve_sizes=[]
        def track_model(settings,messages,images=None,schema=None,reasoning=False):
            payload=json.loads(messages[-1]['content'].split('以下 JSON 是当前任务数据：\n')[-1])
            if 'questions' in payload and payload.get('questions'):
                solve_sizes.append((len(payload['questions']),'proposed_answers' in payload))
            return generate_response(settings,messages,images,schema,reasoning)
        with patch('exam_workbench.answers.request_json',side_effect=track_model):
            run=self.generate('reading_b')
        self.assertEqual(run['status'],'completed',run)
        self.assertEqual(solve_sizes,[(5,False),(5,True),(5,False),(5,True)])
        self.assertEqual(len(self.document('reading_b')['result']['answers']),10)

    def test_reasoning_is_enabled_only_when_model_supports_it(self):
        import json
        from io import BytesIO
        from exam_workbench.answer_provider import request_json,supports_thinking
        requests=[]
        def transport(request,timeout):
            payload=json.loads(request.data)
            requests.append(payload)
            if request.full_url.endswith('/api/show'):
                return BytesIO(json.dumps({'capabilities':['thinking'],'thinking':None}).encode())
            return BytesIO(b'{"message":{"content":"{\\"ok\\":true}","thinking":"private trace"}}')
        settings={'provider':'ollama','base_url':'http://127.0.0.1:11434','model':'qwen3:reasoning-fixture','timeout':30,'api_key':''}
        supports_thinking.cache_clear()
        try:
            with patch('exam_workbench.answer_provider.urlopen',side_effect=transport):
                result=request_json(settings,[{'role':'user','content':'test'}],reasoning=True)
            self.assertEqual(result,{'ok':True})
            self.assertTrue(requests[-1]['think'])
            self.assertEqual(requests[-1]['options']['temperature'],0.6)
            self.assertEqual(requests[-1]['options']['top_p'],0.95)
            with patch('exam_workbench.answer_provider.supports_thinking',return_value=False),patch('exam_workbench.answer_provider.urlopen',side_effect=transport):
                request_json(settings,[{'role':'user','content':'test'}],reasoning=True)
            self.assertFalse(requests[-1]['think'])
            self.assertEqual(requests[-1]['options']['temperature'],0)
        finally:
            supports_thinking.cache_clear()


if __name__=='__main__':unittest.main()
