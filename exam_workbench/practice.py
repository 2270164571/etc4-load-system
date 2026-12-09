"""Online practice attempts, timing logs, objective grading, and subjective self/AI evaluation."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import re
from uuid import uuid4

from .answer_materials import english_sentences, word_count, writing_limits
from .answer_provider import request_json
from .config import DATA_DIR, ensure_data_dirs, read_json, write_json

ALL_PARTS = ('writing', 'listening', 'reading_a', 'reading_b', 'reading_c', 'translation')
OBJECTIVE_PARTS = ('listening', 'reading_a', 'reading_b', 'reading_c')
SUBJECTIVE_PARTS = ('writing', 'translation')

RUBRICS = {
    'writing': {
        'max_score': 15,
        'cet_weight_score': 106.5,
        'dimensions': [
            {'key': 'relevance', 'name': '切题与内容完整性', 'max_score': 5, 'desc': '是否紧扣题目要求、覆盖全部要点并给出有效论证或描述'},
            {'key': 'coherence', 'name': '结构与连贯性', 'max_score': 5, 'desc': '段落层次是否清晰，逻辑衔接与过渡词使用是否自然'},
            {'key': 'language', 'name': '语言表达与准确性', 'max_score': 5, 'desc': '词汇丰富度、句式多样性及语法/拼写准确度'},
        ],
        'bands': [
            {'band': '14分档（13–15分）', 'summary': '切题，表达思想清楚，文字通顺、连贯，基本上无语言错误，仅有个别小错。'},
            {'band': '11分档（10–12分）', 'summary': '切题，表达思想清楚，文字连贯，但有少量语言错误。'},
            {'band': '8分档（7–9分）', 'summary': '基本切题，有些地方表达思想不够清楚，文字勉强连贯；语言错误相当多，其中有一些是严重错误。'},
            {'band': '5分档（4–6分）', 'summary': '基本切题，表达思想不清楚，连贯性差，有较多的严重语言错误。'},
            {'band': '2分档（1–3分）', 'summary': '条理不清，思路紊乱，语言支离破碎或大部分句子均有错误，且多数为严重错误。'},
        ],
    },
    'translation': {
        'max_score': 15,
        'cet_weight_score': 106.5,
        'dimensions': [
            {'key': 'accuracy', 'name': '忠实原意与信息完整', 'max_score': 5, 'desc': '是否准确传达中文原文全部语义，无漏译、错译或曲解'},
            {'key': 'fluency', 'name': '译文流畅与句式地道', 'max_score': 5, 'desc': '是否符合英文表达习惯，长短句处理、语态与连接是否自然'},
            {'key': 'vocabulary_grammar', 'name': '核心词组与语法准确', 'max_score': 5, 'desc': '关键专有名词/动词搭配是否准确，时态、单复数及拼写是否正确'},
        ],
        'bands': [
            {'band': '14分档（13–15分）', 'summary': '译文准确表达了原文的意思。用词贴切，行文流畅，基本上无语言错误，仅有个别小错。'},
            {'band': '11分档（10–12分）', 'summary': '译文基本表达了原文的意思。结构、用词有少量错误，但无严重影响理解的错误。'},
            {'band': '8分档（7–9分）', 'summary': '译文勉强表达了原文的意思。用词欠准确，语言错误相当多，其中有些是严重语言错误。'},
            {'band': '5分档（4–6分）', 'summary': '译文仅表达了一小部分原文的意思。用词不准确，有相当多的严重语言错误。'},
            {'band': '2分档（1–3分）', 'summary': '译文支离破碎。除个别词语或句子，绝大部分文字没有表达原文意思。'},
        ],
    },
}

QUESTION_RANGES = {
    'listening': list(range(1, 26)),
    'reading_a': list(range(26, 36)),
    'reading_b': list(range(36, 46)),
    'reading_c': list(range(46, 56)),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')


def _safe_id(value: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '_', str(value or '').strip())
    if not cleaned:
        raise ValueError('无效的标识符')
    return cleaned


def _question_weight(number: int) -> float:
    if 1 <= number <= 15:
        return 7.1
    if 16 <= number <= 25:
        return 14.2
    if 26 <= number <= 35:
        return 3.55
    if 36 <= number <= 45:
        return 7.1
    if 46 <= number <= 55:
        return 14.2
    return 0.0


def _score_band(part: str, score: float | None) -> str:
    if score is None:
        return ''
    if score >= 13:
        return RUBRICS[part]['bands'][0]['band']
    if score >= 10:
        return RUBRICS[part]['bands'][1]['band']
    if score >= 7:
        return RUBRICS[part]['bands'][2]['band']
    if score >= 4:
        return RUBRICS[part]['bands'][3]['band']
    return RUBRICS[part]['bands'][4]['band']


def _paragraphs(values) -> list[dict]:
    result = []
    for index, item in enumerate(values or []):
        if isinstance(item, dict):
            result.append({
                'index': index,
                'label': str(item.get('label') or ''),
                'text': str(item.get('content') or ''),
            })
        else:
            result.append({'index': index, 'label': '', 'text': str(item or '')})
    return result


class PracticeService:
    """Manages local practice attempts, objective auto-grading, and subjective self/AI evaluation."""

    def __init__(self, catalogue, answer_service, data_dir: Path | None = None):
        self.catalogue = catalogue
        self.answers = answer_service
        base = Path(data_dir) if data_dir is not None else DATA_DIR
        self.paths = ensure_data_dirs(base)
        self.root = self.paths['local_practice']

    def _exam_dir(self, exam_id: str) -> Path:
        return self.root / _safe_id(exam_id)

    def _attempt_path(self, exam_id: str, attempt_id: str) -> Path:
        return self._exam_dir(exam_id) / f'{_safe_id(attempt_id)}.json'

    def _list_items(self) -> list[dict]:
        if hasattr(self.catalogue, 'list'):
            return self.catalogue.list()
        if hasattr(self.catalogue, 'list_items'):
            return self.catalogue.list_items()
        return []

    def _get_row(self, exam_id: str) -> dict | None:
        if hasattr(self.catalogue, 'get'):
            return self.catalogue.get(exam_id)
        if hasattr(self.catalogue, 'get_row'):
            return self.catalogue.get_row(exam_id)
        return None

    def _exam_meta(self, exam_id: str) -> dict:
        item = next((x for x in self._list_items() if x.get('id') == exam_id), None)
        row = self._get_row(exam_id)
        if not item and not row:
            raise ValueError(f'未找到试卷：{exam_id}')
        data = (row or {}).get('_data') or {}
        if item:
            return {
                'id': item['id'],
                'title': item['title'],
                'level': item['level'],
                'year': item['year'],
                'month': item['month'],
                'set_number': item['set_number'],
                'audio': item.get('audio'),
                'omissions': item.get('omissions') or [],
            }
        return {
            'id': exam_id,
            'title': row.get('title') or exam_id,
            'level': row.get('level') or 'cet4',
            'year': row.get('year') or 0,
            'month': row.get('month') or 0,
            'set_number': row.get('set_number') or 1,
            'audio': None,
            'omissions': data.get('omissions') or [],
        }

    def _build_sections(self, exam_id: str, row: dict, meta: dict) -> dict:
        data = deepcopy((row or {}).get('_data') or {})
        writing = data.get('writing') or {}
        listening = data.get('listening') or {}
        reading = data.get('reading') or {}
        translation = data.get('translation') or {}

        writing_directions = str(writing.get('directions') or '')
        writing_figures = [
            {
                'url': f'/api/exams/{exam_id}/figures/{index}',
                'description': str(fig.get('description') or f'作文配图 {index + 1}'),
            }
            for index, fig in enumerate(writing.get('figures') or [])
        ]

        listening_groups = []
        listening_questions = []
        for sec_key in ('section_a', 'section_b', 'section_c'):
            sec = listening.get(sec_key) or {}
            if not sec:
                continue
            for group in sec.get('questions') or []:
                items = [
                    {
                        'number': int(item['number']),
                        'text': str(item.get('text') or ''),
                        'options': [
                            {'label': str(opt.get('label') or ''), 'content': str(opt.get('content') or '')}
                            for opt in (item.get('options') or [])
                        ],
                    }
                    for item in (group.get('items') or [])
                ]
                if items:
                    listening_groups.append({
                        'section': sec_key,
                        'title': str(sec.get('title') or ''),
                        'directions': str(sec.get('directions') or ''),
                        'intro': str(group.get('intro') or ''),
                        'items': items,
                    })
                    listening_questions.extend(items)

        sec_a = reading.get('section_a') or {}
        sec_a_paragraphs = _paragraphs(sec_a.get('paragraphs') or [])
        sec_a_word_bank = [
            {'label': str(opt.get('label') or ''), 'content': str(opt.get('content') or '')}
            for opt in (sec_a.get('word_bank') or [])
        ]
        sec_a_questions = []
        for num in sec_a.get('blanks') or []:
            marker = f'__{num}__'
            context = next((p['text'] for p in sec_a_paragraphs if marker in p['text']), '')
            sentence = next((s for s in english_sentences(context) if marker in s), context)
            sec_a_questions.append({
                'number': int(num),
                'text': sentence,
                'options': sec_a_word_bank,
            })

        sec_b = reading.get('section_b') or {}
        sec_b_paragraphs = _paragraphs(sec_b.get('paragraphs') or [])
        sec_b_labels = [p['label'] for p in sec_b_paragraphs if p.get('label')]
        sec_b_questions = [
            {
                'number': int(stmt['number']),
                'text': str(stmt.get('content') or ''),
                'options': [{'label': lbl, 'content': f'Paragraph {lbl}'} for lbl in sec_b_labels],
            }
            for stmt in (sec_b.get('statements') or [])
        ]

        sec_c = reading.get('section_c') or {}
        sec_c_passages = []
        for idx, passage in enumerate(sec_c.get('passages') or []):
            sec_c_passages.append({
                'id': f'reading_c-{idx}',
                'label': str(passage.get('label') or f'Passage {idx + 1}'),
                'intro': str(passage.get('intro') or ''),
                'title': str(passage.get('title') or ''),
                'paragraphs': _paragraphs(passage.get('paragraphs') or []),
                'questions': [
                    {
                        'number': int(q['number']),
                        'text': str(q.get('text') or ''),
                        'options': [
                            {'label': str(opt.get('label') or ''), 'content': str(opt.get('content') or '')}
                            for opt in (q.get('options') or [])
                        ],
                    }
                    for q in (passage.get('questions') or [])
                ],
            })

        return {
            'writing': {
                'part': 'writing',
                'title': '作文',
                'available': bool(writing_directions or writing_figures),
                'directions': writing_directions,
                'figures': writing_figures,
                'word_limit': writing_limits(writing_directions),
            },
            'listening': {
                'part': 'listening',
                'title': '听力',
                'available': bool(listening_questions or meta.get('audio')),
                'omitted_note': str(listening.get('omitted_note') or ''),
                'availability_notice': listening.get('availability_notice'),
                'audio': meta.get('audio'),
                'groups': listening_groups,
                'questions': listening_questions,
            },
            'reading_a': {
                'part': 'reading_a',
                'title': '选词填空',
                'available': bool(sec_a_questions),
                'directions': str(sec_a.get('directions') or ''),
                'paragraphs': sec_a_paragraphs,
                'word_bank': sec_a_word_bank,
                'questions': sec_a_questions,
            },
            'reading_b': {
                'part': 'reading_b',
                'title': '段落匹配',
                'available': bool(sec_b_questions),
                'directions': str(sec_b.get('directions') or ''),
                'passage_title': str(sec_b.get('passage_title') or ''),
                'paragraphs': sec_b_paragraphs,
                'labels': sec_b_labels,
                'questions': sec_b_questions,
            },
            'reading_c': {
                'part': 'reading_c',
                'title': '仔细阅读',
                'available': bool(sec_c_passages),
                'directions': str(sec_c.get('directions') or ''),
                'passages': sec_c_passages,
            },
            'translation': {
                'part': 'translation',
                'title': '翻译',
                'available': bool(translation.get('content')),
                'directions': str(translation.get('directions') or ''),
                'paragraphs': _paragraphs(translation.get('content') or []),
            },
        }

    def _extract_standard_answers(self, exam_id: str) -> dict:
        objective: dict[str, dict] = {}
        writing_ref = None
        translation_ref = None
        try:
            ws = self.answers.workspace(exam_id)
        except Exception:
            ws = None
        if not ws:
            return {'objective': objective, 'writing': writing_ref, 'translation': translation_ref}
        docs = ws.get('documents') or {}
        for unit in ws.get('units') or []:
            doc = docs.get(unit['id'])
            if not doc or not isinstance(doc.get('result'), dict):
                continue
            result = doc['result']
            part = unit.get('part')
            if part in ('reading_a', 'reading_b', 'reading_c'):
                raw_answers = list(result.get('answers') or [])
                for p in result.get('passages') or []:
                    if isinstance(p, dict):
                        raw_answers.extend(p.get('answers') or [])
                for item in raw_answers:
                    num = item.get('number')
                    if num is None:
                        continue
                    key_answer = item.get('option_label') or item.get('paragraph_label') or ''
                    if key_answer:
                        objective[str(num)] = {
                            'number': int(num),
                            'part': part,
                            'answer': str(key_answer).strip().upper(),
                            'word': item.get('word'),
                            'explanation_zh': item.get('context_reason_zh') or item.get('explanation_zh') or '',
                            'evidence': item.get('evidence') or [],
                            'question_translation_zh': item.get('question_translation_zh') or item.get('statement_translation_zh') or '',
                        }
            elif part == 'writing':
                writing_ref = {
                    'task_analysis': result.get('task_analysis'),
                    'writing_plan': result.get('writing_plan'),
                    'sample_essay': result.get('sample_essay'),
                }
            elif part == 'translation':
                translation_ref = {
                    'reference_translation': result.get('reference_translation') or [],
                    'sentence_analysis': result.get('sentence_analysis') or [],
                }
        return {'objective': objective, 'writing': writing_ref, 'translation': translation_ref}

    def _read_attempts(self, exam_id: str) -> list[dict]:
        folder = self._exam_dir(exam_id)
        if not folder.exists():
            return []
        attempts = []
        for path in folder.glob('*.json'):
            try:
                data = read_json(path)
                if isinstance(data, dict) and data.get('id'):
                    attempts.append(data)
            except Exception:
                continue
        attempts.sort(key=lambda x: str(x.get('updated_at') or x.get('started_at') or ''), reverse=True)
        return attempts

    def _load_attempt(self, exam_id: str, attempt_id: str) -> dict:
        path = self._attempt_path(exam_id, attempt_id)
        if not path.exists():
            raise ValueError('未找到该答题记录')
        return read_json(path)

    def _save_attempt(self, attempt: dict) -> dict:
        path = self._attempt_path(attempt['exam_id'], attempt['id'])
        write_json(path, attempt)
        return attempt

    def _grade_objective(self, exam_id: str, attempt: dict, sections: dict, std_answers: dict) -> dict:
        selected_parts = attempt.get('selected_parts') or list(ALL_PARTS)
        objective_answers = attempt.get('objective_answers') or {}
        std_obj = std_answers.get('objective') or {}

        question_parts: dict[int, str] = {}
        for part in ('listening', 'reading_a', 'reading_b'):
            if part in selected_parts:
                for q in sections.get(part, {}).get('questions') or []:
                    question_parts[int(q['number'])] = part
        if 'reading_c' in selected_parts:
            for passage in sections.get('reading_c', {}).get('passages') or []:
                for q in passage.get('questions') or []:
                    question_parts[int(q['number'])] = 'reading_c'

        # Fallback if a section exists in selected_parts without parsed items
        for part in OBJECTIVE_PARTS:
            if part in selected_parts and not any(v == part for v in question_parts.values()):
                for num in QUESTION_RANGES[part]:
                    question_parts[num] = part

        items = {}
        per_part: dict[str, dict] = {}
        for part in OBJECTIVE_PARTS:
            if part in selected_parts:
                per_part[part] = {
                    'total': 0,
                    'answered': 0,
                    'gradable': 0,
                    'ungraded': 0,
                    'correct': 0,
                    'wrong': 0,
                    'accuracy': None,
                    'estimated_score': 0.0,
                }

        total_questions = 0
        answered_count = 0
        gradable_count = 0
        ungraded_count = 0
        correct_count = 0
        wrong_count = 0
        estimated_score = 0.0

        for num in sorted(question_parts):
            part = question_parts[num]
            key = str(num)
            user_ans = str(objective_answers.get(key) or '').strip().upper()
            std = std_obj.get(key)
            correct_ans = str(std['answer']).strip().upper() if std and std.get('answer') else ''

            total_questions += 1
            per_part[part]['total'] += 1
            if user_ans:
                answered_count += 1
                per_part[part]['answered'] += 1

            if not correct_ans:
                ungraded_count += 1
                per_part[part]['ungraded'] += 1
                status = 'no_answer_key'
                is_correct = None
            else:
                gradable_count += 1
                per_part[part]['gradable'] += 1
                if not user_ans:
                    status = 'unanswered'
                    is_correct = False
                    wrong_count += 1
                    per_part[part]['wrong'] += 1
                elif user_ans == correct_ans:
                    status = 'correct'
                    is_correct = True
                    correct_count += 1
                    per_part[part]['correct'] += 1
                    pts = _question_weight(num)
                    estimated_score += pts
                    per_part[part]['estimated_score'] = round(per_part[part]['estimated_score'] + pts, 1)
                else:
                    status = 'wrong'
                    is_correct = False
                    wrong_count += 1
                    per_part[part]['wrong'] += 1

            items[key] = {
                'number': num,
                'part': part,
                'user_answer': user_ans,
                'correct_answer': correct_ans or None,
                'is_correct': is_correct,
                'status': status,
            }

        for part, bucket in per_part.items():
            if bucket['gradable'] > 0:
                bucket['accuracy'] = round(bucket['correct'] / bucket['gradable'], 4)
            else:
                bucket['estimated_score'] = None

        accuracy = round(correct_count / gradable_count, 4) if gradable_count > 0 else None
        return {
            'total_questions': total_questions,
            'answered_count': answered_count,
            'gradable_count': gradable_count,
            'ungraded_count': ungraded_count,
            'correct_count': correct_count,
            'wrong_count': wrong_count,
            'accuracy': accuracy,
            'estimated_score': round(estimated_score, 1) if gradable_count > 0 else None,
            'per_part': per_part,
            'items': items,
        }

    def workspace(self, exam_id: str) -> dict:
        meta = self._exam_meta(exam_id)
        row = self._get_row(exam_id)
        sections = self._build_sections(exam_id, row, meta)
        std_answers = self._extract_standard_answers(exam_id)
        attempts = self._read_attempts(exam_id)

        # Refresh objective_result if standard answers were generated after submission
        refreshed = []
        for att in attempts:
            if att.get('status') == 'submitted':
                att['objective_result'] = self._grade_objective(exam_id, att, sections, std_answers)
            refreshed.append(att)

        submitted = [a for a in refreshed if a.get('status') == 'submitted']
        accuracies = [
            a['objective_result']['accuracy']
            for a in submitted
            if (a.get('objective_result') or {}).get('accuracy') is not None
        ]
        in_progress = next((a for a in refreshed if a.get('status') == 'in_progress'), None)
        return {
            'exam': meta,
            'sections': sections,
            'standard_answers': std_answers,
            'rubrics': RUBRICS,
            'attempts': refreshed,
            'summary': {
                'total_attempts': len(refreshed),
                'submitted_count': len(submitted),
                'in_progress_id': in_progress['id'] if in_progress else None,
                'best_objective_accuracy': max(accuracies) if accuracies else None,
                'last_practiced_at': refreshed[0].get('updated_at') if refreshed else None,
            },
        }

    def summary_map(self) -> dict[str, dict]:
        result: dict[str, dict] = {}
        if not self.root.exists():
            return result
        for exam_dir in self.root.iterdir():
            if not exam_dir.is_dir():
                continue
            attempts = self._read_attempts(exam_dir.name)
            if not attempts:
                continue
            submitted = [a for a in attempts if a.get('status') == 'submitted']
            in_progress = next((a for a in attempts if a.get('status') == 'in_progress'), None)
            result[exam_dir.name] = {
                'total_attempts': len(attempts),
                'submitted_count': len(submitted),
                'in_progress_id': in_progress['id'] if in_progress else None,
                'last_practiced_at': attempts[0].get('updated_at') or attempts[0].get('started_at'),
            }
        return result

    def create_attempt(self, exam_id: str, *, mode: str, selected_parts: list[str], time_limit_seconds: int | None = None) -> dict:
        meta = self._exam_meta(exam_id)
        parts = [p for p in selected_parts if p in ALL_PARTS]
        if not parts:
            raise ValueError('请至少选择一个答题板块')
        now = _now_iso()
        attempt = {
            'id': f'att_{datetime.now().strftime("%Y%m%d_%H%M%S")}_{uuid4().hex[:6]}',
            'exam_id': exam_id,
            'exam_title': meta['title'],
            'mode': mode,
            'selected_parts': parts,
            'status': 'in_progress',
            'answer_revealed': False,
            'revealed_parts': [],
            'started_at': now,
            'updated_at': now,
            'submitted_at': None,
            'elapsed_seconds': 0,
            'time_limit_seconds': time_limit_seconds,
            'part_durations': {p: 0 for p in parts},
            'last_active_part': parts[0],
            'timeline_events': [
                {'at': now, 'event': 'started', 'part': parts[0], 'detail': f'开始{("全真模考" if mode == "mock" else "自由练习")}'}
            ],
            'objective_answers': {},
            'flagged_questions': [],
            'eliminated_options': {},
            'subjective_answers': {
                'writing': {'text': '', 'word_count': 0},
                'translation': {'text': '', 'word_count': 0},
            },
            'objective_result': None,
            'subjective_evaluations': {
                'writing': {'self_eval': None, 'ai_eval': None},
                'translation': {'self_eval': None, 'ai_eval': None},
            },
        }
        return self._save_attempt(attempt)

    def save_progress(self, exam_id: str, attempt_id: str, payload: dict) -> dict:
        attempt = self._load_attempt(exam_id, attempt_id)
        if attempt.get('status') == 'submitted':
            raise ValueError('该次作答已交卷，不能再修改答案')
        now = _now_iso()
        revealed_parts = list(attempt.get('revealed_parts') or [])
        if isinstance(payload.get('revealed_parts'), list):
            for p in payload['revealed_parts']:
                if p in ALL_PARTS and p not in revealed_parts:
                    revealed_parts.append(p)
        attempt['revealed_parts'] = revealed_parts
        if payload.get('answer_revealed') is True:
            attempt['answer_revealed'] = True
        locked_parts = set(ALL_PARTS) if attempt.get('answer_revealed') and not revealed_parts else set(revealed_parts)

        if 'objective_answers' in payload and isinstance(payload['objective_answers'], dict):
            current_obj = dict(attempt.get('objective_answers') or {})
            for k, v in payload['objective_answers'].items():
                num = int(k) if str(k).isdigit() else -1
                part_of_q = next((p for p, rng in QUESTION_RANGES.items() if num in rng), None)
                if part_of_q in locked_parts:
                    continue
                val = str(v or '').strip().upper()
                if val:
                    current_obj[str(k)] = val
                else:
                    current_obj.pop(str(k), None)
            # Remove keys for unlocked parts that were cleared
            for existing_k in list(current_obj.keys()):
                num = int(existing_k) if existing_k.isdigit() else -1
                part_of_q = next((p for p, rng in QUESTION_RANGES.items() if num in rng), None)
                if part_of_q not in locked_parts and existing_k not in payload['objective_answers']:
                    current_obj.pop(existing_k, None)
            attempt['objective_answers'] = current_obj

        if 'eliminated_options' in payload and isinstance(payload['eliminated_options'], dict):
            current_elim = dict(attempt.get('eliminated_options') or {})
            for k, v in payload['eliminated_options'].items():
                num = int(k) if str(k).isdigit() else -1
                part_of_q = next((p for p, rng in QUESTION_RANGES.items() if num in rng), None)
                if part_of_q in locked_parts:
                    continue
                if isinstance(v, list) and v:
                    current_elim[str(k)] = [str(opt) for opt in v]
                else:
                    current_elim.pop(str(k), None)
            attempt['eliminated_options'] = current_elim

        if 'subjective_answers' in payload and isinstance(payload['subjective_answers'], dict):
            sub = attempt.setdefault('subjective_answers', {})
            for part in SUBJECTIVE_PARTS:
                if part in locked_parts:
                    continue
                if part in payload['subjective_answers'] and isinstance(payload['subjective_answers'][part], dict):
                    text = str(payload['subjective_answers'][part].get('text') or '')
                    sub[part] = {'text': text, 'word_count': word_count(text)}

        if 'flagged_questions' in payload and isinstance(payload['flagged_questions'], list):
            attempt['flagged_questions'] = [str(x) for x in payload['flagged_questions']]
        if 'elapsed_seconds' in payload and payload['elapsed_seconds'] is not None:
            attempt['elapsed_seconds'] = max(0, int(payload['elapsed_seconds']))
        if 'part_durations' in payload and isinstance(payload['part_durations'], dict):
            attempt['part_durations'] = {
                str(k): max(0, int(v))
                for k, v in payload['part_durations'].items()
                if k in ALL_PARTS
            }
        if payload.get('last_active_part') in ALL_PARTS:
            attempt['last_active_part'] = payload['last_active_part']
        if isinstance(payload.get('timeline_events'), list):
            attempt['timeline_events'] = payload['timeline_events'][-100:]
        attempt['updated_at'] = now
        return self._save_attempt(attempt)

    def submit_attempt(self, exam_id: str, attempt_id: str, payload: dict | None = None) -> dict:
        if payload:
            attempt = self.save_progress(exam_id, attempt_id, payload)
        else:
            attempt = self._load_attempt(exam_id, attempt_id)
        if attempt.get('status') == 'submitted':
            return attempt

        meta = self._exam_meta(exam_id)
        row = self._get_row(exam_id)
        sections = self._build_sections(exam_id, row, meta)
        std_answers = self._extract_standard_answers(exam_id)

        now = _now_iso()
        attempt['status'] = 'submitted'
        attempt['submitted_at'] = now
        attempt['updated_at'] = now
        events = attempt.setdefault('timeline_events', [])
        events.append({'at': now, 'event': 'submitted', 'detail': f'交卷完成，用时 {attempt.get("elapsed_seconds", 0)} 秒'})
        attempt['timeline_events'] = events[-100:]
        attempt['objective_result'] = self._grade_objective(exam_id, attempt, sections, std_answers)
        return self._save_attempt(attempt)

    def save_self_eval(self, exam_id: str, attempt_id: str, *, part: str, score: float | None, criteria_checks: dict[str, bool], notes: str) -> dict:
        if part not in SUBJECTIVE_PARTS:
            raise ValueError('仅支持作文或翻译的自评')
        attempt = self._load_attempt(exam_id, attempt_id)
        if score is not None and (score < 0 or score > 15):
            raise ValueError('评分须在 0 到 15 分之间')
        now = _now_iso()
        evals = attempt.setdefault('subjective_evaluations', {})
        part_eval = evals.setdefault(part, {'self_eval': None, 'ai_eval': None})
        part_eval['self_eval'] = {
            'score': round(float(score), 1) if score is not None else None,
            'max_score': 15,
            'band': _score_band(part, score),
            'criteria_checks': {str(k): bool(v) for k, v in (criteria_checks or {}).items()},
            'notes': str(notes or '').strip(),
            'updated_at': now,
        }
        attempt['updated_at'] = now
        events = attempt.setdefault('timeline_events', [])
        events.append({'at': now, 'event': 'self_eval', 'part': part, 'detail': f'保存{("作文" if part == "writing" else "翻译")}自评'})
        attempt['timeline_events'] = events[-100:]
        return self._save_attempt(attempt)

    def ai_eval(self, exam_id: str, attempt_id: str, *, part: str) -> dict:
        if part not in SUBJECTIVE_PARTS:
            raise ValueError('仅支持作文或翻译的 AI 批改')
        attempt = self._load_attempt(exam_id, attempt_id)
        user_text = str(((attempt.get('subjective_answers') or {}).get(part) or {}).get('text') or '').strip()
        if not user_text:
            raise ValueError('请先填写作答内容再进行 AI 批改')

        meta = self._exam_meta(exam_id)
        row = self._get_row(exam_id)
        sections = self._build_sections(exam_id, row, meta)
        std_answers = self._extract_standard_answers(exam_id)
        settings = self.answers.settings(public=False)

        rubric = RUBRICS[part]
        if part == 'writing':
            sec = sections['writing']
            prompt_payload = {
                'task_type': 'CET Writing Grading (0-15 scale)',
                'exam_title': meta['title'],
                'directions': sec['directions'],
                'word_limit': sec['word_limit'],
                'reference': std_answers.get('writing'),
                'student_answer': user_text,
                'student_word_count': word_count(user_text),
                'rubric_dimensions': rubric['dimensions'],
                'rubric_bands': rubric['bands'],
            }
        else:
            sec = sections['translation']
            source_text = '\n'.join(p['text'] for p in sec['paragraphs'])
            prompt_payload = {
                'task_type': 'CET Translation Grading (0-15 scale)',
                'exam_title': meta['title'],
                'directions': sec['directions'],
                'source_chinese': source_text,
                'reference': std_answers.get('translation'),
                'student_answer': user_text,
                'student_word_count': word_count(user_text),
                'rubric_dimensions': rubric['dimensions'],
                'rubric_bands': rubric['bands'],
            }

        system_prompt = (
            '你是大学英语四六级（CET-4/6）资深阅卷老师。请严格依据提供的评分标准（15分制）对考生作答进行客观、细致的批改，'
            '并只返回一个合法的 JSON 对象，不要输出任何额外解释或 Markdown 代码块。JSON 字段要求如下：\n'
            '{\n'
            '  "score": 数字(0-15, 允许0.5分),\n'
            '  "band": "所属分档名称",\n'
            '  "summary_zh": "总体评价（2-3句中文）",\n'
            '  "dimension_scores": [{"name": "维度名", "score": 数字(0-5), "max_score": 5, "comment_zh": "中文点评"}],\n'
            '  "strengths": ["亮点1", "亮点2"],\n'
            '  "improvements": ["改进建议1", "改进建议2"],\n'
            '  "grammar_issues": [{"original": "原句或片段", "suggestion": "修改建议", "reason_zh": "原因说明"}],\n'
            '  "polished_version": "基于考生原稿润色提升后的完整英文版本"\n'
            '}'
        )
        messages = [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': f'请批改以下作答：\n{prompt_payload}'},
        ]
        raw = request_json(settings, messages, reasoning=False)
        try:
            score = round(min(15.0, max(0.0, float(raw.get('score', 0)))), 1)
        except (TypeError, ValueError):
            score = 0.0

        now = _now_iso()
        ai_result = {
            'score': score,
            'max_score': 15,
            'band': str(raw.get('band') or _score_band(part, score)),
            'summary_zh': str(raw.get('summary_zh') or '').strip(),
            'dimension_scores': [
                {
                    'name': str(d.get('name') or ''),
                    'score': float(d.get('score') or 0),
                    'max_score': float(d.get('max_score') or 5),
                    'comment_zh': str(d.get('comment_zh') or ''),
                }
                for d in (raw.get('dimension_scores') or [])
                if isinstance(d, dict)
            ],
            'strengths': [str(s) for s in (raw.get('strengths') or []) if str(s).strip()],
            'improvements': [str(s) for s in (raw.get('improvements') or []) if str(s).strip()],
            'grammar_issues': [
                {
                    'original': str(g.get('original') or ''),
                    'suggestion': str(g.get('suggestion') or ''),
                    'reason_zh': str(g.get('reason_zh') or ''),
                }
                for g in (raw.get('grammar_issues') or [])
                if isinstance(g, dict)
            ],
            'polished_version': str(raw.get('polished_version') or '').strip(),
            'model': settings.get('model') or '',
            'evaluated_at': now,
        }

        evals = attempt.setdefault('subjective_evaluations', {})
        part_eval = evals.setdefault(part, {'self_eval': None, 'ai_eval': None})
        part_eval['ai_eval'] = ai_result
        attempt['updated_at'] = now
        events = attempt.setdefault('timeline_events', [])
        events.append({'at': now, 'event': 'ai_eval', 'part': part, 'detail': f'AI 批改{("作文" if part == "writing" else "翻译")}得分 {score}/15'})
        attempt['timeline_events'] = events[-100:]
        return self._save_attempt(attempt)

    def delete_attempt(self, exam_id: str, attempt_id: str) -> dict:
        path = self._attempt_path(exam_id, attempt_id)
        if not path.exists():
            raise ValueError('未找到该答题记录')
        path.unlink()
        return {'deleted': True, 'attempt_id': attempt_id}
