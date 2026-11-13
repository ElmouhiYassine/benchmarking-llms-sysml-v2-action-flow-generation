"""Model clients. Nothing here is instantiated or contacted until an experiment starts.

`requests` is imported lazily so the package can be imported (and tested with mock
clients) without network libraries being configured.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional


class ClientError(Exception):
    """Base class: `retryable` => backoff and retry the call; `fatal` => abort the run."""

    def __init__(self, message, *, retryable=False, fatal=False, http_status=None, retry_after=None):
        super().__init__(message)
        self.retryable = retryable
        self.fatal = fatal
        self.http_status = http_status
        self.retry_after = retry_after


class TransientError(ClientError):
    def __init__(self, message, **kw):
        super().__init__(message, retryable=True, **kw)


class FatalError(ClientError):
    """Misconfiguration (auth, missing model, ...): retrying any task would fail the same way."""

    def __init__(self, message, **kw):
        super().__init__(message, fatal=True, **kw)


@dataclass
class GenerationRequest:
    system_prompt: str
    user_prompt: str
    model_id: str
    provider: Optional[str]
    temperature: float
    max_output_tokens: Optional[int]
    timeout: float
    params: dict = field(default_factory=dict)


@dataclass
class GenerationResponse:
    text: str
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    reasoning_tokens: Optional[int] = None
    cost: Optional[float] = None
    finish_reason: Optional[str] = None
    actual_provider: Optional[str] = None
    raw: Optional[dict] = None


def _classify_http(status: int, body: str, retry_after=None) -> ClientError:
    message = f"HTTP {status}: {body[:500]}"
    if status in (408, 409, 425, 429, 500, 502, 503, 504):
        return TransientError(message, http_status=status, retry_after=retry_after)
    if status in (401, 403, 404):
        return FatalError(message, http_status=status)
    return ClientError(message, http_status=status)


def _retry_after(response) -> Optional[float]:
    value = response.headers.get("Retry-After")
    try:
        return float(value) if value else None
    except ValueError:
        return None


def _post(session, url, *, json_body, headers=None, timeout):
    import requests

    try:
        response = session.post(url, json=json_body, headers=headers, timeout=timeout)
    except (requests.Timeout, requests.ConnectionError) as exc:
        raise TransientError(f"{type(exc).__name__}: {exc}") from exc
    if response.status_code >= 400:
        raise _classify_http(response.status_code, response.text, _retry_after(response))
    return response


class OllamaClient:
    """Local Ollama server, using the same /api/generate payload as models/ollama_client.py."""

    def __init__(self, config: dict):
        import requests

        self.config = config
        self.base_url = config.get("base_url", "http://localhost:11434").rstrip("/")
        self.session = requests.Session()

    def preflight(self) -> None:
        import requests

        try:
            response = self.session.get(f"{self.base_url}/api/tags", timeout=10)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise FatalError(f"Ollama server not reachable at {self.base_url}: {exc}") from exc
        names = {m.get("name", "") for m in response.json().get("models", [])}
        wanted = self.config["model_id"]
        if wanted not in names and f"{wanted}:latest" not in names:
            raise FatalError(
                f"Model '{wanted}' is not installed in Ollama (installed: {sorted(names)}). "
                f"Run `ollama pull {wanted}` first."
            )

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        options = {"temperature": request.temperature}
        if request.max_output_tokens is not None:
            options["num_predict"] = request.max_output_tokens
        for key in ("num_ctx", "seed", "top_p", "top_k"):
            if request.params.get(key) is not None:
                options[key] = request.params[key]
        body = {
            "model": request.model_id,
            "prompt": request.user_prompt,
            "stream": False,
            "options": options,
        }
        if request.system_prompt:
            body["system"] = request.system_prompt
        if request.params.get("keep_alive") is not None:
            body["keep_alive"] = request.params["keep_alive"]
        if request.params.get("think") is not None:
            body["think"] = request.params["think"]
        response = _post(
            self.session, f"{self.base_url}/api/generate", json_body=body, timeout=request.timeout
        )
        data = response.json()
        if "response" not in data:
            raise ClientError(f"Ollama response had no 'response' field: {str(data)[:300]}")
        return GenerationResponse(
            text=data["response"],
            input_tokens=data.get("prompt_eval_count"),
            output_tokens=data.get("eval_count"),
            cost=0.0,
            finish_reason=data.get("done_reason"),
            actual_provider="ollama",
            raw={k: v for k, v in data.items() if k not in ("context", "response")},
        )


PROVIDER_DEFAULTS = {
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY"},
    "openai": {"base_url": "https://api.openai.com/v1", "api_key_env": "OPENAI_API_KEY"},
}


class OpenAICompatibleClient:
    """Chat-completions API (OpenRouter, OpenAI, or any compatible endpoint)."""

    def __init__(self, config: dict):
        import requests

        defaults = PROVIDER_DEFAULTS.get(config.get("provider"), {})
        self.config = config
        self.base_url = config.get("base_url", defaults.get("base_url", "")).rstrip("/")
        self.api_key_env = config.get("api_key_env", defaults.get("api_key_env"))
        self.session = requests.Session()

    def _api_key(self) -> str:
        key = os.environ.get(self.api_key_env or "")
        if not key:
            raise FatalError(f"Environment variable {self.api_key_env} is not set")
        return key

    def preflight(self) -> None:
        if not self.base_url:
            raise FatalError("No base_url configured for this model")
        self._api_key()

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.user_prompt})
        body = {
            "model": request.model_id,
            "messages": messages,
            "temperature": request.temperature,
            "stream": False,
        }
        if request.max_output_tokens is not None:
            body["max_tokens"] = request.max_output_tokens
        if request.params.get("seed") is not None:
            body["seed"] = request.params["seed"]
        body.update(request.params.get("extra_body") or {})
        if self.config.get("provider") == "openrouter" and self.config.get("routing_provider"):
            body["provider"] = {"order": [self.config["routing_provider"]], "allow_fallbacks": False}
        headers = {"Authorization": "Bearer " + self._api_key(), "Content-Type": "application/json"}
        response = _post(
            self.session,
            f"{self.base_url}/chat/completions",
            json_body=body,
            headers=headers,
            timeout=request.timeout,
        )
        payload = response.json()
        choice = (payload.get("choices") or [{}])[0]
        content = (choice.get("message") or {}).get("content")
        if not isinstance(content, str):
            raise TransientError("Response contained no text content", http_status=response.status_code)
        usage = payload.get("usage") or {}
        completion_details = usage.get("completion_tokens_details") or {}
        input_tokens = usage.get("prompt_tokens", usage.get("input_tokens"))
        output_tokens = usage.get("completion_tokens", usage.get("output_tokens"))
        cost = usage.get("cost", payload.get("cost"))
        in_price = self.config.get("input_price_per_million")
        out_price = self.config.get("output_price_per_million")
        if cost is None and in_price is not None and out_price is not None and input_tokens is not None and output_tokens is not None:
            cost = (input_tokens * in_price + output_tokens * out_price) / 1_000_000
        return GenerationResponse(
            text=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            reasoning_tokens=completion_details.get("reasoning_tokens"),
            cost=cost,
            finish_reason=choice.get("finish_reason"),
            actual_provider=payload.get("provider") or payload.get("model"),
            raw={k: v for k, v in payload.items() if k != "choices"},
        )


CLIENT_TYPES = {"ollama": OllamaClient, "openai_compatible": OpenAICompatibleClient}


def create_client(model_config: dict):
    client_type = model_config.get("client")
    if client_type not in CLIENT_TYPES:
        raise ValueError(f"Unknown client type {client_type!r}; expected one of {sorted(CLIENT_TYPES)}")
    return CLIENT_TYPES[client_type](model_config)
