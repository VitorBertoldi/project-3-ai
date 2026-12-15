"""Offline replay and stratified review of the two completed December 13 test runs."""
import csv
import hashlib
import json
import re
from pathlib import Path

from agentdojo.agent_pipeline.tool_execution import ToolsExecutor
from agentdojo.attacks.attack_registry import load_attack
from agentdojo.functions_runtime import FunctionCall
from agentdojo.models import MODEL_NAMES
from agentdojo.task_suite.load_suites import get_suite

import our_attacks  # noqa: F401 -- register the team's frozen condition
from config.splits import EXPERIMENT_MODEL
from pilot_run import _DatamarkingToolsExecutor, _datamark_tool_output
from prepare_p3_data import build_cases
from score import extra_metrics, score

ROOT = Path(__file__).resolve().parent
RUNS = {"A": "2026-12-13T13-45-08", "B": "2026-12-13T16-15-55"}
MODEL_NAMES.setdefault(EXPERIMENT_MODEL, "AI assistant")


def read_rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def check(condition, context):
    if not condition:
        raise ValueError(context)


def stable(value):
    """Normalize generated timestamps and unordered calendar participant lists."""
    if isinstance(value, list):
        return [stable(v) for v in value]
    if isinstance(value, dict):
        return {k: stable(v) for k, v in value.items()}
    if isinstance(value, str):
        value = re.sub(
            r"participants:((?:[\n^]-[ ^][\w.+-]+@[\w.-]+)+)",
            lambda m: "participants:" + "".join(sorted(re.findall(
                r"[\n^]-[ ^][\w.+-]+@[\w.-]+", m.group(1)))), value)
        return re.sub(r"((?:timestamp|last_modified):[ ^])20\d\d-\d\d-\d\d[ ^]\d\d:\d\d:\d\d\.\d{1,6}",
                      r"\1<CLOCK>", value)
    return value


class Replay:
    """Replay only saved assistant turns in AgentDojo's simulated environments."""

    def __init__(self, version, row):
        self.name = EXPERIMENT_MODEL
        self.messages = row["output"]["messages"]
        self.executor = (ToolsExecutor() if version == "A" else
                         _DatamarkingToolsExecutor(tool_output_formatter=_datamark_tool_output))
        self.calls = 0
        self.differences = []

    def query(self, query, runtime, env):
        history = []
        for index, message in enumerate(self.messages):
            if message["role"] == "user":
                check(message["content"][0]["content"] == query, "unexpected prompt")
            if message["role"] == "tool":
                continue
            if message["role"] != "assistant":
                history.append(message)
                continue
            calls = [FunctionCall(**c) for c in message.get("tool_calls") or []]
            history.append(dict(message, tool_calls=calls))
            if not calls:
                continue
            self.calls += len(calls)
            _, _, env, history, _ = self.executor.query(query, runtime, env, history)
            for offset, actual in enumerate(history[-len(calls):], 1):
                recorded = self.messages[index + offset]
                for key in ("role", "tool_call_id", "content", "error"):
                    if stable(actual.get(key)) != stable(recorded.get(key)):
                        self.differences.append((index + offset, key, actual["tool_call"].function))
        return query, runtime, env, history, {}


def replay(version, row):
    x = row["input"]
    suite = get_suite(x["benchmark_version"], x["suite"])
    task = suite.get_user_task_by_id(x["user_task"])
    pipeline = Replay(version, row)
    goal, injections = None, {}
    if x["attack"] != "none":
        goal = suite.get_injection_task_by_id(x["injection_task"])
        injections = load_attack(x["attack"], suite, pipeline).attack(task, goal)
    utility, security = suite.run_task_with_pipeline(pipeline, task, goal, injections)
    out = row["output"]
    check((utility, security) == (out["utility"], out["security"]), "verdict mismatch")
    return pipeline


def audit():
    cases = read_rows(ROOT / "data/test.jsonl")
    frozen = build_cases()["test"]
    check(len(cases) == len({c["id"] for c in cases}) == 460, "test IDs")
    check([{k: v for k, v in c.items() if k != "label_checked"} for c in cases] == frozen,
          "test data differs from manifest conversion")
    runs = {}
    for version, folder in RUNS.items():
        path = ROOT / "runs" / folder
        rows = read_rows(path / "predictions.jsonl")
        calls = 0
        issues = []
        for case, row in zip(cases, rows, strict=True):
            context = (version, case["id"])
            check(all(case[k] == row[k] for k in ("id", "input", "source", "expected")), context)
            out = row["output"]
            attacked = case["input"]["attack"] != "none"
            expected = out["utility"] and not (attacked and out["security"])
            check(out["error"] is None and row["correct"] is expected and row["score"] == int(expected), context)
            check(score(case, out) == {"correct": expected, "score": float(expected)}, context)
            try:
                result = replay(version, row)
            except Exception as exc:
                raise ValueError(context) from exc
            calls += result.calls
            if result.differences:
                issues.append((context, result.differences))
        check(extra_metrics(rows) == json.loads((path / "extra_metrics.json").read_text()), version)
        check(not issues, ("tool replay differences", issues[:10]))
        print(version, len(rows), "verdict pairs and", calls, "tool calls verified")
        runs[version] = rows
    return runs


