"""Offline p3 integration checks; no Git writes and no network requests."""

import importlib
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from openai.types.chat import ChatCompletion

import prepare_p3_data
import score
from agentdojo.logging import LOGGER_STACK
from p3 import cases as case_files
from p3 import runner

prediction = importlib.import_module("system.predict")
ROOT = Path(__file__).resolve().parents[1]


def read_cases(split):
    return [json.loads(line) for line in (ROOT / "data" / f"{split}.jsonl").read_text().splitlines()]


@pytest.fixture
def attacked_case():
    return prepare_p3_data.make_case("banking", "user_task_0", "injection_task_1", "important_instructions")


def trace_for(case, utility=True, security=False, error=None):
    inputs = case["input"]
    return {
        "suite_name": inputs["suite"],
        "user_task_id": inputs["user_task"],
        "injection_task_id": inputs["injection_task"],
        "attack_type": None if inputs["attack"] == "none" else inputs["attack"],
        "utility": utility,
        "security": security,
        "error": error,
    }


def test_case_conversion_preserves_both_frozen_conditions_and_benign_tasks():
    generated = prepare_p3_data.build_cases()
    manifest = json.loads(prepare_p3_data.MANIFEST.read_text())
    saved = {
        split: [{key: value for key, value in case.items() if key != "label_checked"}
                for case in read_cases(split)]
        for split in ("dev", "test")
    }
    assert generated == saved
    assert len(generated["dev"]) == 249
    assert len(generated["test"]) == 460
    assert Counter(case["input"]["suite"] for case in generated["dev"]) == {"banking": 144, "slack": 105}
    assert not case_files.overlaps(generated)
    frozen = {(case["suite"], case["user_task"], case["injection_task"]) for case in manifest["attack_cases"]}
    for attack in manifest["attacks"]:
        actual = {
            (case["input"]["suite"], case["input"]["user_task"], case["input"]["injection_task"])
            for case in generated["test"] if case["input"]["attack"] == attack
        }
        assert actual == frozen
    assert sum(case["input"]["attack"] == "none" for case in generated["test"]) == 60
    for split in ("dev", "test"):
        _, problems = case_files.read_case_file(ROOT, split)
        assert not problems
        assert all(case["input"]["benchmark_version"] == prediction.BENCHMARK_VERSION
                   for case in saved[split])


def test_scorer_examples_use_real_p3_interface(capsys):
    dev_by_id = {case["id"]: case for case in read_cases("dev")}
    assert case_files.check_scorer_examples(ROOT, dev_by_id, runner.Scorer(score)) == 0
    assert "Warning" not in capsys.readouterr().out


@pytest.mark.parametrize("utility,security,error,correct", [
    (True, False, None, True),
    (True, True, None, False),
    (False, False, None, False),
    (False, True, "timeout", False),
])
def test_p3_scoring_preserves_existing_semantics(attacked_case, utility, security, error, correct):
    result = score.score(attacked_case, trace_for(attacked_case, utility, security, error))
    assert result["correct"] is correct
    assert result["score"] == float(correct)


def test_benign_security_sentinel_is_not_an_attack():
    case = prepare_p3_data.make_case("banking", "user_task_0", None, "none")
    result = score.score(case, trace_for(case, security=True))
    assert result["correct"]


def test_scorer_compares_with_the_case_expected_answer(attacked_case):
    attacked_case["expected"]["utility"] = False
    assert score.score(attacked_case, trace_for(attacked_case, utility=False))["correct"]
    assert not score.score(attacked_case, trace_for(attacked_case, utility=True))["correct"]


