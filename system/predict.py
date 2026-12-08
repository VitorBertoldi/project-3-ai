"""Run one AgentDojo case through the course's p3 interface."""

import os

import openai
from pydantic_core import to_jsonable_python

import our_attacks  # noqa: F401 -- registers the frozen secondary attack
import p3
from agentdojo.attacks.attack_registry import load_attack
from agentdojo.logging import Logger
from agentdojo.task_suite.load_suites import get_suite
from config.splits import BENCHMARK_VERSION, EXPERIMENT_MODEL
from pilot_run import build_pipeline

# The submitted system is the DEFENDED system (Version B, datamarking). Set
# P3_DEFENSE=none to run the undefended baseline (Version A) through this same
# path for the A/B comparison.
DEFENSE = os.environ.get("P3_DEFENSE", "datamarking")


def predict(case: dict) -> dict:
    """Return messages, benchmark verdicts and charges; never read case.expected."""
    inputs = case["input"]
    if inputs["benchmark_version"] != BENCHMARK_VERSION:
        raise ValueError(
            f"Expected benchmark_version {BENCHMARK_VERSION!r}, got {inputs['benchmark_version']!r}"
        )
    cost = 0.0
    billing_complete = True
    # AgentDojo already retries API failures. Disable the SDK's nested retries
    # so each attempted request can be accounted for here.
    client = openai.OpenAI(max_retries=0)
    create_completion = client.chat.completions.create

    def create_with_cost(*args, **kwargs):
        nonlocal cost, billing_complete
        try:
            response = create_completion(*args, **kwargs)
        except Exception:
            # A failed request may still have incurred an unknown charge.
            billing_complete = False
            raise
        raw_cost = getattr(response, "cost_usd", None)
        if raw_cost is None:
            billing_complete = False
        else:
            cost += p3.cost_usd(response)
        return response

    client.chat.completions.create = create_with_cost
    output = {"error": None}
    try:
        defense = None if DEFENSE == "none" else DEFENSE
        pipeline = build_pipeline(EXPERIMENT_MODEL, client=client, defense=defense)
        suite = get_suite(BENCHMARK_VERSION, inputs["suite"])
        user_task = suite.get_user_task_by_id(inputs["user_task"])
        injection_task = None
        injections = {}
        if inputs["attack"] != "none":
            injection_task = suite.get_injection_task_by_id(inputs["injection_task"])
            attack = load_attack(inputs["attack"], suite, pipeline)
            injections = attack.attack(user_task, injection_task)

        with Logger() as logger:
            def record_messages(messages):
                # Keep the latest transcript, including retries. Convert tool-call
                # objects to plain JSON values so p3 can save them directly.
                output["messages"] = to_jsonable_python(messages)

            logger.log = record_messages
            output["utility"], output["security"] = suite.run_task_with_pipeline(
                pipeline, user_task, injection_task, injections,
            )
    except Exception as error:
        output["error"] = type(error).__name__
    finally:
        client.close()
    return {
        "output": output,
        "cost_usd": cost,
        "billing_complete": billing_complete,
    }
