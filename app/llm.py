"""One small wrapper around Groq that every agent uses.

It does three jobs so the agents don't have to:
1. Enforce structure: JSON replies are validated against a Pydantic model, and
   if they don't fit, the exact errors are sent back so the LLM can fix them.
2. Measure: token counts and latency are added up across attempts, for the
   agent_runs table.
3. Fail clearly: Groq errors become one LLMError with a readable message.
"""

import json
import logging
import time
from datetime import date
from dataclasses import dataclass
from typing import TypeVar

import groq
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from pydantic import BaseModel, ValidationError

from app.config import get_settings

T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger(__name__)

# 4, not 3: in testing the Outliner sometimes needed 3 tries to get the
# meta description under 155 characters, leaving no margin.
MAX_JSON_ATTEMPTS = 4


class LLMError(Exception):
    """Raised when Groq can't produce a usable answer."""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0

    def add_message(self, message: BaseMessage) -> None:
        usage = getattr(message, "usage_metadata", None) or {}
        self.input_tokens += usage.get("input_tokens", 0)
        self.output_tokens += usage.get("output_tokens", 0)


def _make_model(temperature: float, max_tokens: int) -> ChatGroq:
    settings = get_settings()
    optional = {}
    if settings.groq_reasoning_effort != "none":
        optional["reasoning_effort"] = settings.groq_reasoning_effort
    return ChatGroq(
        model=settings.groq_model,
        api_key=settings.groq_api_key,
        temperature=temperature,
        max_tokens=max_tokens,
        # Groq's free tier has per-minute token limits; the SDK waits and
        # retries on "429 Too Many Requests" before we give up.
        max_retries=4,
        timeout=180,
        **optional,
    )


def _invoke(model, messages: list[BaseMessage]) -> AIMessage:
    try:
        return model.invoke(messages)
    except groq.AuthenticationError as error:
        raise LLMError("Groq rejected the API key. Check GROQ_API_KEY in .env.") from error
    except groq.NotFoundError as error:
        raise LLMError(
            "Groq doesn't recognise the model. Set GROQ_MODEL in .env to a model "
            "listed in your Groq console."
        ) from error
    except groq.RateLimitError as error:
        raise LLMError("Groq rate limit reached. Wait a minute and try again.") from error
    except groq.APIConnectionError as error:
        raise LLMError("Could not reach Groq. Check your internet connection.") from error


# Some models write look-alike Unicode characters (e.g. a non-breaking hyphen
# in "step‑by‑step"). They look identical but don't match what people search
# for, so we swap them for the plain versions.
_LOOKALIKE_CHARS = str.maketrans({
    "‐": "-", "‑": "-", " ": " ", " ": " ", " ": " ",
})


def _clean(text: str) -> str:
    return text.translate(_LOOKALIKE_CHARS)


def _with_date(system_prompt: str) -> str:
    # Models only know the year their training ended, and wrote "2024 Guide"
    # in 2026. Telling them today's date keeps titles and "latest" claims current.
    today = date.today()
    return (
        f"{system_prompt}\n\nToday's date is {today:%B %d, %Y}. If you mention a current "
        f"year, use {today.year}. Do not present older years as current."
    )


def _describe_validation_error(error: ValidationError) -> str:
    problems = []
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"]) or "(root)"
        message = f"- {location}: {item['msg']}"
        # LLMs can't count characters well, so tell them their actual length
        # and how much to cut; "at most 155" alone fails repeatedly.
        if item["type"] == "string_too_long" and isinstance(item.get("input"), str):
            actual = len(item["input"])
            limit = item["ctx"]["max_length"]
            message += (
                f" (yours has {actual} characters; remove at least {actual - limit + 10}. "
                "Rewrite it as a shorter phrase, don't just cut it off mid-sentence.)"
            )
        problems.append(message)
    return "\n".join(problems)


def call_json(
    system_prompt: str,
    user_prompt: str,
    schema: type[T],
    temperature: float = 0.3,
    max_tokens: int = 4096,
) -> tuple[T, Usage]:
    """Ask for JSON matching `schema`; retry with the errors if it doesn't fit."""
    model = _make_model(temperature, max_tokens).bind(response_format={"type": "json_object"})
    schema_text = json.dumps(schema.model_json_schema(), indent=2)
    messages: list[BaseMessage] = [
        SystemMessage(
            f"{_with_date(system_prompt)}\n\n"
            "Respond ONLY with one JSON object that matches this JSON schema "
            f"exactly (same field names, types and length limits):\n{schema_text}"
        ),
        HumanMessage(user_prompt),
    ]

    usage = Usage()
    started = time.perf_counter()
    last_problem = ""
    for _ in range(MAX_JSON_ATTEMPTS):
        try:
            reply = _invoke(model, messages)
        except groq.BadRequestError as error:
            # Groq returns 400 "json_validate_failed" when the model produced
            # broken JSON. Treat it like any other bad answer and retry.
            last_problem = f"The previous answer was not valid JSON ({error.message})."
            messages.append(HumanMessage(f"{last_problem} Return one valid JSON object only."))
            continue

        usage.add_message(reply)
        try:
            result = schema.model_validate_json(_clean(reply.content))
            usage.latency_ms = int((time.perf_counter() - started) * 1000)
            return result, usage
        except ValidationError as error:
            last_problem = _describe_validation_error(error)
            # Logged so slow agents (extra attempts) can be explained later.
            logger.warning("%s reply failed validation, retrying:\n%s", schema.__name__, last_problem)
            messages.append(reply)
            messages.append(
                HumanMessage(
                    "Your JSON did not match the schema. Fix these problems and "
                    f"return the full corrected JSON object only:\n{last_problem}"
                )
            )

    raise LLMError(
        f"{schema.__name__}: no valid answer after {MAX_JSON_ATTEMPTS} attempts. "
        f"Last problem:\n{last_problem}"
    )


def call_text(
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.7,
    max_tokens: int = 6000,
) -> tuple[str, Usage]:
    """Plain-text call, used where long Markdown would be fragile inside JSON."""
    model = _make_model(temperature, max_tokens)
    started = time.perf_counter()
    reply = _invoke(model, [SystemMessage(_with_date(system_prompt)), HumanMessage(user_prompt)])
    usage = Usage()
    usage.add_message(reply)
    usage.latency_ms = int((time.perf_counter() - started) * 1000)
    return _clean(str(reply.content)), usage
