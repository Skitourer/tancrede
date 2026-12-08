"""Evaluation journal recorder (SPEC §10): stores routed calls in the profile database."""

from __future__ import annotations

from tancrede.models.types import ModelRequest, ModelResponse
from tancrede.persistence.eval_repository import EvalRepository


class JournalRecorder:
    """Records each successful routed call as an `EvalRecord`; never writes to logs."""

    def __init__(self, repository: EvalRepository) -> None:
        self._repo = repository

    def record(self, request: ModelRequest, response: ModelResponse) -> None:
        self._repo.add(
            request.task_kind.value,
            response.gateway,
            response.model,
            request.prompt,
            response.text,
            response.latency_ms,
        )
