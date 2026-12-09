"""Export contract tests: selection, warning scope, layout and independent papers."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'.runtime/python'))
import tempfile
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from fastapi.testclient import TestClient
from exam_workbench.app import create_app
from exam_workbench.schemas import Layout
from exam_workbench.config import ROOT,read_json


class WorkbenchTest(unittest.TestCase):
    def test_writing_figure_preview_and_word_keep_original_image(self):
        import fitz
        from copy import deepcopy
        from exam_workbench.word import build_word
        image=self.output/'output/figure.png';image.parent.mkdir()
        source=fitz.open();page=source.new_page(width=180,height=80)
        page.insert_text((10,30),'Original chart 51.6%')
        page.get_pixmap().save(image);source.close()
        row=deepcopy(self.client.app.state.catalogue.get('cet4-2024-12-1'))
        row['_data']['writing']['figures']=[{'image_path':'output/figure.png','description':'作文原图'}]
        with patch.object(self.client.app.state.catalogue,'get',return_value=row),patch('exam_workbench.figures.ROOT',self.output):
            response=self.client.get('/api/exams/cet4-2024-12-1/preview?parts=writing')
            block=next(block for block in response.json()['layout_blocks'] if block['kind']=='image')
            self.assertEqual(self.client.get(block['src']).content,image.read_bytes())
            self.assertEqual(self.client.get('/api/exams/cet4-2024-12-1/figures/-1').status_code,404)
            self.assertEqual(self.client.get('/api/exams/cet4-2024-12-1/figures/1').status_code,404)
            path=self.output/'chart.docx'
            build_word([('图表试卷',row['_data'])],Layout(),path)
            with ZipFile(path) as archive:
                images=[archive.read(name) for name in archive.namelist() if name.startswith('word/media/')]
                self.assertIn(image.read_bytes(),images)
            row['_data']['writing']['figures'][0]['image_path']='../outside.png'
            self.assertEqual(self.client.get(block['src']).status_code,404)

    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(dir=ROOT/'temp')
        self.output=Path(self.folder.name)
        self.patches=[patch('exam_workbench.jobs.EXPORTS',self.output),patch('exam_workbench.app.EXPORTS',self.output)]
        for p in self.patches:p.start()
        self.client=TestClient(create_app())

    def tearDown(self):
        self.client.app.state.jobs.executor.shutdown(wait=True)
        self.client.app.state.jobs.ocr_executor.shutdown(wait=True)
        self.client.close()
        for p in self.patches:p.stop()
        self.folder.cleanup()

    def export(self,**override):
        payload={'exam_ids':['cet4-2024-12-1'],'parts':['writing'],'format':'txt'}
        payload.update(override)
        response=self.client.post('/api/exports',json=payload)
        self.assertEqual(response.status_code,202,response.text)
        key=response.json()['id']
        for _ in range(100):
            job=self.client.get(f'/api/jobs/{key}').json()
            if job['status'] not in ('queued','running'):return job
            time.sleep(.02)
        self.fail('Job did not finish')

    def test_warning_in_unselected_reading_does_not_block_writing(self):
        job=self.export(exam_ids=['cet4-2020-09-2'])
        self.assertEqual(job['status'],'completed')
        text=self.client.get(f"/api/jobs/{job['id']}/download").text
        self.assertIn('Writing',text)
        self.assertNotIn('Reading Comprehension',text)

    def test_clear_one_record_persists_and_preserves_download_and_other_jobs(self):
        first,second=self.export(),self.export()
        download=self.client.get(f"/api/jobs/{first['id']}/download").content
        artifact=self.output/first['id']/first['download_file']
        response=self.client.post(f"/api/jobs/{first['id']}/clear")
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['cleared_ids'],[first['id']])
        self.assertEqual([job['id'] for job in self.client.get('/api/jobs').json()],[second['id']])
        self.assertEqual(artifact.read_bytes(),download)
        self.assertEqual(self.client.get(f"/api/jobs/{first['id']}/download").content,download)
        self.assertTrue(self.client.get(f"/api/jobs/{first['id']}").json()['cleared_at'])
        self.assertEqual(self.client.post(f"/api/jobs/{first['id']}/clear").json()['cleared'],0)
        from exam_workbench.jobs import JobManager
        restarted=JobManager(self.client.app.state.catalogue)
        try:
            self.assertEqual([job['id'] for job in restarted.list()],[second['id']])
        finally:
            restarted.shutdown()

    def test_bulk_clear_includes_older_records_and_keeps_running_and_queued_jobs(self):
        from exam_workbench.config import write_json
        for index in range(36):
            key=f'{index:032x}'
            folder=self.output/key
            folder.mkdir()
            (folder/'result.txt').write_text('Keep this file.',encoding='utf-8')
            write_json(folder/'job.json',{'id':key,'kind':'export','status':('completed','failed','partial')[index%3],
                                        'created_at':f'2026-10-12T00:00:{index:02d}', 'download_file':'result.txt','files':['result.txt']})
        active=[]
        for index,status in ((100,'running'),(101,'queued')):
            key=f'{index:032x}'
            active.append(key)
            write_json(self.output/key/'job.json',{'id':key,'kind':'export','status':status,'created_at':'2026-10-13'})
            self.assertEqual(self.client.post(f'/api/jobs/{key}/clear').status_code,409)
        self.assertEqual(len(self.client.get('/api/jobs').json()),30)
        response=self.client.post('/api/jobs/clear')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['cleared'],36)
        self.assertEqual({job['id'] for job in self.client.get('/api/jobs').json()},set(active))
        for index in range(36):
            self.assertEqual((self.output/f'{index:032x}'/'result.txt').read_text(encoding='utf-8'),'Keep this file.')
        self.assertEqual(self.client.post('/api/jobs/clear').json()['cleared'],0)
        self.assertEqual(self.client.post('/api/jobs/missing/clear').status_code,404)
        self.assertEqual(self.client.post('/api/jobs/'+'f'*32+'/clear').status_code,404)

    def test_selected_damaged_section_requires_explicit_confirmation(self):
        payload={'exam_ids':['cet4-2020-09-2'],'parts':['reading_a'],'format':'txt'}
        self.assertEqual(self.client.post('/api/exports',json=payload).status_code,422)
        job=self.export(**payload,allow_warnings=True)
        self.assertEqual(job['status'],'completed')
        self.assertTrue(job['warnings'])

    def test_missing_section_is_rejected_instead_of_silently_omitted(self):
        response=self.client.post('/api/exports',json={'exam_ids':['cet6-2019-12-2'],'parts':['writing'],'format':'txt','allow_warnings':True})
        self.assertEqual(response.status_code,422)

    def test_completion_preview_matches_export_and_job_provenance(self):
        key='cet6-2021-12-3'
        row=self.client.app.state.catalogue.get(key)
        omission=next(o for o in row['omissions'] if o['part']=='reading_a')
        candidate=omission['candidates'][0]
        payload={'exam_ids':[key],'parts':['reading_a'],'format':'txt','completion_mode':'fill',
                 'completion_choices':[{'exam_id':key,'part':'reading_a','source_id':candidate['source_id'],
                                        'source_hash':candidate['source_hash']}]}
        response=self.client.post(f'/api/exams/{key}/preview',json=payload)
        self.assertEqual(response.status_code,200,response.text)
        preview=response.json()
        self.assertEqual(preview['provenance'][0]['status'],'exact')
        self.assertEqual(len(next(b for b in preview['layout_blocks'] if b['kind']=='word_bank')['items']),15)
        job=self.export(**payload)
        self.assertEqual(job['provenance'],preview['provenance'])
        self.assertIn('已按确认关联补全',self.client.get(f"/api/jobs/{job['id']}/download").text)

    def test_original_omitted_export_succeeds_but_stale_and_mismatched_preview_are_rejected(self):
        key='cet4-2022-06-3'
        job=self.export(exam_ids=[key],parts=['reading_c'])
        self.assertEqual(job['status'],'completed')
        self.assertEqual(job['provenance'][0]['status'],'omitted')
        self.assertIn('46–55',self.client.get(f"/api/jobs/{job['id']}/download").text)
        row=self.client.app.state.catalogue.get(key)
        candidate=next(o for o in row['omissions'] if o['part']=='reading_c')['candidates'][0]
        payload={'exam_ids':[key],'parts':['reading_c'],'completion_mode':'fill',
                 'completion_choices':[{'exam_id':key,'part':'reading_c','source_id':candidate['source_id'],'source_hash':'0'*64}]}
        self.assertEqual(self.client.post(f'/api/exams/{key}/preview',json=payload).status_code,422)
        payload['exam_ids']=['cet6-2022-06-3']
        self.assertEqual(self.client.post(f'/api/exams/{key}/preview',json=payload).status_code,422)

    def test_multi_paper_completion_packs_completed_and_unfilled_files_with_provenance(self):
        filled='cet6-2021-12-3';unfilled='cet4-2023-03-3'
        candidate=next(o for o in self.client.app.state.catalogue.get(filled)['omissions'] if o['part']=='reading_a')['candidates'][0]
        job=self.export(exam_ids=[filled,unfilled],parts=['reading_a'],completion_mode='fill',mode='separate',
            completion_choices=[{'exam_id':filled,'part':'reading_a','source_id':candidate['source_id'],'source_hash':candidate['source_hash']}])
        self.assertEqual(job['status'],'completed')
        self.assertEqual([p['status'] for p in job['provenance']],['exact','omitted'])
        with ZipFile(self.output/job['id']/job['download_file']) as archive:
            texts=[archive.read(name).decode('utf-8') for name in archive.namelist() if name.endswith('.txt') and name!='导出说明.txt']
        self.assertEqual(len(texts),2)
        self.assertTrue(any('未补全' in text for text in texts))
        self.assertTrue(any('已按确认关联补全' in text and 'A)' in text for text in texts))

    def test_content_preview_preserves_question_bank_and_matching_structures(self):
        for key in ('cet4-2024-12-1','cet6-2025-06-1'):
            with self.subTest(exam=key):
                response=self.client.get(f'/api/exams/{key}/preview',
                    params=[('parts',part) for part in ('listening','reading_a','reading_b','reading_c')])
                self.assertEqual(response.status_code,200)
                preview=response.json()
                blocks=preview['layout_blocks']
                self.assertEqual([block['prefix'] for block in blocks if block['kind']=='part_header'],['Part II','Part III'])
                questions=[block for block in blocks if block['kind']=='question']
                self.assertEqual(len(questions),35)
                self.assertEqual(str(questions[0]['number']),'1')
                self.assertEqual(questions[0]['text'],'')
                self.assertEqual([option['label'] for option in questions[0]['options']],list('ABCD'))
                self.assertTrue(questions[25]['text'].strip())
                bank=next(block for block in blocks if block['kind']=='word_bank')
                self.assertEqual(bank['columns'],3)
                self.assertEqual([option['label'] for option in bank['items']],list('ABCDEFGHIJKLMNO'))
                matching=next(block for block in blocks if block['kind']=='statements')
                self.assertEqual([str(item['number']) for item in matching['items']],[str(number) for number in range(36,46)])
                self.assertTrue(preview['blocks'])
                writing=self.client.get(f'/api/exams/{key}/preview?parts=writing').json()['layout_blocks']
                self.assertEqual([block['prefix'] for block in writing if block['kind']=='part_header'],['Part I'])
                self.assertFalse(any(block['kind'] in ('question','word_bank','statements') for block in writing))

    def test_three_column_preview_keeps_short_word_banks_without_adding_options(self):
        from copy import deepcopy
        from exam_workbench.preview import layout_blocks
        source={'reading':{'section_a':{'word_bank':[
            {'label':chr(65+index),'content':f'word {index}'} for index in range(12)]}}}
        unchanged=deepcopy(source)
        bank=next(block for block in layout_blocks(source) if block['kind']=='word_bank')
        self.assertEqual(bank['columns'],3)
        self.assertEqual(len(bank['items']),12)
        self.assertEqual(source,unchanged)

    def test_word_bank_ends_before_next_section_and_statements_can_paginate(self):
        from docx import Document
        from docx.oxml.ns import qn
        from exam_workbench.word import build_word
        data={'reading':{'part_prefix':'Part III','part_title':'Reading Comprehension','time_info':'(40 minutes)',
            'section_a':{'paragraphs':['The final paragraph contains __35__.'],
                         'word_bank':[{'label':chr(65+i),'content':f'word{i}'} for i in range(15)]},
            'section_b':{'statements':[{'number':i,'content':'A long statement about the article.'} for i in range(36,46)]}}}
        path=self.output/'pagination.docx'
        build_word([('Pagination fixture',data)],Layout(),path)
        doc=Document(path)
        bank=next(table for table in doc.tables if len(table.columns)==3 and len(table.rows)==5)
        self.assertTrue(all(p.paragraph_format.keep_with_next is False
                            for cell in bank.rows[-1].cells for p in cell.paragraphs))
        statements=next(table for table in doc.tables if len(table.rows)==10)
        self.assertTrue(all(p.paragraph_format.keep_with_next is False
                            for row in statements.rows for cell in row.cells for p in cell.paragraphs))
        self.assertTrue(all(row._tr.trPr.find(qn('w:cantSplit')) is not None for row in statements.rows))

    def test_choice_pagination_survives_layout_without_binding_next_question(self):
        from docx import Document
        from docx.text.paragraph import Paragraph
        from exam_workbench.word import build_word
        question=lambda number:{'number':number,'options':[{'label':label,'content':'An option.'} for label in 'ABCD']}
        data={'listening':{'part_prefix':'Part II','part_title':'Listening','time_info':'(25 minutes)',
                          'section_a':{'title':'Section A','questions':[{'items':[question(1),question(2)]}]}}}
        path=self.output/'questions.docx'
        build_word([('Two questions',data)],Layout(),path)
        tables=[table for table in Document(path).tables if len(table.columns)==2]
        self.assertEqual(len(tables),2)
        for table in tables:
            for index,row in enumerate(table._tbl.tr_lst):
                for cell in row.tc_lst:
                    for node in cell.p_lst:
                        paragraph=Paragraph(node,table)
                        self.assertEqual(paragraph.paragraph_format.keep_with_next,index<len(table.rows)-1)
                        self.assertTrue(paragraph.paragraph_format.keep_together)

    def test_multi_year_separate_exports_are_packed_without_losing_content(self):
        job=self.export(exam_ids=['cet4-2023-12-1','cet4-2024-12-1'],parts=['translation'])
        self.assertEqual(job['status'],'completed')
        with ZipFile(self.output/job['id']/job['download_file']) as package:
            files=[name for name in package.namelist() if '导出说明' not in name]
            self.assertEqual(len(files),2)
            for name in files:
                text=package.read(name).decode('utf-8')
                self.assertIn('Translation',text)
                self.assertNotIn('Writing',text)

    def test_word_settings_apply_to_body_and_table_paragraphs(self):
        job=self.export(parts=['listening'],format='docx',layout={'margin_top':2.8,'margin_left':2.3,'space_after':11,'line_spacing':1.5,'font_size':12})
        self.assertEqual(job['status'],'completed',job['errors'])
        with ZipFile(self.output/job['id']/job['download_file']) as package:
            xml=ET.fromstring(package.read('word/document.xml'))
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        margins=xml.find('.//w:pgMar',ns)
        self.assertAlmostEqual(int(margins.get('{'+ns['w']+'}top')),2.8*1440/2.54,delta=1)
        for paragraph in xml.findall('.//w:p',ns):
            spacing=paragraph.find('w:pPr/w:spacing',ns)
            if spacing is not None:self.assertEqual(spacing.get('{'+ns['w']+'}after'),'220')
        text=''.join(xml.itertext())
        self.assertIn('Listening',text)
        self.assertNotIn('Translation',text)
        self.assertIsNotNone(xml.find('.//w:tbl/w:tr/w:tc/w:p/w:pPr/w:keepNext',ns))

    def test_merged_word_keeps_both_titles_and_breaks_between_papers(self):
        job=self.export(exam_ids=['cet4-2023-12-1','cet4-2024-12-1'],format='docx',mode='merged')
        with ZipFile(self.output/job['id']/job['download_file']) as package:
            xml=ET.fromstring(package.read('word/document.xml'))
        text=''.join(xml.itertext())
        self.assertIn('2023.12',text)
        self.assertIn('2024.12',text)
        self.assertIn('pageBreakBefore',ET.tostring(xml,encoding='unicode'))

    def test_cet6_index_ranges_are_unique_and_exclude_mixed_cet4_pages(self):
        index=read_json(ROOT/'output/library/cet6-index.json')
        self.assertEqual(len(index['papers']),58)
        self.assertEqual(len({x['id'] for x in index['papers']}),58)
        self.assertEqual(index['papers'][0]['page_start'],1)
        self.assertEqual(index['papers'][-1]['page_end'],512)
        for left,right in zip(index['papers'],index['papers'][1:]):
            if left['page_end']==right['page_start']:
                self.assertEqual(left['last_page_clip'][3],right['first_page_clip'][1])
            else:
                self.assertEqual(left['page_end']+1,right['page_start'])

    def test_shared_pdf_page_is_cropped_without_leaking_the_other_paper(self):
        import fitz
        from exam_workbench.extraction import write_source_range
        source=self.output/'shared.pdf'
        with fitz.open() as document:
            page=document.new_page(width=600,height=800)
            page.insert_text((40,80),'Previous paper writing')
            page.insert_text((40,480),'Next paper translation')
            document.save(source)
        with fitz.open(source) as document:
            write_source_range(document,{'page_start':1,'page_end':1,'last_page_clip':[0,0,600,350]},self.output/'upper.pdf')
            write_source_range(document,{'page_start':1,'page_end':1,'first_page_clip':[0,350,600,800]},self.output/'lower.pdf')
        with fitz.open(self.output/'upper.pdf') as upper,fitz.open(self.output/'lower.pdf') as lower:
            self.assertIn('Previous paper',upper[0].get_text())
            self.assertNotIn('Next paper',upper[0].get_text())
            self.assertIn('Next paper',lower[0].get_text())
            self.assertNotIn('Previous paper',lower[0].get_text())

    def test_invalid_layout_and_job_paths_are_rejected(self):
        with self.assertRaises(ValueError):Layout(paper='A5',margin_left=6,margin_right=6)
        self.assertEqual(self.client.get('/api/jobs/not-a-task').status_code,404)

    def test_formal_validation_warning_is_visible_even_if_remaining_parts_are_complete(self):
        catalogue=self.client.app.state.catalogue
        data={'writing':{'directions':'Write an essay.'},'translation':{'content':['中文正文。']},
              'extraction':{'formal_validation':{'passed':False}}}
        row=catalogue._entry({'id':'fixture','title':'Fixture'},self.output/'fixture.json',data)
        self.assertEqual(row['status'],'review')
        data['extraction']['formal_validation']['passed']=True
        row=catalogue._entry({'id':'fixture','title':'Fixture'},self.output/'fixture.json',data)
        self.assertEqual(row['status'],'ready')

    def test_pdf_page_preview_requires_a_generated_pdf(self):
        job=self.export()
        self.assertEqual(self.client.get(f"/api/jobs/{job['id']}/preview/info").status_code,409)
        self.assertEqual(self.client.get(f"/api/jobs/{job['id']}/preview/pages/1").status_code,409)

    def test_pdf_page_preview_keeps_page_geometry_and_rejects_invalid_pages(self):
        import fitz
        job=self.export()
        pdf=self.output/job['id']/'preview.pdf'
        with fitz.open() as document:
            document.new_page(width=612,height=792).insert_text((72,72),'Portrait page')
            document.new_page(width=792,height=612).insert_text((72,72),'Landscape page')
            document.save(pdf)
        with patch.object(self.client.app.state.jobs,'get',return_value={**job,'files':['preview.pdf']}):
            info=self.client.get(f"/api/jobs/{job['id']}/preview/info").json()
            self.assertEqual(info['pages'],[{'number':1,'width':612,'height':792},{'number':2,'width':792,'height':612}])
            response=self.client.get(f"/api/jobs/{job['id']}/preview/pages/2")
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.headers['content-type'],'image/png')
            pixels=fitz.Pixmap(response.content)
            self.assertEqual((pixels.width,pixels.height),(2376,1836))
            for number in (0,3):
                self.assertEqual(self.client.get(f"/api/jobs/{job['id']}/preview/pages/{number}").status_code,404)

    def test_export_is_not_queued_behind_a_long_ocr_job(self):
        from threading import Event
        started,release=Event(),Event()
        def blocked_ocr(metadata,folder,strategy,stage):
            started.set()
            release.wait(10)
            return {'source_pdf':metadata['source_pdf']}
        with patch('exam_workbench.admin_storage.extract_candidate',blocked_ocr),patch('exam_workbench.admin_storage.ADMIN',self.output/'admin'):
            response=self.client.post('/api/extractions',json={'exam_ids':['cet6-2025-06-1']})
            self.assertEqual(response.status_code,202)
            self.assertTrue(started.wait(2))
            try:
                job=self.export()
                self.assertEqual(job['status'],'completed')
            finally:
                release.set()
                self.client.app.state.jobs.ocr_executor.shutdown(wait=True)


if __name__=='__main__':unittest.main()
