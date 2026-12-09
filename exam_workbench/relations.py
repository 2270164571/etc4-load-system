"""Original availability, evidence-backed links and immutable export completion."""
from copy import deepcopy
from hashlib import sha256
import json
import re
from pathlib import Path
from .config import RUNTIME_DIR, read_json, write_json
from .schemas import PART_LABELS

RANGES = {'listening': [1, 25], 'reading_a': [26, 35],
          'reading_b': [36, 45], 'reading_c': [46, 55]}
HEADERS = {'listening': ('Part II', 'Listening Comprehension', '(25 minutes)'),
           'reading': ('Part III', 'Reading Comprehension', '(40 minutes)')}


def part_data(data, part):
    if part.startswith('reading_'):
        return ((data or {}).get('reading') or {}).get('section_' + part[-1])
    return (data or {}).get(part)


def set_part(data, part, value):
    if part.startswith('reading_'):
        if not data.get('reading'):
            prefix, title, time = HEADERS['reading']
            data['reading'] = {'part_prefix': prefix, 'part_title': title, 'time_info': time}
        data['reading']['section_' + part[-1]] = value
    else:
        data[part] = value


def fingerprint(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(',', ':')).encode('utf-8')).hexdigest()


def references(note):
    text = re.sub(r'\s+', '', note or '')
    if re.search(r'前[两2]套|第一套或第二套|只考两套|仅考两套', text):
        # A specific "与第二套" takes precedence over the number of test versions.
        specific = re.search(r'(?:与|同)(?:第)?([一二12])套', text)
        if specific and not re.search(r'第一套或第二套|前[两2]套', text):
            return [int(specific[1]) if specific[1].isdigit() else {'一': 1, '二': 2}[specific[1]]]
        return [1, 2]
    match = re.search(r'(?:与|同)(?:第)?([一二三123])套', text)
    return [int(match[1]) if match[1].isdigit() else {'一': 1, '二': 2, '三': 3}[match[1]]] if match else []


