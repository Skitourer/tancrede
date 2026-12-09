"""Morning plan, evening review and weekly review (SPEC §14), without model."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from tancrede.domain.rituals import Ritual, RitualKind, build_ritual, ritual_at_opening
from tancrede.persistence.ritual_repository import RitualRepository
from tancrede.services.workload_service import WorkloadService


class RitualService:
    def __init__(
        self,
        workload: WorkloadService,
        runs: RitualRepository,
        enabled: frozenset[RitualKind],
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._workload = workload
        self._runs = runs
        self._enabled = enabled
        self._clock = clock

    def at_opening(self) -> Ritual | None:
        """The ritual due now, recorded as shown; None: the plain daily brief."""
        now = self._clock()
        kind = ritual_at_opening(now, self._runs.shown(), self._enabled)
        return self.run(kind) if kind is not None else None

    def run(self, kind: RitualKind) -> Ritual:
        """Built now and recorded as shown (an asked ritual is not offered again)."""
        items = self._workload.items()
        ritual = build_ritual(kind, items, self._workload.assess(items))
        self._runs.mark(kind, self._clock().date())
        return ritual
