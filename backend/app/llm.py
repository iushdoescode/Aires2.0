"""One function the rest of the app uses: ask the LLM for JSON."""
import json
import re

import anthropic
import httpx

from .config import get_settings


class LLMError(RuntimeError):
    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        # False for rate limits and timeouts: trying again straight away only makes the user wait longer
        self.retryable = retryable


def llm_configured() -> bool:
    s = get_settings()
    return bool(s.anthropic_api_key) if s.llm_provider == "anthropic" else bool(s.groq_api_key)


def _parse_json(text: str) -> dict | list:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1)
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    try:
        return json.loads(text[min(starts) if starts else 0 :])
    except json.JSONDecodeError as e:
        raise LLMError(f"Model returned invalid JSON: {e}") from e


def _groq(system: str, user: str, temperature: float = 0.7, timeout: float = 60) -> str:
    s = get_settings()
    try:
        res = httpx.post(
            f"{s.groq_base_url}/chat/completions",
            headers={"Authorization": f"Bearer {s.groq_api_key}"},
            json={
                "model": s.groq_model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_object"},
                "temperature": temperature,
            },
            timeout=timeout,
        )
    except httpx.TimeoutException as e:
        raise LLMError("The AI took too long to answer.", retryable=False) from e
    if res.status_code >= 400:
        raise LLMError(f"Groq error {res.status_code}: {res.text[:300]}", retryable=res.status_code not in (429, 503))
    return res.json()["choices"][0]["message"]["content"]


_anthropic_client: anthropic.Anthropic | None = None


def _anthropic(system: str, user: str) -> str:
    global _anthropic_client
    s = get_settings()
    if _anthropic_client is None:
        _anthropic_client = anthropic.Anthropic(api_key=s.anthropic_api_key)
    try:
        response = _anthropic_client.beta.messages.create(
            model=s.anthropic_model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "low"},
            # If the model declines, the API retries on a fallback model within the same call
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.RateLimitError as e:
        raise LLMError("Claude rate limit hit, try again shortly.") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"Claude error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("Couldn't reach the Claude API.") from e
    if response.stop_reason == "refusal":
        raise LLMError("The model declined this request.")
    return "".join(b.text for b in response.content if b.type == "text")


def complete_json(system: str, user: str, temperature: float = 0.7, timeout: float = 60) -> dict | list:
    s = get_settings()
    system = system + "\n\nRespond with a single JSON object only. No markdown, no commentary."
    raw = _anthropic(system, user) if s.llm_provider == "anthropic" else _groq(system, user, temperature, timeout)
    return _parse_json(raw)
