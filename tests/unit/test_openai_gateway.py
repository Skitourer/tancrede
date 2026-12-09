from __future__ import annotations

import json
import ssl
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import truststore

from tancrede.domain.errors import ConfigError, ModelUnavailable
from tancrede.domain.task_kind import TaskKind
from tancrede.models import ModelRequest
from tancrede.models.openai_compat import OpenAICompatibleGateway
from tancrede.models.tls import ssl_context
from tancrede.policy.network import is_loopback

PROMPT = "fictitious question about Orion"


def _gateway(
    handler: Callable[[httpx.Request], httpx.Response], **kwargs: Any
) -> OpenAICompatibleGateway:
    return OpenAICompatibleGateway(
        "local",
        "http://localhost:11434/v1",
        "llama3.1:8b",
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def test_sends_chat_completion_and_parses_answer() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200, json={"model": "llama3.1:8b", "choices": [{"message": {"content": "pong"}}]}
        )

    gw = _gateway(handler, api_key="sk-test-not-real")
    resp = gw.complete(ModelRequest(TaskKind.ANSWER, PROMPT, system="be brief"))
    assert resp.text == "pong"
    assert resp.gateway == "local"
    assert seen["url"] == "http://localhost:11434/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-test-not-real"
    assert seen["body"]["messages"] == [
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": PROMPT},
    ]
    assert gw.endpoint_hosts == frozenset({"localhost"})


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, text=f"server error while handling {PROMPT}"),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"choices": []}),
    ],
)
def test_errors_become_model_unavailable_without_content(response: httpx.Response) -> None:
    gw = _gateway(lambda _req: response)  # pyright: ignore[reportUnknownLambdaType]
    with pytest.raises(ModelUnavailable) as info:
        gw.complete(ModelRequest(TaskKind.ANSWER, PROMPT))
    assert "Orion" not in str(info.value)


def test_connection_error_becomes_model_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ModelUnavailable, match="connexion impossible"):
        _gateway(handler).complete(ModelRequest(TaskKind.ANSWER, PROMPT))


@pytest.mark.parametrize("url", ["ftp://localhost/v1", "localhost:11434", "http:///v1"])
def test_invalid_base_url(url: str) -> None:
    with pytest.raises(ConfigError):
        OpenAICompatibleGateway("x", url, "m")


@pytest.mark.parametrize(
    "host, expected",
    [("localhost", True), ("127.0.0.1", True), ("::1", True), ("api.example.com", False)],
)
def test_is_loopback(host: str, expected: bool) -> None:
    assert is_loopback(host) is expected


def test_certificate_error_is_named() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(
            "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed", request=request
        )

    with pytest.raises(ModelUnavailable, match="certificat HTTPS non reconnu"):
        _gateway(handler).complete(ModelRequest(TaskKind.ANSWER, PROMPT))


def test_certificate_error_found_in_cause() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        try:
            raise ssl.SSLCertVerificationError("unable to get local issuer certificate")
        except ssl.SSLError as exc:
            raise httpx.ConnectError("handshake failed", request=request) from exc

    with pytest.raises(ModelUnavailable, match="certificat"):
        _gateway(handler).complete(ModelRequest(TaskKind.ANSWER, PROMPT))


def test_system_trust_store_is_used() -> None:
    assert isinstance(ssl_context(), truststore.SSLContext)


def test_missing_ca_bundle_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="introuvable"):
        ssl_context(tmp_path / "missing.pem")


def test_invalid_ca_bundle_is_a_config_error(tmp_path: Path) -> None:
    bundle = tmp_path / "bad.pem"
    bundle.write_text("not a certificate", encoding="utf-8")
    with pytest.raises(ConfigError, match="illisible"):
        ssl_context(bundle)


def _events(*pieces: str) -> bytes:
    lines = [
        "data: " + json.dumps({"model": "llama3.1:8b", "choices": [{"delta": {"content": p}}]})
        for p in pieces
    ]
    return ("\n\n".join([": keep-alive", *lines, "data: [DONE]"]) + "\n\n").encode()


def test_t_stream_01_server_sent_events_reach_the_sink() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, content=_events('{"say": "Bon', 'jour"}'))

    texts: list[str] = []
    response = _gateway(handler).stream(ModelRequest(TaskKind.AGENT, PROMPT), texts.append)
    assert seen["body"]["stream"] is True
    assert texts == ['{"say": "Bon', '{"say": "Bonjour"}']
    assert response.text == '{"say": "Bonjour"}' and response.model == "llama3.1:8b"


def test_stream_errors_carry_no_text() -> None:
    def failing(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    def garbage(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"data: {not json}\n\n")

    for handler in (failing, garbage):
        with pytest.raises(ModelUnavailable) as error:
            _gateway(handler).stream(ModelRequest(TaskKind.AGENT, PROMPT), lambda _: None)
        assert PROMPT not in str(error.value)
