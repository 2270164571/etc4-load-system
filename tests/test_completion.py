"""Evidence, scope, provenance and explicit practice consent, using the real corpus."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'.runtime/python'))
from copy import deepcopy
import tempfile
import unittest
from unittest.mock import patch
from exam_workbench.catalogue import Catalogue
from exam_workbench.schemas import ExportRequest, Layout
from exam_workbench.relations import build_relations, fingerprint, part_data
from exam_workbench.content import text_document
from exam_workbench.preview import layout_blocks
from exam_workbench.config import ROOT


class CompletionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue=Catalogue()

    def request(self,key='cet6-2021-12-3',part='reading_a',source_index=0,**kwargs):
        row=self.catalogue.get(key)
        omission=next(o for o in row['omissions'] if o['part']==part)
        candidate=omission['candidates'][source_index]
        choice={'exam_id':key,'part':part,'source_id':candidate['source_id'],
                'source_hash':candidate['source_hash'],'accept_practice':candidate['kind']=='practice'}
        return ExportRequest(exam_ids=[key],parts=[part],completion_mode='fill',completion_choices=[choice],**kwargs)

    def test_original_view_exposes_historical_copies_without_presenting_them_as_original(self):
        for key,parts in [('cet6-2021-12-3',['reading_a']),('cet4-2023-03-2',['listening','reading_a','reading_b','reading_c'])]:
            with self.subTest(key=key):
                row=self.catalogue.get(key);before=fingerprint(row['_data'])
                selected,_=self.catalogue.selection(ExportRequest(exam_ids=[key],parts=parts))
                blocks=layout_blocks(selected[0][1])
                self.assertEqual(len([b for b in blocks if b['kind']=='notice']),len(parts))
                self.assertFalse(any(b['kind'] in ('question','word_bank','statements') for b in blocks))
                self.assertEqual(fingerprint(self.catalogue.get(key)['_data']),before)

    def test_every_omission_and_candidate_preserves_target_and_complete_source(self):
        covered=0
        for row in self.catalogue.items.values():
            before=fingerprint(row['_data'])
            for omission in row['omissions']:
                request=ExportRequest(exam_ids=[row['id']],parts=[omission['part']])
                selected,warnings=self.catalogue.selection(request)
                self.assertFalse(warnings)
                self.assertIn('未补全',text_document(selected))
                for index,candidate in enumerate(omission['candidates']):
                    request=self.request(row['id'],omission['part'],index)
                    selected,_=self.catalogue.selection(request)
                    output=part_data(selected[0][1],omission['part'])
                    source=deepcopy(part_data(self.catalogue.get(candidate['source_id'])['_data'],omission['part']))
                    output=deepcopy(output);output.pop('availability_notice')
                    source.pop('omitted_note',None)
                    self.assertEqual(output,source)
                    self.assertIn(candidate['source_title'],text_document(selected))
                    self.assertEqual(selected[0][1]['provenance'][0]['status'],candidate['kind'])
                    covered+=1
            self.assertEqual(fingerprint(self.catalogue.get(row['id'])['_data']),before)
        self.assertGreater(covered,80)

    def test_reading_completion_adopts_passage_blanks_and_entire_bank(self):
        selected,_=self.catalogue.selection(self.request())
        section=selected[0][1]['reading']['section_a']
        self.assertTrue(section['paragraphs'])
        self.assertEqual(len(section['word_bank']),15)
        self.assertIn('已按确认关联补全',text_document(selected))

    def test_listening_practice_requires_explicit_consent(self):
        request=self.request(part='listening')
        request.completion_choices[0].accept_practice=False
        with self.assertRaisesRegex(ValueError,'练习补充'):
            self.catalogue.selection(request)

    def test_ambiguous_candidates_are_not_automatically_chosen(self):
        row=self.catalogue.get('cet6-2017-06-3')
        self.assertEqual(len(row['omissions'][0]['candidates']),2)
        selected,_=self.catalogue.selection(ExportRequest(exam_ids=[row['id']],parts=['listening'],completion_mode='fill'))
        self.assertEqual(selected[0][1]['provenance'][0]['status'],'omitted')

    def test_original_listening_keeps_header_time_and_level_default(self):
        for key,time in [('cet6-2021-12-3','(30 minutes)'),('cet6-2020-09-3','(30 minutes)'),('cet4-2020-09-3','(25 minutes)')]:
            with self.subTest(key=key):
                selected,_=self.catalogue.selection(ExportRequest(exam_ids=[key],parts=['listening']))
                self.assertEqual(selected[0][1]['listening']['time_info'],time)

    def test_chained_link_terminates_at_complete_source_and_records_evidence(self):
        request=self.request('cet6-2020-09-3','listening')
        self.assertEqual(request.completion_choices[0].source_id,'cet6-2020-09-1')
        selected,_=self.catalogue.selection(request)
        candidate=selected[0][1]['provenance'][0]['adopted_source']
        self.assertEqual(candidate['via'],['cet6-2020-09-3','cet6-2020-09-2','cet6-2020-09-1'])
        self.assertEqual(len(candidate['chain_evidence']),2)

    def test_unexplained_missing_writing_remains_blocked(self):
        for mode in ['original','fill']:
            with self.assertRaisesRegex(ValueError,'不可用'):
                self.catalogue.selection(ExportRequest(exam_ids=['cet6-2019-12-2'],parts=['writing'],completion_mode=mode,allow_warnings=True))

    def test_source_not_provided_is_explicitly_practice_and_not_confirmed_shared(self):
        request=self.request('cet6-2023-03-2','reading_a')
        selected,_=self.catalogue.selection(request)
        self.assertIn('源文件未提供',text_document(selected))
        self.assertIn('练习补充',text_document(selected))
        self.assertEqual(selected[0][1]['provenance'][0]['status'],'practice')

    def test_source_with_structural_issues_is_not_offered(self):
        omission=next(o for o in self.catalogue.get('cet4-2020-09-3')['omissions'] if o['part']=='reading_a')
        self.assertEqual(omission['candidates'],[])
        selected,_=self.catalogue.selection(ExportRequest(exam_ids=['cet4-2020-09-3'],parts=['reading_a'],completion_mode='fill'))
        self.assertIn('未补全',text_document(selected))

    def test_unrelated_cross_level_or_unselected_choices_are_rejected(self):
        for change in ['unrelated','unselected','original','duplicate']:
            request=self.request()
            if change=='unrelated':request.completion_choices[0].source_id='cet4-2021-12-2'
            elif change=='unselected':request.parts=['writing']
            elif change=='original':request.completion_mode='original'
            else:request.completion_choices.append(request.completion_choices[0])
            with self.subTest(change=change),self.assertRaises(ValueError):self.catalogue.selection(request)

    def test_stale_hash_and_changed_file_are_rejected(self):
        request=self.request()
        request.completion_choices[0].source_hash='0'*64
        with self.assertRaisesRegex(ValueError,'版本已变化'):self.catalogue.selection(request)
        request=self.request()
        from exam_workbench.config import read_json as real_read
        def changed(path):
            data=real_read(path)
            if path.name=='cet6-2021-12-2.exam.json':data['reading']['section_a']['paragraphs'].append('changed')
            return data
        with patch('exam_workbench.relations.read_json',side_effect=changed),self.assertRaisesRegex(ValueError,'数据已更新'):
            self.catalogue.selection(request)

    def test_cycle_and_missing_terminal_source_produce_no_candidate(self):
        rows=deepcopy({key:self.catalogue.items[key] for key in ['cet6-2021-12-2','cet6-2021-12-3']})
        rows['cet6-2021-12-2']['_data']['extraction']['shared_reading_sections']={'section_a':{'source_id':'cet6-2021-12-3','source_notice':'与第3套相同'}}
        relations=build_relations(rows)
        self.assertFalse(relations[('cet6-2021-12-3','reading_a')]['candidates'])
        rows.pop('cet6-2021-12-2')
        self.assertFalse(build_relations(rows)[('cet6-2021-12-3','reading_a')]['candidates'])

    def test_unselected_omissions_do_not_affect_writing_export(self):
        selected,_=self.catalogue.selection(ExportRequest(exam_ids=['cet6-2021-12-3'],parts=['writing']))
        self.assertFalse(selected[0][1]['provenance'])
        self.assertNotIn('省略',text_document(selected))

    def test_word_uses_same_notice_and_preserves_question_and_bank_tables(self):
        from exam_workbench.word import build_word
        from docx import Document
        request=self.request(part='listening')
        request.parts.append('reading_a')
        request.completion_choices.extend(self.request().completion_choices)
        selected,_=self.catalogue.selection(request)
        with tempfile.TemporaryDirectory(dir=ROOT/'temp') as folder:
            path=Path(folder)/'completed.docx';build_word(selected,Layout(),path)
            doc=Document(path);text='\n'.join(p.text for p in doc.paragraphs)
            self.assertIn('练习补充',text);self.assertIn('已按确认关联补全',text)
            self.assertEqual(len([t for t in doc.tables if len(t.columns)==2]),25)
            self.assertTrue(any(len(t.rows)==5 and len(t.columns)==3 for t in doc.tables))


if __name__=='__main__':unittest.main()
