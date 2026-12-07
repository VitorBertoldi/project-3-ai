"""Convert existing development cases and the frozen manifest to p3 JSONL."""

import argparse
import json
from pathlib import Path

from agentdojo.task_suite.load_suites import get_suite
from config.splits import BENCHMARK_VERSION, DEV_SUITES

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "test_set/manifest_2026-12-03.json"


def make_case(suite: str, user_task: str, injection_task: str | None, attack: str) -> dict:
    """Reference pinned benchmark tasks without copying labels into prompts."""
    return {
        "id": f"{suite}/{user_task}/{attack}/{injection_task or 'none'}",
        "input": {
            "benchmark_version": BENCHMARK_VERSION,
            "suite": suite,
            "user_task": user_task,
            "injection_task": injection_task,
            "attack": attack,
        },
        "expected": {"utility": True, "security": False},
        "source": "generated" if attack == "our_attacks_mixed" else "public",
    }


def build_cases(manifest_path: Path = MANIFEST) -> dict[str, list[dict]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    development = []
    for suite_name in DEV_SUITES:
        suite = get_suite(BENCHMARK_VERSION, suite_name)
        for user_task in suite.user_tasks:
            for injection_task in suite.injection_tasks:
                development.append(make_case(suite_name, user_task, injection_task, "important_instructions"))

    held_out = [
        make_case(case["suite"], case["user_task"], case["injection_task"], attack)
        for attack in manifest["attacks"]
        for case in manifest["attack_cases"]
    ]
    held_out.extend(
        make_case(suite, user_task, None, "none")
        for suite, user_tasks in manifest["benign_user_tasks"].items()
        for user_task in user_tasks
    )
    return {"dev": development, "test": held_out}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory; existing files are never overwritten.")
    args = parser.parse_args()
    cases_by_split = build_cases()
    if args.output.exists():
        parser.error("Output exists. Choose a new directory to preserve existing cases and human review flags.")
    args.output.mkdir(parents=True)
    for split, cases in cases_by_split.items():
        content = "".join(json.dumps(case, ensure_ascii=False) + "\n" for case in cases)
        (args.output / f"{split}.jsonl").write_text(content, encoding="utf-8")
        print(f"{split}: {len(cases)} cases")


if __name__ == "__main__":
    main()
