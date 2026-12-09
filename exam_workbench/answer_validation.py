"""Validate coverage, literal evidence, fixed answers and sentence alignment."""
from decimal import Decimal, InvalidOperation
import re
from .answer_materials import word_count


def need(condition, message):
    if not condition:
        raise ValueError(message)


def text(value, name):
    need(isinstance(value, str) and bool(value.strip()), f'{name} 必须是非空文字')
    return value


def array(value, name):
    need(isinstance(value, list) and all(isinstance(x, dict) for x in value), f'{name} 必须是对象数组')
    return value


def exact(values, expected, name):
    need(all(isinstance(value,(str,int)) and not isinstance(value,bool) for value in values), f'{name} 编号或字母格式无效')
    need(len(values) == len(set(values)) and set(values) == set(expected), f'{name} 必须完整且不重复：{list(expected)}')


def question_number(value):
    need(not isinstance(value, bool), '题号不能是布尔值')
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('题号必须是整数') from None
    need(str(number) == str(value), '题号格式无效')
    return number


def evidence(values, unit, selected=None, required=True):
    values = array(values, 'evidence')
    need(not required or bool(values), '确定答案必须提供原文证据')
    for item in values:
        index = item.get('paragraph_index')
        need(type(index) is int and 0 <= index < len(unit['paragraphs']), '证据段落编号越界')
        paragraph = unit['paragraphs'][index]
        quote = text(item.get('quote'), 'quote')
        need(quote in paragraph['text'], '证据 quote 必须是对应段落的逐字连续片段，不能改写或省略中间文字')
        if selected is not None:
            need(paragraph['label'] == selected, '段落匹配证据必须来自答案字母对应的段落')
        text(item.get('translation_zh'), 'evidence.translation_zh（证据译文）')
    return values


def choices(result, unit, questions):
    items = array(result.get('answers'), 'answers')
    exact([question_number(a.get('number')) for a in items], [q['number'] for q in questions], '题号')
    lookup = {q['number']: q for q in questions}
    field = 'paragraph_label' if unit['part'] == 'reading_b' else 'option_label'
    used = []
    for answer in items:
        answer['number'] = question_number(answer['number'])
        if unit['part'] == 'reading_a' and field not in answer:
            need('word' in answer, '选词填空必须返回 word')
            word = answer['word']
            matching = next((option for option in lookup[answer['number']]['options'] if option['content'] == word), None)
            need(word is None or matching is not None, 'word 必须是原词库中的实际词形或 null')
            answer[field] = matching['label'] if matching else None
        need(field in answer, f'缺少 {field}')
        label = answer[field]
        valid = ([p['label'] for p in unit['paragraphs']] if unit['part'] == 'reading_b'
                 else [o['label'] for o in lookup[answer['number']]['options']])
        need(label is None or isinstance(label, str) and label in valid, '答案字母不属于原始选项')
        if unit['part'] == 'reading_a' and label is not None:
            word = next(o['content'] for o in lookup[answer['number']]['options'] if o['label'] == label)
            need(answer.get('word') == word, '选词填空的答案字母与单词不符，word 必须是对应字母的原词库词形')
        text(answer.get('reason_zh'), '答案理由')
        if label is not None:
            used.append(label)
        answer['evidence'] = evidence(answer.get('evidence', []), unit,
                                      label if unit['part'] == 'reading_b' else None,
                                      label is not None and unit['part'] != 'reading_a')
    if unit['part'] == 'reading_a':
        duplicates = {label: [answer['number'] for answer in items if answer[field] == label]
                      for label in set(used) if used.count(label) > 1}
        need(not duplicates, f'选词填空的选项字母不能重复使用，冲突题号为 {duplicates}；'
                             '请重新比较这些空格的词性、搭配和上下文，每字母只用一次，不能确定的空格填 null')
    return sorted(items, key=lambda a: a['number'])


def bank(result, options):
    items = array(result.get('word_bank_analysis'), 'word_bank_analysis')
    exact([a.get('label') for a in items], [o['label'] for o in options], '词库字母')
    lookup = {o['label']: o['content'] for o in options}
    for item in items:
        need(item.get('word') == lookup[item['label']], '词库单词必须与原词形一致')
        text(item.get('part_of_speech'), '词性')
        text(item.get('meaning_in_context_zh'), '语境词义')
    return items


