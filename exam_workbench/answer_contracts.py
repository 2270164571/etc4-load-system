"""Small, stage-specific output contracts grounded in the supplied source."""
from .answer_materials import english_sentences
import re

TEXT = {'type': 'string', 'minLength': 1}
STRING = {'type': 'string'}
ERROR_TYPES = ['not_supported', 'contradicted', 'overgeneralization', 'wrong_viewpoint',
               'scope_mismatch', 'causal_reversal', 'paraphrase_distortion']


def obj(properties, optional=()):
    return {'type': 'object', 'properties': properties,
            'required': [key for key in properties if key not in optional], 'additionalProperties': False}


def array(items, count=None, minimum=0, maximum=None):
    value = {'type': 'array', 'items': items, 'minItems': count if count is not None else minimum}
    if count is not None or maximum is not None:
        value['maxItems'] = count if count is not None else maximum
    return value


def labels(values, nullable=False):
    return {'enum': list(values) + ([None] if nullable else [])}


def sentence_phrases(sentence):
    tokens = list(re.finditer(r"[A-Za-z0-9]+(?:[-’'][A-Za-z0-9]+)*", sentence))
    return list(dict.fromkeys([sentence] + [sentence[tokens[start].start():tokens[end].end()]
        for start in range(len(tokens)) for end in range(start, min(start + 5, len(tokens)))]))


def source_evidence(paragraphs):
    variants = []
    for paragraph in paragraphs:
        quotes = list(dict.fromkeys(english_sentences(paragraph['text']) + [paragraph['text']]))
        quotes = [quote for quote in quotes if quote and quote in paragraph['text']]
        if quotes:
            variants.append(obj({'paragraph_index': {'const': paragraph['index']},
                                 'quote': labels(quotes), 'translation_zh': TEXT}))
    return array({'anyOf': variants} if variants else obj({'paragraph_index': {'type': 'integer'},
                        'quote': TEXT, 'translation_zh': TEXT}), maximum=2)


