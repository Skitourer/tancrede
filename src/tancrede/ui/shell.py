"""Main window: sidebar navigation, views, mode indicator always visible (SPEC §2, §4)."""

from __future__ import annotations

from functools import partial

from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QMainWindow, QStackedWidget, QWidget

from tancrede.app.bootstrap import AppContext
from tancrede.i18n import t
from tancrede.ui.conversation_view import ConversationView
from tancrede.ui.mode_indicator import ModeIndicator
from tancrede.ui.notes_view import NotesView
from tancrede.ui.projects_view import ProjectsView
from tancrede.ui.proposal_view import ProposalView

NAVIGATION = ("conversation", "notes", "projects", "proposals")


class DesktopShell(QMainWindow):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__()
        self.setWindowTitle(t("ui.title"))
        self.resize(1100, 750)

        self.conversation = ConversationView(ctx.conversation)
        self.notes = NotesView(ctx.notes)
        self.projects = ProjectsView(ctx.projects, ctx.proposals)
        self.proposals = ProposalView(ctx.proposals, ctx.projects)
        self.projects.proposal_created.connect(self.proposals.refresh)
        self.proposals.changed.connect(self.projects.refresh)

        self.sidebar = QListWidget()
        self.sidebar.addItems([t(f"ui.nav_{name}") for name in NAVIGATION])
        self.sidebar.setFixedWidth(170)
        self.stack = QStackedWidget()
        for view in (self.conversation, self.notes, self.projects, self.proposals):
            self.stack.addWidget(view)
        self.sidebar.currentRowChanged.connect(self.show_view)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.addWidget(self.sidebar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.mode_indicator = ModeIndicator(ctx.mode, ctx.mode_overridden)
        self.statusBar().addPermanentWidget(self.mode_indicator)
        if not ctx.router.available:
            self.statusBar().addWidget(QLabel(t("mode.no_model")))

        for number in range(len(NAVIGATION)):
            QShortcut(QKeySequence(f"Ctrl+{number + 1}"), self, partial(self.show_view, number))
        self.show_view(0)

    def show_view(self, index: int) -> None:
        if self.sidebar.currentRow() != index:
            self.sidebar.setCurrentRow(index)
            return  # currentRowChanged calls back
        self.stack.setCurrentIndex(index)
        if self.stack.currentWidget() is self.proposals:
            self.proposals.refresh()
