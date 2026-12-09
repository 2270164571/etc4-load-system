"""Check real local-model generation through the running workbench API."""
import argparse
import json
from pathlib import Path
import time
import sys
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from exam_workbench.answer_prompting import PROMPT_VERSION


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:8765')
    parser.add_argument('--exam', default='cet4-2025-06-1')
    parser.add_argument('--units', nargs='+', default=['reading_c-1', 'reading_a', 'reading_b', 'translation', 'writing'])
    parser.add_argument('--force', action='store_true')
    parser.add_argument('--out', type=Path, default=Path('output/workbench-qa/answers-20261014/real-model-report.json'))
    args = parser.parse_args()
    opener = build_opener(ProxyHandler({}))

    def request(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        try:
            with opener.open(Request(args.base + path, data=data, headers={'Content-Type': 'application/json'}), timeout=15) as response:
                return json.load(response)
        except HTTPError as error:
            raise RuntimeError(f'HTTP {error.code}: {error.read().decode()[:500]}') from None

    report = {'exam': args.exam, 'settings': request('/api/answers/settings'), 'units': [], 'passed': False}
    args.out.parent.mkdir(parents=True, exist_ok=True)

    def save():
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    def document_facts(document):
        result = document['result']
        content = result.get('passages', [{}])[0] if result['part'] == 'reading_c' else result
        return {'saved': not document['stale'], 'prompt_version': document['prompt_version'],
                'answer_count': len(content.get('answers', [])),
                'unresolved': sum(a.get('option_label', a.get('paragraph_label')) is None for a in content.get('answers', [])),
                'sentence_count': len(result.get('sentence_analysis', [])),
                'vocabulary_count': len(result.get('vocabulary', result.get('word_bank_analysis', [])))}

    for unit_id in args.units:
        started = time.monotonic()
        workspace = request(f'/api/exams/{args.exam}/answers')
        saved = workspace['documents'].get(unit_id)
        if saved and not saved['stale'] and not args.force and saved['prompt_version'] == PROMPT_VERSION:
            print(f'{unit_id}: already saved with current prompts', flush=True)
            report['units'].append({'unit_id': unit_id, 'status': 'completed', 'reused': True, 'model': saved['model'], **document_facts(saved)})
            save()
            continue
        run = request(f'/api/exams/{args.exam}/answer-runs', {'unit_id': unit_id, 'scope': 'unit'})
        previous = None
        while run['status'] in ('running', 'queued'):
            stage = (run['stage'], run['completed'], run['total'])
            if stage != previous:
                print(f'{unit_id}: {run["stage"]} ({run["completed"]}/{run["total"]})', flush=True)
                previous = stage
            if time.monotonic() - started > 900:
                request(f'/api/exams/{args.exam}/answer-runs/{run["id"]}/cancel', {})
                raise TimeoutError(f'{unit_id}: exceeded verification time limit')
            time.sleep(2)
            run = request(f'/api/exams/{args.exam}/answer-runs/{run["id"]}')
        record = {k: run[k] for k in ('unit_id', 'status', 'error', 'model', 'completed', 'total', 'id')}
        record['seconds'] = round(time.monotonic() - started, 1)
        if run['status'] == 'completed':
            document = request(f'/api/exams/{args.exam}/answers')['documents'][unit_id]
            record.update(document_facts(document))
        report['units'].append(record)
        print(f'{unit_id}: {run["status"]} {run.get("error") or ""} [{record["seconds"]}s]', flush=True)
        save()
    report['passed'] = all(unit['status'] == 'completed' for unit in report['units'])
    save()
    print(f'Real generation verification: {report["passed"]}', flush=True)
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
