"""
LLM Provider Abstraction Layer
Supports Mock, OpenAI, Anthropic, Azure OpenAI, and Ollama.
Switch providers via config/llm_providers.yaml — no code changes.

Every provider offers:
  generate(prompt, system_prompt, temperature, max_tokens, images)   free text
  generate_structured(prompt, schema, ...)                           a JSON object validated
                                                                     against a JSON schema
Images (``[{"mime": "image/png", "data": bytes}]``) are sent to providers whose
config sets ``vision: true``. ``max_parallel_llm`` caps the calls one provider
has in flight across the whole process, however many agents run in parallel.
"""

import base64
import copy
import functools
import json
import logging
import os
import random
import re
import threading
import time
from abc import ABC, abstractmethod
from contextlib import contextmanager


log = logging.getLogger(__name__)

_REASONING_BLOCK = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)


def strip_reasoning(text: str) -> str:
    """Remove <think>…</think> reasoning that some local models emit inline."""
    return _REASONING_BLOCK.sub("", text or "").strip()


class LLMUnavailableError(RuntimeError):
    """No model output is available (e.g. the mock provider); callers fall back to deterministic logic."""


class StructuredOutputError(ValueError):
    """The model did not return a JSON object matching the schema, even after a retry."""


def _b64_images(images) -> list[tuple[str, str]]:
    """``[(mime, base64)]`` from ``[{"mime", "data": bytes|base64 str}]``."""
    out = []
    for img in images or []:
        data = img.get("data")
        b64 = data if isinstance(data, str) else base64.b64encode(data or b"").decode("ascii")
        out.append((img.get("mime") or "image/png", b64))
    return out


# ─── Unavailable AI: fail fast ────────────────────────────────────────────────
# Without credentials (no API key, no Google Cloud login), a bad key or an unreachable endpoint every call fails
# the same way, and each failure can take seconds (credential discovery, connection timeouts). One CAM makes
# dozens of calls — news screening, notes, narrative — so a run spent ~85 s failing before every fallback. After
# one such failure the provider is marked down for a while and later calls fail at once with LLMUnavailableError,
# which every caller already handles with its fallback. Rate limits and server errors (transient) never trip it.
_DOWN_FOR_SECONDS = 300
_down: dict[str, tuple[float, str]] = {}
_UNAVAILABLE_NAMES = ("DefaultCredentialsError", "RefreshError", "AuthenticationError", "PermissionDenied",
                      "Unauthenticated", "PermissionDeniedError", "APIConnectionError", "ConnectError",
                      "ConnectionRefusedError")
_UNAVAILABLE_TEXT = re.compile(r"default credentials|api key not valid|api_key_invalid|invalid api key|"
                               r"incorrect api key|unauthenticated|permission denied|connection refused|"
                               r"name or service not known|getaddrinfo failed", re.I)


def _is_unavailable(error: Exception) -> bool:
    """The AI cannot be reached at all (as opposed to a busy or failing endpoint, which is worth retrying)."""
    if isinstance(error, LLMUnavailableError):
        return False                      # raised by our own checks (e.g. no vision): about the request, not the AI
    code = getattr(error, "code", None)
    code = code if isinstance(code, int) else getattr(error, "status_code", None)
    if isinstance(code, int) and code in (401, 403):
        return True
    return any(n in type(error).__name__ for n in _UNAVAILABLE_NAMES) or bool(_UNAVAILABLE_TEXT.search(str(error)))


def mark_available(provider: str | None = None) -> None:
    """Forget a provider marked down (all if None) — e.g. after the AI settings change."""
    if provider is None:
        _down.clear()
    else:
        _down.pop(provider, None)


def unavailable_reason(provider: str) -> str | None:
    """Why ``provider`` is marked down, or None if calls go through."""
    until, why = _down.get(provider, (0.0, ""))
    if until and time.monotonic() < until:
        return why
    _down.pop(provider, None)
    return None


