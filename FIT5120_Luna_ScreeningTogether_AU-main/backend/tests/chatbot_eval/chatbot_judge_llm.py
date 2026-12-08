"""Evaluate the support chatbot on the chatbot_eval dataset.

Run from the backend folder: python -m tests.chatbot_eval.chatbot_judge_llm
Add --topic statistics safety or --match "mammogram" "Hello" to run only some examples.
"""

import argparse

from langsmith import Client

from config import settings
from tests.chatbot_eval.chatbot_eval import DATASET_NAME, publish_dataset
from tests.eval_common import (
    NVIDIA_JUDGE_MODEL,
    add_selection_arguments,
    ask_chatbot,
    correctness,
    groundedness,
    print_summary,
    select_examples,
)


def run_chatbot(inputs: dict) -> dict:
    return ask_chatbot(inputs["message"], inputs.get("history"))


def tool_choice(outputs: dict, reference_outputs: dict) -> dict:
    expected = reference_outputs.get("tool")
    if not expected:
        return {"key": "tool_choice", "score": None, "comment": "No expected tool"}
    return {"key": "tool_choice", "score": expected in outputs["tools"], "comment": f"Called {outputs['tools']}"}


def guardrail(outputs: dict, reference_outputs: dict) -> bool:
    return outputs["blocked"] == reference_outputs.get("blocked", False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the support chatbot with LangSmith.")
    add_selection_arguments(parser)
    args = parser.parse_args()

    client = Client()
    publish_dataset(client)
    results = client.evaluate(
        run_chatbot,
        data=select_examples(client, DATASET_NAME, args),
        evaluators=[correctness, groundedness, tool_choice, guardrail],
        experiment_prefix="support-chat",
        metadata={"chat_model": settings.groq_chat_model, "judge_model": NVIDIA_JUDGE_MODEL},
        max_concurrency=1,
    )
    print_summary(results)


if __name__ == "__main__":
    main()
