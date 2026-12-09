"""Update selected learning components while preserving their source and siblings."""
from copy import deepcopy
import base64
from . import answer_validation as check
from .answer_materials import completed_paragraphs, fingerprint

MODULES = {
    'reading_a': {'answers', 'material', 'word_bank'},
    'reading_b': {'answers', 'material'},
    'reading_c': {'answers', 'options', 'material'},
    'translation': {'sentences', 'vocabulary'},
    'writing': {'sentences', 'vocabulary', 'guide'},
}


def content_of(result, part):
    return (result.get('passages') or [{}])[0] if part == 'reading_c' else result


def validate_request(service, key, unit, request):
    check.need(request.scope == 'module' or request.module is None, 'module 仅用于按模块更新')
    if request.scope not in ('module', 'sentence'):
        return None
    if request.scope == 'module':
        check.need(request.module in MODULES[unit['part']], '当前题型不支持更新该模块')
        check.need(request.question_id is None, '模块更新不接受单题编号')
    else:
        check.need(unit['part'] in ('translation', 'writing'), '只有翻译和作文支持逐句更新')
    existing = service.document(key, unit)
    check.need(existing and not existing['stale'], '请先根据当前原文生成本篇答案，再更新指定模块')
    content = content_of(existing['result'], unit['part'])
    if request.scope == 'sentence' or request.module in ('sentences', 'vocabulary'):
        check.need(bool(content.get('sentence_analysis')), '请先生成参考译文或范文及逐句内容')
        if request.scope == 'sentence':
            check.need(any(s['sentence_id'] == request.question_id for s in content['sentence_analysis']), '当前句子不存在')
    if request.module in ('answers', 'options'):
        saved = {a['number'] for a in content.get('answers', [])}
        check.need(all(q['number'] in saved for q in unit['questions']), '部分题目尚无答案，请先生成本篇答案')
    if request.module == 'guide':
        check.need(bool(content.get('sample_essay', {}).get('paragraphs')), '请先生成参考范文')
    return fingerprint(existing)


def sentence_source(unit, sentence):
    names = ('sentence_id', 'unit_id', 'paragraph_id', 'paragraph_index', 'source_sentence_ids', 'sentence_en', 'translation_en')
    source = {name: deepcopy(sentence[name]) for name in names if name in sentence}
    if unit['part'] == 'translation':
        sources = {s['id']: s['text'] for s in unit.get('source_sentences', [])}
        ids = sentence.get('source_sentence_ids') or []
        check.need(bool(ids) and all(id in sources for id in ids), '原句对应信息不完整，请重新生成本篇答案')
        source['source_text'] = ''.join(sources[id] for id in ids)
    return source