def build_relations(items, evidence=None):
    """No similarity-based assertions. Incomplete notes stay unresolved."""
    evidence = evidence or {}
    descriptors = {}
    for key, row in items.items():
        data = row['_data'] or {}
        extraction = data.get('extraction') or {}
        specs = {}
        note = (data.get('listening') or {}).get('omitted_note')
        if note:
            specs['listening'] = {'quote': note, 'state': 'omitted', 'sets': references(note)}
        for name, number in (extraction.get('shared_parts') or {}).items():
            for part in (['reading_a', 'reading_b', 'reading_c'] if name == 'reading' else [name]):
                specs[part] = {'quote': '；'.join(extraction.get('notes') or []),
                               'state': 'omitted', 'sets': [number],
                               'exact': part != 'listening', 'historically_filled': True}
        for name, shared in (extraction.get('shared_reading_sections') or {}).items():
            part = 'reading_' + name[-1]
            specs[part] = {'quote': shared['source_notice'], 'state': 'omitted',
                           'source_ids': [shared['source_id']], 'exact': True,
                           'historically_filled': True}
        if evidence.get(key, {}).get('managed'):
            specs = {}
        for spec in evidence.get(key, {}).get('parts', []):
            specs[spec['part']] = {**spec, 'historically_filled':
                                  specs.get(spec['part'], {}).get('historically_filled', False)}
        for part, spec in specs.items():
            if part not in RANGES:
                continue
            quote = spec.get('quote', '')
            order = 'different' if re.search(r'顺序.*(?:不同|不一样|不一)', quote) else spec.get('option_order', 'unknown')
            exact = bool(spec.get('exact')) and order != 'different'
            source_ids = spec.get('source_ids') or [
                f"{row['level']}-{row['year']}-{row['month']:02d}-{n}"
                for n in spec.get('sets', references(quote)) if n != row['set_number']]
            label = f"{PART_LABELS[part]} {RANGES[part][0]}–{RANGES[part][1]} 题"
            descriptor = {'id': f'{key}:{part}', 'exam_id': key, 'part': part,
                          'question_range': RANGES[part], 'scope': 'complete_section',
                          'state': spec.get('state', 'omitted'), 'label': label,
                          'evidence': {'quote': quote, 'page': spec.get('page'),
                                       'source_pdf': row.get('source_pdf', ''),
                                       'source_sha256': spec.get('source_sha256'),
                                       'method': spec.get('method', 'extraction_metadata')},
                          'option_order': 'same' if exact else order,
                          'verification': 'confirmed' if exact else 'declared' if source_ids else 'unresolved',
                          'historically_filled': spec.get('historically_filled', False),
                          'target_hash': fingerprint(data), 'candidates': [],
                          '_source_ids': source_ids, '_exact': exact}
            descriptors[(key, part)] = descriptor

    def candidates(key, part, visited):
        if key in visited or key not in items:
            return []
        row = items[key]
        linked = descriptors.get((key, part))
        if linked:
            result = []
            for source_id in linked['_source_ids']:
                for candidate in candidates(source_id, part, visited + [key]):
                    result.append({**candidate, 'kind': 'exact' if linked['_exact'] and candidate['kind'] == 'exact' else 'practice',
                                   'via': [key] + candidate['via']})
            return result
        quality = row['parts'].get(part) or {}
        if not quality.get('available') or quality.get('issues'):
            return []
        return [{'source_id': key, 'source_title': row['title'], 'part': part,
                 'question_range': RANGES[part], 'source_hash': fingerprint(part_data(row['_data'], part)),
                 'kind': 'exact', 'via': [key]}]

    for (key, part), descriptor in descriptors.items():
        seen = set()
        for candidate in candidates(key, part, []):
            source = items[candidate['source_id']]
            target = items[key]
            if any(source[field] != target[field] for field in ('level', 'year', 'month')):
                continue
            if candidate['source_id'] in seen:
                continue
            seen.add(candidate['source_id'])
            candidate['chain_evidence'] = [
                {'exam_id': node, 'target_hash': descriptors[(node, part)]['target_hash'],
                 'evidence': deepcopy(descriptors[(node, part)]['evidence'])}
                for node in candidate['via'][:-1]]
            descriptor['candidates'].append(candidate)
    for descriptor in descriptors.values():
        descriptor.pop('_source_ids')
        descriptor.pop('_exact')
    return descriptors


def attach_relations(items, runtime_dir: Path | None = None):
    evidence = {}
    for key, row in items.items():
        if row.get('_omission_specs'):
            evidence[key] = {'parts': row['_omission_specs'], 'managed': True}
    relations = build_relations(items, evidence)
    for key, row in items.items():
        row['omissions'] = [value for (exam, _), value in relations.items() if exam == key]
        for omission in row['omissions']:
            if omission['part'] in row['parts']:
                row['parts'][omission['part']]['original_state'] = omission['state']
    manifest = {'version': 1, 'relations': list(relations.values())}
    path = (runtime_dir or RUNTIME_DIR) / 'relations.json'
    if not path.exists() or read_json(path) != manifest:
        write_json(path, manifest)


