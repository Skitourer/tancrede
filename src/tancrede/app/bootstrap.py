"""Manual dependency injection (SPEC §6): the one place where things are wired."""

from __future__ import annotations

import logging
import os
import sqlite3
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from tancrede import i18n
from tancrede.adapters.outlook import (
    OutlookConnector,
    outlook_connector,
    outlook_installed,
)
from tancrede.adapters.outlook_actions import outlook_writer
from tancrede.adapters.outlook_strong import outlook_strong_writer
from tancrede.adapters.sources import LocalFolderRepository
from tancrede.adapters.tame import TameCli, TameTaskStore
from tancrede.app.destinations import (
    ConfirmOpen,
    Destination,
    destinations_text,
    model_destinations,
    refuse_open,
)
from tancrede.app.logging_setup import configure_logging
from tancrede.config.profiles import (
    Profile,
    ProfilePaths,
    check_profile,
    default_dev_settings,
    ensure_real_allowed_here,
    repo_root,
    resolve_paths,
)
from tancrede.config.settings import Settings, load_settings
from tancrede.domain.day_load import WorkHours
from tancrede.domain.errors import ConfigError
from tancrede.domain.rituals import RitualKind
from tancrede.i18n import t
from tancrede.models import ModelRouter
from tancrede.models.eval_recorder import JournalRecorder
from tancrede.models.factory import build_router
from tancrede.models.plugins import GatewayFactory, discover_gateway_factories
from tancrede.persistence.conversation_repository import ConversationRepository
from tancrede.persistence.database import open_database
from tancrede.persistence.draft_repository import DraftRepository
from tancrede.persistence.eval_repository import EvalRepository
from tancrede.persistence.index_repository import IndexRepository
from tancrede.persistence.mail_item_repository import MailItemRepository
from tancrede.persistence.memory_repository import MemoryRepository
from tancrede.persistence.mode_repository import ModeRepository
from tancrede.persistence.note_repository import NoteRepository
from tancrede.persistence.personality_repository import PersonalityRepository
from tancrede.persistence.project_repository import ProjectRepository
from tancrede.persistence.proposal_repository import ProposalRepository
from tancrede.persistence.pseudonym_repository import PseudonymRepository
from tancrede.persistence.ritual_repository import RitualRepository
from tancrede.persistence.style_repository import StyleConsentRepository
from tancrede.persistence.tame_link_repository import TameLinkRepository
from tancrede.persistence.task_store import TaskStore
from tancrede.policy.allowed_folders import AllowedFolders
from tancrede.policy.classification import ClassificationFilter
from tancrede.policy.mode_guard import ModeGuard, check_settings
from tancrede.policy.mode_switch import ModePrompt, resolve_mode
from tancrede.policy.pseudonyms import Pseudonymizer
from tancrede.services.agent_service import AgentService
from tancrede.services.assistant_service import AssistantService
from tancrede.services.calendar_service import CalendarService
from tancrede.services.conversation_service import ConversationService
from tancrede.services.index_service import IndexService
from tancrede.services.mail_actions import STRONG_NAMES, MailActions
from tancrede.services.note_service import NoteService
from tancrede.services.project_service import ProjectService
from tancrede.services.proposal_service import ProposalService
from tancrede.services.ritual_service import RitualService
from tancrede.services.search_service import SearchService
from tancrede.services.tame_shell import TameShell
from tancrede.services.workload_service import WorkloadService

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class AppContext:
    profile: Profile
    paths: ProfilePaths
    settings: Settings
    router: ModelRouter
    database: sqlite3.Connection
    index: IndexService
    sources: LocalFolderRepository  # its folders change from the app (Settings › Folders)
    search: SearchService
    conversation: ConversationService
    notes: NoteService
    projects: ProjectService
    proposals: ProposalService
    workload: WorkloadService
    assistant: AssistantService
    agent: AgentService
    mode_overridden: bool  # configured `open` not confirmed: running in `enclave`
    destinations: tuple[Destination, ...]  # configured models and their addresses
    notices: tuple[str, ...] = ()  # translation keys shown once in the chat at startup

    @property
    def mode(self) -> str:
        return self.settings.mode

    def close(self) -> None:
        self.database.close()


