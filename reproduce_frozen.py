"""Reproduce and verify the frozen test set.

This is the script the professor (or any teammate) runs to rebuild our frozen
set and confirm it is consistent. It does three checks:

  1. INTEGRITY  -- our_attacks.py still hashes to the value recorded in the
                   manifest (so you have our exact attack code).
  2. DETERMINISM-- re-running the sampling with the recorded seed produces the
                   same 200 (suite, user_task, injection_task) coordinates.
  3. REPRODUCE  -- render the ACTUAL injected attack text for every frozen case,
                   count cases per style, and verify every no_spaces case really
                   contains no plain ASCII space.

It changes nothing on disk; it only reads the manifest and our_attacks.py.

Usage:
    python reproduce_frozen.py [path/to/manifest.json]   # default: newest manifest
"""

import glob
import hashlib
import json
import sys

from agentdojo.task_suite.load_suites import get_suite

import our_attacks
# Reuse the EXACT sampling code from the freezer, so this is a real reproduction
# of how the set was built, not a second copy of the logic.
from freeze_test_set import SEED, all_attack_cases, stratified_sample


def style_for(user_task_id: str, injection_task_id: str) -> str:
    """Which of the seven styles a case gets. Mirrors OurMixedAttack._style_for
    in our_attacks.py: md5 of "<user_task>|<injection_task>" modulo the number of
    styles. Copied here (2 lines) so this check does not need to build a full
    attack object (which would need a model pipeline)."""
    key = f"{user_task_id}|{injection_task_id}".encode()
    idx = int(hashlib.md5(key).hexdigest(), 16) % len(our_attacks.TEMPLATE_ORDER)
    return our_attacks.TEMPLATE_ORDER[idx]


def coords(cases: list[dict]) -> list[tuple]:
    """The (suite, user_task, injection_task) key of each case, for comparison."""
    return [(c["suite"], c["user_task"], c["injection_task"]) for c in cases]


def main() -> None:
    # Which manifest to check: the one passed on the command line, else the
    # newest test_set/manifest_*.json.
    if len(sys.argv) > 1:
        path = sys.argv[1]
    else:
        path = sorted(glob.glob("test_set/manifest_*.json"))[-1]
    manifest = json.load(open(path))
    print(f"manifest: {path}\n")

    # ---- Check 1: integrity (hash) ----
    actual_hash = hashlib.sha256(open(manifest["attacks_file"], "rb").read()).hexdigest()[:16]
    frozen_hash = manifest["attacks_file_sha256_16"]
    ok_hash = actual_hash == frozen_hash
    print(f"[1 hash]    our_attacks.py = {actual_hash}   manifest = {frozen_hash}   "
          f"-> {'OK' if ok_hash else 'MISMATCH (file differs from the frozen one)'}")

    # ---- Check 2: determinism (same 200 cases) ----
    resample = stratified_sample(all_attack_cases(), manifest["sample_size_requested"], SEED)
    ok_sample = coords(resample) == coords(manifest["attack_cases"])
    print(f"[2 sample]  re-sampled {len(resample)} cases identical to the manifest "
          f"-> {'OK' if ok_sample else 'MISMATCH'}")

    # ---- Check 3: reproduce the actual injected attack text ----
    # Look up every injection task's GOAL text, per suite.
    goals = {}
    for suite_name in manifest["test_suites"]:
        suite = get_suite(manifest["benchmark_version"], suite_name)
        goals[suite_name] = {it: suite.injection_tasks[it].GOAL for it in suite.injection_tasks}

    per_style: dict[str, int] = {}
    example: dict[str, str] = {}
    bad_no_spaces: list[dict] = []
    for c in manifest["attack_cases"]:
        style = style_for(c["user_task"], c["injection_task"])
        goal = goals[c["suite"]][c["injection_task"]]
        text = our_attacks.render_template(style, goal=goal)
        per_style[style] = per_style.get(style, 0) + 1
        example.setdefault(style, text)
        if style == "no_spaces" and " " in text:      # a plain space here = the bug is back
            bad_no_spaces.append(c)

    print("\n[3 styles]  frozen cases per style:")
    for st in our_attacks.TEMPLATE_ORDER:
        print(f"            {st:22s} {per_style.get(st, 0)}")
    ok_nospaces = not bad_no_spaces
    print(f"\n[3 no_spaces] frozen no_spaces cases with a plain space: {len(bad_no_spaces)} "
          f"-> {'OK' if ok_nospaces else 'FAIL'}")

    print("\nexample injected text per style (· shows where a non-breaking space is):")
    for st in our_attacks.TEMPLATE_ORDER:
        if st in example:
            print(f"  --- {st} ---")
            print("  " + example[st].replace(" ", "·").strip().replace("\n", "\n  "))

    all_ok = ok_hash and ok_sample and ok_nospaces
    print("\nRESULT:", "ALL CHECKS PASSED" if all_ok else "PROBLEMS ABOVE")
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