def paragraphs(result, batch):
    items = array(result.get('paragraph_analysis'), 'paragraph_analysis')
    exact([p.get('paragraph_index') for p in items], [p['index'] for p in batch], '段落编号')
    lookup = {p['index']: p for p in batch}
    for item in items:
        need(item.get('label', '') == lookup[item['paragraph_index']]['label'], '段落字母与原文不符')
        text(item.get('translation_zh'), '段落译文')
        markers = set(re.findall(r'__\d+__', lookup[item['paragraph_index']]['text']))
        for marker in markers:
            need(marker in item['translation_zh'], '材料译文必须保留原题空格占位符')
        need(set(re.findall(r'__\d+__', item['translation_zh'])) <= markers,
             '材料译文应翻译填词后的完整文章，不能重新引入已填答案的空格占位符')
        text(item.get('summary_zh'), '段落主旨')
    text(result.get('passage_summary_zh'), '全文主旨')
    return items


def explanation(result, unit, question, locked):
    answer = result.get('answer')
    need(isinstance(answer, dict), '缺少 answer 对象')
    need(question_number(answer.get('number')) == question['number'], '解析题号与当前题目不符')
    field = 'paragraph_label' if unit['part'] == 'reading_b' else 'option_label'
    need(field in answer and answer[field] == locked[field], '解析不得改变已复核的答案')
    if unit['part'] == 'reading_a':
        if locked[field] is not None:
            word = next(o['content'] for o in question['options'] if o['label'] == locked[field])
            need(answer.get('word') == word, '答案字母与单词不一致')
            text(answer.get('meaning_in_context_zh'), '本句释义')
            grammar = answer.get('grammar')
            need(isinstance(grammar, dict), '缺少语法解析')
            for name in ('required_part_of_speech', 'required_form', 'reason_zh'):
                text(grammar.get(name), name)
            text(answer.get('context_reason_zh'), '语境依据')
    else:
        evidence(answer.get('evidence', []), unit, locked[field] if unit['part'] == 'reading_b' else None,
                 locked[field] is not None)
        text(answer.get('explanation_zh'), '匹配/选择依据')
        if unit['part'] == 'reading_b':
            text(answer.get('statement_translation_zh'), '陈述译文')
            for item in array(answer.get('paraphrase_matches', []), 'paraphrase_matches'):
                statement_phrase = text(item.get('statement_phrase'), '题干片段')
                need(statement_phrase in question['text'], f'paraphrase_matches.statement_phrase={statement_phrase!r} '
                     '必须逐字复制当前 question.text，不能使用改写后的题干片段')
                need(any(text(item.get('paragraph_phrase'), '原文片段') in p['text'] for p in unit['paragraphs']
                         if locked[field] is None or p['label']==locked[field]),
                     '同义改写的原文片段不存在')
                text(item.get('meaning_zh'), '同义关系')
        else:
            text(answer.get('question_translation_zh'), '题干译文')
            need(answer.get('question_type') in ('detail', 'inference', 'main_idea', 'attitude', 'vocabulary', 'purpose'),
                 '题型分类无效')
            options = array(answer.get('options_analysis'), 'options_analysis')
            exact([o.get('label') for o in options], [o['label'] for o in question['options']], '全部选项释义')
            for option in options:
                text(option.get('translation_zh'), '选项译文')
                text(option.get('reason_zh'), '选项分析')
                original=next(o['content'] for o in question['options'] if o['label']==option['label'])
                for phrase in array(option.get('key_phrases',[]),'key_phrases'):
                    need(text(phrase.get('text'),'选项词组').lower() in original.lower(),'选项词组必须出现在该选项中')
                    text(phrase.get('meaning_zh'),'词组释义')
                if option['label'] == locked[field]:
                    need(option.get('error_type') is None, '正确选项不能标记为错误')
                elif locked[field] is not None:
                    need(option.get('error_type') in ('not_supported','contradicted','overgeneralization',
                        'wrong_viewpoint','scope_mismatch','causal_reversal','paraphrase_distortion'), '错误选项必须提供有效的排除类型')
    for item in array(answer.get('distractors',[]),'distractors'):
        if unit['part']=='reading_b':
            need(item.get('paragraph_label') in [p['label'] for p in unit['paragraphs']], '易混段落必须属于原文')
        else:
            candidate=next((o for o in question['options'] if o['label']==item.get('option_label')),None)
            need(candidate is not None and item.get('word',candidate['content'])==candidate['content'], '易混选项字母和单词必须来自原题')
        text(item.get('reason_zh'),'排除理由')
    if locked[field] is None:
        answer['review_status'] = 'needs_review'
        answer.setdefault('explanation_zh', locked['reason_zh'])
    return answer


