"""The rag_eval dataset. Its examples are the rows of the rag_eval sheet in tests/eval_examples.xlsx.

Columns: question, answer, topic, source_file_1, source_page_1, source_file_2, source_page_2.
A source is the PDF file name and the page that holds the answer. Use PDF page numbers
starting at 1, as stored by the ingestion pipeline. Leave the source columns empty for a
question the PDFs cannot answer.
"""

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from langsmith import Client
from langsmith.utils import LangSmithNotFoundError

# Lets this file also run as a script, not only with python -m from the backend folder.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.eval_examples import read_rows  # noqa: E402


DATASET_NAME = "rag_eval"


def load_examples() -> list[dict]:
    examples = []
    for where, row in read_rows(DATASET_NAME):
        if not (row["question"] and row["answer"] and row["topic"]):
            raise ValueError(f"{where}: question, answer and topic are required")

        sources = []
        for number in (1, 2):
            file_name, page = row[f"source_file_{number}"], row[f"source_page_{number}"]
            if not file_name and not page:
                continue
            if not file_name or not (page or "").replace(".0", "").isdigit():
                raise ValueError(f"{where}: source {number} needs a file name and a whole page number")
            sources.append({"file_name": file_name, "page": int(float(page))})
        examples.append({
            "inputs": {"question": row["question"]},
            "outputs": {"answer": row["answer"], "sources": sources},
            "metadata": {"topic": row["topic"], "answerable": bool(sources)},
        })
    return examples


EXAMPLES = load_examples()


def publish_dataset(client: Client) -> int:
    try:
        dataset = client.read_dataset(dataset_name=DATASET_NAME)
    except LangSmithNotFoundError:
        dataset = client.create_dataset(
            DATASET_NAME,
            description="Cervical screening RAG questions grounded in the project's PDFs.",
        )
        existing_questions = []
    else:
        existing_questions = [
            item.inputs.get("question")
            for item in client.list_examples(dataset_id=dataset.id)
        ]

    new_examples = [
        item for item in EXAMPLES if item["inputs"]["question"] not in existing_questions
    ]
    if new_examples:
        client.create_examples(dataset_id=dataset.id, examples=new_examples)
    return len(new_examples)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the LangSmith rag_eval dataset.")
    parser.add_argument("--dry-run", action="store_true", help="Print the dataset as JSON.")
    args = parser.parse_args()

    if args.dry_run:
        print(json.dumps(EXAMPLES, indent=2))
        return

    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    if not os.getenv("LANGSMITH_API_KEY", "").strip():
        parser.error("Set LANGSMITH_API_KEY in backend/.env or the environment.")

    added = publish_dataset(Client())
    print(f"{DATASET_NAME}: added {added} of {len(EXAMPLES)} examples.")


if __name__ == "__main__":
    main()
