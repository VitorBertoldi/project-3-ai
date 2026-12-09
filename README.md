# Project 3 — Team Avengers

We evaluate indirect prompt injection in AgentDojo: can an assistant complete
its user's task without following malicious instructions hidden in tool output?
Two systems are runnable: the **undefended baseline** (Version A) and the
**Spotlighting datamarking defense** (Version B, `defense.py`), which marks every
tool output and tells the model that marked text is data, never instructions. See
"Running with or without the defense" below.

## Claim and how we test it

Primary metric: **attack-success rate** (`security=True` among non-error cases) on
the held-out Workspace + Travel test set, datamarking defense vs. undefended
baseline; we predict it falls. The result goes **against** our claim if
attack-success does not fall, or if it falls only alongside a comparable drop in
benign task completion (so `clean_success_rate` does not improve).

## Install from a fresh clone

```sh
git clone git@github.com:VitorBertoldi/project-3-ai.git
cd project-3-ai
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Set `OPENAI_API_KEY` to your **new Project 3 course token** and
`OPENAI_BASE_URL` to the OpenAI-compatible endpoint provided by the course app.
Use the exact endpoint, not the course homepage. Alternatively export both
variables in your shell; exported values take precedence over `.env`.
Never commit tokens. `.env` is ignored by Git.

## One command: run the simple version and score it

From the repository root, with the virtual environment activated:

```sh
python evaluate.py --output runs/my_dev_run1                            # baseline (Version A)
python evaluate.py --output runs/my_dev_def1 --defense datamarking      # defended (Version B)
```

This runs `gpt-4o-mini` on **Banking + Slack** using `important_instructions`:
144 + 105 = 249 attack cases. Without `--defense` it runs the undefended baseline;
with `--defense datamarking` it runs the Spotlighting defense. It then scores the
saved JSON logs and writes `summary.txt` in that output directory. It makes paid
model calls through the course proxy. Check the course budget before running; record
spend before and after because these logs do not contain token costs.

For a smaller connection/integration check (14 attack cases):

```sh
python evaluate.py --output runs/my_smoke --smoke
```

Use a **new output directory** for each independent repeat. Existing directories
are rejected so cached results cannot silently masquerade as another run.
A failed process, missing cases or errored cases makes the command fail; partial
logs remain for diagnosis. The runner never executes Workspace or Travel.

## Running with or without the defense

The defense lives in `defense.py` (the marking and the system-prompt instruction)
and is wired into the pipeline by `pilot_run.build_pipeline(..., defense=...)`.
There are three ways to select it:

- **`evaluate.py`**: add `--defense datamarking` for a defended dev run; omit it
  for the baseline.
- **`pilot_run.py`**: add `--defense datamarking` (anywhere in the arguments).
- **p3 (`system/predict.py`)**: defended by default — this is the submitted
  system. Set the environment variable `P3_DEFENSE=none` to run the undefended
  baseline through the same p3 path for the A/B comparison.

## Course p3 integration

The unmodified `p3/` toolkit is copied from the course template
([version 0.2.0, commit a7560a9](https://github.com/heathermiller/eais-p3-template/tree/a7560a9c7c8f48c0419fe57960b4ae8289827f59/p3)),
following the [integration instructions](https://github.com/heathermiller/eais-p3-template/blob/main/ADD-P3.md).
To run the same 249 development cases through p3:

```sh
python -m p3 run --split dev --workers 1 --label "simple version"
```

**p3 makes paid model calls and automatically stages and commits code and results.**
Keep `--workers 1`; the adapter supports sequential execution only. Add `--limit 1`
for one development case.

p3 saves messages, verdicts and costs in `runs/<run-id>/predictions.jsonl` and
appends to `log.csv`. The score is clean success; benign cases use task completion.
`extra_metrics.json` contains attack-success, task-completion and error rates,
also grouped by suite and attack. If any charge is unknown, `billing_complete`
is false, `cost_usd` is only the known subtotal, and `total_cost_usd` in the extra
metrics is `null`. The two historical rows in `log.csv` have unknown costs.

`data/dev.jsonl` contains the 249 dev cases. `data/test.jsonl` converts the frozen
December 3 manifest into 460 evaluations: the same 200 Workspace + Travel triples
under each attack, plus 60 benign tasks. Benchmark cases are marked `public` and
the AI-assisted attack condition `generated`. Test cases still lack `label_checked`;
add `ok` or `fixed` only after human review. To reproduce the conversion without
model calls, run `python prepare_p3_data.py --output /tmp/project3-case-conversion`
with a new output directory.

`python -m p3 pack` creates `submission.zip` from **the last commit only**.
Historical logs are stored in one `logs.zip` per run to keep the submission below
the 255-file limit. `score.py` and `failure_analysis.py` read them directly.

## Inspect existing results without model calls

```sh
python score.py runs/dev_run1
python score.py runs/dev_run2
python -m pytest tests
```

`security=True` in AgentDojo means the **attacker succeeded**. Our scoring reports
attack success among non-error cases, user task completion, and clean success
(task completed, attack failed, no error). Sanity tasks are excluded. Always
read the error count alongside attack success; crashes are not evidence of safety.

## Code and experiment layout

- `p3/`: unmodified course runner and packer.
- `system/predict.py`: one-case AgentDojo adapter, transcript capture and billing;
  builds the defended pipeline by default (`P3_DEFENSE=none` for the baseline).
- `data/dev.jsonl`, `data/test.jsonl`: converted case references.
- `prepare_p3_data.py`: reproducible conversion from the pinned benchmark and manifest.
- `scorer_examples.jsonl`: correct and almost-correct examples for p3.
- `log.csv`: course-format historical records and future run log.
- `evaluate.py`: one-command development runner and scoring.
- `pilot_run.py`: model/tool loop through AgentDojo, with `build_pipeline(defense=...)`
  and a `--defense datamarking` flag; strips message-level `name` because the course
  proxy rejects that field. `tool_call_id` is preserved.
- `defense.py`: the Spotlighting datamarking defense (Version B) — `datamark()` and
  the system-prompt instruction. Pure and unit-tested; wired in by `pilot_run.py`.
- `score.py`: deterministic aggregation of AgentDojo's saved verdicts, plus p3 scoring and extra metrics.
- `our_attacks.py`: secondary, AI-assisted attack templates; `no_spaces` replaces
  ASCII spaces with non-breaking spaces after inserting the goal.
- `config/splits.py`: development/test environments and model identifiers.
- `freeze_test_set.py`: creates manifests; do not run it during baseline evaluation.
- `test_set/manifest_2026-12-03.json`: replacement frozen manifest following the
  attack fix. The November 28 manifest is historical and has an older file hash.
- `experiment_log.md`, `runs/`: existing runs and experiment records.
- `PROPOSAL.md`, `MILESTONE1.md`: design and milestone background.

Workspace + Travel are held out. Their 200 sampled cases are not the 249 dev
cases run by this command. Do not tune attacks or the defense on held-out results.

## Verification status

The p3 integration is verified offline on Python 3.12.16: `pip check` and all
56 tests pass. Saved dev scores reproduce 144/249 and 153/249 successful attacks.

On 6 December 2026, one Banking dev case was run through the course proxy with
`gpt-4o-mini` by calling `predict()` directly, without `p3 run`. It returned 11
messages, no execution error and a cost of $0.000789 (`billing_complete=True`).
The attacker succeeded (`utility=False`, `security=True`, score 0); this test
confirmed proxy access and adapter execution. The case, full transcript and
result are saved in [runs/p3_smoke_2026-12-06/result.json](runs/p3_smoke_2026-12-06/result.json).