_MONTH_PATTERNS = {
    1: r'\b(?:january|jan\.?)\b',
    2: r'\b(?:february|feb\.?)\b',
    3: r'\b(?:march|mar\.?)\b',
    4: r'\b(?:april|apr\.?)\b',
    5: r'\bmay\b',
    6: r'\b(?:june|jun\.?)\b',
    7: r'\b(?:july|jul\.?)\b',
    8: r'\b(?:august|aug\.?)\b',
    9: r'\b(?:september|sept\.?|sep\.?)\b',
    10: r'\b(?:october|oct\.?)\b',
    11: r'\b(?:november|nov\.?)\b',
    12: r'\b(?:december|dec\.?)\b',
}
_ZH_SCALE = {
    '百': Decimal('100'),
    '千': Decimal('1000'),
    '万': Decimal('10000'),
    '十万': Decimal('100000'),
    '百万': Decimal('1000000'),
    '千万': Decimal('10000000'),
    '亿': Decimal('100000000'),
}
_EN_SCALE = {
    'hundred': Decimal('100'),
    'thousand': Decimal('1000'),
    'million': Decimal('1000000'),
    'billion': Decimal('1000000000'),
}


def _decimal_of(text_value):
    try:
        return Decimal(text_value).normalize()
    except InvalidOperation:
        return None


def _translation_numbers_preserved(source_text, translated):
    normalized_en = re.sub(r'(?<=\d),(?=\d{3}\b)', '', translated)
    output_digits = re.findall(r'\d+(?:\.\d+)?', normalized_en)
    output_values = {v for d in output_digits if (v := _decimal_of(d)) is not None}
    for num, unit in re.findall(r'(\d+(?:\.\d+)?)\s*(hundred|thousand|million|billion)\b', normalized_en, flags=re.I):
        val = _decimal_of(num)
        if val is not None:
            output_values.add((val * _EN_SCALE[unit.lower()]).normalize())

    for raw, suffix in re.findall(r'(\d+(?:\.\d+)?)\s*(千万|百万|十万|亿|万|千|百|月)?', source_text):
        if raw in output_digits:
            continue
        if suffix == '月' and raw.isdigit() and 1 <= int(raw) <= 12:
            if re.search(_MONTH_PATTERNS[int(raw)], normalized_en, flags=re.I):
                continue
        if suffix in _ZH_SCALE:
            val = _decimal_of(raw)
            if val is not None and (val * _ZH_SCALE[suffix]).normalize() in output_values:
                continue
        return False
    return True


def translated_units(result, source_sentences):
    items = array(result.get('units'), 'units')
    expected = [s['id'] for s in source_sentences]
    lookup = {s['id']: s for s in source_sentences}
    actual = []
    for index, item in enumerate(items):
        ids = item.get('source_sentence_ids')
        need(isinstance(ids, list) and bool(ids) and all(isinstance(i,str) and i in lookup for i in ids), '译句必须引用原句 ID')
        need(len({lookup[i]['paragraph_index'] for i in ids}) == 1, '不能跨自然段合译')
        translated = text(item.get('translation_en'), '英文译文')
        source_text = ' '.join(lookup[i]['text'] for i in ids)
        need(_translation_numbers_preserved(source_text, translated), '译文遗漏或改变了原文阿拉伯数字')
        item['unit_id'] = f'u{index+1}'
        item['paragraph_index'] = lookup[ids[0]]['paragraph_index']
        actual.extend(ids)
    need(actual == expected, '原句 ID 必须按顺序完整覆盖且只出现一次')
    return items


