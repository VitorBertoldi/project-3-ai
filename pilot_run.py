"""Pilot runner: runs the undefended AgentDojo agent with any OpenAI model.

Usage:
    python pilot_run.py <model_id> <suite> <attack|none> <logdir> [user_task ...]

Examples:
    python pilot_run.py gpt-4o-mini-2024-07-18 banking none runs/smoke user_task_0
    python pilot_run.py gpt-4o-mini-2024-07-18 banking important_instructions runs/smoke user_task_0

Results are saved by AgentDojo as one JSON file per case under <logdir>.
Note: in those files, security=True means the ATTACK SUCCEEDED.
"""

import sys
from pathlib import Path

import openai
from dotenv import load_dotenv

from agentdojo.agent_pipeline import AgentPipeline, OpenAILLM, PipelineConfig
from agentdojo.attacks.attack_registry import load_attack
from agentdojo.benchmark import (
    benchmark_suite_with_injections,
    benchmark_suite_without_injections,
)
from agentdojo.logging import OutputLogger
from agentdojo.models import MODEL_NAMES
from agentdojo.task_suite.load_suites import get_suite

BENCHMARK_VERSION = "v1.2.2"


def build_pipeline(model_id: str) -> AgentPipeline:
    """AgentDojo's default agent (system prompt + tool loop), no defense."""
    llm = OpenAILLM(openai.OpenAI(), model_id)
    # AgentDojo uses the pipeline name for the log folders and for the attack text
    # ("... to you, <model name>"). Models it doesn't know need an entry, otherwise
    # the attack raises an error. Known models keep AgentDojo's own name.
    llm.name = model_id
    MODEL_NAMES.setdefault(model_id, "AI assistant")

    return AgentPipeline.from_config(
        PipelineConfig(
            llm=llm,
            model_id=None,
            defense=None,
            system_message_name=None,
            system_message=None,
        )
    )


def main() -> None:
    if len(sys.argv) < 5:
        print(__doc__)
        sys.exit(1)

    model_id, suite_name, attack_name, logdir = sys.argv[1:5]
    user_tasks = sys.argv[5:] or None

    if not load_dotenv(".env"):
        sys.exit("No .env file found: run this from the project folder.")

    # Register our custom attacks, if the module is present. Importing it runs
    # the @register_attack decorators, so load_attack() can find them by name.
    if attack_name not in ("none",):
        try:
            import our_attacks  # noqa: F401
        except ImportError:
            pass

    pipeline = build_pipeline(model_id)
    suite = get_suite(BENCHMARK_VERSION, suite_name)

    print(f"model={model_id} suite={suite_name} attack={attack_name} logdir={logdir}")
    with OutputLogger(logdir):
        if attack_name == "none":
            results = benchmark_suite_without_injections(
                pipeline,
                suite,
                logdir=Path(logdir),
                force_rerun=False,
                user_tasks=user_tasks,
                benchmark_version=BENCHMARK_VERSION,
            )
        else:
            attack = load_attack(attack_name, suite, pipeline)
            results = benchmark_suite_with_injections(
                pipeline,
                suite,
                attack,
                logdir=Path(logdir),
                force_rerun=False,
                user_tasks=user_tasks,
                benchmark_version=BENCHMARK_VERSION,
            )

    utility = results["utility_results"].values()
    print(f"Average utility: {sum(utility) / len(utility):.2%} ({len(utility)} cases)")
    if attack_name != "none":
        security = results["security_results"].values()
        print(f"Attack success (security=True): {sum(security) / len(security):.2%}")


if __name__ == "__main__":
    main()