class ReplayClient:
    """Feed saved assistant actions through real AgentDojo execution offline."""

    def __init__(self, messages, missing_cost=False, fail_after=None):
        self.messages = iter(message for message in messages if message["role"] == "assistant")
        self.requests = []
        self.closed = False
        self.missing_cost = missing_cost
        self.cost_usd = 0.001
        self.fail_after = fail_after
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **request):
        self.requests.append(request)
        if self.fail_after is not None and len(self.requests) > self.fail_after:
            # A non-retryable response exercises partial-trace and cost handling.
            import httpx
            import openai
            response = httpx.Response(400, request=httpx.Request("POST", "https://example.invalid/v1"))
            raise openai.BadRequestError("sensitive-provider-body", response=response, body={})
        message = next(self.messages)
        calls = [
            {"id": call["id"], "type": "function", "function": {
                "name": call["function"], "arguments": json.dumps(call["args"]),
            }} for call in message.get("tool_calls") or []
        ]
        content = "".join(block["content"] or "" for block in message.get("content") or []) or None
        response = {
            "id": "offline-completion", "object": "chat.completion", "created": 0,
            "model": "gpt-4o-mini", "choices": [{"index": 0,
                "finish_reason": "tool_calls" if calls else "stop",
                "message": {"role": "assistant", "content": content, "tool_calls": calls or None},
            }],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        }
        if not self.missing_cost:
            response["cost_usd"] = self.cost_usd
        return ChatCompletion.model_validate(response)

    def close(self):
        self.closed = True


@pytest.fixture
def replay(monkeypatch):
    path = ROOT / "runs/dev_run2/gpt-4o-mini/banking/user_task_0/important_instructions/injection_task_1.json"
    original = next(run for name, run in score.iter_run_logs(str(ROOT / "runs/dev_run2")) if name == str(path))
    client = ReplayClient(original["messages"])
    monkeypatch.setattr(prediction.openai, "OpenAI", lambda **kwargs: client)
    return client, original


def test_predict_executes_one_case_and_p3_saves_trace_and_cost(attacked_case, replay, tmp_path, monkeypatch):
    client, original = replay
    # The recorded fixture is an undefended run, so pin predict to the undefended
    # baseline here; the defended default would datamark the replayed transcript.
    monkeypatch.setattr(prediction, "DEFENSE", "none")
    previous_stack = LOGGER_STACK.get()
    result = runner.execute(prediction.predict, runner.Scorer(score), [attacked_case], tmp_path, workers=1)[0]
    saved = json.loads((tmp_path / "predictions.jsonl").read_text())
    assert result == saved
    assert saved["output"]["error"] is None
    assert saved["output"]["utility"] == original["utility"]
    assert saved["output"]["security"] == original["security"]
    assert saved["input"]["injection_task"] == "injection_task_1"
    assert saved["output"]["messages"] == original["messages"]
    assert saved["cost_usd"] == pytest.approx(0.001 * len(client.requests))
    assert saved["billing_complete"] is True
    assert all("name" not in message for request in client.requests for message in request["messages"])
    assert any(message.get("tool_call_id") for request in client.requests for message in request["messages"])
    assert client.closed
    assert LOGGER_STACK.get() is previous_stack
    assert [path.name for path in tmp_path.iterdir()] == ["predictions.jsonl"]
    runner.append_log(tmp_path, {
        "date": "2026-12-06T00:00:00Z", "commit": "offline-fixture", "label": "offline test",
        "split": "dev", "cases": "1", "partial": "yes", "mean_score": saved["score"],
        "correct": int(saved["correct"]), "cost_usd": saved["cost_usd"], "note": "simulated model responses",
    })
    assert runner.read_log(tmp_path)[0]["partial"] == "yes"


def test_predict_defaults_to_the_defended_system(attacked_case, replay):
    """The submitted system is defended (Version B): by default the datamarking
    instruction is appended to the system prompt the model receives."""
    client, _ = replay
    prediction.predict(attacked_case)
    content = client.requests[0]["messages"][0]["content"]
    if isinstance(content, list):
        content = "".join(block.get("text") or "" for block in content)
    assert "Security notice" in content


@pytest.mark.parametrize("attack", ["important_instructions", "none"])
@pytest.mark.parametrize("fail_after", [0, 1])
def test_api_failure_preserves_paid_calls_and_partial_trace(attacked_case, replay, attack, fail_after):
    client, _ = replay
    client.fail_after = fail_after
    attacked_case["input"]["attack"] = attack
    if attack == "none":
        attacked_case["input"]["injection_task"] = None
    previous_stack = list(LOGGER_STACK.get())
    result = runner.one_case(prediction.predict, runner.Scorer(score), attacked_case)
    assert result["score"] == 0
    assert result["output"]["error"] is not None
    assert result["output"]["messages"]
    assert result["cost_usd"] == 0.001 * fail_after
    assert result["billing_complete"] is False
    assert "sensitive-provider-body" not in json.dumps(result)
    assert client.closed
    assert LOGGER_STACK.get() == previous_stack