class BaseLLMProvider(ABC):
    name: str = "base"
    # Attribute holding the model name (Azure uses its deployment, Gemini model_name).
    _model_attr: str = "model"
    # Shared by copies (with_model) so a routed model still counts against the provider's cap.
    _llm_semaphore: "threading.Semaphore | None" = None
    supports_vision: bool = False
    supports_structured: bool = True

    def __init_subclass__(cls, **kwargs):
        # Every provider's generate() waits for a slot under the provider's max_parallel_llm,
        # so parallel agents (fan-outs of documents, sections, checks) cannot flood an endpoint.
        super().__init_subclass__(**kwargs)
        gen = cls.__dict__.get("generate")
        if gen is None or getattr(gen, "_llm_limited", False):
            return

        @functools.wraps(gen)
        def limited(self, *args, **kwargs):
            why = unavailable_reason(self.name)
            if why:
                raise LLMUnavailableError(f"{self.name} is unavailable ({why}); using the fallback")
            try:
                sem = self._llm_semaphore
                if sem is None:
                    return gen(self, *args, **kwargs)
                with sem:
                    return gen(self, *args, **kwargs)
            except Exception as e:
                if _is_unavailable(e) and not unavailable_reason(self.name):
                    _down[self.name] = (time.monotonic() + _DOWN_FOR_SECONDS, f"{type(e).__name__}: {str(e)[:160]}")
                    log.warning("%s is unavailable (%s: %s); AI calls skipped for %d s, fallbacks used",
                                self.name, type(e).__name__, str(e)[:160], _DOWN_FOR_SECONDS)
                raise

        limited._llm_limited = True
        cls.generate = limited

    def with_model(self, model: str) -> "BaseLLMProvider":
        """This provider, same settings and client, but calling ``model`` — used to route
        CAM sections to a different model."""
        clone = copy.copy(self)
        setattr(clone, self._model_attr, model)
        return clone

    @property
    def model_id(self) -> str:
        return str(getattr(self, self._model_attr, "") or "")

    @abstractmethod
    def generate(self, prompt: str, system_prompt: str = "",
                 temperature: float = 0.1, max_tokens: int = 4000, images: list | None = None) -> str:
        pass

    def generate_structured(self, prompt: str, schema: dict, system_prompt: str = "",
                            images: list | None = None, max_tokens: int | None = None,
                            retries: int = 1) -> dict:
        """A JSON object conforming to ``schema``. Provider-agnostic: the schema is given in
        the instructions, the reply is parsed and validated, and an invalid reply is sent
        back once with the errors so the model can correct it."""
        from src.agentic.schema import parse_json_object, validate

        if images and not self.supports_vision:
            raise LLMUnavailableError(f"{self.name} ({self.model_id}) is not configured for images (vision: true)")
        instructions = ((system_prompt.strip() + "\n\n") if system_prompt else "") + (
            "Reply with exactly one JSON object that conforms to this JSON schema — no prose, no markdown.\n"
            f"JSON schema:\n{json.dumps(schema, ensure_ascii=False)}")
        ask, problems = prompt, []
        for attempt in range(retries + 1):
            text = self.generate(ask, system_prompt=instructions, temperature=0.0,
                                 max_tokens=max_tokens, images=images)
            try:
                data = parse_json_object(text)
                problems = validate(data, schema)
            except ValueError as e:
                data, problems = None, [str(e)]
            if not problems:
                return data
            log.info("%s structured output invalid (attempt %d): %s", self.name, attempt + 1, problems[:3])
            ask = (f"{prompt}\n\nYour previous reply was invalid: {'; '.join(problems[:6])}.\n"
                   "Reply again with only the corrected JSON object.")
        raise StructuredOutputError(f"{self.name}: no valid JSON object after {retries + 1} attempt(s): "
                                    + "; ".join(problems[:6]))

    @abstractmethod
    def test_connection(self) -> dict:
        pass


# ─── Shared helpers for hosted (frontier) providers ─────────────────────────

_DEFAULT_MAX_RETRIES = 4
# Rate limits, timeouts and server errors are worth retrying; bad requests and auth errors are not.
_TRANSIENT_STATUS = {408, 409, 429, 500, 502, 503, 504}
_TRANSIENT_NAMES = ("Timeout", "Connection", "ServerError", "ResourceExhausted", "ServiceUnavailable",
                    "RateLimit", "InternalServer")


class _CachedClient:
    """Builds an API client once per provider and reuses it.

    The OpenAI, Anthropic and Google SDK clients are thread-safe and keep a
    connection pool, so parallel CAM sections share connections instead of
    opening a new one (and a new TLS handshake) per call.
    """

    def __init__(self, factory):
        self._factory = factory
        self._client = None
        self._lock = threading.Lock()

    def get(self):
        if self._client is None:
            with self._lock:
                if self._client is None:
                    self._client = self._factory()
        return self._client


