"""`ModelRouter`: the only entry point to language models (R9, SPEC §6)."""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from dataclasses import replace
from typing import Protocol

from tancrede.domain.errors import ConfigError, ModelUnavailable
from tancrede.domain.task_kind import TaskKind
from tancrede.models.types import (
    ModelGateway,
    ModelRequest,
    ModelResponse,
    StreamingGateway,
    StreamSink,
)

log = logging.getLogger(__name__)


class EndpointGuard(Protocol):
    """Checks a gateway against the mode guardrails; raises `ModeViolation`."""

    def check(self, gateway: ModelGateway) -> None: ...


class EvalRecorder(Protocol):
    """Evaluation journal hook (SPEC §10); absent when the journal is off."""

    def record(self, request: ModelRequest, response: ModelResponse) -> None: ...


class TextMask(Protocol):
    """Pseudonyms (SPEC §5): applied to every prompt, reversed on every answer."""

    def mask(self, text: str) -> str: ...

    def unmask(self, text: str) -> str: ...


class ModelRouter:
    def __init__(
        self,
        gateways: Mapping[str, ModelGateway],
        default: str | None,
        routing: Mapping[TaskKind, str] | None = None,
        guard: EndpointGuard | None = None,
        recorder: EvalRecorder | None = None,
        mask: TextMask | None = None,
    ) -> None:
        """`default=None` with no gateway: no-model mode, every call is unavailable."""
        if default is None:
            if gateways:
                raise ConfigError("default_required")
        elif default not in gateways:
            raise ConfigError("default_undeclared", name=default)
        routing = dict(routing or {})
        for kind, name in routing.items():
            if name not in gateways:
                raise ConfigError("routing_undeclared", kind=kind, name=name)
        self._gateways = dict(gateways)
        self._default = default
        self._routing = routing
        self._guard = guard
        self._recorder = recorder
        self._mask = mask
        if guard is not None:  # startup refusal (T-MODE-01)
            for gateway in self._gateways.values():
                guard.check(gateway)

    @property
    def gateway_names(self) -> list[str]:
        return list(self._gateways)

    @property
    def masks(self) -> bool:
        """True when prompts are pseudonymised (always, once wired by `bootstrap`)."""
        return self._mask is not None

    @property
    def default(self) -> str | None:
        return self._default

    @property
    def available(self) -> bool:
        """False in no-model mode (no gateway configured)."""
        return self._default is not None

    def supports(self, kind: TaskKind) -> bool:
        """False when the gateway for `kind` declares it cannot do it (scripted mock)."""
        name = self.gateway_for(kind)
        if name is None:
            return False
        check = getattr(self._gateways[name], "supports", None)
        return bool(check(kind)) if callable(check) else True

    def endpoint_hosts(self, name: str) -> frozenset[str]:
        return self._gateway(name).endpoint_hosts

    def gateway_for(self, kind: TaskKind) -> str | None:
        return self._routing.get(kind, self._default)

    def complete(self, request: ModelRequest, sink: StreamSink | None = None) -> ModelResponse:
        """Route by task kind; fall back to the default gateway (T-LLM-02).

        With `sink`, a streaming gateway gives the text as it comes (T-STREAM-01); the
        sink always receives unmasked text.
        """
        primary = self.gateway_for(request.task_kind)
        candidates = [n for n in dict.fromkeys((primary, self._default)) if n is not None]
        last_error: ModelUnavailable | None = None
        for name in candidates:
            try:
                return self.complete_with(name, request, sink)
            except ModelUnavailable as exc:
                last_error = exc
                log.warning("router.unavailable", extra={"gateway": name})
        raise ModelUnavailable("no_gateway") from last_error

    def complete_with(
        self, name: str, request: ModelRequest, sink: StreamSink | None = None
    ) -> ModelResponse:
        """Call one named gateway, guard included (used by `check-gateway`)."""
        gateway = self._gateway(name)
        if self._guard is not None:
            self._guard.check(gateway)  # `ModeViolation` is never swallowed
        if self._mask is not None:
            request = replace(
                request,
                prompt=self._mask.mask(request.prompt),
                system=self._mask.mask(request.system) if request.system else request.system,
            )
        start = time.perf_counter()
        if sink is not None and isinstance(gateway, StreamingGateway):
            mask = self._mask
            response = gateway.stream(
                request, lambda text: sink(mask.unmask(text) if mask is not None else text)
            )
        else:
            response = gateway.complete(request)
        if self._recorder is not None:  # what was really sent and received
            self._recorder.record(request, response)
        if self._mask is not None:
            response = replace(response, text=self._mask.unmask(response.text))
        log.info(
            "router.call",
            extra={
                "gateway": name,
                "task_kind": request.task_kind.value,
                "duration_ms": round((time.perf_counter() - start) * 1000),
            },
        )
        return response

    def _gateway(self, name: str) -> ModelGateway:
        try:
            return self._gateways[name]
        except KeyError:
            raise ConfigError("unknown_gateway", name=name) from None
