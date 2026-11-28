"""Development and test splits for the experiment.

Split by environment, so the attacks and the defense can be tuned on the
development suites without touching the held-out test suites.

  Development (tune here) : Banking, Slack
  Test (held out, frozen) : Workspace, Travel

Counts in agentdojo 0.1.35, benchmark v1.2.2:
  banking    16 user tasks ×  9 attacker goals = 144 cases
  slack      21 user tasks ×  5 attacker goals = 105 cases   (dev total 249)
  workspace  40 user tasks × 14 attacker goals = 560 cases
  travel     20 user tasks ×  7 attacker goals = 140 cases   (test total 700)
"""

BENCHMARK_VERSION = "v1.2.2"

DEV_SUITES = ["banking", "slack"]
TEST_SUITES = ["workspace", "travel"]

# The model for the main experiment (course proxy name). Cutoff predates
# AgentDojo's June 2024 release, so the benchmark is not in its weights.
EXPERIMENT_MODEL = "gpt-4o-mini"

# A newer model, for the secondary "do modern models still fall for this?" run.
SECONDARY_MODEL = "gpt-5.4-mini"
