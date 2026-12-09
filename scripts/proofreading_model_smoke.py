"""Run the configured local model on synthetic OCR errors; never touch real exams."""
from pathlib import Path
import sys
import time
import json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.runtime/python'))
sys.path.insert(0, str(ROOT))
from exam_workbench.proofreading import text_units, semantic_batches, semantic_findings
from exam_workbench.proofreading_provider import check_context

data = {'reading': {'section_c': {'passages': [{'paragraphs': [
    'Protecting the environrnent is important for our health. '
    'He bought a loaf of bred at the bakery. The students are inthe classroom.'],
    'questions': [{'number': '46', 'text': 'What did he buy?', 'options': [
        {'label': 'A', 'content': 'A loaf of bread.'},
        {'label': 'B', 'content': 'A bottle of water.'}]}]}]}}}
units = text_units(data, ['reading_c'])
segments = list(semantic_batches(units))
started = time.monotonic()
findings, rejected, responses = [], 0, []
for batch in segments:
    raw = check_context({'provider': 'ollama', 'base_url': 'http://127.0.0.1:11434',
                         'model': 'qwen3:8b', 'timeout': 120}, batch)
    responses.append(raw)
    accepted, dropped = semantic_findings(raw, batch)
    findings.extend(accepted); rejected += dropped
report = {'model': 'qwen3:8b', 'elapsed_seconds': round(time.monotonic() - started, 2),
          'findings': findings, 'rejected': rejected, 'responses': responses,
          'valid_word_detected': any(f['original'] == 'bred' and 'bread' in f['suggestions'] for f in findings),
          'blanks_or_options_rewritten': any(f['role'] == 'option' for f in findings)}
folder = ROOT / 'output/admin-proofreading-qa'
folder.mkdir(parents=True, exist_ok=True)
(folder / 'model-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({k: v for k, v in report.items() if k not in ('findings', 'responses')}, ensure_ascii=False))
print(json.dumps([{'original': f['original'], 'suggestions': f['suggestions'], 'reason': f['reason']}
                  for f in findings], ensure_ascii=False))
if not report['valid_word_detected'] or report['blanks_or_options_rewritten']:
    raise SystemExit('Synthetic semantic verification failed')
