"""Streaming (T-STREAM-01): partial `say`, router sink, agent cancellation."""

from __future__ import annotations

import sqlite3

from tancrede.domain.task_kind import TaskKind
from tancrede.models.router import ModelRouter
from tancrede.models.types import ModelRequest, ModelResponse, StreamSink
from tancrede.persistence.pseudonym_repository import PseudonymRepository
from tancrede.policy.pseudonyms import Pseudonymizer
from tancrede.services.agent_service import partial_say


class StreamingGateway:
    """Gives its answer in fixed pieces."""

    def __init__(self, pieces: list[str]) -> None:
        self.pieces = pieces

    @property
    def name(self) -> str:
        return "streaming"

    @property
    def endpoint_hosts(self) -> frozenset[str]:
        return frozenset()

    def complete(self, request: ModelRequest) -> ModelResponse:
        return ModelResponse("".join(self.pieces), self.name, "m", 0)

    def stream(self, request: ModelRequest, sink: StreamSink) -> ModelResponse:
        text = ""
        for piece in self.pieces:
            text += piece
            sink(text)
        return ModelResponse(text, self.name, "m", 0)


def test_partial_say_decodes_what_has_arrived() -> None:
    assert partial_say("Plain answer so") == "Plain answer so"
    assert partial_say('{"tools": [], "sa') == ""
    assert partial_say('{"say": "Ligne 1\\nLigne \\"2') == 'Ligne 1\nLigne "2'
    assert partial_say('{"say": "caf\\u00e9 et th\\u00') == "café et th"  # cut escape waits
    assert partial_say('{"say": "Fini.", "tools": [{"name": "x"}]}') == "Fini."
    assert partial_say('{"say": "a\\') == "a"


def test_router_sink_receives_unmasked_text(memory_db: sqlite3.Connection) -> None:
    pseudonyms = Pseudonymizer(PseudonymRepository(memory_db))
    pseudonyms.mask("sam@orion.example")  # token [email-1]
    gateway = StreamingGateway(["Écrivez à [ema", "il-1] demain."])
    router = ModelRouter({"streaming": gateway}, "streaming", mask=pseudonyms)
    texts: list[str] = []
    response = router.complete(ModelRequest(TaskKind.AGENT, "q"), texts.append)
    assert texts == ["Écrivez à [ema", "Écrivez à sam@orion.example demain."]
    assert response.text == "Écrivez à sam@orion.example demain."


def test_without_sink_or_streaming_the_answer_comes_whole() -> None:
    router = ModelRouter({"streaming": StreamingGateway(["a", "b"])}, "streaming")
    assert router.complete(ModelRequest(TaskKind.AGENT, "q")).text == "ab"
