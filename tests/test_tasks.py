from fastapi.testclient import TestClient

from exam_workbench.app import create_app


def _make_app(tmp_path):
    app = create_app(data_dir=tmp_path, auto_bootstrap=False)
    return app


def test_unified_task_center_aggregates_and_clears(tmp_path):
    app = _make_app(tmp_path)
    client = TestClient(app)

    # Seed one completed export job, one answer run, and one speaklab TTS task
    job_id = 'a' * 32
    export_dir = app.state.jobs.exports_dir / job_id
    export_dir.mkdir(parents=True, exist_ok=True)
    (export_dir / 'job.json').write_text(
        '{"id":"' + job_id + '","kind":"export","status":"completed","completed":1,"total":1,'
        '"created_at":"2026-12-04T10:00:00+08:00","finished_at":"2026-12-04T10:00:05+08:00",'
        '"request":{"format":"pdf","mode":"separate","exam_ids":["cet4-2023-06-1"],"parts":["writing"]},'
        '"files":["out.pdf"],"errors":[],"warnings":[],"download_file":"out.pdf"}',
        encoding='utf-8',
    )

    run_id = 'b' * 32
    run_dir = app.state.answers.runs_dir / 'cet4-2023-06-1'
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / f'{run_id}.json').write_text(
        '{"id":"' + run_id + '","exam_id":"cet4-2023-06-1","unit_id":"writing","scope":"unit",'
        '"status":"running","stage":"正在生成作文解析","completed":0,"total":1,'
        '"created_at":"2026-12-04T10:01:00+08:00","finished_at":null,"error":null,'
        '"model":"gpt-4o-mini","tasks":[],"cancel_requested":false}',
        encoding='utf-8',
    )

    app.state.speaklab._tts_batch_progress['speech-1'] = {
        'speech_id': 'speech-1',
        'speech_title': 'TED Talk',
        'active': False,
        'status': 'completed',
        'created_at': '2026-12-04T09:59:00+08:00',
        'finished_at': '2026-12-04T09:59:30+08:00',
        'error': None,
        'cleared_at': None,
        'done_words': 120,
        'total_words': 120,
        'done_chunks': 2,
        'total_chunks': 2,
    }

    res = client.get('/api/tasks')
    assert res.status_code == 200
    payload = res.json()
    assert payload['counts']['total'] == 3
    assert payload['counts']['active'] == 1
    assert payload['counts']['by_category'] == {
        'export': 1,
        'answer': 1,
        'el_import': 0,
        'speaklab_tts': 1,
    }
    categories = [item['category'] for item in payload['items']]
    assert categories == ['answer', 'export', 'speaklab_tts']

    # Cancel running answer task
    cancel_res = client.post(f'/api/tasks/answer/{run_id}/cancel')
    assert cancel_res.status_code == 200
    assert cancel_res.json()['cancel_requested'] is True

    # Clear finished tasks (export + speaklab_tts); running answer task remains
    clear_res = client.post('/api/tasks/clear')
    assert clear_res.status_code == 200
    assert clear_res.json()['cleared'] == 2

    after = client.get('/api/tasks').json()
    assert after['counts']['total'] == 1
    assert after['items'][0]['id'] == run_id
