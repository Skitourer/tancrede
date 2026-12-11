"""`render_config` writes TOML that loads back to the same answers."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import httpx
import pytest

from tancrede.config.settings import parse_settings
from tancrede.config.template import TEMPLATE_URL, ConfigAnswers, inline_array, render_config
from tancrede.domain.errors import ModelUnavailable
from tancrede.models import list_models


def test_round_trip_with_special_characters() -> None:
    answers = ConfigAnswers(
        mode="enclave",
        base_url="https://gateway.example.com/v1",
        model='model "quoted"',
        allowed_folders=[Path("C:\\Users\\someone\\Notes"), Path("/home/someone/l'été")],
        excluded_labels=["FICTIVE-SECRET", 'A "B" \\ C'],
        allowed_hosts=["gateway.example.com"],
        api_key="sk-fictive",
    )
    settings = parse_settings(tomllib.loads(render_config(answers)))
    assert settings.mode == "enclave"
    assert settings.allowed_folders == answers.allowed_folders
    gateway = settings.gateways["local"]
    assert gateway.model == answers.model and gateway.base_url == answers.base_url
    assert gateway.api_key is not None and gateway.api_key.get_secret_value() == "sk-fictive"
    assert settings.enclave.allowed_hosts == ["gateway.example.com"]
    rules = settings.classification.excluded_labels
    assert [(r.name, r.patterns) for r in rules] == [(n, [n]) for n in answers.excluded_labels]


def test_no_api_key_line_without_key() -> None:
    text = render_config(ConfigAnswers(mode="open", base_url="http://localhost:1/v1", model="m"))
    assert "api_key" not in text
    assert parse_settings(tomllib.loads(text)).classification.excluded_labels == []


def _transport(response: httpx.Response) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        return response

    return httpx.MockTransport(handler)


def test_list_models_sorted() -> None:
    response = httpx.Response(200, json={"data": [{"id": "b"}, {"id": "a"}]})
    assert list_models("http://localhost:1/v1", transport=_transport(response)) == ["a", "b"]


@pytest.mark.parametrize(
    ("response", "fragment"),
    [
        (httpx.Response(401), "HTTP 401"),
        (httpx.Response(200, json={"models": []}), "réponse invalide"),
        (httpx.Response(200, text="not json"), "réponse invalide"),
    ],
)
def test_list_models_errors(response: httpx.Response, fragment: str) -> None:
    with pytest.raises(ModelUnavailable, match=fragment):
        list_models("http://localhost:1/v1", transport=_transport(response))


def test_list_models_connection_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ModelUnavailable, match="connexion impossible"):
        list_models("http://localhost:1/v1", transport=httpx.MockTransport(handler))


def test_optional_keys_are_written_commented_with_their_real_defaults() -> None:
    # Asked by the maintainer: the generated file must show what can be changed.
    text = render_config(
        ConfigAnswers(mode="enclave", base_url="http://x/v1", model="m", outlook=True)
    )
    settings = parse_settings(tomllib.loads(text))
    assert settings.outlook.enabled and settings.outlook.actions == []
    assert TEMPLATE_URL in text and "# actions = []" in text and "# focus = [" in text
    uncommented = re.sub(r"^# (\w+ = )", r"\1", text, flags=re.MULTILINE)
    assert parse_settings(tomllib.loads(uncommented)) == settings  # same values as defaults


def test_inline_array() -> None:
    assert inline_array(["send", 'a "b"']) == '["send", "a \\"b\\""]'
    assert inline_array([]) == "[]"