def load_profile_settings(
    profile: Profile, paths: ProfilePaths, repo: Path | None, config_path: Path | None
) -> Settings:
    if config_path is not None:
        if profile is not Profile.DEV:
            raise ConfigError("config_only_dev")
        return load_settings(config_path)
    if profile is Profile.DEV and not paths.config_file.is_file():
        assert repo is not None
        return default_dev_settings(repo)
    return load_settings(paths.config_file)


def bootstrap(
    profile: Profile,
    *,
    environ: Mapping[str, str] = os.environ,
    config_path: Path | None = None,
    confirm_mode: ConfirmOpen = refuse_open,
) -> AppContext:
    """`confirm_mode` answers the blocking mode questions (T-MODE-05/06); default: no."""
    repo = repo_root()
    if profile is Profile.REAL:
        ensure_real_allowed_here(environ)  # before reading anything real (T-DEV-02)
    paths = resolve_paths(profile, environ, repo)
    settings = load_profile_settings(profile, paths, repo, config_path)
    i18n.set_locale(i18n.choose_locale(settings.language, i18n.system_locale(environ)))
    check_profile(profile, settings, paths, repo)  # T-DEV-01
    check_settings(settings)  # T-MODE-03

    paths.root.mkdir(parents=True, exist_ok=True)
    configure_logging(profile, paths)

    database = open_database(paths.database)
    try:
        return _wire(profile, paths, settings, database, confirm_mode)
    except BaseException:
        database.close()
        raise


def task_store(settings: Settings, database: sqlite3.Connection) -> TaskStore:
    """Tancrède's database, or the TAME list when configured (SPEC §16).

    TAME is read once here so a missing or failing `tk` stops the start with a clear
    message instead of tasks silently disappearing (T-TAME-04).
    """
    if settings.tasks.store != "tame":
        return ProjectRepository(database)
    store = TameTaskStore(
        tame_cli(settings), TameLinkRepository(database), t("assistant.inbox_project")
    )
    store.list_projects()
    return store


def tame_cli(settings: Settings) -> TameCli:
    return TameCli(settings.tasks.tame_command, settings.tasks.tame_home)


def tame_shell(settings: Settings, store: TaskStore) -> TameShell | None:
    """`/tk` in the chat, only when TAME keeps the tasks (SPEC §16)."""
    if not isinstance(store, TameTaskStore):
        return None
    return TameShell(tame_cli(settings), store.refresh)


@dataclass(frozen=True)
class OutlookLink:
    connector: OutlookConnector | None
    notice: str = ""  # translation key when the connector is enabled but cannot work


def connect_outlook(
    settings: Settings, installed: Callable[[], bool] = outlook_installed
) -> OutlookLink:
    """The Outlook connector when enabled (SPEC §17).

    Another system is a configuration that can never work: startup refused. Windows
    without classic Outlook (none, or the new Outlook only) runs as if the connector
    were off, with a notice, so the app stays usable and no closed-Outlook message
    suggests a temporary failure.
    """
    if not settings.outlook.enabled:
        return OutlookLink(None)
    if sys.platform != "win32":
        raise ConfigError("outlook_windows_only")
    if not installed():
        log.warning("outlook.not_installed")
        return OutlookLink(None, "notices.outlook_not_installed")
    return OutlookLink(outlook_connector(settings.outlook))


