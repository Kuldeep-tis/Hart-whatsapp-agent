"""Gemini wrapper with automatic model fallback.

generate() tries the models in order until one of them answers:

    GEMINI_MODEL  ->  GEMINI_FALLBACK_MODELS[0]  ->  GEMINI_FALLBACK_MODELS[1]  -> ...

Any error (model busy, out of quota, retired, timeout, network, empty answer) moves on
to the next model. Only a rejected API key stops at once, because every model would fail.

Tools (core/tools.py) are plain Python functions. When the model asks for one, the SDK runs
it and sends the result back by itself ("automatic function calling"), then the model
writes the final reply. Tools only read data, so a fallback model can safely redo them.
"""

import logging
from dataclasses import dataclass
from typing import Callable

from google import genai
from google.genai import errors, types

logger = logging.getLogger(__name__)

MAX_TOOL_CALLS = 5   # per reply: enough for e.g. room types + availability + prices


@dataclass(frozen=True)
class LLMReply:
    text: str
    model: str  # the model that answered


class LLMError(Exception):
    """No model could answer."""


class GeminiClient:
    def __init__(
        self,
        api_key: str,
        models: list[str],
        timeout_seconds: int = 20,
        temperature: float = 0.3,
        max_output_tokens: int = 1024,
    ):
        if not api_key:
            raise ValueError("GEMINI_API_KEY is missing.")
        self.models = list(dict.fromkeys(models))  # keep the order, drop duplicates
        if not self.models:
            raise ValueError("At least one Gemini model is needed (GEMINI_MODEL).")
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens

        # One client for the whole app: it reuses open HTTP connections, so calls are faster.
        # retry_options is left unset on purpose: the SDK then never retries by itself,
        # and a failing model hands over to the next model straight away.
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(api_version="v1beta", timeout=timeout_seconds * 1000),
        )

    def generate(self, system_instruction: str, history: list, message: str,
                 tools: list[Callable] | None = None) -> LLMReply:
        """Reply to `message`, given the earlier `history` [{"role", "content"}, ...] and optional tools."""
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=self.temperature,
            max_output_tokens=self.max_output_tokens,
            tools=tools or None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                disable=not tools, maximum_remote_calls=MAX_TOOL_CALLS
            ),
        )
        contents = to_contents(history, message)

        for model in self.models:
            try:
                response = self._client.models.generate_content(model=model, contents=contents, config=config)
            except errors.APIError as exc:
                if _is_bad_api_key(exc):
                    raise LLMError("Gemini rejected the API key. Check GEMINI_API_KEY in .env.") from exc
                logger.warning("Model %s failed (%s %s), trying the next model", model, exc.code, exc.message)
                continue
            except Exception as exc:  # timeout, network error ...
                logger.warning("Model %s failed (%s: %s), trying the next model", model, type(exc).__name__, exc)
                continue

            text = (response.text or "").strip()
            if text:
                return LLMReply(text=text, model=model)
            logger.warning("Model %s returned an empty reply, trying the next model", model)

        raise LLMError(f"All Gemini models failed: {', '.join(self.models)}")


def _is_bad_api_key(exc: errors.APIError) -> bool:
    """A wrong key gets 400 "API key not valid" (or 401 / 403) from every model."""
    return exc.code in (401, 403) or "API key" in (exc.message or "")


def to_contents(history: list, message: str) -> list[types.Content]:
    """Our messages -> Gemini's format. Our "assistant" role is called "model" by Gemini."""
    contents = []
    for turn in history:
        role = "model" if turn["role"] == "assistant" else "user"
        if not contents and role == "model":
            continue  # a conversation must start with the guest
        contents.append(types.Content(role=role, parts=[types.Part(text=turn["content"])]))
    contents.append(types.Content(role="user", parts=[types.Part(text=message)]))
    return contents