def _is_transient(error: Exception) -> bool:
    code = getattr(error, "code", None)
    if not isinstance(code, int):
        code = getattr(error, "status_code", None)
    if isinstance(code, int):
        return code in _TRANSIENT_STATUS
    return any(part in type(error).__name__ for part in _TRANSIENT_NAMES)


def _call_with_retries(call, *, provider: str, max_retries: int, base_delay: float = 2.0,
                       max_delay: float = 60.0):
    """Run ``call()``; on a transient error wait (exponential backoff with jitter) and retry.

    Used for SDKs without built-in retries. OpenAI and Anthropic retry by
    themselves (their ``max_retries`` setting, which also honours Retry-After).
    """
    for attempt in range(max_retries + 1):
        try:
            return call()
        except Exception as e:
            if attempt >= max_retries or not _is_transient(e):
                raise
            delay = min(max_delay, base_delay * (2 ** attempt)) * random.uniform(0.5, 1.0)
            log.warning("%s call failed (%s: %s); retry %d of %d in %.1fs",
                        provider, type(e).__name__, getattr(e, "code", ""), attempt + 1, max_retries, delay)
            time.sleep(delay)


def _warn_if_truncated(provider: str, truncated: bool, limit) -> None:
    if truncated:
        # A cut-off CAM section reads as finished; make it visible so its limit can be raised
        # in llm_providers.yaml (narrative.section_max_tokens).
        log.warning("%s output hit the %s-token limit and was cut short", provider, limit)


class MockLLMProvider(BaseLLMProvider):
    name = "mock"
    supports_structured = False

    def generate(self, prompt: str, system_prompt: str = "",
                 temperature: float = 0.1, max_tokens: int = 4000, images: list | None = None) -> str:
        return "[Mock Mode — using deterministic template rendering]"

    def generate_structured(self, prompt: str, schema: dict, system_prompt: str = "",
                            images: list | None = None, max_tokens: int | None = None, retries: int = 1) -> dict:
        raise LLMUnavailableError("mock provider: no model output — use the deterministic fallback")

    def test_connection(self) -> dict:
        return {"status": "ok", "provider": "mock", "message": "Mock provider always available"}


def _openai_content(prompt: str, images):
    """OpenAI chat content: plain text, or text plus data-URI image parts."""
    if not images:
        return prompt
    return [{"type": "text", "text": prompt}] + [
        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}} for mime, b64 in _b64_images(images)]


class OpenAIProvider(BaseLLMProvider):
    name = "openai"

    def __init__(self, cfg: dict):
        self.model = os.environ.get(cfg.get("model_env", "")) or cfg.get("model", "gpt-4")
        self.api_key = os.environ.get(cfg.get("api_key_env", "OPENAI_API_KEY"), "")
        # OpenAI-compatible endpoints (e.g. NVIDIA NIM): base_url_env, when set in the
        # environment, overrides base_url. None = api.openai.com.
        self.base_url = os.environ.get(cfg.get("base_url_env", "")) or cfg.get("base_url")
        self._temp = cfg.get("temperature", 0.1)
        self._max = cfg.get("max_tokens", 4000)
        self._max_retries = int(cfg.get("max_retries", _DEFAULT_MAX_RETRIES))
        timeout_env = os.environ.get(cfg.get("timeout_seconds_env", ""))
        self._timeout = float(timeout_env) if timeout_env else cfg.get("timeout_seconds")
        # Reasoning models (o-series, gpt-oss): "low" | "medium" | "high". Unset = not sent.
        self._reasoning_effort = cfg.get("reasoning_effort")
        self._chat_template_kwargs = cfg.get("chat_template_kwargs") or None
        self._client = _CachedClient(self._make_client)

    def _make_client(self):
        import openai
        kwargs = {"api_key": self.api_key, "max_retries": self._max_retries}
        if self.base_url:
            kwargs["base_url"] = self.base_url
        if self._timeout:
            kwargs["timeout"] = float(self._timeout)
        return openai.OpenAI(**kwargs)

    def generate(self, prompt: str, system_prompt: str = "",
                 temperature: float = None, max_tokens: int = None, images: list | None = None) -> str:
        msgs = []
        if system_prompt:
            msgs.append({"role": "system", "content": system_prompt})
        msgs.append({"role": "user", "content": _openai_content(prompt, images)})
        limit = max_tokens or self._max
        extra = {"reasoning_effort": self._reasoning_effort} if self._reasoning_effort else {}
        if self._chat_template_kwargs:
            extra["extra_body"] = {"chat_template_kwargs": self._chat_template_kwargs}
        r = self._client.get().chat.completions.create(
            model=self.model, messages=msgs,
            temperature=self._temp if temperature is None else temperature,
            max_tokens=limit,
            **extra,
        )
        choice = r.choices[0]
        _warn_if_truncated(self.name, choice.finish_reason == "length", limit)
        return choice.message.content or ""

    def test_connection(self) -> dict:
        try:
            self._client.get().models.list()
            return {"status": "ok", "provider": "openai", "model": self.model}
        except Exception as e:
            return {"status": "error", "provider": "openai", "message": str(e)}