def _wire(
    profile: Profile,
    paths: ProfilePaths,
    configured: Settings,
    database: sqlite3.Connection,
    confirm_mode: ConfirmOpen,
) -> AppContext:
    modes = ModeRepository(database)
    destinations = model_destinations(configured)
    text = destinations_text(destinations)

    def confirm(prompt: ModePrompt) -> bool:
        return confirm_mode(prompt, text)

    resolution = resolve_mode(configured.mode, modes.current(), confirm)
    settings = configured.model_copy(update={"mode": resolution.effective})
    check_settings(settings)  # T-MODE-03 again: open refused may fall back to enclave

    factories: dict[str, GatewayFactory] = {}
    if settings.plugin_gateway_types:
        allowed = settings.enclave.allowed_plugins if settings.mode == "enclave" else None
        factories = discover_gateway_factories(allowed)  # T-MODE-04
    guard = ModeGuard.from_settings(settings)
    # Evaluation journal off by default; when on, stored in this profile's database (T-EVAL-01).
    recorder = JournalRecorder(EvalRepository(database)) if settings.eval_journal else None
    # Every prompt leaves with email addresses and header names pseudonymised (T-PSEUDO-01).
    pseudonyms = Pseudonymizer(PseudonymRepository(database))
    router = build_router(
        settings, plugin_factories=factories, guard=guard, recorder=recorder, mask=pseudonyms
    )  # T-MODE-01

    classifier = ClassificationFilter(
        settings.classification.excluded_labels, settings.classification.included_labels
    )
    sources = LocalFolderRepository(
        AllowedFolders(settings.allowed_folders, settings.excluded_paths)
    )
    index_repository = IndexRepository(database)
    outlook_link = connect_outlook(settings)
    outlook = outlook_link.connector
    mail_items = MailItemRepository(database)
    index = IndexService(
        sources,
        classifier,
        index_repository,
        outlook,
        people=pseudonyms.register_headers,
        mail_items=mail_items,
    )
    # The notes view searches on every keystroke in the UI thread: it never reads Outlook.
    notes = NoteService(
        NoteRepository(database), index_repository, classifier, SearchService(index_repository)
    )
    search = SearchService(
        index_repository, before_search=index.current_emails if outlook is not None else None
    )
    project_repository = task_store(settings, database)
    proposal_repository = ProposalRepository(database)
    calendar = (
        CalendarService(
            outlook,
            classifier,
            rules=settings.workload.rules,
            people=pseudonyms.register_headers,
        )
        if outlook is not None
        else None
    )
    actions = frozenset(settings.outlook.actions)
    mail = (
        MailActions(
            outlook_writer(),
            mail_items,
            actions,
            pseudonyms.known_address,
            # Send, delete, invite, respond, delete an event: strong confirmation only (#38).
            outlook_strong_writer() if actions & STRONG_NAMES else None,
            frozenset(settings.outlook.internal_domains),
            changed=index.mail_changed,
            drafts=DraftRepository(database),
            event=calendar.find if calendar is not None else None,
        )
        if outlook is not None and actions
        else None
    )  # Outlook actions, each one confirmed (issues #37, #38)
    proposals = ProposalService(database, proposal_repository, project_repository, mail)
    projects = ProjectService(project_repository)
    hours = WorkHours(
        settings.workload.day_start,
        settings.workload.day_end,
        settings.workload.busy,
        settings.workload.saturated,
    )
    workload = WorkloadService(
        project_repository, proposal_repository, calendar=calendar, hours=hours
    )
    conversation = ConversationService(search, router)
    enabled = frozenset(
        kind for kind in RitualKind if getattr(settings.rituals, kind.value)
    )  # config keys are the ritual kinds
    rituals = RitualService(
        workload,
        RitualRepository(database),
        enabled,
        energy_check=settings.rituals.energy,
    )
    assistant = AssistantService(
        conversation, notes, projects, proposals, workload, classifier, router, rituals
    )
    agent = AgentService(
        router=router,
        fallback=assistant,
        search=search,
        notes=notes,
        projects=projects,
        proposals=proposals,
        workload=workload,
        classifier=classifier,
        conversations=ConversationRepository(database),
        personality=PersonalityRepository(database),
        memory=MemoryRepository(database),
        style=StyleConsentRepository(database),
        emails=index.current_emails if outlook is not None else None,
        tame=tame_shell(settings, project_repository),
    )

    if resolution.change is not None:  # recorded once startup succeeded (T-MODE-06)
        modes.record(*resolution.change)
        log.info("mode.changed", extra={"code": resolution.effective})

    log.info("app.started", extra={"code": profile.value, "count": len(router.gateway_names)})
    return AppContext(
        profile=profile,
        paths=paths,
        settings=settings,
        router=router,
        database=database,
        index=index,
        sources=sources,
        search=search,
        conversation=conversation,
        notes=notes,
        projects=projects,
        proposals=proposals,
        workload=workload,
        assistant=assistant,
        agent=agent,
        mode_overridden=resolution.effective != configured.mode,
        destinations=destinations,
        notices=(outlook_link.notice,) if outlook_link.notice else (),
    )
