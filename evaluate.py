"""Run and score the development set (undefended baseline or datamarking
defense); never opens held-out suites."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from config.splits import DEV_SUITES, EXPERIMENT_MODEL
from score import aggregate, load_runs

ROOT = Path(__file__).resolve().parent


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True,
                        help="New output directory (existing directories are rejected).")
    parser.add_argument("--smoke", action="store_true",
                        help="Only user_task_0 in each dev suite; still calls the model.")
    parser.add_argument("--defense", choices=["datamarking"], default=None,
                        help="Run the datamarking defense (Version B). Default: undefended baseline.")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if output.exists():
        parser.error("Output already exists. Choose a new directory for an independent run.")

    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    missing = [key for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL") if not os.environ.get(key)]
    if missing:
        parser.error("Set " + ", ".join(missing) + " in the environment or project .env.")
    output.mkdir(parents=True)
    for suite in DEV_SUITES:
        command = [sys.executable, str(ROOT / "pilot_run.py"), EXPERIMENT_MODEL,
                   suite, "important_instructions", str(output)]
        if args.smoke:
            command.append("user_task_0")
        if args.defense:
            command += ["--defense", args.defense]
        subprocess.run(command, cwd=ROOT, check=True)
    metrics = aggregate(load_runs(str(output)))
    expected = 14 if args.smoke else 249
    report = metrics.report() if metrics.n else "No experiment cases were saved."
    (output / "summary.txt").write_text(report + "\n", encoding="utf-8")
    print(report)
    if metrics.n != expected or metrics.errors:
        raise SystemExit(f"Incomplete evaluation: expected {expected} cases without errors; "
                         f"got {metrics.n} cases and {metrics.errors} errors. See saved logs.")


if __name__ == "__main__":
    main()
