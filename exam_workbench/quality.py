"""Field-level checks; failures in unselected sections do not block exports."""
from .schemas import PART_LABELS


def part_quality(data):
    result = {}
    reading = data.get('reading') or {}
    for key,label in PART_LABELS.items():
        part = reading.get('section_'+key[-1]) if key.startswith('reading_') else data.get(key)
        issues = []
        available = bool(part)
        if not part:
            result[key] = {'available':False, 'issues':['原文未提供或尚未提取'], 'label':label}
            continue
        if key == 'writing' and not part.get('directions','').strip():
            issues.append('作文要求为空')
        elif key == 'translation' and not any(str(x).strip() for x in part.get('content', [])):
            issues.append('翻译正文为空')
        elif key == 'listening':
            questions = [q for section in ('section_a','section_b','section_c')
                         for group in (part.get(section) or {}).get('questions', []) for q in group.get('items', [])]
            if not questions:
                available = False
                issues.append(part.get('omitted_note') or '听力题目未提取')
            elif len(questions)!=25 or set(str(q['number']) for q in questions) != set(map(str,range(1,26))):
                issues.append('听力 1–25 题不完整')
            for q in questions:
                if not abcd(q):
                    issues.append(f"第 {q['number']} 题选项不完整或重复")
        elif key == 'reading_a':
            if not part.get('paragraphs'):
                issues.append('填空正文为空')
            if set(part.get('blanks', [])) != set(range(26,36)):
                issues.append('26–35 填空编号不完整')
            if sorted(w.get('label','') for w in part.get('word_bank',[])) != list('ABCDEFGHIJKLMNO'):
                issues.append('A–O 词库不完整或重复')
        elif key == 'reading_b':
            if not part.get('paragraphs'):
                issues.append('匹配文章为空')
            labels=[p.get('label','') for p in part.get('paragraphs',[])]
            if not labels or sorted(labels)!=list('ABCDEFGHIJKLMNOPQRSTUVWXYZ'[:len(labels)]) or any(not p.get('content','').strip() for p in part.get('paragraphs',[])):
                issues.append('文章段落标签不连续或正文为空')
            if len(part.get('statements',[]))!=10 or set(str(x['number']) for x in part.get('statements',[])) != set(map(str,range(36,46))):
                issues.append('36–45 匹配题不完整')
        elif key == 'reading_c':
            passages = part.get('passages', [])
            if len(passages) != 2 or any(not p.get('paragraphs') for p in passages):
                issues.append('两篇阅读正文未完整提取')
            questions = [q for p in passages for q in p.get('questions',[])]
            if len(questions)!=10 or set(str(q['number']) for q in questions) != set(map(str,range(46,56))):
                issues.append('46–55 阅读题不完整')
            for q in questions:
                if not q.get('text','').strip() or not abcd(q):
                    issues.append(f"第 {q['number']} 题题干或选项异常")
        result[key] = {'available':available, 'issues':issues, 'label':label}
    return result


def abcd(question):
    return sorted(o.get('label','') for o in question.get('options',[]) if o.get('content','').strip()) == list('ABCD')