def choices_for(request, items):
    selected = {}
    checked_pdfs = {}
    if request.completion_mode == 'original' and request.completion_choices:
        raise ValueError('保持原始范围时不能提交补全来源')
    for choice in request.completion_choices:
        key = (choice.exam_id, choice.part)
        if choice.exam_id not in request.exam_ids or choice.part not in request.parts:
            raise ValueError('补全来源必须属于本次选中的试卷和板块')
        if key in selected:
            raise ValueError('同一试卷板块不能选择多个补全来源')
        row = items.get(choice.exam_id)
        omission = next((o for o in (row or {}).get('omissions', []) if o['part'] == choice.part), None)
        candidate = next((c for c in (omission or {}).get('candidates', []) if c['source_id'] == choice.source_id), None)
        if not candidate:
            raise ValueError('该来源没有有效的题目关联，或来源内容不完整；请刷新目录')
        if candidate['kind'] == 'practice' and not choice.accept_practice:
            raise ValueError('选项顺序或原卷关联未确认，请明确选择允许作为练习补充')
        if choice.source_hash != candidate['source_hash']:
            raise ValueError('补全来源版本已变化，请刷新目录并重新选择来源')
        source = items[choice.source_id]
        current_source = source.get('_data') or {}
        current_target = row.get('_data') or {}
        if fingerprint(part_data(current_source, choice.part)) != candidate['source_hash'] or fingerprint(current_target) != omission['target_hash']:
            raise ValueError('试卷数据已更新，请刷新目录并重新核对补全来源')
        for node in candidate['chain_evidence']:
            node_row = items[node['exam_id']]
            if fingerprint(node_row.get('_data') or {}) != node['target_hash']:
                raise ValueError('中间关联试卷已更新，请刷新目录并重新选择来源')
            evidence = node['evidence']
            if evidence.get('source_sha256') and evidence.get('source_pdf'):
                from .config import ROOT
                path = Path(evidence['source_pdf'])
                path = path if path.is_absolute() else ROOT / path
                if path.is_file():
                    if path not in checked_pdfs:
                        checked_pdfs[path] = sha256(path.read_bytes()).hexdigest()
                    if checked_pdfs[path] != evidence['source_sha256']:
                        raise ValueError('原始 PDF 已变化，省略说明需要重新核对，不能继续采用旧关联')
        selected[key] = (omission, candidate)
    return selected


def resolve_content(row, parts, choices, items):
    """Resolve a deep copy; even historically copied parts are omitted by default."""
    from .content import select_content
    data = deepcopy(row['_data'] or {})
    provenance = []
    for omission in row.get('omissions', []):
        part = omission['part']
        if part not in parts:
            continue
        chosen = choices.get((row['id'], part))
        original = '原卷省略' if omission['state'] == 'omitted' else '源文件未提供'
        if chosen:
            _, candidate = chosen
            value = deepcopy(part_data(items[candidate['source_id']]['_data'], part))
            kind = candidate['kind']
            notice = f"已补全：{omission['label']}（来源于「{candidate['source_title']}」，本套试题该部分与该卷题目完全一致）。"
            # The source's omission notice must not suggest that the adopted body is empty.
            value.pop('omitted_note', None)
            record = {**deepcopy(omission), 'status': kind, 'adopted_source': deepcopy(candidate)}
        else:
            kind = 'omitted'
            cands = omission.get('candidates') or []
            default_cand = next((c for c in cands if c.get('kind') == 'exact'), None) or (cands[0] if cands else None)
            if default_cand:
                if part == 'listening' and omission['state'] == 'omitted':
                    level_name = '四级' if row.get('level') == 'cet4' else '六级'
                    quote = (omission.get('evidence') or {}).get('quote') or ''
                    count_word = '一' if any(k in quote for k in ('一套', '1套', '1 套', '仅考1', '仅考了1', '共考1', '共考了1')) else '两'
                    notice = f"{original}：{omission['label']}。本次{level_name}考试全国仅考{count_word}套听力，本套试题该部分与「{default_cand['source_title']}」题目完全一致，故原卷不再重复列出。"
                else:
                    notice = f"{original}：{omission['label']}。本套试题该部分与「{default_cand['source_title']}」题目完全一致，故原卷不再重复列出。"
            else:
                notice = f"{original}：{omission['label']}。本套试题该部分与同场次其他套卷共用，故原卷不再重复列出（如需关联请通过报错联系管理员处理）。"
            if part == 'listening':
                prefix, title, time = HEADERS[part]
                if row['level'] == 'cet6':
                    time = '(30 minutes)'
                value = {'part_prefix': prefix, 'part_title': title, 'time_info': time}
                original_part = part_data(row['_data'], part) or {}
                value.update({field: original_part[field] for field in value if original_part.get(field)})
            else:
                value = {'title': 'Section ' + part[-1].upper()}
            record = {**deepcopy(omission), 'status': 'omitted', 'adopted_source': None}
        value['availability_notice'] = {'text': notice, 'tone': kind}
        set_part(data, part, value)
        provenance.append(record)
    result = select_content(data, parts)
    result['provenance'] = provenance
    return result
