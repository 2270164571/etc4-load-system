import json
import unittest
from copy import deepcopy
from unittest.mock import patch
from test_answers import AnswersFixture
from answer_fixtures import generate_response
from exam_workbench.config import read_json,write_json


class RegenerationTest(AnswersFixture):
    def save_content(self,unit,transform):
        path=self.service._document_path(self.key,unit)
        document=read_json(path)
        content=(document['result'].get('passages') or [document['result']])[0]
        transform(content)
        write_json(path,document)
        return deepcopy(document['result'])

    def assert_preserved(self,before,after,changed):
        before=deepcopy(before);after=deepcopy(after)
        for field in ('schema_version','review_status','answer_source','part','exam_id'):
            before.pop(field,None);after.pop(field,None)
        for field in changed:
            before.pop(field,None);after.pop(field,None)
        self.assertEqual(before,after)

    def test_reading_components_preserve_other_fields_and_do_not_resolve_choices(self):
        for unit,modules in [('reading_a',['material','word_bank','answers']),('reading_b',['material','answers']),('reading_c-0',['material','answers','options'])]:
            self.assertEqual(self.generate(unit)['status'],'completed')
            for module in modules:
                before=self.document(unit)['result']
                calls=[]
                def model(settings,messages,images=None,schema=None,reasoning=False):
                    task=json.loads(messages[-1]['content'].split('以下 JSON 是当前任务数据：\n')[-1])
                    calls.append(task)
                    value=generate_response(settings,messages,images,schema,reasoning)
                    if 'paragraph_analysis' in value:
                        for paragraph in value['paragraph_analysis']:paragraph['translation_zh']='更新译文：'+paragraph['translation_zh']
                    if 'word_bank_analysis' in value:
                        for word in value['word_bank_analysis']:word['meaning_in_context_zh']='更新后的语境词义'
                    if 'answer' in value:
                        value['answer']['explanation_zh']='更新后的解析。'
                        if 'options_analysis' in value['answer']:
                            for option in value['answer']['options_analysis']:option['translation_zh']='更新后的选项释义。'
                    return value
                with patch('exam_workbench.answers.request_json',side_effect=model):run=self.generate(unit,'module',module=module)
                self.assertEqual(run['status'],'completed',run)
                self.assertEqual(run['completed'],run['total'])
                self.assertEqual(run['module'],module)
                self.assertTrue(all(not call.get('questions') for call in calls),'A component update must not solve all choices again')
                after=self.document(unit)['result']
                a=(before.get('passages') or [before])[0];b=(after.get('passages') or [after])[0]
                changed={'material':['paragraph_analysis','passage_summary_zh','summary_zh'],'word_bank':['word_bank_analysis'],'answers':['answers'],'options':['answers']}[module]
                self.assert_preserved(a,b,changed)
                self.assertNotEqual(a,b)
                if module in ('answers','options'):
                    for old,new in zip(a['answers'],b['answers']):
                        self.assertEqual(old.get('option_label',old.get('paragraph_label')),new.get('option_label',new.get('paragraph_label')))
                        if module=='options':
                            self.assert_preserved(old,new,['options_analysis'])
                        elif 'options_analysis' in old:self.assertEqual(old['options_analysis'],new['options_analysis'])
                if unit=='reading_a' and module=='material':
                    self.assertNotIn('__26__',calls[0]['full_article'][0]['text'])

    def test_sentence_and_analysis_modules_preserve_reference_and_vocabulary(self):
        for unit in ['translation','writing']:
            self.assertEqual(self.generate(unit)['status'],'completed')
            before=self.document(unit)['result']
            first=before['sentence_analysis'][0]['sentence_id']
            calls=[]
            def model(settings,messages,images=None,schema=None,reasoning=False):
                task=json.loads(messages[-1]['content'].split('以下 JSON 是当前任务数据：\n')[-1]);calls.append(task)
                self.assertTrue(task['analysis_only'])
                self.assertNotIn('vocabulary',schema['properties']['sentence_analysis']['items']['properties'])
                value=generate_response(settings,messages,images,schema,reasoning)
                value['sentence_analysis'][0]['translation_zh']='更新后的句子译文。'
                return value
            with patch('exam_workbench.answers.request_json',side_effect=model):run=self.generate(unit,'sentence',first)
            self.assertEqual(run['status'],'completed',run)
            self.assertEqual(len(calls),1)
            after=self.document(unit)['result']
            self.assertEqual(before['vocabulary'],after['vocabulary'])
            self.assertEqual(before['sentence_analysis'][1:],after['sentence_analysis'][1:])
            self.assertEqual(before['sentence_analysis'][0]['vocabulary_ids'],after['sentence_analysis'][0]['vocabulary_ids'])
            self.assertEqual(before['sentence_analysis'][0]['sentence_en'],after['sentence_analysis'][0]['sentence_en'])
            if unit=='writing':
                for old,new in zip(before['sample_essay']['paragraphs'],after['sample_essay']['paragraphs']):self.assertEqual(old['text_en'],new['text_en'])
                self.assertTrue(after['sample_essay']['paragraphs'][0]['translation_zh'].startswith('更新后的句子译文。'))
                self.assertEqual(before['writing_plan'],after['writing_plan'])
            else:self.assertEqual(before['reference_translation'],after['reference_translation'])
            self.assertEqual(self.generate(unit,'module',module='sentences')['status'],'completed')
            self.assertEqual(after['vocabulary'],self.document(unit)['result']['vocabulary'])

    def test_vocabulary_only_rebuilds_associations_without_changing_analyses(self):
        for unit in ['translation','writing']:
            self.assertEqual(self.generate(unit)['status'],'completed')
            before=self.document(unit)['result'];calls=[]
            def model(settings,messages,images=None,schema=None,reasoning=False):
                self.assertEqual(list(schema['properties']),['vocabulary'])
                calls.append(messages)
                value=generate_response(settings,messages,images,schema,reasoning)
                for word in value['vocabulary']:word['meaning_in_context_zh']='更新后的语境含义。'
                return value
            with patch('exam_workbench.answers.request_json',side_effect=model):run=self.generate(unit,'module',module='vocabulary')
            self.assertEqual(run['status'],'completed',run)
            after=self.document(unit)['result']
            self.assertEqual(len(calls),len(before['sentence_analysis']))
            self.assert_preserved(before,after,['vocabulary','sentence_analysis'])
            self.assertNotEqual(before['vocabulary'],after['vocabulary'])
            ids={word['id'] for word in after['vocabulary']}
            for old,new in zip(before['sentence_analysis'],after['sentence_analysis']):
                self.assert_preserved(old,new,['vocabulary_ids'])
                self.assertTrue(new['vocabulary_ids'])
                self.assertTrue(set(new['vocabulary_ids'])<=ids)

    def test_writing_guide_keeps_essay_sentences_and_vocabulary(self):
        self.assertEqual(self.generate('writing')['status'],'completed')
        before=self.document('writing')['result']
        run=self.generate('writing','module',module='guide')
        self.assertEqual(run['status'],'completed',run)
        after=self.document('writing')['result']
        self.assert_preserved(before,after,['task_analysis','writing_plan'])
        self.assertNotEqual(before['writing_plan'],after['writing_plan'])

    def test_partial_update_validation_precedes_any_model_request(self):
        endpoint=f'/api/exams/{self.key}/answer-runs'
        for body in [{'unit_id':'reading_a','scope':'module','module':'material'},
                     {'unit_id':'reading_a','scope':'module','module':'guide'},
                     {'unit_id':'writing','scope':'module','module':'unknown'},
                     {'unit_id':'reading_a','scope':'sentence','question_id':'26'},
                     {'unit_id':'reading_a','scope':'unit','module':'material'}]:
            with self.subTest(body=body):self.assertEqual(self.client.post(endpoint,json=body).status_code,422)
        self.assertEqual(self.generate('translation')['status'],'completed')
        self.assertEqual(self.client.post(endpoint,json={'unit_id':'translation','scope':'sentence','question_id':'missing'}).status_code,422)
        self.assertEqual(self.client.post(endpoint,json={'unit_id':'translation','scope':'module','module':'sentences','question_id':'u1'}).status_code,422)
        self.catalogue.row['_data']['translation']['content'][0]+='原文已经改变。'
        self.assertEqual(self.client.post(endpoint,json={'unit_id':'translation','scope':'module','module':'vocabulary'}).status_code,422)

    def test_failed_partial_update_keeps_the_entire_previous_document(self):
        self.assertEqual(self.generate('reading_a')['status'],'completed')
        path=self.service._document_path(self.key,'reading_a');before=path.read_bytes()
        with patch('exam_workbench.answers.request_json',side_effect=ValueError('模型接口返回 HTTP 503')):
            run=self.generate('reading_a','module',module='material')
        self.assertEqual(run['status'],'failed')
        self.assertEqual(before,path.read_bytes())

    def test_document_changed_during_partial_update_is_not_overwritten(self):
        self.assertEqual(self.generate('reading_b')['status'],'completed')
        path=self.service._document_path(self.key,'reading_b')
        def model(settings,messages,images=None,schema=None,reasoning=False):
            changed=read_json(path);changed['result']['external_edit']='keep this change';write_json(path,changed)
            return generate_response(settings,messages,images,schema,reasoning)
        with patch('exam_workbench.answers.request_json',side_effect=model):run=self.generate('reading_b','module',module='material')
        self.assertEqual(run['status'],'failed')
        self.assertIn('已保存内容发生变化',run['error'])
        self.assertEqual(read_json(path)['result']['external_edit'],'keep this change')


if __name__=='__main__':unittest.main()
