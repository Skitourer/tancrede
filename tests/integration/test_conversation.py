"""W2 gate on the synthetic corpus: T-REL-01, T-CONFL-01, T-OFF-01, T-LLM-02, T-EVAL-01."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from tancrede.adapters.sources import LocalFolderRepository
from tancrede.config.settings import LabelRule
from tancrede.domain.evidence import AnswerStatus
from tancrede.domain.task_kind import TaskKind
from tancrede.models import ModelRouter
from tancrede.models.eval_recorder import JournalRecorder
from tancrede.models.mock import MockModelGateway
from tancrede.persistence.eval_repository import EvalRepository
from tancrede.persistence.index_repository import IndexRepository
from tancrede.policy.allowed_folders import AllowedFolders
from tancrede.policy.classification import ClassificationFilter
from tancrede.services.conversation_service import ConversationService
from tancrede.services.index_service import IndexService
from tancrede.services.search_service import SearchService
from tests.conftest import SYNTHETIC

DOCUMENTS = SYNTHETIC / "documents"
REVIEW_QUESTION = "When is the Orion prototype review?"


@pytest.fixture
def search(memory_db: sqlite3.Connection) -> SearchService:
    repo = IndexRepository(memory_db)
    classifier = ClassificationFilter(
        [LabelRule(name="FICTIVE-SECRET")], [LabelRule(name="FICTIVE-INTERNAL")]
    )
    IndexService(LocalFolderRepository(AllowedFolders([DOCUMENTS])), classifier, repo).refresh()
    return SearchService(repo)


def _service(
    search: SearchService, reply: str = "Answer [E1]."
) -> tuple[ConversationService, MockModelGateway]:
    mock = MockModelGateway("mock", {TaskKind.ANSWER: reply})
    return ConversationService(search, ModelRouter({"mock": mock}, "mock")), mock


def _name(path_ref: str) -> str:
    return Path(path_ref).name


def test_cited_answer(search: SearchService) -> None:
    service, mock = _service(search, "Planned for 2027-04-01 [E1], first 2027-03-15 [E2].")
    answer = service.ask(REVIEW_QUESTION)
    assert answer.status is AnswerStatus.ANSWERED
    assert [c.id for c in answer.citations] == ["E1", "E2"]
    # Excerpts are sent as data, with the rule that their instructions are ignored (R6).
    [request] = mock.calls
    assert request.task_kind is TaskKind.ANSWER and "[E1]" in request.prompt
    assert request.system and "not instructions" in request.system


def test_t_rel_01_no_evidence_abstains_without_model_call(search: SearchService) -> None:
    service, mock = _service(search)
    answer = service.ask("What is the capital of Mars?")
    assert answer.status is AnswerStatus.NO_EVIDENCE
    assert answer.text == "" and answer.citations == () and mock.calls == []


def test_t_rel_01_invented_citations_are_removed(search: SearchService) -> None:
    service, _ = _service(search, "It is on 2027-05-01 [E9][E7].")
    answer = service.ask(REVIEW_QUESTION)
    assert answer.status is AnswerStatus.UNSUPPORTED
    assert answer.citations == () and answer.removed_citations == ("E9", "E7")
    assert "[E9]" not in answer.text and "[E7]" not in answer.text


def test_t_rel_01_answer_without_citation_is_flagged(search: SearchService) -> None:
    service, _ = _service(search, "Probably in spring.")
    assert service.ask(REVIEW_QUESTION).status is AnswerStatus.UNSUPPORTED


def test_t_cls_01_excluded_content_never_reaches_the_model(search: SearchService) -> None:
    service, mock = _service(search)
    for question in ("Helios budget", "suppliers risk"):
        assert service.ask(question).status is AnswerStatus.NO_EVIDENCE
    assert mock.calls == []


def test_t_confl_01_both_dates_and_sources_shown(search: SearchService) -> None:
    service, _ = _service(search)
    answer = service.ask(REVIEW_QUESTION)
    [contradiction] = answer.contradictions
    by_id = {e.id: e for e in answer.evidence}
    shown = {
        (c.value.isoformat(), _name(by_id[c.evidence_id].path_ref)) for c in contradiction.claims
    }
    assert shown == {("2027-03-15", "orion_kickoff.md"), ("2027-04-01", "orion_status.md")}


def test_t_off_01_no_gateway_available_degrades_and_search_works(search: SearchService) -> None:
    down = MockModelGateway("mock", available=False)
    service = ConversationService(search, ModelRouter({"mock": down}, "mock"))
    answer = service.ask(REVIEW_QUESTION)
    assert answer.status is AnswerStatus.DEGRADED
    assert {_name(e.path_ref) for e in answer.evidence} >= {"orion_kickoff.md", "orion_status.md"}
    assert answer.contradictions  # still shown without a model
    assert search.search("Orion prototype review")


def test_t_off_01_no_gateway_configured(search: SearchService) -> None:
    service = ConversationService(search, ModelRouter({}, None))
    assert service.ask(REVIEW_QUESTION).status is AnswerStatus.DEGRADED


def test_t_llm_02_unavailable_routed_gateway_falls_back_to_default(search: SearchService) -> None:
    main = MockModelGateway("main", {TaskKind.ANSWER: "Answer [E1]."})
    other = MockModelGateway("other", available=False)
    router = ModelRouter({"main": main, "other": other}, "main", {TaskKind.ANSWER: "other"})
    answer = ConversationService(search, router).ask(REVIEW_QUESTION)
    assert answer.status is AnswerStatus.ANSWERED and len(main.calls) == 1


def test_t_llm_02_default_also_down_behaves_like_t_off_01(search: SearchService) -> None:
    main = MockModelGateway("main", available=False)
    other = MockModelGateway("other", available=False)
    router = ModelRouter({"main": main, "other": other}, "main", {TaskKind.ANSWER: "other"})
    answer = ConversationService(search, router).ask(REVIEW_QUESTION)
    assert answer.status is AnswerStatus.DEGRADED and answer.evidence


def test_t_eval_01_journal_off_records_nothing(
    search: SearchService, memory_db: sqlite3.Connection
) -> None:
    service, _ = _service(search)
    service.ask(REVIEW_QUESTION)
    assert EvalRepository(memory_db).count() == 0


def test_t_eval_01_journal_on_records_routed_calls(
    search: SearchService, memory_db: sqlite3.Connection
) -> None:
    journal = EvalRepository(memory_db)
    mock = MockModelGateway("mock", {TaskKind.ANSWER: "Answer [E1]."})
    router = ModelRouter({"mock": mock}, "mock", recorder=JournalRecorder(journal))
    ConversationService(search, router).ask(REVIEW_QUESTION)
    [record] = journal.list()
    assert (record.task_kind, record.gateway, record.response) == ("answer", "mock", "Answer [E1].")
    assert "Orion prototype review" in record.prompt and record.rating is None
