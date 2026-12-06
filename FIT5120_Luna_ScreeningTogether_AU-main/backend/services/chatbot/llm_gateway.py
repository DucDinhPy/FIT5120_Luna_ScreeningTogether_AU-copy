"""LiteLLM gateway for the support chatbot.

Every chat and embedding call in this package goes through LiteLLM. The chat
model is published under one Router alias with ordered fallbacks, so callers
never name a provider and models change through configuration.
"""

import logging
import os
from datetime import datetime
from functools import lru_cache
from typing import Any

# Use the pricing table bundled with LiteLLM instead of downloading it at import.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

import litellm
from langchain_litellm import ChatLiteLLMRouter, LiteLLMEmbeddings
from litellm import Router
from litellm.exceptions import LITELLM_EXCEPTION_TYPES
from litellm.types.router import RetryPolicy, RouterRateLimitError
from pydantic import SecretStr

from config import settings


logger = logging.getLogger(__name__)
litellm.suppress_debug_info = True

CHAT_MODEL_ALIAS = "support-chat"
CHAT_TIMEOUT_SECONDS = 15.0
CHAT_MAX_TOKENS = 1000
GUARD_MODEL_ALIAS = "support-guard"
GUARD_MODEL = "groq/openai/gpt-oss-safeguard-20b"
GUARD_TIMEOUT_SECONDS = 5.0
GUARD_MAX_TOKENS = 200
EMBEDDING_TIMEOUT_SECONDS = 20.0
LOW_REASONING_MODELS = ("groq/openai/gpt-oss-20b", "groq/openai/gpt-oss-120b", GUARD_MODEL)
# The Router raises RouterRateLimitError while a model with a bad key or name is in cooldown.
GATEWAY_ERRORS: tuple[type[Exception], ...] = (*LITELLM_EXCEPTION_TYPES, RouterRateLimitError)


def _log_usage(kwargs: dict, response: Any, start_time: datetime, end_time: datetime) -> None:
    """Log model, tokens, latency and cost of a finished call. Prompts are never logged."""
    usage = getattr(response, "usage", None)
    logger.info(
        "LLM call: type=%s, model=%s, input_tokens=%s, output_tokens=%s, "
        "latency_ms=%d, cost_usd=%s",
        kwargs.get("call_type"),
        kwargs.get("model"),
        getattr(usage, "prompt_tokens", None),
        getattr(usage, "completion_tokens", None),
        (end_time - start_time).total_seconds() * 1000,
        kwargs.get("response_cost"),
    )


litellm.success_callback.append(_log_usage)


def _secret(value: SecretStr | None) -> str | None:
    return (value.get_secret_value().strip() or None) if value else None


def _deployment(alias: str, model: str, **extra: Any) -> dict:
    params: dict[str, Any] = {"model": model, **extra}
    # Other providers read their own environment variable, e.g. OPENAI_API_KEY.
    provider_keys = {"groq": settings.groq_api_key, "gemini": settings.gemini_api_key}
    api_key = _secret(provider_keys.get(model.split("/", 1)[0]))
    if api_key:
        params["api_key"] = api_key
    if model in LOW_REASONING_MODELS:
        params["reasoning_effort"] = "low"
    return {"model_name": alias, "litellm_params": params}


@lru_cache(maxsize=1)
def _chat_router() -> Router:
    primary = f"groq/{settings.groq_chat_model.strip()}"
    fallback_models = list(dict.fromkeys(
        model.strip()
        for model in settings.support_chat_fallback_models
        if model.strip() and model.strip() != primary
    ))
    fallback_aliases = [
        f"{CHAT_MODEL_ALIAS}-fallback-{index}"
        for index in range(1, len(fallback_models) + 1)
    ]
    return Router(
        model_list=[
            _deployment(CHAT_MODEL_ALIAS, primary),
            *map(_deployment, fallback_aliases, fallback_models),
            _deployment(GUARD_MODEL_ALIAS, GUARD_MODEL, timeout=GUARD_TIMEOUT_SECONDS),
        ],
        fallbacks=[{CHAT_MODEL_ALIAS: fallback_aliases}] if fallback_aliases else [],
        timeout=CHAT_TIMEOUT_SECONDS,
       
        num_retries=1,
        retry_policy=RetryPolicy(
            RateLimitErrorRetries=0,
            TimeoutErrorRetries=0,
            AuthenticationErrorRetries=0,
            BadRequestErrorRetries=0,
            NotFoundErrorRetries=0,
            ContentPolicyViolationErrorRetries=0,
        ),
    )


def get_chat_model() -> ChatLiteLLMRouter:
    """Return the support chat model, served by the Router with its fallbacks."""
    return ChatLiteLLMRouter(
        router=_chat_router(),
        model=CHAT_MODEL_ALIAS,
        max_tokens=CHAT_MAX_TOKENS,
        temperature=1.0,
    )


def get_guard_model() -> ChatLiteLLMRouter:
    """Return the safety classifier that screens user messages. It has no fallback."""
    return ChatLiteLLMRouter(
        router=_chat_router(),
        model=GUARD_MODEL_ALIAS,
        max_tokens=GUARD_MAX_TOKENS,
        temperature=0.0,
    )


def is_temporary_failure(exc: Exception) -> bool:
    """Whether a gateway error is a rate limit, timeout or provider outage."""
    status = getattr(exc, "status_code", None)
    return isinstance(status, int) and (status in (408, 429) or status >= 500)


def build_embeddings(
    task_type: str, *, dimensions: int | None = None, title: str | None = None
) -> LiteLLMEmbeddings:
    """Return the Gemini embedding model for one task type, called through LiteLLM.

    Gemini uses the document title only with the RETRIEVAL_DOCUMENT task type.
    """
    api_key = _secret(settings.gemini_api_key)
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    model = settings.rag_embedding_model.strip().removeprefix("models/")
    model_kwargs = {"task_type": task_type}
    if title:
        model_kwargs["title"] = title
    return LiteLLMEmbeddings(
        model=f"gemini/{model}",
        api_key=api_key,
        dimensions=dimensions,
        request_timeout=EMBEDDING_TIMEOUT_SECONDS,
        max_retries=2,
        model_kwargs=model_kwargs,
    )
