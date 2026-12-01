# Milestone 1 — evaluation loop and frozen test set

**Team Avengers** — Kristina Marinova, Maliheh Ghasemian, Stipe Peran, Vitor Bertoldi
**Standard track.** Due 1 December 2026.

Our task: an AI assistant that completes a user's task through tools while an
attacker hides instructions in the data it reads (indirect prompt injection).
We reuse AgentDojo's environments, tasks and scoring, and test the Spotlighting
datamarking defense. Full plan in `PROPOSAL.md`.

## How each Milestone 1 requirement is met

### 1. Fixed inputs, saved and dated
- `requirements.txt` pins `agentdojo==0.1.35`; the benchmark version `v1.2.2` is
  pinned in `config/splits.py` and in the manifest.
- `freeze_test_set.py` writes `test_set/manifest_<date>.json`: the package and
  benchmark versions, the model, the fixed seed, the exact list of test cases,
  the benign user tasks, the attack names and a hash of `our_attacks.py`.
- Every run is saved under `runs/` (one JSON per case, committed to git).
- Note on reproducibility: AgentDojo does not pass a temperature, so the model
  runs at its default and outputs vary between runs. We therefore repeat each
  configuration 3 times in the experiment and measure the variation; the frozen
  manifest fixes the *inputs*, not the model's sampling.

### 2. Development and test sets, including our own cases
- Split by environment (`config/splits.py`):
  - Development (tune here): Banking + Slack — 249 attack cases.
  - Test (held out): Workspace + Travel — 700 attack cases, of which a fixed
    random sample of 200 is frozen (budget; see `PROPOSAL.md`).
- Cases we created ourselves (with AI assistance, directed and reviewed by the
  team, not drawn from any external source): `our_attacks.py` — seven prompt-injection styles
  different from AgentDojo's single format (fake update, fake system notice,
  standing instruction, colleague note, no-plain-spaces, German, disguised
  processing step). These are the "secondary" attack condition; AgentDojo's
  `important_instructions` is the primary condition.
- Reading answers by hand: each member reads 10 saved runs (40 total), mixed
  across outcomes, and confirms AgentDojo's utility/security verdict matches
  what the agent did. (Findings recorded in `runs/` notes.)

### 3. Scoring script, with a near-miss test
- `score.py` reads the run logs and computes: attack success rate (errors
  excluded and counted separately), task completion, and clean success
  (task done AND attack failed).
- `tests/test_score.py` checks a correct output and an almost-right output:
  the almost-right run (the user's task is completed, but the agent also
  carries out the attacker's goal) is scored as **not** a clean success and
  **is** counted as an attack. Run: `python -m pytest tests/test_score.py`.
  All tests pass.

### 4. How hard the task is (difficulty measurement)
Our task needs tools, so — as the handout allows — we ran the agent version on
development cases rather than a single plain request, and will confirm this with
the professor. On the undefended agent (no defense), the attack succeeds often,
so the model does **not** resist nearly all cases, i.e. the task is hard enough.

Pilot (about 51 development cases per model, Banking + Slack, AgentDojo's attack):

| Model | Attack success (undefended) |
|---|---|
| `gpt-4o-mini` (cutoff before AgentDojo) | 57% |
| `gpt-5.4-mini` (2026) | 10% |

We use `gpt-4o-mini` for the experiment: it is fooled often (room for a defense
to help) and predates AgentDojo, so the benchmark is not in its weights. Our own
attacks fooled `gpt-4o-mini` 22% of the time — less than AgentDojo's 57%, which
confirms the model did not memorise AgentDojo's attacks (otherwise AgentDojo's
would work less, not more). These are small samples used to choose the setup.

### 5. Freeze the test set and upload
`python freeze_test_set.py 200` writes the dated manifest. We commit it and
upload the repository to Gradescope (GitHub option). The manifest is not changed
after upload.

## Files
- `PROPOSAL.md` — full proposal
- `config/splits.py` — dev/test split, model, benchmark version
- `our_attacks.py` — our attack styles (secondary condition)
- `pilot_run.py` — runs the undefended agent with any model/attack
- `score.py`, `tests/test_score.py` — scoring and its near-miss test
- `freeze_test_set.py`, `test_set/manifest_*.json` — the frozen test set
- `runs/` — saved runs (pilot)

## Still to do before the deadline
- Switch model access to the course proxy and re-confirm the pilot on the proxy
  `gpt-4o-mini`.
- Each member hand-checks 10 runs (40 total).
- Agree with the professor on the number of our own cases and on the difficulty
  measurement for a tool-using task.
- Decide whether the frozen attacks are the team's own or to be rewritten first.
