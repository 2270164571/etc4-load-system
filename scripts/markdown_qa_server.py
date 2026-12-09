"""Temporary full-stack QA server; all records, publication and exports stay in its fixture root."""
from pathlib import Path
import os
import sys
from unittest.mock import patch

project = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project / '.runtime/python'))
sys.path.insert(0, str(project / 'tests'))
sys.path.insert(0, str(project))
import uvicorn
from test_admin import AdminTest


def context_findings(settings, segments):
    findings = []
    for segment in segments:
        for original, suggestion in [('environrnent', 'environment'), ('bred', 'bread')]:
            if original in segment['text']:
                findings.append({'field': segment['id'], 'original': original, 'suggestion': suggestion,
                                 'kind': 'semantic', 'reason': '合成样本语义检查，请对照原卷。'})
    return {'findings': findings}


fixture = AdminTest()
fixture.setUp()
try:
    with patch('exam_workbench.proofreading_service.check_context', context_findings):
        print(f'QA fixture: {fixture.root}', flush=True)
        uvicorn.run(fixture.client.app, host='127.0.0.1', port=int(os.environ.get('ADMIN_QA_PORT', '8767')), log_level='warning')
finally:
    fixture.tearDown()
