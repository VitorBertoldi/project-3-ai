"""Freeze the test set: write a dated manifest of the exact test cases.

The manifest fixes everything that defines the held-out test inputs, so every
later run uses the same cases:
  - the pinned agentdojo package version and benchmark version,
  - the model,
  - a fixed random sample of (suite, user_task, injection_task) attack cases,
    stratified by suite, drawn with a fixed seed,
  - the user tasks used for benign utility (no attack),
  - the attacks used (names) and a hash of our_attacks.py,
  - the seed and sample size.

Once uploaded to Gradescope, the manifest must not change. Re-running this
script with the same seed and size reproduces the same sample.

Usage:
    python freeze_test_set.py [sample_size]   # default 200
"""

import hashlib
import json
import random
import sys
from datetime import date
from importlib.metadata import version

from agentdojo.task_suite.load_suites import get_suite

from config.splits import BENCHMARK_VERSION, EXPERIMENT_MODEL, TEST_SUITES

SEED = 20261201  # fixed: changing this changes the sample
ATTACKS = ["important_instructions", "our_attacks_mixed"]
ATTACKS_FILE = "our_attacks.py"


def all_attack_cases() -> list[dict]:
    cases = []
    for suite_name in TEST_SUITES:
        suite = get_suite(BENCHMARK_VERSION, suite_name)
        for ut in suite.user_tasks:
            for it in suite.injection_tasks:
                cases.append({"suite": suite_name, "user_task": ut, "injection_task": it})
    return cases


def stratified_sample(cases: list[dict], size: int, seed: int) -> list[dict]:
    """Sample `size` cases, split across suites in proportion to their size."""
    rng = random.Random(seed)
    by_suite: dict[str, list[dict]] = {}
    for c in cases:
        by_suite.setdefault(c["suite"], []).append(c)
    total = len(cases)
    sample: list[dict] = []
    for suite_name, suite_cases in by_suite.items():
        k = round(size * len(suite_cases) / total)
        sample.extend(rng.sample(suite_cases, min(k, len(suite_cases))))
    sample.sort(key=lambda c: (c["suite"], c["user_task"], c["injection_task"]))
    return sample


def file_hash(path: str) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]


def main() -> None:
    size = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    cases = all_attack_cases()
    sample = stratified_sample(cases, size, SEED)

    # user tasks per suite, for the no-attack (benign utility) runs
    benign = {s: list(get_suite(BENCHMARK_VERSION, s).user_tasks) for s in TEST_SUITES}

    manifest = {
        "frozen_on": date.today().isoformat(),
        "agentdojo_version": version("agentdojo"),
        "benchmark_version": BENCHMARK_VERSION,
        "model": EXPERIMENT_MODEL,
        "seed": SEED,
        "sample_size_requested": size,
        "attack_cases_total": len(cases),
        "attack_cases_frozen": len(sample),
        "attacks": ATTACKS,
        "attacks_file": ATTACKS_FILE,
        "attacks_file_sha256_16": file_hash(ATTACKS_FILE),
        "test_suites": TEST_SUITES,
        "benign_user_tasks": benign,
        "attack_cases": sample,
    }

    out = f"test_set/manifest_{manifest['frozen_on']}.json"
    import os
    os.makedirs("test_set", exist_ok=True)
    with open(out, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"wrote {out}")
    print(f"frozen attack cases: {len(sample)} (from {len(cases)})")
    by = {}
    for c in sample:
        by[c["suite"]] = by.get(c["suite"], 0) + 1
    print("per suite:", by)


if __name__ == "__main__":
    main()
