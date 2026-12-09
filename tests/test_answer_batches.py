import json
import time
import unittest
from copy import deepcopy
from unittest.mock import patch
from test_answers import AnswersFixture
from answer_fixtures import generate_response
from exam_workbench.config import read_json,write_json


class AnswerBatchTest(AnswersFixture):
    def batch(self,selections):
        response=self.client.post(f'/api/exams/{self.key}/answer-batches',json={'selections':selections})
        self.assertEqual(response.status_code,202,response.text)
        for _ in range(500):
            run=self.service.read_run(self.key,response.json()['id'])
            if run['status'] not in ('queued','running'):return run
            time.sleep(.01)
        self.fail('Batch generation did not finish')

    def test_mixed_questions_and_modules_are_generated_once_and_other_content_is_preserved(self):
        for unit in ['reading_a','reading_c-0','translation','writing']:self.assertEqual(self.generate(unit)['status'],'completed')
        before={unit:self.document(unit)['result'] for unit in ['reading_a','reading_c-0','translation','writing']}
        calls=[]
        def model(settings,messages,images=None,schema=None,reasoning=False):
            payload=json.loads(messages[-1]['content'].split('以下 JSON 是当前任务数据：\n')[-1]);calls.append(payload)
            value=generate_response(settings,messages,images,schema,reasoning)
            if 'answer' in value:
                value['answer']['explanation_zh']='组合更新后的解析。'
                for option in value['answer'].get('options_analysis',[]):option['translation_zh']='组合更新后的选项释义。'
            if 'sentence_analysis' in value:value['sentence_analysis'][0]['translation_zh']='组合更新后的句子译文。'
            if 'vocabulary' in value:
                for word in value['vocabulary']:word['meaning_in_context_zh']='组合更新后的语境含义。'
            return value
        translation=before['translation']['sentence_analysis']
        selections=[{'unit_id':'reading_c-0','items':[{'id':'46','modules':['answers','options']},{'id':'47','modules':['options']}]},
                    {'unit_id':'translation','items':[{'id':translation[0]['sentence_id'],'modules':['sentences','vocabulary']}]},
                    {'unit_id':'writing','modules':['guide']}]
        with patch('exam_workbench.answers.request_json',side_effect=model):run=self.batch(selections)
        self.assertEqual(run['status'],'completed',run)
        self.assertEqual(run['scope'],'batch')
        self.assertEqual(run['completed'],run['total'])
        # Q46 has two checked modules but one explanation request.
        self.assertEqual(len([call for call in calls if call.get('question',{}).get('number')==46]),1)
        after=self.document('reading_c-0')['result']['passages'][0]
        old=before['reading_c-0']['passages'][0]
        self.assertEqual(after['answers'][0]['explanation_zh'],'组合更新后的解析。')
        self.assertEqual(after['answers'][1]['explanation_zh'],old['answers'][1]['explanation_zh'])
        self.assertNotEqual(after['answers'][1]['options_analysis'],old['answers'][1]['options_analysis'])
        self.assertEqual(after['paragraph_analysis'],old['paragraph_analysis'])
        after=self.document('translation')['result']
        self.assertEqual(after['reference_translation'],before['translation']['reference_translation'])
        self.assertEqual(after['sentence_analysis'][1:],translation[1:])
        self.assertEqual(after['sentence_analysis'][0]['translation_zh'],'组合更新后的句子译文。')
        ids={word['id'] for word in after['vocabulary']}
        for sentence in after['sentence_analysis']:self.assertTrue(set(sentence['vocabulary_ids'])<=ids)
        self.assertEqual(self.document('writing')['result']['sample_essay'],before['writing']['sample_essay'])
        self.assertEqual(self.document('reading_a')['result'],before['reading_a'])

    def test_selected_question_can_be_generated_without_existing_answers(self):
        run=self.batch([{'unit_id':'reading_c-0','items':[{'id':'47','modules':['answers','options']}]}])
        self.assertEqual(run['status'],'completed',run)
        content=self.document('reading_c-0')['result']['passages'][0]
        self.assertEqual([answer['number'] for answer in content['answers']],[47])
        self.assertEqual(len(content['answers'][0]['options_analysis']),4)
        self.assertNotIn('paragraph_analysis',content)
        self.assertEqual(run['completed'],3)

    def test_full_generation_supersedes_checked_components_and_supports_entire_exam(self):
        run=self.batch([{'unit_id':unit,'full':True} for unit in ['reading_a','reading_b','reading_c-0','translation','writing']])
        self.assertEqual(run['status'],'completed',run)
        for unit in ['reading_a','reading_b','reading_c-0','translation','writing']:self.assertIsNotNone(self.document(unit))
        first=self.document('translation')['result']['sentence_analysis'][0]['sentence_id']
        calls=[]
        def model(settings,messages,images=None,schema=None,reasoning=False):
            calls.append(json.loads(messages[-1]['content'].split('以下 JSON 是当前任务数据：\n')[-1]))
            return generate_response(settings,messages,images,schema,reasoning)
        with patch('exam_workbench.answers.request_json',side_effect=model):
            run=self.batch([{'unit_id':'translation','full':True,'items':[{'id':first,'modules':['sentences','vocabulary']}]}])
        self.assertEqual(run['status'],'completed',run)
        self.assertFalse(any(call.get('analysis_only') for call in calls))
        self.assertEqual(len(calls),2+len(self.document('translation')['result']['sentence_analysis']))

    def test_empty_invalid_duplicate_and_missing_dependency_selections_are_rejected(self):
        endpoint=f'/api/exams/{self.key}/answer-batches'
        invalid=[[],[{'unit_id':'reading_b'}],[{'unit_id':'reading_b','full':True},{'unit_id':'reading_b','full':True}],
                 [{'unit_id':'reading_a','items':[{'id':'26','modules':['answers']}]}],
                 [{'unit_id':'reading_c-0','items':[{'id':'46','modules':['options']}]}],
                 [{'unit_id':'reading_c-0','items':[{'id':'999','modules':['answers']}]}],
                 [{'unit_id':'reading_b','modules':['guide']}],
                 [{'unit_id':'reading_b','items':[{'id':'36','modules':['answers','answers']}]}],
                 [{'unit_id':'writing','modules':['guide']}]]
        for selection in invalid:
            with self.subTest(selection=selection):self.assertEqual(self.client.post(endpoint,json={'selections':selection}).status_code,422)

    def test_failure_in_one_unit_saves_other_completed_units_as_partial(self):
        self.assertEqual(self.generate('reading_b')['status'],'completed')
        def model(settings,messages,images=None,schema=None,reasoning=False):
            payload=json.loads(messages[-1]['content'].split('以下 JSON 是当前任务数据：\n')[-1])
            if payload.get('supplied_limits') is not None:raise ValueError('模型接口返回 HTTP 503')
            value=generate_response(settings,messages,images,schema,reasoning)
            if 'paragraph_analysis' in value:
                for p in value['paragraph_analysis']:p['translation_zh']='更新译文：'+p['translation_zh']
            return value
        with patch('exam_workbench.answers.request_json',side_effect=model):
            run=self.batch([{'unit_id':'reading_b','modules':['material']},{'unit_id':'writing','full':True}])
        self.assertEqual(run['status'],'partial',run)
        by_unit={t['unit_id']:t for t in run['tasks']}
        self.assertEqual(by_unit['reading_b']['status'],'completed')
        self.assertEqual(by_unit['writing']['status'],'failed')
        self.assertIn('更新译文：',self.document('reading_b')['result']['paragraph_analysis'][0]['translation_zh'])
        self.assertIsNone(self.document('writing'))

    def test_transient_network_error_is_retried_automatically(self):
        attempts={'count':0}
        def flaky_model(settings,messages,images=None,schema=None,reasoning=False):
            payload=json.loads(messages[-1]['content'].split('以下 JSON 是当前任务数据：\n')[-1])
            if payload.get('supplied_limits') is not None and attempts['count']==0:
                attempts['count']+=1
                raise ValueError('模型接口返回 HTTP 503，请检查地址、模型和密钥')
            return generate_response(settings,messages,images,schema,reasoning)
        with patch('exam_workbench.answers.request_json',side_effect=flaky_model):
            run=self.batch([{'unit_id':'writing','full':True}])
        self.assertEqual(run['status'],'completed',run)
        self.assertEqual(attempts['count'],1)
        self.assertIsNotNone(self.document('writing'))

    def test_changed_saved_content_prevents_publishing_all_selected_materials(self):
        self.assertEqual(self.generate('reading_b')['status'],'completed')
        path=self.service._document_path(self.key,'reading_b')
        def model(settings,messages,images=None,schema=None,reasoning=False):
            changed=read_json(path);changed['result']['manual_edit']='保留';write_json(path,changed)
            return generate_response(settings,messages,images,schema,reasoning)
        with patch('exam_workbench.answers.request_json',side_effect=model):run=self.batch([{'unit_id':'reading_b','modules':['material']},{'unit_id':'reading_c-0','full':True}])
        self.assertEqual(run['status'],'failed')
        self.assertEqual(read_json(path)['result']['manual_edit'],'保留')
        self.assertIsNone(self.document('reading_c-0'))

    def test_cancelled_batch_keeps_all_saved_documents(self):
        from threading import Event
        self.assertEqual(self.generate('reading_b')['status'],'completed')
        path=self.service._document_path(self.key,'reading_b');before=path.read_bytes()
        started,release=Event(),Event()
        def model(settings,messages,images=None,schema=None,reasoning=False):
            started.set();release.wait(4)
            return generate_response(settings,messages,images,schema,reasoning)
        with patch('exam_workbench.answers.request_json',side_effect=model):
            response=self.client.post(f'/api/exams/{self.key}/answer-batches',json={'selections':[{'unit_id':'reading_b','modules':['material']}]})
            self.assertEqual(response.status_code,202,response.text)
            self.assertTrue(started.wait(2));id=response.json()['id']
            self.service.cancel(self.key,id);release.set()
            for _ in range(200):
                run=self.service.read_run(self.key,id)
                if run['status']=='cancelled':break
                time.sleep(.01)
        self.assertEqual(run['status'],'cancelled')
        self.assertEqual(path.read_bytes(),before)

    def test_multiple_question_types_run_concurrently_and_track_per_unit_tasks(self):
        from threading import Barrier, current_thread, Lock
        units=['reading_a','reading_b','reading_c-0']
        barrier=Barrier(len(units),timeout=3)
        seen_threads=set()
        seen_units=set()
        guard=Lock()
        def concurrent_model(settings,messages,images=None,schema=None,reasoning=False):
            payload=json.loads(messages[-1]['content'].split('以下 JSON 是当前任务数据：\n')[-1])
            part=payload.get('part')
            first_for_unit=False
            with guard:
                seen_threads.add(current_thread().ident)
                if part and part not in seen_units:
                    seen_units.add(part)
                    first_for_unit=True
            if first_for_unit:
                barrier.wait()
            return generate_response(settings,messages,images,schema,reasoning)
        with patch('exam_workbench.answers.request_json',side_effect=concurrent_model):
            run=self.batch([{'unit_id':unit,'full':True} for unit in units])
        self.assertEqual(run['status'],'completed',run)
        self.assertEqual(run['parallel_workers'],len(units))
        self.assertEqual(len(seen_threads),len(units))
        self.assertEqual([t['unit_id'] for t in run['tasks']],units)
        self.assertTrue(all(t['status']=='completed' and t['completed']==t['total']>0 for t in run['tasks']))

if __name__=='__main__':unittest.main()
