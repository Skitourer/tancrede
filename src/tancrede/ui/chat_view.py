"""Single conversation window (SPEC §2 item 1, §14): thread of messages, proposal cards.

Enter sends, Shift+Enter adds a line, Escape cancels. Only the model call runs off
the UI thread; proposals are applied only from their card's Confirm button (R3).
"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from tancrede.domain.errors import StaleVersion
from tancrede.domain.proposals import Proposal
from tancrede.i18n import t
from tancrede.models import ModelResponse
from tancrede.services.assistant_service import AssistantService, Reply, TurnPlan
from tancrede.services.project_service import ProjectService
from tancrede.services.proposal_service import ProposalService
from tancrede.ui.presenters import describe_proposal, reply_html
from tancrede.ui.worker import CancelToken, run_in_background

SEND_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)
USER_INDENT = 140  # pixels: user messages on the right, as in usual chat apps
ASSISTANT_INDENT = 40


class PromptEdit(QPlainTextEdit):
    """Enter sends; Shift+Enter inserts a new line (T-UI-01)."""

    submitted = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt override
        if event.key() in SEND_KEYS:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.insertPlainText("\n")
            else:
                self.submitted.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class Bubble(QFrame):
    def __init__(self, role: str, html: str) -> None:
        super().__init__()
        self.role = role
        self.setObjectName(f"{role}Bubble")
        self.label = QLabel(html)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.addWidget(self.label)

    def set_html(self, html: str) -> None:
        self.label.setText(html)


class ProposalCard(QFrame):
    """A proposal with Confirm / Reject; the only way the chat writes project data."""

    decided = Signal(object)  # replacement proposal or None

    def __init__(
        self, proposal: Proposal, proposals: ProposalService, projects: ProjectService
    ) -> None:
        super().__init__()
        self.setObjectName("proposalCard")
        self.proposal = proposal
        self._proposals = proposals
        text = describe_proposal(proposal, projects.project, projects.task, with_version=False)
        self.label = QLabel(text)
        self.label.setTextFormat(Qt.TextFormat.PlainText)  # user and model text, never markup
        self.label.setWordWrap(True)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.confirm_button = QPushButton(t("ui.proposals.confirm"))
        self.reject_button = QPushButton(t("ui.proposals.reject"))
        buttons = QHBoxLayout()
        buttons.addWidget(self.status, 1)
        buttons.addWidget(self.reject_button)
        buttons.addWidget(self.confirm_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.addWidget(self.label)
        layout.addLayout(buttons)
        self.confirm_button.clicked.connect(self.confirm)
        self.reject_button.clicked.connect(self.reject)

    def confirm(self) -> None:
        replacement: Proposal | None = None
        try:
            result = self._proposals.confirm(self.proposal.id)
        except StaleVersion:
            key = "ui.proposals.gone"
        else:
            replacement = result.replacement
            if result.applied:
                key = "ui.chat.applied"
            else:
                key = "ui.chat.stale" if replacement else "ui.proposals.gone"
        self._close(t(key))
        self.decided.emit(replacement)

    def reject(self) -> None:
        try:
            self._proposals.reject(self.proposal.id)
        except StaleVersion:
            self._close(t("ui.proposals.gone"))
        else:
            self._close(t("ui.chat.rejected"))
        self.decided.emit(None)

    def _close(self, status: str) -> None:
        self.status.setText(status)
        self.confirm_button.setEnabled(False)
        self.reject_button.setEnabled(False)


class ChatView(QWidget):
    changed = Signal()  # a proposal was decided: other views refresh

    def __init__(
        self,
        assistant: AssistantService,
        proposals: ProposalService,
        projects: ProjectService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._assistant = assistant
        self._proposals = proposals
        self._projects = projects
        self._token: CancelToken | None = None
        self._signals: object = None
        self._pending: Bubble | None = None
        self.items: list[QWidget] = []

        self.thread_widget = QWidget()
        self.thread_layout = QVBoxLayout(self.thread_widget)
        self.thread_layout.addStretch(1)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(self.thread_widget)
        self.prompt = PromptEdit()
        self.prompt.setPlaceholderText(t("ui.chat.placeholder"))
        self.prompt.setFixedHeight(90)
        self.send_button = QPushButton(t("ui.conversation.send"))
        self.cancel_button = QPushButton(t("ui.conversation.cancel"))
        self.cancel_button.setEnabled(False)
        self.status = QLabel()

        row = QHBoxLayout()
        row.addWidget(self.prompt, 1)
        column = QVBoxLayout()
        column.addWidget(self.send_button)
        column.addWidget(self.cancel_button)
        row.addLayout(column)
        layout = QVBoxLayout(self)
        layout.addWidget(self.scroll_area, 1)
        layout.addWidget(self.status)
        layout.addLayout(row)

        self.prompt.submitted.connect(self.send)
        self.send_button.clicked.connect(self.send)
        self.cancel_button.clicked.connect(self.cancel)
        QShortcut(QKeySequence("Escape"), self, self.cancel)
        self.prompt.installEventFilter(self)

        self.add_bubble("assistant", f"<p>{escape(t('ui.chat.welcome'))}</p>")
        self.show_reply(assistant.opening_brief())

    # --- thread -----------------------------------------------------------------

    @property
    def busy(self) -> bool:
        return self._token is not None

    def transcript(self) -> str:
        """Plain text of the thread (tests, accessibility)."""
        lines: list[str] = []
        for item in self.items:
            if isinstance(item, Bubble):
                lines.append(f"{item.role}: {item.label.text()}")
            elif isinstance(item, ProposalCard):
                lines.append(f"card: {item.label.text()} {item.status.text()}")
        return "\n".join(lines)

    def cards(self) -> list[ProposalCard]:
        return [item for item in self.items if isinstance(item, ProposalCard)]

    def add_bubble(self, role: str, html: str) -> Bubble:
        bubble = Bubble(role, html)
        self._append(bubble, indent=role == "user")
        return bubble

    def add_card(self, proposal: Proposal) -> ProposalCard:
        card = ProposalCard(proposal, self._proposals, self._projects)
        card.decided.connect(self._card_decided)
        self._append(card, indent=False)
        return card

    def show_reply(self, reply: Reply) -> None:
        self.add_bubble("assistant", reply_html(reply))
        for proposal in reply.proposals:
            self.add_card(proposal)

    def _append(self, widget: QWidget, indent: bool) -> None:
        """Assistant items use the full width; user messages are indented on the left."""
        self.items.append(widget)
        row = QHBoxLayout()
        if indent:
            row.addSpacing(USER_INDENT)
        row.addWidget(widget, 1)
        if not indent:
            row.addSpacing(ASSISTANT_INDENT)
        self.thread_layout.addLayout(row)
        QTimer.singleShot(0, self._scroll_to_end)

    def _scroll_to_end(self) -> None:
        bar = self.scroll_area.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _card_decided(self, replacement: object) -> None:
        if isinstance(replacement, Proposal):
            self.add_card(replacement)
        self.changed.emit()

    # --- turn -------------------------------------------------------------------

    def send(self) -> None:
        message = self.prompt.toPlainText().strip()
        if not message or self.busy:
            return
        self.prompt.clear()
        self.add_bubble("user", _escape_lines(message))
        plan = self._assistant.prepare(message)  # local and fast
        if plan.reply is not None or plan.request is None:
            self._finish(plan, None)
            return
        token = CancelToken()
        self._token = token
        self._pending = self.add_bubble("assistant", _note("ui.chat.thinking"))
        self._set_busy(True)
        self._signals = run_in_background(
            lambda: self._assistant.call_model(plan),
            lambda response: self._done(token, plan, response),
            self._failed,
            token,
        )

    def cancel(self) -> None:
        if self._token is None:
            return
        self._token.cancel()
        self._token = None
        self._set_busy(False)
        if self._pending is not None:
            self._pending.set_html(_note("ui.conversation.cancelled"))
            self._pending = None

    def _done(self, token: CancelToken, plan: TurnPlan, response: object) -> None:
        if token is not self._token:
            return
        model_response = response if isinstance(response, ModelResponse) else None
        self._finish(plan, model_response)

    def _finish(self, plan: TurnPlan, response: ModelResponse | None) -> None:
        reply = self._assistant.finish(plan, response)
        if self._pending is not None:
            self._pending.set_html(reply_html(reply))
            self._pending = None
            for proposal in reply.proposals:
                self.add_card(proposal)
        else:
            self.show_reply(reply)
        self._token = None
        self._set_busy(False)
        if reply.proposals:
            self.changed.emit()

    def _failed(self, error: Exception) -> None:
        self._token = None
        self._set_busy(False)
        if self._pending is not None:
            self._pending.set_html(_note("ui.chat.failed", error=type(error).__name__))
            self._pending = None

    def _set_busy(self, busy: bool) -> None:
        self.send_button.setEnabled(not busy)
        self.cancel_button.setEnabled(busy)
        self.status.setText(t("ui.chat.running") if busy else "")

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt override
        # Escape inside the prompt cancels too (the prompt has the focus most of the time).
        if (
            watched is self.prompt
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() == Qt.Key.Key_Escape
        ):
            self.cancel()
            return True
        return super().eventFilter(watched, event)


def _escape_lines(text: str) -> str:
    return "<p>" + escape(text).replace("\n", "<br>") + "</p>"


def _note(key: str, **params: object) -> str:
    """Short assistant text in italics, escaped."""
    return f"<p><i>{escape(t(key).format(**params))}</i></p>"
