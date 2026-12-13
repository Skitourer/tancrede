"""Main window: the conversation, other views behind a menu, mode always visible (SPEC §2, §4)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import cast

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QKeySequence,
)
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QMenu, QMessageBox, QStackedWidget

from tancrede.app.bootstrap import AppContext
from tancrede.app.connectors import ConnectorOffers
from tancrede.app.folders import apply_folders
from tancrede.app.outlook_settings import save_outlook
from tancrede.config.profiles import Profile
from tancrede.domain.errors import ConfigError, TaskStoreError
from tancrede.i18n import LOCALES, t
from tancrede.services.index_service import IndexReport
from tancrede.ui.appearance import (
    Appearance,
    load_appearance,
    mix,
    save_appearance,
    stylesheet,
)
from tancrede.ui.appearance_dialog import AppearanceDialog
from tancrede.ui.chat_view import ChatView
from tancrede.ui.folders_dialog import FolderChooser, FoldersDialog, choose_folder
from tancrede.ui.help import (
    NEW_ISSUE_URL,
    TextDialog,
    about_lines,
    current_guide_url,
    log_folder,
    shortcut_lines,
    version_text,
)
from tancrede.ui.identity import app_icon, load_house_fonts
from tancrede.ui.load_indicator import LoadIndicator
from tancrede.ui.mode_indicator import ModeIndicator
from tancrede.ui.notes_view import NotesView
from tancrede.ui.outlook_dialog import OutlookDialog
from tancrede.ui.personality_dialog import PersonalityDialog
from tancrede.ui.presenters import Theme
from tancrede.ui.privacy import PRIVACY_GUIDE_PAGE, privacy_lines
from tancrede.ui.projects_view import ProjectsView
from tancrede.ui.proposal_view import ProposalView
from tancrede.ui.worker import CancelToken, run_in_background

log = logging.getLogger(__name__)

NAVIGATION = ("conversation", "notes", "projects", "proposals")
LOAD_REFRESH_MS = 15 * 60_000  # meetings start and end, the day changes
INDEX_REPORT_MS = 15_000  # how long the end-of-indexing summary stays in the status bar


class IndexCancelled(Exception):
    """The window closed while indexing: stop between two files."""


def app_font(appearance: Appearance, base: QFont) -> QFont:
    font = QFont(base)
    if appearance.font_family:
        font.setFamily(appearance.font_family)
    font.setPointSize(appearance.font_size)
    return font


def apply_appearance(appearance: Appearance) -> None:
    """Font on the application (sizes every widget and menu), colours by style sheet."""
    load_house_fonts()
    app = QApplication.instance()
    if isinstance(app, QApplication):
        app.setFont(app_font(appearance, QFont()))
        app.setStyleSheet(stylesheet(appearance))


class DesktopShell(QMainWindow):
    def __init__(
        self,
        ctx: AppContext,
        connectors: ConnectorOffers | None = None,
        chooser: FolderChooser = choose_folder,
        open_url: Callable[[QUrl], object] = QDesktopServices.openUrl,
    ) -> None:
        super().__init__()
        self._ctx = ctx
        self._chooser = chooser
        self._open_url = open_url  # browser and file manager; replaced in tests
        self._index_token: CancelToken | None = None
        self._outlook: tuple[list[str], list[str]] | None = None  # saved, applied at restart
        # Folders as last saved: `ctx.settings` keeps those read at startup.
        self._folders = (list(ctx.settings.allowed_folders), list(ctx.settings.excluded_paths))
        self.setWindowTitle(t("ui.title"))
        self.setWindowIcon(app_icon())
        self.resize(1000, 780)
        self._settings_dir: Path = ctx.paths.root
        self.appearance = load_appearance(self._settings_dir)
        apply_appearance(self.appearance)

        self._agent = ctx.agent
        self.chat = ChatView(ctx.agent, ctx.projects, notices=ctx.notices, connectors=connectors)
        self.notes = NotesView(ctx.notes)
        self.projects = ProjectsView(ctx.projects, ctx.proposals)
        self.proposals = ProposalView(ctx.proposals, ctx.projects)
        self.projects.proposal_created.connect(self.proposals.refresh)
        self.proposals.changed.connect(self.projects.refresh)
        self.chat.changed.connect(self.projects.refresh)
        self.chat.quit_requested.connect(self.close)  # `/quitter`
        self.chat.changed.connect(self.proposals.refresh)

        self.stack = QStackedWidget()
        for view in (self.chat, self.notes, self.projects, self.proposals):
            self.stack.addWidget(view)
        self.setCentralWidget(self.stack)
        self._build_menus()
        self._apply_chat_style()

        self.load_indicator = LoadIndicator()
        self.load_indicator.clicked.connect(partial(self.run_command, "/matin"))
        self.load_indicator.setVisible(self.appearance.load_indicator)
        self.statusBar().addPermanentWidget(self.load_indicator)
        self.mode_indicator = ModeIndicator(ctx.mode, ctx.mode_overridden, ctx.destinations)
        self.mode_indicator.privacy_requested.connect(self.show_privacy)
        self.statusBar().addPermanentWidget(self.mode_indicator)
        # Meetings start and end, the day changes: read the load again now and then.
        self.load_timer = QTimer(self)
        self.load_timer.setInterval(LOAD_REFRESH_MS)
        self.load_timer.timeout.connect(self.refresh_load)
        self.load_timer.start()
        self.chat.changed.connect(self.refresh_load)
        self.proposals.changed.connect(self.refresh_load)
        self.refresh_load()
        self.index_status = QLabel()
        self.index_status.hide()
        self.statusBar().addPermanentWidget(self.index_status)
        if not ctx.router.available:
            self.statusBar().addWidget(QLabel(t("mode.no_model")))
        self.show_view(0)

    def _build_menus(self) -> None:
        views = self.menuBar().addMenu(t("ui.menu.views"))
        for number, name in enumerate(NAVIGATION):
            action = QAction(t(f"ui.nav_{name}"), self)
            action.setShortcut(QKeySequence(f"Ctrl+{number + 1}"))
            action.triggered.connect(partial(self.show_view, number))
            views.addAction(action)
            self.addAction(action)  # shortcut active even with the menu bar hidden
        views.addSeparator()
        self.terminal_action = QAction(t("ui.menu.terminal"), self)
        self.terminal_action.setCheckable(True)
        self.terminal_action.setChecked(self.appearance.terminal)
        self.terminal_action.setShortcut(QKeySequence("Ctrl+T"))
        self.terminal_action.toggled.connect(self.set_terminal)
        views.addAction(self.terminal_action)
        self.addAction(self.terminal_action)
        self.timestamps_action = QAction(t("ui.menu.timestamps"), self)
        self.timestamps_action.setCheckable(True)
        self.timestamps_action.setChecked(self.appearance.timestamps)
        self.timestamps_action.toggled.connect(self.set_timestamps)
        views.addAction(self.timestamps_action)
        self.load_action = QAction(t("ui.menu.load_indicator"), self)
        self.load_action.setCheckable(True)
        self.load_action.setChecked(self.appearance.load_indicator)
        self.load_action.toggled.connect(self.set_load_indicator)
        views.addAction(self.load_action)
        settings = self.menuBar().addMenu(t("ui.menu.settings"))
        appearance = QAction(t("ui.menu.appearance"), self)
        appearance.setShortcut(QKeySequence("Ctrl+,"))
        appearance.triggered.connect(self.edit_appearance)
        settings.addAction(appearance)
        self.addAction(appearance)
        personality = QAction(t("ui.menu.personality"), self)
        personality.triggered.connect(self.edit_personality)
        settings.addAction(personality)
        self.folders_action = QAction(t("ui.menu.folders"), self)
        self.folders_action.triggered.connect(self.edit_folders)
        # `dev` reads the fixtures only; its folders are not edited from the app.
        editable = self._ctx.profile is Profile.REAL and self._ctx.paths.config_file.is_file()
        self.folders_action.setEnabled(editable)
        settings.addAction(self.folders_action)
        self.outlook_action = QAction(t("ui.menu.outlook"), self)
        self.outlook_action.triggered.connect(self.edit_outlook)
        self.outlook_action.setEnabled(editable and self._ctx.settings.outlook.enabled)
        settings.addAction(self.outlook_action)
        self.index_action = QAction(t("ui.menu.index_now"), self)
        self.index_action.triggered.connect(self.start_indexing)
        settings.addAction(self.index_action)
        languages = settings.addMenu(t("ui.menu.language"))
        group = QActionGroup(self)
        self.language_actions: dict[str, QAction] = {}
        for code in ("auto", *LOCALES):
            action = QAction(t(f"ui.language.{code}"), self, checkable=True)
            action.setChecked(self.appearance.language == code)
            action.triggered.connect(partial(self.set_language, code))
            group.addAction(action)
            languages.addAction(action)
            self.language_actions[code] = action
        conversation = self.menuBar().addMenu(t("ui.menu.conversation"))
        clear = QAction(t("ui.menu.clear_screen"), self)
        clear.setShortcut(QKeySequence("Ctrl+L"))
        clear.triggered.connect(partial(self.run_command, "/effacer"))
        conversation.addAction(clear)
        self.addAction(clear)
        search = QAction(t("ui.menu.search_history"), self)
        search.setShortcut(QKeySequence("Ctrl+R"))
        search.triggered.connect(self.search_history)
        conversation.addAction(search)
        self.addAction(search)
        for key, command in (
            ("new_conversation", "/nouvelle"),
            ("forget_conversation", "/oublier"),
            ("commands", "/aide"),
        ):
            action = QAction(t(f"ui.menu.{key}"), self)
            action.triggered.connect(partial(self.run_command, command))
            conversation.addAction(action)
        self._build_help_menu()

    def _build_help_menu(self) -> None:
        help_menu = self.menuBar().addMenu(t("ui.menu.help"))
        self.help_actions: dict[str, QAction] = {}
        entries = (
            ("guide", self.open_guide, QKeySequence.StandardKey.HelpContents),
            ("commands", partial(self.run_command, "/aide"), None),
            ("shortcuts", self.show_shortcuts, None),
            ("privacy", self.show_privacy, None),
            (None, None, None),
            ("logs", self.open_logs, None),
            ("report", self.report_problem, None),
            (None, None, None),
            ("about", self.show_about, None),
        )
        for key, slot, shortcut in entries:
            if key is None or slot is None:
                help_menu.addSeparator()
                continue
            action = QAction(t(f"ui.help.{key}"), self)
            action.triggered.connect(slot)
            if shortcut is not None:
                action.setShortcut(QKeySequence(shortcut))
                self.addAction(action)
            help_menu.addAction(action)
            self.help_actions[key] = action

    def open_guide(self) -> None:
        self._open_url(QUrl(current_guide_url()))

    def show_shortcuts(self) -> None:
        menus = self.menuBar().findChildren(QMenu)
        actions = [action for menu in menus for action in menu.actions()]
        lines = [t("ui.help.shortcuts"), *shortcut_lines(actions)]
        TextDialog(t("ui.help.shortcuts"), lines, self).exec()

    def show_privacy(self) -> None:
        """Help › Privacy: how data is protected, then this installation's settings."""
        settings = self._ctx.settings
        lines = privacy_lines(
            mode=self._ctx.mode,
            overridden=self._ctx.mode_overridden,
            destinations=self._ctx.destinations,
            excluded_labels=len(settings.classification.excluded_labels),
            outlook=settings.outlook.enabled,
            skip_private=settings.outlook.skip_private,
        )
        guide = QUrl(current_guide_url() + PRIVACY_GUIDE_PAGE)
        link = (t("ui.help.privacy_guide"), partial(self._open_url, guide))
        TextDialog(t("ui.help.privacy"), lines, self, link).exec()

    def open_logs(self) -> None:
        self._open_url(QUrl.fromLocalFile(str(log_folder(self._ctx.paths.logs_dir))))

    def report_problem(self) -> None:
        """Versions copied for the report; the person writes it, nothing is sent by the app."""
        QGuiApplication.clipboard().setText(version_text())
        QMessageBox.information(self, t("ui.help.report"), t("ui.help.report_copied"))
        self._open_url(QUrl(NEW_ISSUE_URL))

    def show_about(self) -> None:
        TextDialog(t("ui.help.about"), about_lines(), self).exec()

    def show_view(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        current = self.stack.currentWidget()
        if current is self.proposals:
            self.proposals.refresh()
        elif current is self.projects:
            self.projects.refresh()
        elif current is self.chat:
            self.chat.prompt.setFocus()

    def search_history(self) -> None:
        self.show_view(0)
        self.chat.open_history_search()

    def run_command(self, command: str) -> None:
        """Menu entries run the matching chat command, so both stay identical."""
        self.show_view(0)
        if not self.chat.busy:
            self.chat.submit(command)

    def edit_appearance(self) -> None:
        dialog = AppearanceDialog(self.appearance, apply_appearance, self)
        if dialog.exec():
            self.set_appearance(dialog.value)

    def edit_personality(self) -> None:
        dialog = PersonalityDialog(self._agent.profile(), self)
        if dialog.exec():
            self._agent.save_profile(dialog.value)

    def edit_folders(self) -> None:
        dialog = FoldersDialog(*self._folders, self, self._chooser)
        if not dialog.exec():
            return
        self.save_folders(dialog.allowed, dialog.excluded)

    def edit_outlook(self) -> None:
        outlook = self._ctx.settings.outlook
        actions, domains = self._outlook or (list(outlook.actions), list(outlook.internal_domains))
        dialog = OutlookDialog(actions, domains, self)
        if dialog.exec():
            self.save_outlook(dialog.chosen_actions, dialog.domains)

    def save_outlook(self, actions: list[str], domains: list[str]) -> bool:
        """Write the Outlook actions and domains; they apply at the next start."""
        try:
            save_outlook(self._ctx.paths.config_file, actions, domains)
        except ConfigError as exc:
            QMessageBox.warning(self, t("ui.outlook.title"), str(exc))
            return False
        self._outlook = (list(actions), list(domains))
        QMessageBox.information(self, t("ui.outlook.title"), t("ui.outlook.restart"))
        return True

    def save_folders(self, allowed: list[Path], excluded: list[Path]) -> bool:
        """Write the folders, then index them in the background; False if refused."""
        try:
            apply_folders(self._ctx.paths.config_file, self._ctx.sources, allowed, excluded)
        except ConfigError as exc:
            QMessageBox.warning(self, t("ui.folders.title"), str(exc))
            return False
        self._folders = (list(allowed), list(excluded))
        self.start_indexing()
        return True

    @property
    def indexing(self) -> bool:
        return self._index_token is not None

    def start_indexing(self) -> None:
        """Read the allowed folders (and emails) again, off the UI thread, with progress."""
        if self._index_token is not None:
            return
        token = CancelToken()
        self._index_token = token
        self.index_action.setEnabled(False)
        self.index_status.setText(t("ui.index.starting"))
        self.index_status.show()

        def work(report: Callable[[object], None]) -> object:
            def progress(count: int, path: Path) -> None:
                if token.cancelled:
                    raise IndexCancelled
                report((count, path.name))

            return self._ctx.index.refresh(progress)

        run_in_background(
            work, self._indexed, self._index_failed, token, on_partial=self._index_progress
        )

    def _index_progress(self, value: object) -> None:
        if isinstance(value, tuple):
            count, name = cast(tuple[int, str], value)
            self.index_status.setText(t("ui.index.progress", count=count, name=name))

    def _indexed(self, result: object) -> None:
        self._end_indexing()
        assert isinstance(result, IndexReport)
        summary = t(
            "ui.index.done",
            indexed=result.indexed,
            unchanged=result.unchanged,
            excluded=result.excluded + result.non_extractable,
            removed=result.removed,
        )
        self.statusBar().showMessage(summary, INDEX_REPORT_MS)
        self.chat.changed.emit()  # views showing sources refresh

    def _index_failed(self, error: Exception) -> None:
        self._end_indexing()
        QMessageBox.warning(self, t("ui.menu.index_now"), t("ui.index.failed", message=error))

    def _end_indexing(self) -> None:
        self._index_token = None
        self.index_action.setEnabled(True)
        self.index_status.hide()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - Qt override
        if self._index_token is not None:
            self._index_token.cancel()  # stops between two files; run_ui waits for it
        super().closeEvent(event)

    def set_appearance(self, appearance: Appearance) -> None:
        """Apply and keep for the next start (T-UI-01)."""
        self.appearance = appearance
        apply_appearance(appearance)
        self._apply_chat_style()
        save_appearance(self._settings_dir, appearance)

    def set_terminal(self, terminal: bool) -> None:
        """View menu: conversation in terminal style, kept with the appearance."""
        if terminal != self.appearance.terminal:
            self.set_appearance(self.appearance.model_copy(update={"terminal": terminal}))

    def set_language(self, code: str) -> None:
        """Settings menu: interface language, used from the next start (texts already
        shown are not rebuilt)."""
        if code != self.appearance.language:
            self.set_appearance(self.appearance.model_copy(update={"language": code}))
            QMessageBox.information(self, t("ui.menu.language"), t("ui.language.restart"))

    def refresh_load(self) -> None:
        """Read the load on the UI thread, like `/matin`: the SQLite connection is shared
        and two threads reading it at once fail ("bad parameter or other API misuse")."""
        try:
            workload = self._ctx.workload.assess()
        except TaskStoreError as exc:  # tk unavailable: the pill keeps its last level
            log.warning("load.failed", extra={"code": exc.code})
            return
        self.load_indicator.show_load(workload)

    def set_load_indicator(self, shown: bool) -> None:
        """View menu: the load pill, kept with the appearance."""
        self.load_indicator.setVisible(shown)
        if shown != self.appearance.load_indicator:
            self.set_appearance(self.appearance.model_copy(update={"load_indicator": shown}))

    def set_timestamps(self, timestamps: bool) -> None:
        """View menu: time of each message, kept with the appearance."""
        if timestamps != self.appearance.timestamps:
            self.set_appearance(self.appearance.model_copy(update={"timestamps": timestamps}))

    def _apply_chat_style(self) -> None:
        a = self.appearance
        theme = Theme(
            accent=a.accent, code_background=a.outline, muted=mix(a.text, a.background, 0.45)
        )
        self.chat.set_style(a.terminal, theme, a.timestamps)
        self.terminal_action.setChecked(a.terminal)
        self.timestamps_action.setChecked(a.timestamps)
        self.load_action.setChecked(a.load_indicator)
