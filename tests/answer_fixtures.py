"""Synthetic model responses for protocol and interface tests, never production answers."""
from copy import deepcopy
import json
import re


def sample_row():
    return {'id':'cet4-2025-06-1','title':'2025.06 四级 · 第 1 套','level':'cet4','year':2025,'month':6,
            'set_number':1,'source_pdf':'fixture.pdf','page_start':1,'page_end':2,'omissions':[],
            '_data':{'reading':{
                'section_a':{'paragraphs':['Students __26__ every day and work __27__.'], 'blanks':[26,27],
                             'word_bank':[{'label':'A','content':'study'},{'label':'B','content':'carefully'},{'label':'C','content':'difficult'}]},
                'section_b':{'paragraphs':[{'label':'A','content':'Teachers receive training. Students receive support.'},
                                           {'label':'B','content':'The school has a library.'}],
                             'statements':[{'number':'36','content':'Teachers receive training.'},
                                           {'number':'37','content':'Students receive support.'}]},
                'section_c':{'passages':[{'label':'Passage One','paragraphs':['Students benefit from reading.'],
                 'questions':[{'number':'46','text':'Who benefits from reading?','options':[
                     {'label':'A','content':'Students.'},{'label':'B','content':'Only teachers.'},
                     {'label':'C','content':'No one.'},{'label':'D','content':'All animals.'}]},
                     {'number':'47','text':'What benefits students?','options':[
                     {'label':'A','content':'Reading.'},{'label':'B','content':'Sleeping all day.'},
                     {'label':'C','content':'Avoiding books.'},{'label':'D','content':'Never learning.'}]}]}]}},
            'translation':{'content':['这项技术可以使产量提高20-30%。它被广泛使用。']},
            'writing':{'directions':'Write an essay titled "Reading Matters". Write at least 20 words but no more than 60 words.'}}}


class FixtureCatalogue:
    def __init__(self,row=None):self.row=row or sample_row()
    def get(self,key):
        if key!=self.row['id']:raise ValueError('试卷不存在')
        return deepcopy(self.row)


def generate_response(settings,messages,images=None,schema=None,reasoning=False):
    payload=json.loads(messages[-1]['content'].split('以下 JSON 是当前任务数据：\n')[-1])
    if 'sentence_id' in payload:
        first=re.search(r'[A-Za-z]+',payload['sentence_en'])[0]
        result={'sentence_analysis':[{'sentence_id':payload['sentence_id'],'translation_zh':'这是测试句子的中文译文。',
           'main_clause_en':payload['sentence_en'],'writing_function_zh':'说明核心观点。',
           'grammar_notes':[{'point_zh':'主谓结构','explanation_zh':'句子包含主语与谓语。'}],
           'translation_notes':[{'source_expression_zh':payload.get('source_text',''),'translation_en':payload['sentence_en'],'explanation_zh':'说明中文信息的对应表达。'}] if payload.get('part')=='translation' else [],'expression_notes':[],'alternative_expressions':[],
           'vocabulary':[{'term_en':first,'surface_en':first,'part_of_speech':'noun','meanings_zh':['测试释义'],
                          'meaning_in_context_zh':'测试语境','usage_zh':'仅用于协议测试。','collocations':[]}]}]}
        if schema and 'vocabulary' in schema.get('properties',{}):
            return {'vocabulary':result['sentence_analysis'][0]['vocabulary']}
        if payload.get('analysis_only'):
            result['sentence_analysis'][0].pop('vocabulary')
        return result
    if 'supplied_limits' in payload:
        if 'sample_essay' in payload:
            return {'task_analysis':{'genre':'argumentative_essay','prompt_translation_zh':'更新后的题目说明。','required_points_zh':['表达阅读观点']},
                    'writing_plan':{'central_view_zh':'更新后的中心观点。','paragraph_outline':[
                        {'paragraph_id':p['paragraph_id'],'purpose_zh':'更新后的段落作用','key_points_zh':['更新后的要点']} for p in payload['sample_essay']['paragraphs']]}}
        return {'task_analysis':{'genre':'argumentative_essay','prompt_translation_zh':'写一篇关于阅读的短文。',
                                'required_points_zh':['说明阅读的价值']},
                'writing_plan':{'central_view_zh':'阅读有益。','paragraph_outline':[
                    {'paragraph_id':'p1','purpose_zh':'说明阅读的价值','key_points_zh':['获得知识','提高表达能力']}]},
                'sample_essay':{'title_en':payload['supplied_limits'].get('required_title_en'), 'paragraphs':[
                    {'paragraph_id':'p1','text_en':'Reading helps students understand the world and express their ideas clearly. Universities should encourage regular reading because books offer useful knowledge and inspire thoughtful discussions among students.'}]}}
    if 'source_sentences' in payload:
        return {'units':[{'source_sentence_ids':[s['id']], 'translation_en':
                          'This technology can increase yields by 20-30%.' if '20' in s['text'] else 'It is widely used.'}
                         for s in payload['source_sentences']]}
    if 'batch_paragraphs' in payload:
        return {'paragraph_analysis':[{'paragraph_index':p['index'],'label':p['label'],
                'translation_zh':'测试译文：'+p['text'],'summary_zh':'本段讨论学习活动。'} for p in payload['batch_paragraphs']],
                'passage_summary_zh':'本文讨论学习和教育。'}
    if 'word_bank' in payload and 'questions' not in payload:
        return {'word_bank_analysis':[{'label':o['label'],'word':o['content'],'form':'base',
                  'part_of_speech':'verb','meaning_in_context_zh':'测试语境词义'} for o in payload['word_bank']]}
    part=payload['part']
    if 'question' in payload:
        q=payload['question'];locked=payload['locked_answer'];a={'number':q['number']}
        if part=='reading_a':
            label=locked['option_label'];word=next(o['content'] for o in q['options'] if o['label']==label)
            a.update(option_label=label,word=word,meaning_in_context_zh='学习',
                     grammar={'required_part_of_speech':'verb','required_form':'base','reason_zh':'这里需要动词。'},
                     context_reason_zh='符合学习的语境。',distractors=[])
        elif part=='reading_b':
            a.update(paragraph_label=locked['paragraph_label'],statement_translation_zh='教师和学生获得支持。',
                     evidence=locked['evidence'],paraphrase_matches=[],explanation_zh='信息与原文一致。',distractors=[])
        else:
            a.update(option_label=locked['option_label'],question_type='detail',question_translation_zh='题干中文释义。',
                     evidence=locked['evidence'],explanation_zh='原文明确支持这一答案。',
                     options_analysis=[{'label':o['label'],'translation_zh':'选项译文：'+o['content'],
                       'key_phrases':[],'reason_zh':'测试选项分析。','error_type':None if o['label']==locked['option_label'] else 'not_supported'} for o in q['options']])
        return {'answer':a}
    answers=[]
    for q in payload['questions']:
        a={'number':q['number'],'reason_zh':'给定材料支持此答案。','evidence':[]}
        if part=='reading_a':
            a['option_label']='A' if q['number']==26 else 'B'
            a['word']=next(word['content'] for word in payload['word_bank'] if word['label']==a['option_label'])
        elif part=='reading_b':a['paragraph_label']='A'
        else:a['option_label']='A'
        if part!='reading_a':a['evidence']=[{'paragraph_index':0,'quote':payload['paragraphs'][0]['text'],
                                           'translation_zh':'原文证据中文译文。'}]
        answers.append(a)
    return {'answers':answers}
