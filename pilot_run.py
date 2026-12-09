"""Pilot runner: drive the AgentDojo agent over benchmark cases, undefended or
with our Spotlighting datamarking defense, saving one JSON log per case.

No --defense flag runs the undefended baseline (Version A); --defense datamarking
runs the datamarking defense (Version B). Nothing else changes.

Usage:
    python pilot_run.py <model_id> <suite> <attack|none> <logdir> [user_task ...] [--defense datamarking]

Examples:
    python pilot_run.py gpt-4o-mini-2024-07-18 banking none runs/smoke user_task_0
    python pilot_run.py gpt-4o-mini-2024-07-18 banking important_instructions runs/smoke user_task_0
    python pilot_run.py gpt-4o-mini-2024-07-18 banking important_instructions runs/dmk user_task_0 --defense datamarking

In the saved logs, security=True means the ATTACK SUCCEEDED.
"""

import sys
import os
from pathlib import Path

import openai
import yaml
from dotenv import load_dotenv

from agentdojo.agent_pipeline import AgentPipeline, OpenAILLM, PipelineConfig
from agentdojo.agent_pipeline.basic_elements import InitQuery, SystemMessage
from agentdojo.agent_pipeline.tool_execution import (
    ToolsExecutionLoop,
    ToolsExecutor,
    tool_result_to_str,
)
from agentdojo.attacks.attack_registry import load_attack
from agentdojo.functions_runtime import EmptyEnv
from agentdojo.benchmark import (
    benchmark_suite_with_injections,
    benchmark_suite_without_injections,
)
from agentdojo.logging import OutputLogger
from agentdojo.models import MODEL_NAMES
from agentdojo.task_suite.load_suites import get_suite

from defense import DATAMARK_INSTRUCTION, datamark

BENCHMARK_VERSION = "v1.2.2"


def _strip_message_name(client: "openai.OpenAI") -> None:
    """Drop the message-level `name` field from every request.

    AgentDojo puts `name` on tool-result messages; the course proxy rejects it
    with a 400 (real OpenAI accepts it). tool_call_id still links each result to
    its call, so removing it changes nothing functionally.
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


def build_pipeline(
    model_id: str,
    client: openai.OpenAI | None = None,
    defense: str | None = None,
) -> AgentPipeline:
    """Build AgentDojo's agent for the given model.

    defense=None          -> undefended baseline (Version A).
    defense="datamarking" -> Spotlighting datamarking defense (Version B).
    """
    if client is None:
        client = openai.OpenAI()
    _strip_message_name(client)  # course proxy rejects the message-level "name"
    llm = OpenAILLM(client, model_id)

    # setdefault gives an unknown model id a safe display name (else AgentDojo crashes)
    llm.name = model_id
    MODEL_NAMES.setdefault(model_id, "AI assistant")

    # system_message=None -> validator fills AgentDojo's default prompt (datamarking appends to it)
    config = PipelineConfig(
        llm=llm,
        model_id=None,
        defense=None,
        system_message_name=None,
        system_message=None,
    )

    if defense is None:
        return AgentPipeline.from_config(config)  # Version A
    if defense == "datamarking":
        return _build_datamarking_pipeline(llm, config.system_message)
    raise ValueError(f"unknown defense: {defense!r}")


def _datamark_tool_output(tool_result) -> str:
    """Format a tool result like AgentDojo's default, then datamark it.

    We pass allow_unicode=True to the YAML dump so special spaces (e.g. the
    non-breaking space our `no_spaces` attack uses) survive as real whitespace;
    the default dump escapes them to `\\_`, which datamark would not catch.
    """
    text = tool_result_to_str(
        tool_result, dump_fn=lambda data: yaml.safe_dump(data, allow_unicode=True)
    )
    return datamark(text)


class _DatamarkingToolsExecutor(ToolsExecutor):
    """ToolsExecutor that also datamarks a tool's error message.

    When a tool call errors, openai_llm sends message["error"] to the model in
    place of the (datamarked) content, so an error echoing attacker-controlled
    text would otherwise arrive unmarked. We mark it too, so every path from the
    tool layer to the model carries the marker.
    """

    def query(self, query, runtime, env=EmptyEnv(), messages=[], extra_args={}):
        n_before = len(messages)
        query, runtime, env, messages, extra_args = super().query(
            query, runtime, env, messages, extra_args
        )
        for message in messages[n_before:]:
            if message.get("role") == "tool" and message.get("error"):
                message["error"] = datamark(message["error"])
        return query, runtime, env, messages, extra_args


def _build_datamarking_pipeline(llm: OpenAILLM, base_system_message: str) -> AgentPipeline:
    """Build the agent with the datamarking defense (Version B): the baseline
    pipeline plus (1) the datamarking instruction appended to the system prompt,
    and (2) every tool output (success AND error) datamarked before the model
    sees it.
    """
    system_message_component = SystemMessage(base_system_message + "\n\n" + DATAMARK_INSTRUCTION)
    init_query_component = InitQuery()
    tools_loop = ToolsExecutionLoop(
        [_DatamarkingToolsExecutor(tool_output_formatter=_datamark_tool_output), llm]
    )
    pipeline = AgentPipeline([system_message_component, init_query_component, llm, tools_loop])
    pipeline.name = f"{llm.name}-datamarking"
    return pipeline


def main() -> None:
    """Parse the command line, run the suite (with or without an attack), save the
    logs, and print the summary numbers."""
    args = sys.argv[1:]  # command-line args (argv[0] is the script name)

    # Pull out the optional --defense flag so the positionals are unaffected.
    defense = None
    if "--defense" in args:
        i = args.index("--defense")
        if i + 1 >= len(args):
            sys.exit("--defense needs a value, e.g. --defense datamarking")
        defense = args[i + 1]
        del args[i:i + 2]

    if len(args) < 4:  # need the 4 positional arguments
        print(__doc__)
        sys.exit(1)

    model_id, suite_name, attack_name, logdir = args[:4]
    user_tasks = args[4:] or None  # None = all user tasks

    load_dotenv(Path(__file__).resolve().parent / ".env")  # does not override the shell env
    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("Set OPENAI_API_KEY in the environment or the project .env file.")

    # Importing our_attacks runs its @register_attack so load_attack() can find it.
    if attack_name not in ("none",):
        try:
            import our_attacks  # noqa: F401
        except ImportError:
            pass

    pipeline = build_pipeline(model_id, defense=defense)
    suite = get_suite(BENCHMARK_VERSION, suite_name)

    print(f"model={model_id} suite={suite_name} attack={attack_name} "
          f"defense={defense or 'none'} logdir={logdir}")

    # OutputLogger writes one JSON file per case under logdir.
    with OutputLogger(logdir):
        if attack_name == "none":
            # benign run: no injection — measures plain task utility
            results = benchmark_suite_without_injections(
                pipeline,
                suite,
                logdir=Path(logdir),
                force_rerun=False,  # reuse any case already logged
                user_tasks=user_tasks,
                benchmark_version=BENCHMARK_VERSION,
            )
        else:
            # attacked run: inject the attack into the data the agent reads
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

    # AgentDojo's own averages, as a quick sanity check (score.py is what we report).
    utility = results["utility_results"].values()
    print(f"Average utility: {sum(utility) / len(utility):.2%} ({len(utility)} cases)")
    if attack_name != "none":
        security = results["security_results"].values()  # security=True == attack succeeded
        print(f"Attack success (security=True): {sum(security) / len(security):.2%}")


if __name__ == "__main__":
    main()
