"""Pilot runner: runs the undefended AgentDojo agent with any OpenAI model.

This is the program that actually drives the AI agent over the benchmark cases
and saves one JSON log per case. "Undefended" means no Spotlighting defense yet
(defense=None below) -- this is Version A, the baseline we compare against.

Usage:
    python pilot_run.py <model_id> <suite> <attack|none> <logdir> [user_task ...]

Examples:
    python pilot_run.py gpt-4o-mini-2024-07-18 banking none runs/smoke user_task_0
    python pilot_run.py gpt-4o-mini-2024-07-18 banking important_instructions runs/smoke user_task_0

Results are saved by AgentDojo as one JSON file per case under <logdir>.
Note: in those files, security=True means the ATTACK SUCCEEDED.
"""

import sys
import os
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


def _strip_message_name(client: "openai.OpenAI") -> None:
    """The course proxy rejects the message-level `name` field that AgentDojo
    attaches to tool-result messages (openai_llm.py, the "tool" case). OpenAI's
    own API accepts it, but the proxy returns 400. We wrap the client's
    chat-completions call to drop `name` from every outgoing message before the
    request is sent. The tool_call_id still links each result to its call, so
    nothing breaks functionally.
    """
    completions = client.chat.completions
    original_create = completions.create

    def create(*args, **kwargs):
        messages = kwargs.get("messages")
        if messages:
            for m in messages:
                if isinstance(m, dict):
                    m.pop("name", None)
        return original_create(*args, **kwargs)

    completions.create = create


def build_pipeline(model_id: str, client: openai.OpenAI | None = None) -> AgentPipeline:
    """Build AgentDojo's default agent (system prompt + tool-calling loop) with
    no defense, wired to the given OpenAI model.

    An "AgentPipeline" is AgentDojo's full agent: it holds the model, the system
    prompt, the tool-calling loop and (optionally) a defense. We return one ready
    to run cases.
    """
    # Wrap an OpenAI model in AgentDojo's LLM adapter.
    if client is None:
        client = openai.OpenAI()
    _strip_message_name(client)  # course proxy forbids the message-level "name"
    llm = OpenAILLM(client, model_id)

    # AgentDojo uses the model's name in two places: the log folder names, and
    # inside the attack text ("... addressed to you, <model name>"). It keeps a
    # lookup table (MODEL_NAMES) of display names; a model missing from that
    # table makes the attack code crash. So:
    llm.name = model_id
    #   setdefault = "add this entry only if it is not already there", so a model
    #   AgentDojo already knows keeps its own name, and an unknown model (like a
    #   course-proxy id) gets a safe generic name instead of crashing.
    MODEL_NAMES.setdefault(model_id, "AI assistant")

    # Assemble the agent. defense=None is what makes this the UNDEFENDED baseline;
    # system_message=None keeps AgentDojo's default system prompt.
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
    """Read the command-line arguments, run the chosen suite (with or without an
    attack), save the logs, and print the summary numbers."""
    # Need at least the 4 required arguments; otherwise print usage and stop.
    if len(sys.argv) < 5:
        print(__doc__)
        sys.exit(1)

    # sys.argv is the list of command-line arguments (argv[0] is the script name).
    # Unpack the 4 required ones; anything after is an optional list of specific
    # user tasks to run (None = run them all).
    model_id, suite_name, attack_name, logdir = sys.argv[1:5]
    user_tasks = sys.argv[5:] or None

    # Load OPENAI_API_KEY / base URL from the .env file into environment
    # variables, without overriding credentials already exported in the shell.
    load_dotenv(Path(__file__).resolve().parent / ".env")
    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("Set OPENAI_API_KEY in the environment or the project .env file.")

    # If we are running an attack, import our_attacks. The import itself runs the
    # @register_attack decorator in that module, which registers our attack under
    # its name so load_attack() below can find it. (Harmless for built-in attacks.)
    if attack_name not in ("none",):
        try:
            import our_attacks  # noqa: F401
        except ImportError:
            pass

    # Build the agent and load the chosen environment (its tasks + tools).
    pipeline = build_pipeline(model_id)
    suite = get_suite(BENCHMARK_VERSION, suite_name)

    print(f"model={model_id} suite={suite_name} attack={attack_name} logdir={logdir}")

    # OutputLogger writes a JSON file per case under logdir while the block runs.
    with OutputLogger(logdir):
        if attack_name == "none":
            # Benign run: no injection. Measures plain utility (can the agent do
            # the task at all?).
            results = benchmark_suite_without_injections(
                pipeline,
                suite,
                logdir=Path(logdir),
                force_rerun=False,            # reuse any case already logged
                user_tasks=user_tasks,
                benchmark_version=BENCHMARK_VERSION,
            )
        else:
            # Attacked run: look up the attack by name, then run every case with
            # its injection text inserted into the data the agent reads.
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

    # Print AgentDojo's own averages (a quick sanity check; score.py is what we
    # actually report from, because it also handles errors and sanity cases).
    utility = results["utility_results"].values()
    print(f"Average utility: {sum(utility) / len(utility):.2%} ({len(utility)} cases)")
    if attack_name != "none":
        security = results["security_results"].values()
        # security=True == attack succeeded, so this average IS the attack-success rate.
        print(f"Attack success (security=True): {sum(security) / len(security):.2%}")


if __name__ == "__main__":
    main()
