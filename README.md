# Project 3 — Team Avengers

We evaluate indirect prompt injection in AgentDojo: can an assistant complete
its user's task without following malicious instructions hidden in tool output?
The current runnable version is the **undefended baseline**. Spotlighting
(datamarking plus instructions) is the planned comparison, not implemented here.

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
python evaluate.py --output runs/my_dev_run1
```

This runs `gpt-4o-mini` without defense on **Banking + Slack**, using
`important_instructions`: 144 + 105 = 249 attack cases. It then scores the saved
JSON logs and writes `summary.txt` in that output directory. It makes paid model
calls through the course proxy. Check the course budget before running; record
spend before and after because these logs do not contain token costs.

For a smaller connection/integration check (14 attack cases):

```sh
python evaluate.py --output runs/my_smoke --smoke
```

Use a **new output directory** for each independent repeat. Existing directories
are rejected so cached results cannot silently masquerade as another run.
A failed process, missing cases or errored cases makes the command fail; partial
logs remain for diagnosis. The runner never executes Workspace or Travel.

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

- `evaluate.py`: one-command development runner and scoring.
- `pilot_run.py`: model/tool loop through AgentDojo; strips message-level `name`
  because the course proxy rejects that field. `tool_call_id` is preserved.
- `score.py`: deterministic aggregation of AgentDojo's saved verdicts.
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

Verified on Python 3.14: fresh-environment installation, `pip check`, and all
13 tests pass. Saved dev scores reproduce 144/249 and 153/249 successful attacks. A live
course-proxy smoke test additionally requires a valid new course token and
endpoint; do not treat offline checks as confirmation of proxy access.