def regenerate(service, run, unit, settings, result=None, selected_ids=None):
    if result is None:
        existing = service.document(run['exam_id'], unit)
        check.need(existing and fingerprint(existing) == run['base_document_hash'], '已保存内容发生变化，请刷新后重试')
        result = deepcopy(existing['result'])
    content = content_of(result, unit['part'])
    module = run.get('module') or 'sentences'
    if module == 'material':
        article = completed_paragraphs(unit, content.get('answers', [])) if unit['part'] == 'reading_a' else unit['paragraphs']
        batches = [article[i:i+2] for i in range(0, len(article), 2)]
        run['total'] = len(batches)
        paragraphs = []
        summary = ''
        for i, batch in enumerate(batches):
            def validate(value):
                return check.paragraphs(value, batch), value['passage_summary_zh']
            translated, summary = service._call(run, settings, 'material',
                {'full_article': article, 'batch_paragraphs': batch}, validate, f'更新材料译文 {i+1} / {len(batches)}')
            paragraphs.extend(translated)
        content['paragraph_analysis'] = paragraphs
        content['summary_zh' if unit['part'] == 'reading_c' else 'passage_summary_zh'] = summary
    elif module == 'word_bank':
        bank = unit['source']['word_bank']
        batches = [bank[i:i+5] for i in range(0, len(bank), 5)]
        run['total'] = len(batches)
        content['word_bank_analysis'] = []
        for i, batch in enumerate(batches):
            content['word_bank_analysis'].extend(service._call(run, settings, 'word_bank',
                {'article': unit['paragraphs'], 'word_bank': batch}, lambda value: check.bank(value, batch),
                f'更新词库释义 {i+1} / {len(batches)}'))
    elif module in ('answers', 'options'):
        questions = [q for q in unit['questions'] if selected_ids is None or q['id'] in selected_ids]
        run['total'] = len(questions)
        content.setdefault('answers', [])
        saved = {a['number']: a for a in content['answers']}
        for i, question in enumerate(questions):
            previous = saved.get(question['number'])
            if previous is None:
                check.need(module == 'answers' and unit['part'] in ('reading_b', 'reading_c'), '请先生成该题答案，再更新释义')
                run['total'] += 2
                payload = {'part': unit['part'], 'paragraphs': unit['paragraphs'], 'questions': [question],
                           'word_bank': unit['source'].get('word_bank', []), 'directions': unit['source'].get('directions', '')}
                solved = service._call(run, settings, unit['part'] + '_solve', payload,
                    lambda value: check.choices(value, unit, [question]), f'确定第 {question["number"]} 题答案')
                previous = service._call(run, settings, 'review', {**payload, 'proposed_answers': solved},
                    lambda value: check.choices(value, unit, [question]), f'复核第 {question["number"]} 题答案')[0]
                previous = {key: value for key, value in previous.items() if key != 'reason_zh'}
                content['answers'].append(previous)
                saved[question['number']] = previous
            locked = deepcopy(previous)
            locked.setdefault('evidence', [])
            updated = service._call(run, settings, unit['part'] + '_explain',
                {'part': unit['part'], 'paragraphs': unit['paragraphs'], 'word_bank': unit['source'].get('word_bank', []),
                 'questions': None, 'question': question, 'locked_answer': locked},
                lambda value: check.explanation(value, unit, question, locked),
                f'更新第 {question["number"]} 题' + ('选项释义' if module == 'options' else '答案解析'))
            if module == 'options':
                previous['options_analysis'] = updated['options_analysis']
            else:
                if run.get('include_options'):
                    pass
                elif 'options_analysis' in previous:
                    updated['options_analysis'] = previous['options_analysis']
                else:
                    updated.pop('options_analysis', None)
                previous.update(updated)
        content['answers'].sort(key=lambda answer: answer['number'])
    elif module == 'guide':
        run['total'] = 1
        images = []
        if unit['source'].get('figures'):
            from .figures import figure_path
            row = service.catalogue.get(run['exam_id'])
            media_store = getattr(service.catalogue, 'media', None)
            images = [base64.b64encode(figure_path(figure, media_store=media_store).read_bytes()).decode()
                      for figure in row['_data']['writing']['figures']]
        def validate(value):
            checked = check.essay({**value, 'sample_essay': deepcopy(content['sample_essay'])}, unit['word_limit'])
            check.need([p['paragraph_id'] for p in checked['writing_plan']['paragraph_outline']] ==
                       [p['paragraph_id'] for p in content['sample_essay']['paragraphs']], '提纲必须与现有范文的段落顺序一致')
            return {name: checked[name] for name in ('task_analysis', 'writing_plan')}
        guide = service._call(run, settings, 'writing_guide',
            {'directions': unit['source'].get('directions', ''), 'supplied_limits': unit['word_limit'],
             'sample_essay': content['sample_essay']}, validate, '更新审题与思路', images)
        content.update(guide)
    else:
        sentences = content['sentence_analysis']
        selected = [s for s in sentences if (selected_ids is None or s['sentence_id'] in selected_ids)
                    and (run['scope'] != 'sentence' or s['sentence_id'] == run['question_id'])]
        run['total'] = len(selected)
        context = ({'source_sentences': unit['source_sentences']} if unit['part'] == 'translation' else
                   {'writing_plan': content.get('writing_plan'), 'sample_essay': content['sample_essay']})
        selected_set = {sentence['sentence_id'] for sentence in selected}
        selected_word_ids = {id for sentence in selected for id in sentence.get('vocabulary_ids', [])}
        protected_ids = {id for sentence in sentences if sentence['sentence_id'] not in selected_set for id in sentence.get('vocabulary_ids', [])}
        retained = [word for word in content.get('vocabulary', []) if word.get('id') not in selected_word_ids or word.get('id') in protected_ids] if selected_ids is not None else []
        entries = deepcopy(retained)
        vocab = {(word['term_en'].lower(), word['part_of_speech'], word['meaning_in_context_zh']): word['id'] for word in entries}
        next_word = max([int(word.get('id','v0')[1:]) for word in content.get('vocabulary', []) if word.get('id','').startswith('v') and word['id'][1:].isdigit()] or [0]) + 1 if selected_ids is not None else 1
        for i, sentence in enumerate(selected):
            source = sentence_source(unit, sentence)
            payload = {'part': unit['part'], **source, 'context': context}
            if module == 'vocabulary':
                words = service._call(run, settings, 'vocabulary', payload,
                    lambda value: check.vocabulary(value.get('vocabulary'), source), f'更新第 {i+1} 句词汇')
                ids = []
                for word in words:
                    signature = (word['term_en'].lower(), word['part_of_speech'], word['meaning_in_context_zh'])
                    if signature not in vocab:
                        word['id'] = f'v{next_word}'
                        next_word += 1
                        vocab[signature] = word['id']
                        entries.append(word)
                    ids.append(vocab[signature])
                sentence['vocabulary_ids'] = ids
            else:
                updated = service._call(run, settings, 'sentence', {**payload, 'analysis_only': True},
                    lambda value: check.sentence(value, {**source, 'part': unit['part']}), f'更新第 {i+1} 句解析')
                updated.pop('vocabulary', None)
                updated.pop('vocabulary_ids', None)
                updated.update({name: value for name, value in source.items() if name != 'source_text'})
                sentence.update(updated)
        if module == 'vocabulary':
            content['vocabulary'] = entries
        elif unit['part'] == 'writing':
            for paragraph in content['sample_essay']['paragraphs']:
                paragraph['translation_zh'] = ''.join(s['translation_zh'] for s in sentences if s.get('paragraph_id') == paragraph['paragraph_id'])
    return result
