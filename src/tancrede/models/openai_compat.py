"""Gateway for any OpenAI-compatible chat-completions endpoint.

Covers local servers (Ollama, llama.cpp server, LM Studio, vLLM) and cloud
APIs. Error messages never include prompt or answer text.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from tancrede.domain.errors import ConfigError, ModelUnavailable
from tancrede.models.tls import connection_error, ssl_context
from tancrede.models.types import ModelRequest, ModelResponse, StreamSink
from tancrede.policy.network import is_loopback


class OpenAICompatibleGateway:
    def __init__(
        self,
        name: str,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        timeout_s: float = 60.0,
        ca_bundle: Path | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        parts = urlsplit(base_url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ConfigError("gateway_bad_url", name=name)
        if not model:
            raise ConfigError("gateway_no_model", name=name)
        self._name = name
        self._host = parts.hostname
        self._model = model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            headers=headers,
            timeout=timeout_s,
            verify=ssl_context(ca_bundle),
            transport=transport,
            # Never route loopback traffic through a system proxy.
            trust_env=not is_loopback(self._host),
        )

    @property
    def name(self) -> str:
        return self._name

    @property
    def endpoint_hosts(self) -> frozenset[str]:
        return frozenset({self._host})

    def _payload(self, request: ModelRequest) -> dict[str, object]:
        messages: list[dict[str, str]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages.append({"role": "user", "content": request.prompt})
        return {
            "model": self._model,
            "messages": messages,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
        }

    def stream(self, request: ModelRequest, sink: StreamSink) -> ModelResponse:
        """Server-sent events of the chat-completions API (`stream: true`)."""
        payload = {**self._payload(request), "stream": True}
        start = time.perf_counter()
        text = ""
        model = self._model
        try:
            with self._client.stream("POST", "chat/completions", json=payload) as response:
                if response.status_code >= 400:
                    raise ModelUnavailable(
                        "gateway_http", name=self._name, status=response.status_code
                    )
                for line in response.iter_lines():
                    piece, model = self._event(line, model)
                    if piece:
                        text += piece
                        sink(text)
        except httpx.HTTPError as exc:
            raise connection_error(self._name, exc) from None
        latency_ms = round((time.perf_counter() - start) * 1000)
        return ModelResponse(text=text, gateway=self._name, model=model, latency_ms=latency_ms)

    def _event(self, line: str, model: str) -> tuple[str, str]:
        """Text piece and model name of one `data: {...}` line; other lines give ""."""
        if not line.startswith("data:"):
            return "", model
        data = line[len("data:") :].strip()
        if not data or data == "[DONE]":
            return "", model
        try:
            event: dict[str, Any] = json.loads(data)
            choice: dict[str, Any] = event["choices"][0]
            delta: dict[str, Any] = choice.get("delta") or {}
            piece: object = delta.get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ModelUnavailable("gateway_bad_response", name=self._name) from None
        if not isinstance(piece, str):
            raise ModelUnavailable("gateway_bad_response", name=self._name)
        return piece, str(event.get("model") or model)

    def complete(self, request: ModelRequest) -> ModelResponse:
        payload = self._payload(request)
        start = time.perf_counter()
        try:
            response = self._client.post("chat/completions", json=payload)
        except httpx.HTTPError as exc:
            raise connection_error(self._name, exc) from None
        latency_ms = round((time.perf_counter() - start) * 1000)
        if response.status_code >= 400:
            raise ModelUnavailable("gateway_http", name=self._name, status=response.status_code)
        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise ModelUnavailable("gateway_bad_response", name=self._name) from None
        if not isinstance(text, str):
            raise ModelUnavailable("gateway_bad_response", name=self._name)
        return ModelResponse(
            text=text,
            gateway=self._name,
            model=str(data.get("model") or self._model),
            latency_ms=latency_ms,
        )

    def close(self) -> None:
        self._client.close()


def list_models(
    base_url: str,
    *,
    api_key: str | None = None,
    timeout_s: float = 5.0,
    ca_bundle: Path | None = None,
    transport: httpx.BaseTransport | None = None,
) -> list[str]:
    """Model names served by an OpenAI-compatible endpoint (`GET /models`).

    Not a model call: no prompt is sent. Used by `tancrede config init`.
    """
    host = urlsplit(base_url).hostname or ""
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        with httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            headers=headers,
            timeout=timeout_s,
            verify=ssl_context(ca_bundle),
            transport=transport,
            trust_env=not is_loopback(host),
        ) as client:
            response = client.get("models")
    except httpx.HTTPError as exc:
        raise ModelUnavailable("gateway_connection", name=host, error=type(exc).__name__) from None
    if response.status_code >= 400:
        raise ModelUnavailable("gateway_http", name=host, status=response.status_code)
    try:
        items = response.json()["data"]
        names = [str(item["id"]) for item in items]
    except (ValueError, KeyError, TypeError):
        raise ModelUnavailable("gateway_bad_response", name=host) from None
    return sorted(names)
