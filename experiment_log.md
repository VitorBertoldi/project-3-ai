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