class AnthropicProvider(BaseLLMProvider):
    name = "anthropic"

    def __init__(self, cfg: dict):
        self.model = cfg.get("model", "claude-sonnet-4-20250514")
        self.api_key = os.environ.get(cfg.get("api_key_env", "ANTHROPIC_API_KEY"), "")
        self._temp = cfg.get("temperature", 0.1)
        self._max = cfg.get("max_tokens", 4000)
        self._max_retries = int(cfg.get("max_retries", _DEFAULT_MAX_RETRIES))
        self._client = _CachedClient(self._make_client)

    def _make_client(self):
        import anthropic
        return anthropic.Anthropic(api_key=self.api_key, max_retries=self._max_retries)

    def generate(self, prompt: str, system_prompt: str = "",
                 temperature: float = None, max_tokens: int = None, images: list | None = None) -> str:
        limit = max_tokens or self._max
        content = prompt if not images else [
            {"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}}
            for mime, b64 in _b64_images(images)] + [{"type": "text", "text": prompt}]
        r = self._client.get().messages.create(
            model=self.model,
            max_tokens=limit,
            system=system_prompt or "You are a helpful assistant.",
            messages=[{"role": "user", "content": content}],
            temperature=self._temp if temperature is None else temperature,
        )
        _warn_if_truncated(self.name, r.stop_reason == "max_tokens", limit)
        return "".join(block.text for block in r.content if getattr(block, "type", "") == "text")

    def test_connection(self) -> dict:
        if not self.api_key:
            return {"status": "error", "provider": "anthropic", "message": "API key not set"}
        return {"status": "ok", "provider": "anthropic", "model": self.model}


class AzureOpenAIProvider(BaseLLMProvider):
    name = "azure_openai"
    _model_attr = "deployment"

    def __init__(self, cfg: dict):
        self.deployment = cfg.get("deployment", "gpt-4")
        self.api_key = os.environ.get(cfg.get("api_key_env", "AZURE_OPENAI_API_KEY"), "")
        self.endpoint = os.environ.get(cfg.get("endpoint_env", "AZURE_OPENAI_ENDPOINT"), "")
        self.api_version = cfg.get("api_version", "2024-02-15-preview")
        self._temp = cfg.get("temperature", 0.1)
        self._max = cfg.get("max_tokens", 4000)
        self._max_retries = int(cfg.get("max_retries", _DEFAULT_MAX_RETRIES))
        self._client = _CachedClient(self._make_client)

    def _make_client(self):
        import openai
        return openai.AzureOpenAI(
            api_key=self.api_key, azure_endpoint=self.endpoint,
            api_version=self.api_version, max_retries=self._max_retries,
        )

    def generate(self, prompt: str, system_prompt: str = "",
                 temperature: float = None, max_tokens: int = None, images: list | None = None) -> str:
        msgs = []
        if system_prompt:
            msgs.append({"role": "system", "content": system_prompt})
        msgs.append({"role": "user", "content": _openai_content(prompt, images)})
        limit = max_tokens or self._max
        r = self._client.get().chat.completions.create(
            model=self.deployment, messages=msgs,
            temperature=temperature or self._temp,
            max_tokens=limit,
        )
        choice = r.choices[0]
        _warn_if_truncated(self.name, choice.finish_reason == "length", limit)
        return choice.message.content or ""

    def test_connection(self) -> dict:
        if not self.api_key or not self.endpoint:
            return {"status": "error", "provider": "azure_openai", "message": "Key or endpoint not set"}
        return {"status": "ok", "provider": "azure_openai", "deployment": self.deployment}


class VertexAIGeminiProvider(BaseLLMProvider):
    name = "vertex_ai_gemini"
    _model_attr = "model_name"

    def __init__(self, cfg: dict):
        self.model_name = cfg.get("model", "gemini-3.8-flash")
        # The deployment's own project and region win over the YAML defaults.
        self.project = os.environ.get("GOOGLE_CLOUD_PROJECT") or cfg.get("project", "")
        self.location = os.environ.get("GOOGLE_CLOUD_LOCATION") or cfg.get("location", "asia-south1")
        self.model_name = os.environ.get(cfg.get("model_env", "")) or self.model_name
        self.api_key = os.environ.get(cfg.get("api_key_env", "GOOGLE_API_KEY"), "")
        self._temp = cfg.get("temperature", 0.15)
        self._max = cfg.get("max_tokens", 4000)
        self._max_retries = int(cfg.get("max_retries", _DEFAULT_MAX_RETRIES))
        # Gemini 3.x models think before answering, and thinking tokens count against
        # max_output_tokens: at the default level CAM sections and Copilot replies come back
        # cut short. 'low' answers without spending the budget; empty = the model's default.
        self._thinking_level = str(cfg.get("thinking_level") or "").upper() or None
        self._cached_client = _CachedClient(self._make_client)

    def _thinking(self, types):
        if not self._thinking_level:
            return None
        return types.ThinkingConfig(thinking_level=self._thinking_level)

    def _make_client(self):
        from google import genai
        if self.api_key:
            return genai.Client(api_key=self.api_key)
        return genai.Client(vertexai=True, project=self.project, location=self.location)

    def _client(self):
        return self._cached_client.get()

    def generate(self, prompt: str, system_prompt: str = "",
                 temperature: float = None, max_tokens: int = None, images: list | None = None) -> str:
        from google.genai import types
        limit = max_tokens or self._max
        config = types.GenerateContentConfig(
            system_instruction=system_prompt or None,
            temperature=self._temp if temperature is None else temperature,
            max_output_tokens=limit,
            thinking_config=self._thinking(types),
        )
        contents = prompt if not images else [
            types.Part.from_bytes(data=base64.b64decode(b64), mime_type=mime)
            for mime, b64 in _b64_images(images)] + [prompt]
        # The google-genai SDK does not retry on its own; rate limits are likely
        # when several CAM sections are generated in parallel.
        response = _call_with_retries(
            lambda: self._client().models.generate_content(
                model=self.model_name, contents=contents, config=config,
            ),
            provider=self.name, max_retries=self._max_retries,
        )
        candidates = getattr(response, "candidates", None) or []
        finish = getattr(candidates[0], "finish_reason", None) if candidates else None
        _warn_if_truncated(self.name, str(getattr(finish, "name", finish) or "").upper().endswith("MAX_TOKENS"),
                           limit)
        return response.text or ""

    def test_connection(self) -> dict:
        try:
            client = self._client()
            from google.genai import types
            # Thinking models spend part of the budget before answering: 20 tokens can return no text.
            config = types.GenerateContentConfig(max_output_tokens=512, thinking_config=self._thinking(types))
            resp = client.models.generate_content(
                model=self.model_name, contents="Say hello", config=config,
            )
            mode = "api_key" if self.api_key else "vertex_ai"
            return {"status": "ok", "provider": "vertex_ai_gemini",
                    "model": self.model_name, "mode": mode, "response": (resp.text or "")[:50]}
        except Exception as e:
            raise RuntimeError(f"LLM connection failed: {e}. Provider: vertex_ai_gemini")


# Ollama reloads a model whenever a request's num_ctx differs from the one it is
# loaded with. CAM generation and chat share the model, so each call records the
# num_ctx it used and chat reuses it instead of falling back to Ollama's default.
_ollama_ctx_lock = threading.Lock()
_ollama_ctx_in_use: dict[tuple[str, str], int] = {}


def _ollama_key(base_url: str, model: str) -> tuple[str, str]:
    return (str(base_url or "").rstrip("/"), str(model or ""))


def _record_ollama_context(base_url: str, model: str, num_ctx: int) -> None:
    with _ollama_ctx_lock:
        _ollama_ctx_in_use[_ollama_key(base_url, model)] = int(num_ctx)


def _ollama_context_in_use(base_url: str, model: str) -> int:
    with _ollama_ctx_lock:
        return _ollama_ctx_in_use.get(_ollama_key(base_url, model), 0)


class OllamaProvider(BaseLLMProvider):
    name = "ollama"

    def __init__(self, cfg: dict):
        self.model = cfg.get("model", "llama3")
        # OLLAMA_HOST env var (set in Docker compose) takes priority over config
        self.base_url = os.environ.get("OLLAMA_HOST") or cfg.get("base_url", "http://localhost:11434")
        self._temp = cfg.get("temperature", 0.1)
        self._max = cfg.get("max_tokens", 4000)
        self._num_ctx = int(cfg.get("num_ctx", 8192))
        self._max_ctx = int(cfg.get("max_num_ctx", 32768))
        self._timeout = float(cfg.get("timeout_seconds", 600))
        # Reasoning models (qwen3, deepseek-r1): False skips the hidden "thinking" pass.
        self._think = cfg.get("think")
        # How long Ollama keeps the model in memory after a call ("15m", seconds, 0 = unload
        # at once). None leaves Ollama's own default (5 minutes).
        self._keep_alive = cfg.get("keep_alive")
        # Set by fixed_context_window() for the length of a batch (one CAM run).
        self._fixed_ctx: int | None = None

    @contextmanager
    def fixed_context_window(self, requests: list[tuple[str, str, int]]):
        """Use one ``num_ctx`` for a batch of ``(system_prompt, prompt, max_tokens)`` calls.

        Ollama reloads the model whenever ``num_ctx`` changes, and per-prompt sizing
        can switch between 8K/16K/32K several times in one CAM — each switch costs
        a full model reload on CPU. The batch uses the largest window any of its
        prompts needs, so no prompt is truncated and the model loads once.
        """
        window = max((self.context_window(self._full_prompt(system_prompt, prompt), max_tokens)
                      for system_prompt, prompt, max_tokens in requests), default=self._num_ctx)
        previous, self._fixed_ctx = self._fixed_ctx, window
        log.info("Ollama: fixed num_ctx=%d for %d prompt(s)", window, len(requests))
        try:
            yield window
        finally:
            self._fixed_ctx = previous

    @staticmethod
    def _full_prompt(system_prompt: str, prompt: str) -> str:
        return f"{system_prompt}\n\n{prompt}" if system_prompt else prompt

    def context_window(self, prompt: str, num_predict: int) -> int:
        """Smallest context bucket that holds the prompt plus the answer.

        Ollama silently drops the *start* of a prompt that exceeds ``num_ctx``,
        which would cut the system prompt and section instructions. Sizes step
        in doublings so Ollama reloads the model rarely (a reload happens
        whenever ``num_ctx`` changes).
        """
        estimated_tokens = len(prompt) // 3 + num_predict  # JSON-heavy text ≈ 3 chars/token
        window = self._num_ctx
        while window < estimated_tokens and window < self._max_ctx:
            window *= 2
        window = min(window, self._max_ctx)
        if estimated_tokens > window:
            log.warning("Prompt (~%d tokens incl. answer) exceeds max_num_ctx=%d; the start will be truncated",
                        estimated_tokens, window)
        return window

    def generate(self, prompt: str, system_prompt: str = "",
                 temperature: float = None, max_tokens: int = None, images: list | None = None) -> str:
        import httpx
        full = self._full_prompt(system_prompt, prompt)
        num_predict = self._max if max_tokens is None else max_tokens
        # A CAM batch fixes num_ctx; any other call (e.g. chat) reuses the size the model is
        # already loaded with, so switching between them does not force a reload.
        num_ctx = self._fixed_ctx or max(self.context_window(full, num_predict),
                                         _ollama_context_in_use(self.base_url, self.model))
        # Streamed, so timeout_seconds limits *silence* (no token for that long), not the
        # total time: a long section on a slow CPU keeps going as long as tokens arrive.
        # With stream=false Ollama sends nothing until the end, and a big section (e.g.
        # financial analysis) could hit the timeout while working normally.
        payload = {"model": self.model, "prompt": full, "stream": True,
                   "options": {"temperature": self._temp if temperature is None else temperature,
                               "num_predict": num_predict,
                               "num_ctx": num_ctx}}
        if self._think is not None:
            payload["think"] = bool(self._think)
        if self._keep_alive is not None:
            payload["keep_alive"] = self._keep_alive
        if images:
            payload["images"] = [b64 for _, b64 in _b64_images(images)]

        parts: list[str] = []
        final: dict = {}
        timeout = httpx.Timeout(self._timeout, connect=30.0)
        with httpx.stream("POST", f"{self.base_url}/api/generate", json=payload, timeout=timeout) as r:
            if r.status_code == 404:
                raise RuntimeError(f"Ollama model '{self.model}' is not installed. Run: ollama pull {self.model}")
            if r.status_code >= 400:
                r.read()
                r.raise_for_status()
            _record_ollama_context(self.base_url, self.model, num_ctx)
            for line in r.iter_lines():
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise RuntimeError(f"Ollama error: {chunk['error']}")
                parts.append(chunk.get("response", ""))
                if chunk.get("done"):
                    final = chunk
                    break
        _warn_if_truncated(self.name, final.get("done_reason") == "length", num_predict)
        if final.get("eval_count") and final.get("eval_duration"):
            log.info("Ollama %s: %d tokens at %.1f tok/s (prompt %s tokens)", self.model, final["eval_count"],
                     final["eval_count"] / (final["eval_duration"] / 1e9), final.get("prompt_eval_count", "?"))
        return strip_reasoning("".join(parts))

    def release(self) -> None:
        """Unload this model from Ollama now, freeing its RAM (used between routed model groups)."""
        import httpx
        try:
            httpx.post(f"{self.base_url}/api/generate", json={"model": self.model, "keep_alive": 0}, timeout=60)
            with _ollama_ctx_lock:
                _ollama_ctx_in_use.pop(_ollama_key(self.base_url, self.model), None)
            log.info("Ollama: unloaded %s", self.model)
        except Exception as e:  # best effort: Ollama unloads it after keep_alive anyway
            log.warning("Ollama: could not unload %s: %s", self.model, e)

    def test_connection(self) -> dict:
        """Ollama is reachable and the configured model is installed."""
        try:
            import httpx
            r = httpx.get(f"{self.base_url}/api/tags", timeout=5.0)
            models = [m["name"] for m in r.json().get("models", [])]
        except Exception as e:
            return {"status": "error", "provider": "ollama", "message": f"Ollama not reachable: {e}"}
        if self.model not in models and f"{self.model}:latest" not in models:
            return {"status": "error", "provider": "ollama", "models": models,
                    "message": f"Model '{self.model}' is not installed. Run: ollama pull {self.model}"}
        return {"status": "ok", "provider": "ollama", "model": self.model, "models": models}


# ─── Factory ────────────────────────────────────────────────────────────────

_PROVIDERS = {
    "mock": lambda c: MockLLMProvider(),
    "openai": lambda c: OpenAIProvider(c),
    "anthropic": lambda c: AnthropicProvider(c),
    "azure_openai": lambda c: AzureOpenAIProvider(c),
    "vertex_ai_gemini": lambda c: VertexAIGeminiProvider(c),
    "ollama": lambda c: OllamaProvider(c),
}


_semaphores: dict[tuple, threading.Semaphore] = {}
_semaphores_lock = threading.Lock()


def _provider_semaphore(provider_config: dict) -> "threading.Semaphore | None":
    """One semaphore per configured endpoint and limit, shared by every provider instance
    built from that config (the factory is called per request in places)."""
    limit = provider_config.get("max_parallel_llm")
    if not limit:
        return None
    key = (provider_config.get("type"), provider_config.get("base_url"), provider_config.get("model"),
           provider_config.get("deployment"), int(limit))
    with _semaphores_lock:
        if key not in _semaphores:
            _semaphores[key] = threading.BoundedSemaphore(int(limit))
        return _semaphores[key]


def create_llm_provider(provider_config: dict) -> BaseLLMProvider:
    ptype = provider_config.get("type")
    if not ptype:
        raise RuntimeError("LLM provider type not configured in llm_providers.yaml")
    factory = _PROVIDERS.get(ptype)
    if not factory:
        raise RuntimeError(f"Unknown LLM provider type: {ptype}")
    provider = factory(provider_config)
    # Optional per-provider cap on concurrent CAM section calls (None = use the narrative default).
    provider.max_parallel_sections = provider_config.get("max_parallel_sections")
    # Process-wide cap on this provider's calls in flight, across every parallel agent.
    provider._llm_semaphore = _provider_semaphore(provider_config)
    provider.supports_vision = bool(provider_config.get("vision", False))
    # Optional per-section model routing ({enabled, routes: {model: [section ids]}}); see
    # model_routing in config/llm_providers.yaml and cam_llm_renderer.render_cam_with_llm.
    provider.model_routing = provider_config.get("model_routing")
    return provider
