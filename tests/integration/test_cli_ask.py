"""`tancrede search` and `tancrede ask` end to end on the `dev` profile."""

from __future__ import annotations

from pathlib import Path

import pytest

from tancrede.app.cli import main
from tancrede.persistence.database import open_database
from tancrede.persistence.eval_repository import EvalRepository
from tests.conftest import REPO, SYNTHETIC

DEV_DATABASE = REPO / ".dev-data" / "tancrede.db"
LABELS = (
    '[[classification.excluded_labels]]\nname = "FICTIVE-SECRET"\n'
    '[[classification.included_labels]]\nname = "FICTIVE-INTERNAL"\n'
)


def _dev_config(tmp_path: Path, extra: str) -> str:
    folder = (SYNTHETIC / "documents").as_posix()
    cfg = tmp_path / "dev.toml"
    cfg.write_text(f"allowed_folders = ['{folder}']\n{extra}\n{LABELS}", encoding="utf-8")
    return str(cfg)


def _journal_size() -> int:
    conn = open_database(DEV_DATABASE)
    try:
        return EvalRepository(conn).count()
    finally:
        conn.close()


@pytest.fixture(autouse=True)
def indexed() -> None:
    assert main(["--profile", "dev", "index"]) == 0


def test_search_without_model(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--profile", "dev", "search", "Orion prototype review"]) == 0
    out = capsys.readouterr().out
    assert "orion_kickoff.md" in out and "orion_status.md" in out


def test_ask_shows_contradiction_and_sources(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--profile", "dev", "ask", "When is the Orion prototype review?"]) == 0
    out = capsys.readouterr().out
    # The dev mock answers "pong": no citation, so the answer is flagged (R4).
    assert "réponse partielle" in out
    assert "Contradiction" in out and "2027-03-15" in out and "2027-04-01" in out
    assert "[E1]" in out and "orion_kickoff.md" in out


def test_ask_without_evidence_abstains(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--profile", "dev", "ask", "What is the capital of Mars?"]) == 0
    assert "Aucune source trouvée" in capsys.readouterr().out


def test_t_off_01_no_model_configured(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cfg = _dev_config(tmp_path, "")
    assert main(["--profile", "dev", "--config", cfg, "ask", "Orion prototype review"]) == 0
    out = capsys.readouterr().out
    assert "Mode dégradé" in out and "orion_status.md" in out


def test_t_eval_01_journal_off_by_default(capsys: pytest.CaptureFixture[str]) -> None:
    before = _journal_size()
    assert main(["--profile", "dev", "ask", "Orion prototype review"]) == 0
    assert _journal_size() == before


def test_t_eval_01_journal_on_in_dev_stays_in_dev_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = _dev_config(
        tmp_path, 'eval_journal = true\ndefault_gateway = "mock"\n[gateways.mock]\ntype = "mock"\n'
    )
    before = _journal_size()
    assert main(["--profile", "dev", "--config", cfg, "ask", "Orion prototype review"]) == 0
    assert _journal_size() == before + 1
    conn = open_database(DEV_DATABASE)
    try:
        record = EvalRepository(conn).list()[-1]
    finally:
        conn.close()
    # Only synthetic content: the excerpts come from the fictitious corpus.
    assert "fictitious" in record.prompt and "FICTIVE-SECRET" not in record.prompt