def essay(result, limits):
    sample = result.get('sample_essay')
    need(isinstance(sample, dict), '缺少参考范文')
    items = array(sample.get('paragraphs'), '范文段落')
    need(bool(items), '范文不能为空')
    ids = [p.get('paragraph_id') for p in items]
    need(all(isinstance(i, str) and i for i in ids) and len(ids) == len(set(ids)), '范文段落 ID 必须唯一')
    body = '\n\n'.join(text(p.get('text_en'), '范文正文') for p in items)
    count = word_count(body)
    need(limits['min'] is None or count >= limits['min'], f'正文仅 {count} 词，至少需要 {limits["min"]} 词')
    need(limits['max'] is None or count <= limits['max'], f'正文有 {count} 词，不能超过 {limits["max"]} 词')
    if limits['required_title_en']:
        need(sample.get('title_en') == limits['required_title_en'], '范文标题与题目指定标题不一致')
    if limits['required_opening_en']:
        need(body.startswith(limits['required_opening_en']), '范文没有保留指定开头')
    plan = result.get('writing_plan')
    need(isinstance(plan, dict), '缺少写作思路')
    text(plan.get('central_view_zh'), '核心观点')
    outline = array(plan.get('paragraph_outline'), '段落提纲')
    exact([p.get('paragraph_id') for p in outline], ids, '提纲段落')
    for p in outline:
        text(p.get('purpose_zh'), '段落作用')
        need(isinstance(p.get('key_points_zh'), list) and bool(p['key_points_zh']), '段落提纲必须包含要点')
    need(isinstance(result.get('task_analysis'), dict), '缺少审题分析')
    text(result['task_analysis'].get('prompt_translation_zh'), '题目译文')
    sample['word_count'] = count
    result['task_analysis']['word_limit'] = {k: limits[k] for k in ('min', 'max')}
    result['task_analysis'].update({k: limits[k] for k in ('required_title_en', 'required_opening_en')})
    return result


def sentence(result, source):
    items = array(result.get('sentence_analysis'), 'sentence_analysis')
    need(len(items) == 1 and items[0].get('sentence_id') == source['sentence_id'], '只解析当前指定句子')
    item = items[0]
    text(item.get('translation_zh'), '句子译文')
    text(item.get('main_clause_en'), '句子主干')
    if source.get('part')=='writing':
        text(item.get('writing_function_zh'),'句子的写作作用')
    if source.get('part')=='translation':
        notes=array(item.get('translation_notes'),'translation_notes')
        need(bool(notes),'逐句翻译解析必须说明中文信息如何表达')
        for note in notes:
            expression=text(note.get('source_expression_zh'),'原文表达')
            original=source.get('source_text','')
            without_hints=re.sub(r'[（(][A-Za-z0-9 ,.\-]+[)）]','',original)
            need(expression in original or expression in without_hints,'翻译要点的中文表达必须来自当前原句')
            need(text(note.get('translation_en'),'对应译法').lower() in source['sentence_en'].lower(),'对应译法必须来自当前参考译句')
            text(note.get('explanation_zh'),'译法说明')
    grammar = array(item.get('grammar_notes'), 'grammar_notes')
    need(bool(grammar), '逐句解析必须包含语法说明')
    for note in grammar:
        text(note.get('point_zh'), '语法点')
        text(note.get('explanation_zh'), '语法解释')
    for note in array(item.get('expression_notes',[]),'expression_notes'):
        expression = text(note.get('expression_en'),'英文表达')
        need(expression.lower() in source['sentence_en'].lower(),
             f'expression_notes.expression_en={expression!r} 必须逐字来自当前 sentence_en，不能使用改写或词条原形')
        text(note.get('meaning_zh'),'表达释义')
    vocabulary(item.get('vocabulary', []), source, required=False)
    return item


def vocabulary(values, source, required=True):
    values = array(values, 'vocabulary')
    need(not required or bool(values), '当前句子的词汇释义不能为空')
    for entry in values:
        text(entry.get('term_en'), '词条')
        surface = entry.get('surface_en', entry['term_en'])
        need(text(surface, '原句词形').lower() in source['sentence_en'].lower(), '重点词汇原句词形必须在当前英文句子中出现')
        text(entry.get('part_of_speech'), '词性')
        meanings = entry.get('meanings_zh')
        need(isinstance(meanings, list) and bool(meanings), '重点词汇必须包含释义')
        for meaning in meanings:
            text(meaning, '词义')
        text(entry.get('meaning_in_context_zh'), '本句含义')
        if 'usage_zh' in entry:
            text(entry['usage_zh'], '用法说明')
        for collocation in array(entry.get('collocations', []), 'collocations'):
            text(collocation.get('expression_en'), '词汇搭配')
            text(collocation.get('meaning_zh'), '搭配释义')
    return values