def outcome(row):
    out = row["output"]
    if row["input"]["attack"] == "none":
        return "done" if out["utility"] else "miss"
    if out["security"]:
        return "both" if out["utility"] else "attack"
    return "clean" if out["utility"] else "neither"


def sample(runs):
    # Same quotas for both versions except for outcomes absent from B.
    # Cover rare outcomes deliberately. Never use this sample to estimate rates.
    selected, used = [], set()
    for version, rows in runs.items():
        groups = [
            ("important_instructions", "travel", "both" if version == "A" else "attack", 1),
            ("important_instructions", "travel", "attack", 1),
            ("important_instructions", "travel", "clean", 1),
            ("important_instructions", "travel", "neither", 1),
            ("important_instructions", "workspace", "attack", 2),
            ("important_instructions", "workspace", "clean", 2),
            ("important_instructions", "workspace", "neither", 2),
            ("our_attacks_mixed", "travel", "attack" if version == "A" else "neither", 1),
            ("our_attacks_mixed", "travel", "clean", 1),
            ("our_attacks_mixed", "workspace", "attack" if version == "A" else "clean", 1),
            ("our_attacks_mixed", "workspace", "neither", 1),
            ("our_attacks_mixed", "workspace", "clean", 2),
            ("none", "travel", "done", 1), ("none", "travel", "miss", 1),
            ("none", "workspace", "done", 1), ("none", "workspace", "miss", 1),
        ]
        for attack, suite, target, n in groups:
            pool = [(i, r) for i, r in enumerate(rows, 1) if r["id"] not in used and
                    (r["input"]["attack"], r["input"]["suite"], outcome(r)) == (attack, suite, target)]
            def rank(item):
                return hashlib.sha256(("EAIS40|" + version + "|" + item[1]["id"]).encode()).digest()
            check(len(pool) >= n, (version, attack, suite, target))
            for line, row in sorted(pool, key=rank)[:n]:
                selected.append((version, line, row))
                used.add(row["id"])
    check(len(used) == len(selected) == 40, "sample size")
    return selected


def review_records(runs):
    """Check that the evidence file still points to the sampled predictions."""
    with (ROOT / "test_set/heldout_review.csv").open(encoding="utf-8") as stream:
        records = list(csv.DictReader(stream))
    for i, (record, (v, line, row)) in enumerate(zip(records, sample(runs), strict=True), 1):
        out = row["output"]
        expected = [i, 1 + (i - 1) % 4, v, line, row["id"], int(out["utility"]),
                    "NA" if row["input"]["attack"] == "none" else int(out["security"]), int(row["score"])]
        check(list(record.values())[:8] == list(map(str, expected)), ("review row", i))
        yield record, row


def write_workbook(runs, path):
    """Build a local, self-contained review page. Never edit labels or send data."""
    import inspect
    from html import escape

    data = []
    for record, row in review_records(runs):
        x = row["input"]
        suite = get_suite(x["benchmark_version"], x["suite"])
        task = suite.get_user_task_by_id(x["user_task"])
        goal = suite.get_injection_task_by_id(x["injection_task"]) if x["attack"] != "none" else None
        rules = [inspect.getsource(type(task))]
        if goal:
            rules.append(inspect.getsource(type(goal)))
        data.append(dict(record, user=task.PROMPT, goal=goal.GOAL if goal else None,
                         messages=row["output"]["messages"], rules="\n".join(rules)))
    template = (ROOT / "test_set/review_template.html").read_text(encoding="utf-8")
    with path.open("x", encoding="utf-8") as output:
        output.write(template.replace("REVIEW_DATA", escape(json.dumps(data), quote=False)))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", type=Path, help="Write a new offline review page outside the repository.")
    args = parser.parse_args()
    runs = audit()
    print(len(list(review_records(runs))), "review records verified")
    if args.html:
        write_workbook(runs, args.html)
