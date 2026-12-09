"""Main window: the conversation, other views behind a menu, mode always visible (SPEC §2, §4)."""

from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtGui import QAction, QActionGroup, QFont, QKeySequence
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QMessageBox, QStackedWidget

from tancrede.app.bootstrap import AppContext
from tancrede.app.connectors import ConnectorOffers
from tancrede.i18n import LOCALES, t
from tancrede.ui.appearance import (
    Appearance,
    load_appearance,
    mix,
    save_appearance,
    stylesheet,
)
from tancrede.ui.appearance_dialog import AppearanceDialog
from tancrede.ui.chat_view import ChatView
from tancrede.ui.identity import app_icon, load_house_fonts
from tancrede.ui.mode_indicator import ModeIndicator
from tancrede.ui.notes_view import NotesView
from tancrede.ui.personality_dialog import PersonalityDialog
from tancrede.ui.presenters import Theme
from tancrede.ui.projects_view import ProjectsView
from tancrede.ui.proposal_view import ProposalView

NAVIGATION = ("conversation", "notes", "projects", "proposals")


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
    def __init__(self, ctx: AppContext, connectors: ConnectorOffers | None = None) -> None:
        super().__init__()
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
        self.chat.changed.connect(self.proposals.refresh)

        self.stack = QStackedWidget()
        for view in (self.chat, self.notes, self.projects, self.proposals):
            self.stack.addWidget(view)
        self.setCentralWidget(self.stack)
        self._build_menus()
        self._apply_chat_style()

        self.mode_indicator = ModeIndicator(ctx.mode, ctx.mode_overridden, ctx.destinations)
        self.statusBar().addPermanentWidget(self.mode_indicator)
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
        settings = self.menuBar().addMenu(t("ui.menu.settings"))
        appearance = QAction(t("ui.menu.appearance"), self)
        appearance.setShortcut(QKeySequence("Ctrl+,"))
        appearance.triggered.connect(self.edit_appearance)
        settings.addAction(appearance)
        self.addAction(appearance)
        personality = QAction(t("ui.menu.personality"), self)
        personality.triggered.connect(self.edit_personality)
        settings.addAction(personality)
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
        for key, command in (
            ("new_conversation", "/nouvelle"),
            ("forget_conversation", "/oublier"),
            ("commands", "/aide"),
        ):
            action = QAction(t(f"ui.menu.{key}"), self)
            action.triggered.connect(partial(self.run_command, command))
            conversation.addAction(action)

    def show_view(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        current = self.stack.currentWidget()
        if current is self.proposals:
            self.proposals.refresh()
        elif current is self.projects:
            self.projects.refresh()
        elif current is self.chat:
            self.chat.prompt.setFocus()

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
