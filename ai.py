"""Multi-provider free AI client with automatic fallback.

Order: Gemini -> Groq -> OpenRouter. Only providers with a key set are used.
All calls go through plain HTTP (httpx) to keep dependencies minimal.
"""
import json
import re

import httpx

import config

_TIMEOUT = httpx.Timeout(180.0, connect=15.0)


def _gemini_call(prompt: str, system: str, json_mode: bool) -> str:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{config.GEMINI_MODEL}:generateContent?key={config.GEMINI_API_KEY}"
    )
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.3, "maxOutputTokens": 8192},
    }
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    if json_mode:
        payload["generationConfig"]["responseMimeType"] = "application/json"
    r = httpx.post(url, json=payload, timeout=_TIMEOUT)
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def _openai_style_call(
    base_url: str, model: str, key: str, prompt: str, system: str, json_mode: bool
) -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    body = {"model": model, "messages": messages, "temperature": 0.3}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    r = httpx.post(
        base_url,
        json=body,
        headers={"Authorization": f"Bearer {key}"},
        timeout=_TIMEOUT,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def _providers() -> list:
    """Returns [(name, callable)] for every provider with a configured key."""
    out = []
    if config.GEMINI_API_KEY:
        out.append(("gemini", _gemini_call))
    if config.GROQ_API_KEY:
        out.append(
            (
                "groq",
                lambda p, s, j: _openai_style_call(
                    "https://api.groq.com/openai/v1/chat/completions",
                    config.GROQ_MODEL,
                    config.GROQ_API_KEY,
                    p,
                    s,
                    j,
                ),
            )
        )
    if config.OPENROUTER_API_KEY:
        out.append(
            (
                "openrouter",
                lambda p, s, j: _openai_style_call(
                    "https://openrouter.ai/api/v1/chat/completions",
                    config.OPENROUTER_MODEL,
                    config.OPENROUTER_API_KEY,
                    p,
                    s,
                    j,
                ),
            )
        )
    return out


def provider_status() -> list:
    return [name for name, _ in _providers()]


def chat(prompt: str, system: str = "", json_mode: bool = False) -> tuple:
    """Runs the prompt through the first working provider.

    Returns (provider_name, text). Raises RuntimeError if all providers fail.
    """
    errors = []
    for name, fn in _providers():
        try:
            return name, fn(prompt, system, json_mode)
        except Exception as e:  # noqa: BLE001 — try the next provider
            errors.append(f"{name}: {e}")
    raise RuntimeError("All AI providers failed. " + " | ".join(errors))


def parse_json(text: str):
    """Tolerant JSON parse: strips markdown fences and stray prose."""
    text = text.strip()
    text = re.sub(r"^```(json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    # If the model wrapped JSON in prose, grab the outermost braces block.
    if not text.startswith("{"):
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            text = m.group(0)
    return json.loads(text)