def output_contract(name, payload):
    if name.endswith('_solve') or name == 'review':
        part = payload['part']
        if part == 'reading_a':
            return obj({'answers': array(obj({'number': labels(q['number'] for q in payload['questions']),
                'reason_zh': TEXT, 'word': labels((word['content'] for word in payload['word_bank']), True),
                'evidence': array(obj({}), count=0)}), count=len(payload['questions']))})
        field = 'paragraph_label' if part == 'reading_b' else 'option_label'
        choices = ([p['label'] for p in payload['paragraphs']] if part == 'reading_b' else
                   [o['label'] for o in (payload['word_bank'] or payload['questions'][0]['options'])])
        evidence = array(obj({}), count=0) if part == 'reading_a' else source_evidence(payload['paragraphs'])
        return obj({'answers': array(obj({'number': labels(q['number'] for q in payload['questions']),
                     field: labels(choices, True), 'reason_zh': TEXT, 'evidence': evidence}),
                     count=len(payload['questions']))})
    if name == 'material':
        return obj({'paragraph_analysis': array(obj({
            'paragraph_index': labels(p['index'] for p in payload['batch_paragraphs']),
            'label': labels(p['label'] for p in payload['batch_paragraphs']),
            'translation_zh': TEXT, 'summary_zh': TEXT}), count=len(payload['batch_paragraphs'])),
            'passage_summary_zh': TEXT})
    if name == 'word_bank':
        return obj({'word_bank_analysis': array(obj({'label': labels(o['label'] for o in payload['word_bank']),
            'word': labels(o['content'] for o in payload['word_bank']), 'form': TEXT,
            'part_of_speech': TEXT, 'meaning_in_context_zh': TEXT}),
            count=len(payload['word_bank']))})
    if name.endswith('_explain'):
        locked, question = payload['locked_answer'], payload['question']
        part = payload['part']
        field = 'paragraph_label' if part == 'reading_b' else 'option_label'
        fields = {'number': {'const': question['number']}, field: {'const': locked[field]}}
        if part == 'reading_a':
            fields['explanation_zh'] = TEXT
            if locked[field] is not None:
                word = next(o['content'] for o in question['options'] if o['label'] == locked[field])
                fields.update(word={'const': word}, meaning_in_context_zh=TEXT,
                    grammar=obj({'required_part_of_speech': TEXT, 'required_form': TEXT, 'reason_zh': TEXT}),
                    context_reason_zh=TEXT,
                    distractors=array(obj({'option_label': labels(o['label'] for o in question['options']),
                                          'word': labels(o['content'] for o in question['options']), 'reason_zh': TEXT}), maximum=2))
        else:
            paragraphs = payload['paragraphs']
            if part == 'reading_b' and locked[field] is not None:
                paragraphs = [p for p in paragraphs if p['label'] == locked[field]]
            fields.update(evidence=source_evidence(paragraphs), explanation_zh=TEXT)
            if part == 'reading_b':
                paraphrases = array(obj({'statement_phrase': labels(sentence_phrases(question['text'])),
                    'paragraph_phrase': labels(dict.fromkeys(phrase for paragraph in paragraphs
                                                            for phrase in sentence_phrases(paragraph['text']))),
                    'meaning_zh': TEXT}), maximum=3) if locked[field] is not None else array(obj({}), count=0)
                fields.update(statement_translation_zh=TEXT,
                    paraphrase_matches=paraphrases,
                    distractors=array(obj({'paragraph_label': labels(p['label'] for p in payload['paragraphs']),
                                          'reason_zh': TEXT}), maximum=2))
            else:
                variants = [obj({'label': {'const': option['label']}, 'translation_zh': TEXT,
                    'key_phrases': array(obj({'text': labels(sentence_phrases(option['content'])), 'meaning_zh': TEXT}), maximum=3),
                    'reason_zh': TEXT, 'error_type': {'const': None} if option['label'] == locked[field] else
                        labels(ERROR_TYPES, locked[field] is None)}) for option in question['options']]
                fields.update(question_translation_zh=TEXT,
                    question_type=labels(['detail', 'inference', 'main_idea', 'attitude', 'vocabulary', 'purpose']),
                    options_analysis=array({'anyOf': variants}, count=len(question['options'])))
        return obj({'answer': obj(fields)})
    if name == 'translation':
        return obj({'units': array(obj({'source_sentence_ids': array(labels(s['id'] for s in payload['source_sentences']), minimum=1),
                                       'translation_en': TEXT}), minimum=1)})
    if name in ('writing', 'writing_guide'):
        schema = obj({'task_analysis': obj({'genre': TEXT, 'prompt_translation_zh': TEXT, 'required_points_zh': array(TEXT, minimum=1)}),
            'writing_plan': obj({'central_view_zh': TEXT, 'paragraph_outline': array(obj({'paragraph_id': TEXT,
                     'purpose_zh': TEXT, 'key_points_zh': array(TEXT, minimum=1)}), minimum=1)}),
            'sample_essay': obj({'title_en': {'type': ['string', 'null']},
                                'paragraphs': array(obj({'paragraph_id': TEXT, 'text_en': TEXT}), minimum=1)})})
        if name == 'writing_guide':
            del schema['properties']['sample_essay']
            schema['required'].remove('sample_essay')
            outline = schema['properties']['writing_plan']['properties']['paragraph_outline']
            outline['items']['properties']['paragraph_id'] = labels(p['paragraph_id'] for p in payload['sample_essay']['paragraphs'])
            outline['minItems'] = outline['maxItems'] = len(payload['sample_essay']['paragraphs'])
        return schema
    if name == 'vocabulary':
        return obj({'vocabulary': vocabulary_contract(payload)})
    if name == 'sentence':
        translation = payload['part'] == 'translation'
        original_phrases = labels(sentence_phrases(payload['sentence_en']))
        fields = {'sentence_id': {'const': payload['sentence_id']},
            'translation_zh': TEXT, 'main_clause_en': TEXT, 'writing_function_zh': STRING if translation else TEXT,
            'grammar_notes': array(obj({'point_zh': TEXT, 'explanation_zh': TEXT}), minimum=1, maximum=3),
            'translation_notes': array(obj({'source_expression_zh': TEXT, 'translation_en': TEXT, 'explanation_zh': TEXT}),
                                       minimum=1 if translation else 0, maximum=3),
            'expression_notes': array(obj({'expression_en': original_phrases, 'meaning_zh': TEXT, 'usage_zh': TEXT}), maximum=3),
            'alternative_expressions': array(obj({'source_expression_zh': STRING, 'expression_en': TEXT, 'note_zh': TEXT}), maximum=2),
            'vocabulary': vocabulary_contract(payload)}
        if payload.get('analysis_only'):
            del fields['vocabulary']
        return obj({'sentence_analysis': array(obj(fields), count=1)})
    raise ValueError('未知答案生成阶段')


def vocabulary_contract(payload):
    return array(obj({'term_en': TEXT, 'surface_en': labels(sentence_phrases(payload['sentence_en'])),
        'part_of_speech': TEXT, 'meanings_zh': array(TEXT, minimum=1), 'meaning_in_context_zh': TEXT,
        'usage_zh': TEXT, 'collocations': array(obj({'expression_en': TEXT, 'meaning_zh': TEXT}), maximum=2)}),
        minimum=1, maximum=3)
