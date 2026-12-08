"""Proposals and their state."""

from __future__ import annotations

import json
import sqlite3

from tancrede.domain.proposals import Action, ActionKind, Proposal, ProposalState
from tancrede.persistence.database import utc_now

COLUMNS = "id, target, target_version, action, state, created_at, replaced_by"


class ProposalRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(self, target: str, target_version: int, action: Action) -> Proposal:
        payload = json.dumps({"kind": action.kind.value, "params": action.params}, sort_keys=True)
        cur = self._conn.execute(
            "INSERT INTO proposals (target, target_version, action, state, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (target, target_version, payload, ProposalState.PENDING.value, utc_now()),
        )
        proposal = self.get(int(cur.lastrowid or 0))
        assert proposal is not None
        return proposal

    def get(self, proposal_id: int) -> Proposal | None:
        row = self._conn.execute(
            f"SELECT {COLUMNS} FROM proposals WHERE id = ?",  # noqa: S608 - constant columns
            (proposal_id,),
        ).fetchone()
        return _proposal(row) if row else None

    def list(self, state: ProposalState | None = None) -> list[Proposal]:
        if state is None:
            rows = self._conn.execute(
                f"SELECT {COLUMNS} FROM proposals ORDER BY id"  # noqa: S608 - constant columns
            ).fetchall()
        else:
            rows = self._conn.execute(
                f"SELECT {COLUMNS} FROM proposals WHERE state = ? ORDER BY id",  # noqa: S608
                (state.value,),
            ).fetchall()
        return [_proposal(r) for r in rows]

    def set_state(
        self, proposal_id: int, state: ProposalState, replaced_by: int | None = None
    ) -> None:
        self._conn.execute(
            "UPDATE proposals SET state = ?, replaced_by = ? WHERE id = ?",
            (state.value, replaced_by, proposal_id),
        )


def _proposal(row: sqlite3.Row) -> Proposal:
    data = json.loads(row["action"])
    return Proposal(
        id=row["id"],
        target=row["target"],
        target_version=row["target_version"],
        action=Action(ActionKind(data["kind"]), data["params"]),
        state=ProposalState(row["state"]),
        created_at=row["created_at"],
        replaced_by=row["replaced_by"],
    )
