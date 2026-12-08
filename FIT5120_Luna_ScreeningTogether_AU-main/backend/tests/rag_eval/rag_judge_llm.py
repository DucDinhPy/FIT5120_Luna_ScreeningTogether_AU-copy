"""Evaluate retrieval and RAG answers on the rag_eval dataset.

Run from the backend folder: python -m tests.rag_eval.rag_judge_llm
Add --retrieval-only to check retrieval without calling the chatbot or the judge.
Add --topic results register or --match "colposcopy" to run only some examples.
"""

import argparse

from langsmith import Client

from config import settings
from services.chatbot.rag_retrieval import search_screening_knowledge
from tests.eval_common import (
    NVIDIA_JUDGE_MODEL,
    add_selection_arguments,
    ask_chatbot,
    correctness,
    groundedness,
    print_summary,
    select_examples,
)
from tests.rag_eval.rag_eval import DATASET_NAME, publish_dataset


def retrieve(inputs: dict) -> dict:
    return {
        "retrieved": [
            {
                "file_name": document.metadata["file_name"],
                "page": document.metadata["page_number"],
                "similarity": round(document.metadata["similarity"], 3),
            }
            for document in search_screening_knowledge(inputs["question"])
        ]
    }


def retrieve_and_answer(inputs: dict) -> dict:
    return {**retrieve(inputs), **ask_chatbot(inputs["question"])}


def retrieval_hit(outputs: dict, reference_outputs: dict) -> dict:
    expected = {(source["file_name"], source["page"]) for source in reference_outputs["sources"]}
    if not expected:
        return {"key": "retrieval_hit", "score": None, "comment": "Unanswerable question"}
    found = {(document["file_name"], document["page"]) for document in outputs["retrieved"]}
    return {"key": "retrieval_hit", "score": bool(expected & found)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the RAG pipeline with LangSmith.")
    parser.add_argument("--retrieval-only", action="store_true", help="Skip the chatbot and the judge.")
    add_selection_arguments(parser)
    args = parser.parse_args()

    client = Client()
    publish_dataset(client)
    results = client.evaluate(
        retrieve if args.retrieval_only else retrieve_and_answer,
        data=select_examples(client, DATASET_NAME, args),
        evaluators=[retrieval_hit] if args.retrieval_only else [retrieval_hit, correctness, groundedness],
        experiment_prefix="rag-retrieval" if args.retrieval_only else "rag",
        metadata={
            "embedding_model": settings.rag_embedding_model,
            "chat_model": settings.groq_chat_model,
            "judge_model": NVIDIA_JUDGE_MODEL,
        },
        max_concurrency=1,
    )
    print_summary(results)


if __name__ == "__main__":
    main()