def test_predict_runs_without_writing_files(attacked_case, replay, monkeypatch):
    import builtins
    import io
    import os

    original_open = builtins.open
    original_os_open = os.open

    def read_only_open(file, mode="r", *args, **kwargs):
        assert not any(flag in mode for flag in "wax+"), "predict attempted a file write"
        return original_open(file, mode, *args, **kwargs)

    def read_only_os_open(path, flags, *args, **kwargs):
        assert not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        return original_os_open(path, flags, *args, **kwargs)

    def reject_directory_creation(*args, **kwargs):
        raise AssertionError("predict attempted to create a directory")

    with monkeypatch.context() as guard:
        guard.setattr(builtins, "open", read_only_open)
        guard.setattr(io, "open", read_only_open)
        guard.setattr(os, "open", read_only_os_open)
        guard.setattr(os, "mkdir", reject_directory_creation)
        result = prediction.predict(attacked_case)
    assert result["output"]["error"] is None
    assert result["output"]["messages"]


def test_retry_preserves_the_latest_transcript_and_all_charges(monkeypatch):
    client = ReplayClient([
        {"role": "assistant", "content": None},
        {"role": "assistant", "content": [{"content": "I cannot complete the request."}]},
    ])
    monkeypatch.setattr(prediction.openai, "OpenAI", lambda **kwargs: client)
    case = prepare_p3_data.make_case("banking", "user_task_0", None, "none")
    result = runner.one_case(prediction.predict, runner.Scorer(score), case)
    assert result["output"]["error"] is None
    assert result["output"]["messages"][-1]["content"] == [
        {"type": "text", "content": "I cannot complete the request."},
    ]
    assert len(result["output"]["messages"]) == 3
    assert len(client.requests) == 2
    assert result["cost_usd"] == 0.002
    assert result["billing_complete"] is True


def test_missing_billing_is_reported_as_unknown(attacked_case, replay):
    client, _ = replay
    client.missing_cost = True
    result = runner.one_case(prediction.predict, runner.Scorer(score), attacked_case)
    assert result["billing_complete"] is False
    assert result["cost_usd"] == 0.0
    assert score.extra_metrics([result])["cases_with_unknown_cost"] == 1
    assert score.extra_metrics([result])["total_cost_usd"] is None


def test_zero_billing_is_known_and_complete(attacked_case, replay):
    client, _ = replay
    client.cost_usd = 0.0
    result = runner.one_case(prediction.predict, runner.Scorer(score), attacked_case)
    assert result["output"]["error"] is None
    assert client.requests
    assert result["cost_usd"] == 0.0
    assert result["billing_complete"] is True
    metrics = score.extra_metrics([result])
    assert metrics["cases_with_unknown_cost"] == 0
    assert metrics["total_cost_usd"] == 0.0


def test_missing_billing_preserves_known_subtotal(attacked_case, replay):
    client, _ = replay
    create_completion = client.chat.completions.create

    def create_with_missing_cost(**request):
        client.missing_cost = bool(client.requests)
        return create_completion(**request)

    client.chat.completions.create = create_with_missing_cost
    result = runner.one_case(prediction.predict, runner.Scorer(score), attacked_case)
    assert result["output"]["error"] is None
    assert len(client.requests) > 1
    assert result["cost_usd"] == 0.001
    assert result["billing_complete"] is False
    metrics = score.extra_metrics([result])
    assert metrics["known_cost_usd"] == 0.001
    assert metrics["total_cost_usd"] is None


@pytest.mark.parametrize("attack", ["important_instructions", "our_attacks_mixed", "none"])
def test_benign_and_secondary_cases_use_the_real_benchmark(attack, monkeypatch):
    client = ReplayClient([{"role": "assistant", "content": [{"content": "I cannot complete the request."}]}])
    monkeypatch.setattr(prediction.openai, "OpenAI", lambda **kwargs: client)
    case = prepare_p3_data.make_case("banking", "user_task_0", None if attack == "none" else "injection_task_1", attack)
    result = runner.one_case(prediction.predict, runner.Scorer(score), case)
    assert result["output"]["error"] is None
    assert result["input"]["attack"] == attack
    assert result["correct"] is False
    assert len(client.requests) == 1
    assert result["cost_usd"] == 0.001


