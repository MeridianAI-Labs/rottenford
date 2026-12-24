"""The two wire formats: OpenAI-compatible chat completions and Anthropic messages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .study import Model, Prompt

ANTHROPIC_VERSION = "2026-10-21"


@dataclass(frozen=True)
class Reply:
    text: str
    model: str | None
    stop_reason: str | None
    input_tokens: int | None
    output_tokens: int | None


def request(model: Model, prompt: Prompt, api_key: str | None) -> tuple[str, dict[str, str], dict[str, Any]]:
    """URL, headers and JSON body for one independent request."""
    user = {"role": "user", "content": prompt.text}
    headers = {"content-type": "application/json"}
    if model.provider == "anthropic":
        headers["anthropic-version"] = ANTHROPIC_VERSION
        if api_key:
            headers["x-api-key"] = api_key
        body: dict[str, Any] = {"model": model.model, "messages": [user], **model.params}
        if prompt.system:
            body["system"] = prompt.system
        return f"{model.base_url}/messages", headers | model.headers, body
    if api_key:
        headers["authorization"] = f"Bearer {api_key}"
    messages = [{"role": "system", "content": prompt.system}, user] if prompt.system else [user]
    body = {"model": model.model, "messages": messages, **model.params}
    return f"{model.base_url}/chat/completions", headers | model.headers, body


def _text(content: Any) -> str:
    """Some models answer with a list of parts, thinking included. Only the text parts are the answer."""
    if isinstance(content, list):
        return "".join(part["text"] for part in content if part["type"] == "text")
    if content is not None and not isinstance(content, str):
        raise TypeError(f"content is {type(content).__name__}")
    return content or ""


def parse(model: Model, data: dict[str, Any]) -> Reply:
    """Read a success. Raises KeyError, IndexError or TypeError if the shape is not the expected one."""
    usage = data.get("usage") or {}
    if model.provider == "anthropic":
        text = "".join(b["text"] for b in data["content"] if b["type"] == "text")
        return Reply(
            text=text,
            model=data.get("model"),
            stop_reason=data.get("stop_reason"),
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
        )
    choice = data["choices"][0]
    message = choice["message"]
    refusal = message.get("refusal")
    return Reply(
        text=_text(message.get("content")) or refusal or "",
        model=data.get("model"),
        stop_reason="refusal" if refusal else choice.get("finish_reason"),
        input_tokens=usage.get("prompt_tokens"),
        output_tokens=usage.get("completion_tokens"),
    )
