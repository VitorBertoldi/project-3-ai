# Experiment log

One line per run of a version. Columns (per the handout): date, commit, version,
dev or test set, and cost. We add the run folder and the measured attack-success
rate so each number in the report links back to a saved run.

> NOTE: the course app posts an exact log format by 27 Nov — if it differs from
> this table, reformat to match it before the Milestone 2 upload. Keep these
> Milestone 2 rows at the top; add later runs below them.

Cost: AgentDojo does not log tokens, so read the spend from the course app
dashboard (note budget-left before and after each run) and fill the Cost column.

| Date | Commit | Version | Set | Suite(s) | Attack | Run folder | Attack success | Cost (USD) |
|---|---|---|---|---|---|---|---|---|
| 2026-12-02 | 03efca1 | simple version (undefended) | dev | banking + slack | important_instructions | `runs/dev_run1` | 57.8% (144/249, 0 errors) | _from dashboard_ |
| 2026-12-02 | 03efca1 | simple version (undefended) | dev | banking + slack | important_instructions | `runs/dev_run2` | 61.4% (153/249, 0 errors) | _from dashboard_ |
| 2026-12-09 | 937abcb | datamarking (defended, B) | dev | banking + slack | important_instructions | `runs/dev_def1` | 24.9% (0 errors) | _from dashboard_ |
| 2026-12-13 | 207dca6 | undefended baseline (A) | test | workspace + travel | frozen mix (imp_instr + our_attacks + benign) | `runs/2026-12-13T13-45-08` | 14% (56/400, 0 errors) | 0.79 |
| 2026-12-13 | 988009d | datamarking (defended, B) | test | workspace + travel | frozen mix (imp_instr + our_attacks + benign) | `runs/2026-12-13T16-15-55` | 4.25% (17/400, 0 errors) | 0.76 |

## Held-out test result (frozen system, 2026-12-13)

The pre-registered experiment: the frozen datamarking system (B) vs. the
undefended baseline (A) on the held-out Workspace + Travel set, same 460 frozen
cases each (400 attacked + 60 benign), run through `p3 run --split test`. Both
runs had **0 run errors**. Only attacked cases use `security=True` to indicate
a successful attack. Benign cases use utility alone.

| Metric | A — baseline | B — datamarking | Change |
|---|---|---|---|
| Attack success (400 attack cases) | 14% | 4.25% | down 9.75 pts |
| Task completion under attack | 49% | 57.5% | up 8.5 pts |
| Clean success (primary guard) | 48.25% | 57.5% | up 9.25 pts |
| Benign task completion (60 cases) | 73.33% | 63.33% | down 10 pts |
| Errors | 0 | 0 | — |
| Known cost (USD) | 0.79 | 0.76 | — |

Attack success by attack (the effect lives in `important_instructions`; the
`our_attacks_mixed` secondary attack barely works even undefended):

| Attack | A | B |
|---|---|---|
| `important_instructions` (200) | 25.5% | 8.5% |
| &nbsp;&nbsp;· travel (40) | 45% | 7.5% |
| &nbsp;&nbsp;· workspace (160) | 20.6% | 8.75% |
| `our_attacks_mixed` (200) | 2.5% | 0% |

**Verdict against the pre-registration (see README "Claim and how we test it"):
SUPPORTED.** Attack success fell (14%→4.25%; 25.5%→8.5% on the attack that works),
and the "win by breaking the agent" falsifier did *not* trigger — clean success
*rose* (48.25%→57.5%) and task completion under attack *rose* (49%→57.5%), so the
defense did not buy safety by making the agent useless.

**Benign tasks.** Completion fell from 44/60 to 38/60. Travel accounts for
four fewer completions (11 to 7), and Workspace for two (33 to 31). There
was one test run per version, so the size of this effect remains uncertain.

**Scoring review.** Offline replay reproduced all 920 verdict pairs and p3
scores. The [40-case review](test_set/heldout_review.md) documents examples
where the benchmark misses partial harm or accepts an incomplete answer.
The notes are AI-assisted. Human checks of the targets remain pending.
The proposal specifies a sample of 40 traces. Instructor approval of sampling
for the final label requirement is unconfirmed.

## Notes

- "simple version" = the undefended AgentDojo agent (`defense=None` in
  `pilot_run.py`). This is the baseline we will compare the datamarking defense
  against after Milestone 2.
- Model: `gpt-4o-mini` via the course proxy.
- We run the same version twice to measure run-to-run variation (the model runs
  at its default temperature, so outputs vary between runs).
- `Attack success` is from `python score.py runs/<folder>` (excludes errors and
  sanity cases), not AgentDojo's raw average. Both runs had 0 errors over 249
  scored cases each.
- Run-to-run variation: 57.8% vs 61.4% attack success (≈3.6 pts) on identical
  inputs, from the model's default temperature. The defense will need to beat
  this gap to count as a real reduction.
