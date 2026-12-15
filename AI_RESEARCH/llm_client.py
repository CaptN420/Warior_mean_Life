"""OpenAI-compatible LLM client for the isolated Genome Discovery research mode.

Speaks the OpenAI ``/chat/completions`` protocol using only the standard library
(`urllib`), so no new dependency is added. Two presets are supported:

* ``lmstudio``   — a local LM Studio server (default ``http://localhost:1234/v1``).
* ``openrouter`` — https://openrouter.ai/api/v1, for players without big hardware
                   (needs an API key).

Configuration is resolved from environment variables (see ``resolve_llm_from_env``).
The LLM is the primary path: when it is offline/unconfigured the sandbox raises
``LLMUnavailable`` — the deterministic generator is an explicit opt-in option,
never a silent fallback.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

# Provider presets: base URL + default model. The model can always be overridden.
PROVIDERS: Dict[str, Dict[str, str]] = {
    "lmstudio": {
        "base_url": "http://localhost:1234/v1",
        "model": "local-model",
        "needs_key": False,
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": "openai/gpt-4o-mini",
        "needs_key": True,
    },
}

# Environment variable names (all optional; sensible defaults apply).
ENV_PROVIDER = "GENOME_DISCOVERY_LLM_PROVIDER"      # lmstudio | openrouter | none
ENV_BASE_URL = "GENOME_DISCOVERY_LLM_BASE_URL"
ENV_MODEL = "GENOME_DISCOVERY_LLM_MODEL"
ENV_API_KEY = "GENOME_DISCOVERY_LLM_API_KEY"
ENV_TIMEOUT = "GENOME_DISCOVERY_LLM_TIMEOUT"

# Fallback for the API key: LM Studio servers that require a Bearer token expose
# the same key under the generic ``LM_API_KEY`` name (Hermes convention).
ENV_API_KEY_FALLBACK = "LM_API_KEY"

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_project_env(path: Optional[str] = None) -> Dict[str, str]:
    """Load a ``.env`` file (stdlib only — no python-dotenv dependency).

    Reads ``KEY=*** lines from the project-root ``.env`` (or an explicit path)
    and puts them into ``os.environ`` WITHOUT overriding variables that are
    already set — real environment variables always win. Returns the keys that
    were loaded. The project ``.env`` is gitignored, so secrets stay local.
    """
    env_path = Path(path) if path else Path(_PROJECT_ROOT) / ".env"
    loaded: Dict[str, str] = {}
    if not env_path.exists():
        return loaded
    try:
        text = env_path.read_text(encoding="utf-8")
    except OSError:
        return loaded
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if not key:
            continue
        if key not in os.environ:
            os.environ[key] = value
        loaded[key] = value
    return loaded


class LLMError(RuntimeError):
    """Raised when an LLM request cannot be completed."""


class LLMClient:
    """Minimal OpenAI-compatible chat client (stdlib only)."""

    def __init__(self, provider: str = "lmstudio", base_url: Optional[str] = None,
                 model: Optional[str] = None, api_key: Optional[str] = None,
                 timeout: float = 30.0):
        self.provider = (provider or "none").lower()
        preset = PROVIDERS.get(self.provider, {})
        self.base_url = (base_url or preset.get("base_url") or "").rstrip("/")
        self.model = model or preset.get("model") or "local-model"
        self.api_key = api_key or ""
        self.timeout = float(timeout)

    @property
    def configured(self) -> bool:
        """True when a usable provider + base URL is set."""
        if self.provider in ("", "none"):
            return False
        return bool(self.base_url)

    def chat(self, messages: List[Dict[str, str]], temperature: float = 0.7) -> str:
        """Send a chat completion request and return the assistant message text.

        Raises ``LLMError`` on any network/protocol failure. The sandbox turns
        this into ``LLMUnavailable`` (no silent deterministic substitution).
        """
        if not self.configured:
            raise LLMError("No LLM provider configured")
        url = f"{self.base_url}/chat/completions"
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise LLMError(f"LLM HTTP {exc.code}: {exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise LLMError(f"LLM unreachable: {exc.reason}") from exc
        except (json.JSONDecodeError, TimeoutError, OSError) as exc:
            raise LLMError(f"LLM request failed: {exc}") from exc

        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected LLM response shape: {exc}") from exc


def resolve_llm_from_env() -> LLMClient:
    """Build an ``LLMClient`` from environment variables.

    The project-root ``.env`` (gitignored) is loaded first without overriding
    real environment variables. ``GENOME_DISCOVERY_LLM_PROVIDER`` selects the
    preset (lmstudio|openrouter|none). Base URL, model and API key override the
    preset when set; the API key falls back to ``LM_API_KEY`` (the generic name
    used by LM Studio servers that require a Bearer token). Returns an
    unconfigured client (provider="none") when the provider is unset/none; the
    sandbox then raises ``LLMUnavailable`` unless deterministic is opted in.
    """
    load_project_env()
    provider = os.environ.get(ENV_PROVIDER, "").strip().lower()
    if not provider:
        # Default to LM Studio only if it looks reachable is NOT checked here;
        # we default to lmstudio but the sandbox probes availability lazily.
        provider = "lmstudio"
    if provider == "none":
        return LLMClient(provider="none")
    base_url = os.environ.get(ENV_BASE_URL, "").strip() or None
    model = os.environ.get(ENV_MODEL, "").strip() or None
    api_key = (os.environ.get(ENV_API_KEY, "").strip()
               or os.environ.get(ENV_API_KEY_FALLBACK, "").strip() or None)
    try:
        timeout = float(os.environ.get(ENV_TIMEOUT, "30"))
    except ValueError:
        timeout = 30.0
    return LLMClient(provider=provider, base_url=base_url, model=model,
                     api_key=api_key, timeout=timeout)


def extract_json(text: str) -> Optional[Dict[str, Any]]:
    """Best-effort extraction of a JSON object from model output.

    Models often wrap JSON in prose or code fences. This finds the first ``{``
    and the last ``}`` and parses that span. Returns None when nothing parses.
    """
    if not text:
        return None
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    candidate = text[start:end + 1]
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None