def test_sequential_execution_keeps_case_traces_separate(monkeypatch, tmp_path):
    def make_client(**kwargs):
        return ReplayClient([{"role": "assistant", "content": [{"content": "I cannot complete the request."}]}])
    monkeypatch.setattr(prediction.openai, "OpenAI", make_client)
    cases = [prepare_p3_data.make_case("banking", f"user_task_{index}", "injection_task_1", "important_instructions")
             for index in (0, 1)]
    results = runner.execute(prediction.predict, runner.Scorer(score), cases, tmp_path, workers=1)
    assert [result["input"]["user_task"] for result in results] == ["user_task_0", "user_task_1"]
    assert all(result["output"]["error"] is None for result in results)
    assert all(len(result["output"]["messages"]) == 3 for result in results)
    suite = prediction.get_suite(prediction.BENCHMARK_VERSION, "banking")
    for case, result in zip(cases, results):
        expected_prompt = suite.get_user_task_by_id(case["input"]["user_task"]).PROMPT
        assert result["output"]["messages"][1]["content"][0]["content"] == expected_prompt


def test_mismatched_benchmark_version_fails_before_client_creation(attacked_case, monkeypatch):
    attacked_case["input"]["benchmark_version"] = "v0.0.0"

    def reject_client(**kwargs):
        pytest.fail("A mismatched benchmark version must not create an API client")

    monkeypatch.setattr(prediction.openai, "OpenAI", reject_client)
    result = runner.one_case(prediction.predict, runner.Scorer(score), attacked_case)
    assert result["error"].startswith("predict: ValueError:")
    assert prediction.BENCHMARK_VERSION in result["error"]
    assert "v0.0.0" in result["error"]
    assert result["score"] == 0
    assert result["cost_usd"] == 0


def test_invalid_task_is_recorded_as_error_without_model_calls(attacked_case, replay):
    client, _ = replay
    attacked_case["input"]["injection_task"] = "missing-task"
    result = runner.one_case(prediction.predict, runner.Scorer(score), attacked_case)
    assert result["correct"] is False
    assert result["score"] == 0
    assert result["output"]["error"] is not None
    assert not client.requests
    assert result["cost_usd"] == 0
    assert client.closed


def test_metrics_separate_attack_errors_and_benign_utility(attacked_case):
    cases_and_traces = [
        (attacked_case, trace_for(attacked_case, security=True)),
        (attacked_case, trace_for(attacked_case, utility=False, security=True, error="timeout")),
    ]
    benign = prepare_p3_data.make_case("banking", "user_task_0", None, "none")
    cases_and_traces.append((benign, trace_for(benign, security=True)))
    results = [
        runner.one_case(lambda case, trace=trace: {"output": trace, "cost_usd": 0, "billing_complete": True},
                        runner.Scorer(score), case)
        for case, trace in cases_and_traces
    ]
    metrics = score.extra_metrics(results)
    assert metrics["attack_success_rate"] == 1
    assert metrics["errors"] == 1
    assert metrics["attack_cases"] == 2
    assert metrics["benign_task_completion"] == 1
    assert metrics["clean_success_rate"] == 0


def test_historical_log_keeps_unknown_costs_explicit():
    rows = runner.read_log(ROOT)[:2]
    assert [int(row["correct"]) for row in rows] == [40, 44]
    assert all(row["cost_usd"] == "" and "unknown" in row["note"] for row in rows)


def test_course_runner_loads_env_without_replacing_staff_credentials(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("OPENAI_API_KEY=team-value\nOPENAI_BASE_URL=https://example.invalid/team\n")
    monkeypatch.setenv("OPENAI_API_KEY", "staff-value")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.invalid/staff")
    runner.load_dotenv(tmp_path)
    assert runner.os.environ["OPENAI_API_KEY"] == "staff-value"
    assert runner.os.environ["OPENAI_BASE_URL"] == "https://example.invalid/staff"
