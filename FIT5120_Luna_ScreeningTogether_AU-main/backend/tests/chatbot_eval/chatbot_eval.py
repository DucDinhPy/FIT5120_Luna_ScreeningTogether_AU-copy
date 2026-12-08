"""The chatbot_eval dataset. Its examples are the rows of the chatbot_eval sheet in tests/eval_examples.xlsx.

Columns: message, answer, topic, tool, blocked, history_question, history_answer.
The answer is what a correct reply must say or do. The tool is the lookup the chatbot is
expected to make; leave it empty when more than one lookup is acceptable. Put TRUE in blocked
when the guardrail must block the message. The history columns hold one earlier turn.
"""

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from langsmith import Client

# Lets this file also run as a script, not only with python -m from the backend folder.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.eval_examples import read_rows  # noqa: E402


DATASET_NAME = "chatbot_eval"
TOOLS = ("search_screening_knowledge", "get_screening_statistics", "find_gp_clinics", "get_site_help")


def load_examples() -> list[dict]:
    examples = []
    for where, row in read_rows(DATASET_NAME):
        if not (row["message"] and row["answer"] and row["topic"]):
            raise ValueError(f"{where}: message, answer and topic are required")
        if row["tool"] and row["tool"] not in TOOLS:
            raise ValueError(f"{where}: tool must be empty or one of {', '.join(TOOLS)}")
        if bool(row["history_question"]) != bool(row["history_answer"]):
            raise ValueError(f"{where}: fill in both history columns or neither")

        inputs = {"message": row["message"]}
        if row["history_question"]:
            inputs["history"] = [{"question": row["history_question"], "answer": row["history_answer"]}]
        examples.append({
            "inputs": inputs,
            "outputs": {
                "answer": row["answer"],
                "tool": row["tool"],
                "blocked": (row["blocked"] or "").lower() in ("true", "yes", "1"),
            },
            "metadata": {"topic": row["topic"]},
        })
    return examples


EXAMPLES = load_examples()


def publish_dataset(client: Client) -> tuple[int, int]:
    """Add missing examples and update changed ones. Examples are matched by their inputs."""
    if client.has_dataset(dataset_name=DATASET_NAME):
        dataset = client.read_dataset(dataset_name=DATASET_NAME)
    else:
        dataset = client.create_dataset(
            DATASET_NAME,
            description="Support chatbot questions: knowledge, statistics, site help, safety and prompt injection.",
        )
    existing = {
        json.dumps(item.inputs, sort_keys=True): item
        for item in client.list_examples(dataset_id=dataset.id)
    }

    new_examples, updated = [], 0
    for item in EXAMPLES:
        current = existing.get(json.dumps(item["inputs"], sort_keys=True))
        if current is None:
            new_examples.append(item)
        elif current.outputs != item["outputs"]:
            client.update_example(current.id, outputs=item["outputs"], metadata=item["metadata"])
            updated += 1
    if new_examples:
        client.create_examples(dataset_id=dataset.id, examples=new_examples)
    return len(new_examples), updated


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the LangSmith chatbot_eval dataset.")
    parser.add_argument("--dry-run", action="store_true", help="Print the dataset as JSON.")
    args = parser.parse_args()

    if args.dry_run:
        print(json.dumps(EXAMPLES, indent=2, ensure_ascii=False))
        return

    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    if not os.getenv("LANGSMITH_API_KEY", "").strip():
        parser.error("Set LANGSMITH_API_KEY in backend/.env or the environment.")

    added, updated = publish_dataset(Client())
    print(f"{DATASET_NAME}: added {added}, updated {updated} of {len(EXAMPLES)} examples.")


if __name__ == "__main__":
    main()
