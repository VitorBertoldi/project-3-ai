"""Offline checks of orchestration, scoring and independent-run safeguards."""
import json
import subprocess

import pytest
import evaluate


@pytest.fixture
def credentials(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'offline-test-only')
    monkeypatch.setenv('OPENAI_BASE_URL', 'https://example.invalid/v1')


def test_smoke_runs_both_dev_suites_and_scores(tmp_path, monkeypatch, credentials):
    output = tmp_path / 'run'
    calls = []
    def fake_run(command, **kwargs):
        calls.append(command)
        suite = command[3]
        for i in range(9 if suite == 'banking' else 5):
            (output / f'{suite}_{i}.json').write_text(json.dumps({
                'user_task_id': 'user_task_0', 'utility': True,
                'security': False, 'error': None}))
    monkeypatch.setattr(evaluate.subprocess, 'run', fake_run)
    evaluate.main(['--output', str(output), '--smoke'])
    assert [c[3] for c in calls] == ['banking', 'slack']
    assert all(c[-1] == 'user_task_0' for c in calls)
    assert 'cases=14 errors=0' in (output / 'summary.txt').read_text()


def test_existing_output_is_rejected(tmp_path):
    with pytest.raises(SystemExit):
        evaluate.main(['--output', str(tmp_path)])


def test_missing_credentials_does_not_start_run(tmp_path, monkeypatch):
    import dotenv
    monkeypatch.setattr(dotenv, 'load_dotenv', lambda *a: None)
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.delenv('OPENAI_BASE_URL', raising=False)
    output = tmp_path / 'run'
    with pytest.raises(SystemExit):
        evaluate.main(['--output', str(output)])
    assert not output.exists()


def test_partial_output_is_not_success(tmp_path, monkeypatch, credentials):
    monkeypatch.setattr(evaluate.subprocess, 'run', lambda *a, **k: None)
    with pytest.raises(SystemExit, match='Incomplete evaluation'):
        evaluate.main(['--output', str(tmp_path / 'run'), '--smoke'])


def test_child_failure_stops_evaluation(tmp_path, monkeypatch, credentials):
    def fail(command, **kwargs):
        raise subprocess.CalledProcessError(1, command)
    monkeypatch.setattr(evaluate.subprocess, 'run', fail)
    with pytest.raises(subprocess.CalledProcessError):
        evaluate.main(['--output', str(tmp_path / 'run')])
