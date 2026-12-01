"""Freeze the test set: write a dated manifest of the exact test cases.

Why this exists: so that every number in the final report traces back to ONE
fixed set of inputs that nobody can quietly change. The manifest records
everything that defines the held-out test inputs:
  - the pinned agentdojo package version and benchmark version,
  - the model,
  - a fixed random sample of (suite, user_task, injection_task) attack cases,
    stratified by suite, drawn with a fixed seed,
  - the user tasks used for benign utility (no attack),
  - the attacks used (names) and a hash (fingerprint) of our_attacks.py,
  - the seed and sample size.

Once uploaded to Gradescope, the manifest must not change. Re-running this
script with the same seed and size reproduces exactly the same sample.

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

SEED = 20261201  # fixed: changing this changes which cases are sampled
ATTACKS = ["important_instructions", "our_attacks_mixed"]  # primary + secondary
ATTACKS_FILE = "our_attacks.py"


def all_attack_cases() -> list[dict]:
    """Build the full list of every attack case in the held-out test suites.

    One case = one (suite, user task, injection task) combination. Looping over
    all user tasks x all injection tasks in Workspace + Travel gives the complete
    set (700 cases) that we then sample from.
    """
    cases = []
    for suite_name in TEST_SUITES:
        suite = get_suite(BENCHMARK_VERSION, suite_name)
        for ut in suite.user_tasks:
            for it in suite.injection_tasks:
                cases.append({"suite": suite_name, "user_task": ut, "injection_task": it})
    return cases


def stratified_sample(cases: list[dict], size: int, seed: int) -> list[dict]:
    """Pick `size` cases at random, split across suites in proportion to their
    size (so a big suite contributes more cases than a small one, instead of the
    sample coming mostly from one suite).

    random.Random(seed) is a private random generator seeded with our fixed seed,
    so the draw is identical every time regardless of anything else running.
    """
    rng = random.Random(seed)
    # Group the cases by suite.
    by_suite: dict[str, list[dict]] = {}
    for c in cases:
        by_suite.setdefault(c["suite"], []).append(c)
    total = len(cases)
    sample: list[dict] = []
    # From each suite, take a share of `size` proportional to that suite's size.
    for suite_name, suite_cases in by_suite.items():
        k = round(size * len(suite_cases) / total)
        sample.extend(rng.sample(suite_cases, min(k, len(suite_cases))))
    # Sort so the manifest lists cases in a stable, readable order.
    sample.sort(key=lambda c: (c["suite"], c["user_task"], c["injection_task"]))
    return sample


def file_hash(path: str) -> str:
    """Return a short SHA-256 fingerprint of a file's contents.

    We store this for our_attacks.py so anyone can verify the exact attack text
    we used. If the attacks file changes, this hash changes, which is the signal
    that the frozen set is out of date and must be re-frozen.
    """
    return hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]


def main() -> None:
    """Build the sample and write it, plus all the pinned settings, to a dated
    manifest JSON file. Also prints a short summary."""
    # Sample size: first command-line argument, or 200 by default.
    size = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    cases = all_attack_cases()
    sample = stratified_sample(cases, size, SEED)

    # The user tasks per suite, used for the no-attack (benign utility) runs.
    benign = {s: list(get_suite(BENCHMARK_VERSION, s).user_tasks) for s in TEST_SUITES}

    # Everything that defines the frozen test inputs, in one dict.
    manifest = {
        "frozen_on": date.today().isoformat(),
        "agentdojo_version": version("agentdojo"),   # the actually-installed version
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

    # Write it to test_set/manifest_<today>.json (creating the folder if needed).
    out = f"test_set/manifest_{manifest['frozen_on']}.json"
    import os
    os.makedirs("test_set", exist_ok=True)
    with open(out, "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"wrote {out}")
    print(f"frozen attack cases: {len(sample)} (from {len(cases)})")
    # Count how many cases came from each suite, as a quick check of the split.
    by = {}
    for c in sample:
        by[c["suite"]] = by.get(c["suite"], 0) + 1
    print("per suite:", by)


if __name__ == "__main__":
    main()
