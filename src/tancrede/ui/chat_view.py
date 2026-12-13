"""Single conversation window (SPEC §2 item 1, §14): thread of messages and cards.

Enter sends, Shift+Enter adds a line, Escape cancels. Only the agent's model steps
run off the UI thread; a card changes something only from its Confirm button (R3).
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent, QKeySequence, QPalette, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from tancrede.app.connectors import ConnectorOffers
from tancrede.domain.errors import TancredeError
from tancrede.domain.prompt_history import HistorySearch, PromptHistory
from tancrede.domain.strong_actions import STRONG_ACTIONS
from tancrede.domain.text import normalize
from tancrede.i18n import t
from tancrede.services.agent_service import (
    AgentPlan,
    AgentReply,
    AgentService,
    Card,
    CardKind,
    Decision,
)
from tancrede.services.chat_commands import Suggestion, suggest
from tancrede.services.project_service import ProjectService
from tancrede.ui.appearance import mix
from tancrede.ui.connector_card import ConnectorCard
from tancrede.ui.history_search import HistorySearchBar
from tancrede.ui.presenters import (
    Theme,
    agent_reply_html,
    describe_card,
    message_time,
    model_text_html,
    themed_html,
)
from tancrede.ui.strong_dialog import StrongConfirmDialog
from tancrede.ui.worker import CancelToken, run_in_background

SEND_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)
# Arrow keys may carry the keypad flag; with Shift or Ctrl they keep their usual role.
PLAIN_ARROWS = (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier)
USER_INDENT = 140  # pixels: user messages on the right, as in usual chat apps
ASSISTANT_INDENT = 40
FOLLOW_MARGIN = 8  # pixels from the bottom still counted as "at the bottom"
TYPING_INTERVAL_MS = 400  # one dot after the other, like usual messaging apps
DIM_SHARE = 0.7  # dots not lit fade this far towards the background
COMMAND_LIST_HEIGHT = 180  # pixels: about six commands, the list scrolls beyond
SUGGESTION_ROLE = Qt.ItemDataRole.UserRole
MAX_THREAD_ITEMS = 200  # messages and cards on screen; older ones stay stored
FIRST_ROW = 2  # thread layout: stretch, trimmed note, then one row per item
COLUMN_WIDTH = 760  # pixels: a centred reading column, lines stay easy to follow


class CommandList(QListWidget):
    """Direct commands matching what is typed after `/`; the prompt keeps the focus."""

    chosen = Signal(object)  # Suggestion

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("commandList")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMaximumHeight(COMMAND_LIST_HEIGHT)
        self.itemClicked.connect(self._clicked)
        self.hide()

    def show_for(self, text: str) -> None:
        self.clear()
        entries = suggest(text)
        if len(entries) == 1 and normalize(entries[0].usage) == normalize(text):
            entries = []  # the command is complete: nothing left to propose
        for entry in entries:
            item = QListWidgetItem(f"{entry.usage.strip()}  —  {entry.description}")
            item.setData(SUGGESTION_ROLE, entry)
            self.addItem(item)
        self.setVisible(bool(entries))
        if entries:
            self.setCurrentRow(0)

    def current(self) -> Suggestion | None:
        if not self.isVisible() or self.currentRow() < 0:
            return None
        entry: object = self.currentItem().data(SUGGESTION_ROLE)
        return entry if isinstance(entry, Suggestion) else None

    def _clicked(self, item: QListWidgetItem) -> None:
        entry: object = item.data(SUGGESTION_ROLE)
        if isinstance(entry, Suggestion):
            self.chosen.emit(entry)

    def step(self, step: int) -> None:
        self.setCurrentRow((self.currentRow() + step) % max(self.count(), 1))


class PromptEdit(QPlainTextEdit):
    """Enter sends; Shift+Enter inserts a new line (T-UI-01).

    While commands are proposed, Up/Down choose, Tab or Enter completes, Escape closes.
    Otherwise Up on the first line and Down on the last one walk the past messages.
    """

    submitted = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.commands = CommandList()
        self.commands.chosen.connect(self.complete_with)
        self.history = PromptHistory()

    def recall(self, text: str) -> None:
        """Show a past message (or the draft), cursor at the end, no command list."""
        self.setPlainText(text)
        self.moveCursor(QTextCursor.MoveOperation.End)
        self.commands.hide()

    def complete_with(self, entry: Suggestion) -> None:
        self.setPlainText(entry.usage)
        self.moveCursor(QTextCursor.MoveOperation.End)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt override
        if self._command_key(event):
            event.accept()
            return
        if self._history_key(event):
            event.accept()
            return
        if event.key() in SEND_KEYS:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.insertPlainText("\n")
            else:
                self.submitted.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def _history_key(self, event: QKeyEvent) -> bool:
        key = event.key()
        if key not in (Qt.Key.Key_Up, Qt.Key.Key_Down) or event.modifiers() not in PLAIN_ARROWS:
            return False
        # Only at the edge: inside a long message the arrows move the cursor first.
        probe = self.textCursor()
        up = key == Qt.Key.Key_Up
        if probe.movePosition(
            QTextCursor.MoveOperation.Up if up else QTextCursor.MoveOperation.Down
        ):
            return False
        text = self.history.older(self.toPlainText()) if up else self.history.newer()
        if text is None:
            return False
        self.recall(text)
        return True

    def _command_key(self, event: QKeyEvent) -> bool:
        entry = self.commands.current()
        if entry is None:
            return False
        key = event.key()
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.commands.step(-1 if key == Qt.Key.Key_Up else 1)
            return True
        typed = normalize(self.toPlainText())
        if key == Qt.Key.Key_Tab or (key in SEND_KEYS and normalize(entry.usage) != typed):
            self.complete_with(entry)
            return True
        return False

    def focusNextPrevChild(self, next: bool) -> bool:  # noqa: N802, A002 - Qt override
        # Tab completes a command instead of leaving the prompt.
        return False if self.commands.current() is not None else super().focusNextPrevChild(next)


class Bubble(QFrame):
    def __init__(self, role: str, html: str, moment: datetime | None = None) -> None:
        super().__init__()
        self.role = role
        self.setObjectName(f"{role}Bubble")
        self.moment = moment or datetime.now().astimezone()
        self._html = html
        self._prefix = ""
        self._theme = Theme()
        self._timestamps = False
        self._timer: QTimer | None = None
        self._step = 0
        self.label = QLabel(html)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.addWidget(self.label)

    def set_html(self, html: str) -> None:
        self.stop_typing()
        self._html = html
        self._render()

    @property
    def typing(self) -> bool:
        return self._timer is not None

    def start_typing(self) -> None:
        """Three dots lighting up in turn while the reply is being written."""
        self.label.setToolTip(t("ui.chat.thinking"))
        self.label.setAccessibleName(t("ui.chat.thinking"))
        self._step = 0
        self._timer = QTimer(self)
        self._timer.setInterval(TYPING_INTERVAL_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._tick()

    def stop_typing(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer.deleteLater()
            self._timer = None
            self.label.setToolTip("")
            self.label.setAccessibleName("")

    def _tick(self) -> None:
        palette = self.window().palette()  # theme colours, set by the style sheet
        text = palette.color(QPalette.ColorRole.WindowText).name()
        dim = mix(text, palette.color(QPalette.ColorRole.Window).name(), DIM_SHARE)
        dots = "".join(
            f'<span style="color: {text if index == self._step % 3 else dim}">●</span> '
            for index in range(3)
        )
        self._html = f'<p style="font-size: large">{dots.strip()}</p>'
        self._render()
        self._step += 1

    def set_style(self, prefix: str, theme: Theme, timestamps: bool = False) -> None:
        """Speaker shown before the text in terminal style ("" in chat style), theme
        colours of headings and code, and the optional time of the message."""
        self._prefix = prefix
        self._theme = theme
        self._timestamps = timestamps
        self._render()

    def _render(self) -> None:
        html = themed_html(self._html, self._theme)
        prefix = self._prefix
        if self._timestamps:
            when = escape(message_time(self.moment, datetime.now().astimezone()))
            stamp = f'<span style="color: {self._theme.muted}">{when}</span>'
            if prefix:  # terminal style: on the same line, before the speaker
                prefix = f"{stamp} {prefix}"
            else:
                html = f'<p style="font-size: small">{stamp}</p>{html}'
        self.label.setText(_with_prefix(prefix, html))


class ActionCard(QFrame):
    """A card with Confirm / Reject; the only way the chat changes anything (R3)."""

    decided = Signal(object)  # Decision

    def __init__(self, card: Card, agent: AgentService, projects: ProjectService) -> None:
        super().__init__()
        self.setObjectName("proposalCard")
        self.card = card
        self._agent = agent
        self.label = QLabel(describe_card(card, projects.project, projects.task))
        self.label.setTextFormat(Qt.TextFormat.PlainText)  # user and model text, never markup
        self.label.setWordWrap(True)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.strong = card.proposal is not None and card.proposal.action.kind in STRONG_ACTIONS
        question = card.kind is CardKind.TAME  # tk's own yes/no question
        # A strong card's button names its action and opens the strong confirmation, the
        # only way to run it (SPEC §17): there is no direct confirm.
        confirm = (
            f"ui.proposals.prepare_{card.proposal.action.kind.value}"
            if self.strong and card.proposal is not None
            else "ui.proposals.confirm"
        )
        self.confirm_button = QPushButton(t("ui.chat.yes" if question else confirm))
        self.reject_button = QPushButton(t("ui.chat.no" if question else "ui.proposals.reject"))
        self.reject_button.setObjectName("secondary")
        self.status.hide()
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.reject_button)
        buttons.addWidget(self.confirm_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.addWidget(self.label)
        layout.addWidget(self.status)  # own row, like ConnectorCard: long messages wrap
        layout.addLayout(buttons)
        self.confirm_button.clicked.connect(self.confirm)
        self.reject_button.clicked.connect(self.reject)

    def confirm(self) -> None:
        if self.strong:
            self._confirm_strong()
        else:
            self._decide(accept=True)

    def _confirm_strong(self) -> None:
        """Preview read from Outlook now, then the strong dialog (#38)."""
        try:
            preview = self._agent.strong_preview(self.card)
        except TancredeError as error:  # Outlook closed, item gone: nothing done
            self._set_status(t("tasks.failed").format(message=str(error)))
            return
        dialog = StrongConfirmDialog(preview, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self._set_status(t("ui.strong.cancelled"))
            return
        decision = self._agent.confirm_strong(
            self.card, preview.fingerprint, dialog.accepted_unknown
        )
        self._set_status(t(decision.status).format(**decision.params))
        if decision.status != "ui.strong.changed":  # changed: a new preview may be confirmed
            self._settle()
        self.decided.emit(decision)

    def reject(self) -> None:
        self._decide(accept=False)

    def _set_status(self, text: str) -> None:
        self.status.setText(text)
        self.status.show()

    def _decide(self, accept: bool) -> None:
        decision = self._agent.decide(self.card, accept)
        self._set_status(t(decision.status).format(**decision.params))
        self._settle()
        self.decided.emit(decision)

    def _settle(self) -> None:
        """A decided card keeps its status only: disabled buttons still looked clickable."""
        self.confirm_button.hide()
        self.reject_button.hide()


class ChatView(QWidget):
    changed = Signal()  # a card was decided: other views refresh
    quit_requested = Signal()  # `/quitter`

    def __init__(
        self,
        agent: AgentService,
        projects: ProjectService,
        parent: QWidget | None = None,
        *,
        notices: tuple[str, ...] = (),
        connectors: ConnectorOffers | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("chatView")  # terminal style rules are scoped to this view
        self._agent = agent
        self._projects = projects
        self.terminal = False
        self.timestamps = False
        self._theme = Theme()
        self._rows: list[tuple[QWidget, QSpacerItem, int]] = []
        self._token: CancelToken | None = None
        self._pending: Bubble | None = None
        self.items: list[QWidget] = []

        self.thread_widget = QWidget()
        self.thread_layout = QVBoxLayout(self.thread_widget)
        self.thread_layout.addStretch(1)
        # Shown once old items leave the screen (MAX_THREAD_ITEMS); they stay stored.
        self.trimmed_note = QLabel(_note("ui.chat.trimmed"))
        self.trimmed_note.hide()
        self.thread_layout.addWidget(self.trimmed_note)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(self.thread_widget)
        self.thread_widget.setMaximumWidth(COLUMN_WIDTH)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        # Follow the end of the thread while the person is at the bottom: the range grows
        # after the layout, so scrolling right after adding a widget is too early.
        self._follow = True
        bar = self.scroll_area.verticalScrollBar()
        bar.rangeChanged.connect(self._range_changed)
        bar.valueChanged.connect(self._value_changed)
        self.prompt = PromptEdit()
        self.prompt.setObjectName("prompt")
        self.prompt.setPlaceholderText(t("ui.chat.placeholder"))
        self.prompt.setFixedHeight(90)
        self.send_button = QPushButton(t("ui.conversation.send"))
        self.cancel_button = QPushButton(t("ui.conversation.cancel"))
        self.cancel_button.setObjectName("secondary")
        self.cancel_button.setEnabled(False)

        row = QHBoxLayout()
        row.addWidget(self.prompt, 1)
        column = QVBoxLayout()
        column.addWidget(self.send_button)
        column.addWidget(self.cancel_button)
        row.addLayout(column)
        composer = QWidget()
        composer.setMaximumWidth(COLUMN_WIDTH)
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(0, 0, 0, 0)
        composer_layout.addWidget(self.prompt.commands)
        self.search_bar = HistorySearchBar()
        self._search: HistorySearch | None = None
        composer_layout.addWidget(self.search_bar)
        composer_layout.addLayout(row)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 12)
        layout.addWidget(self.scroll_area, 1)
        centred = QHBoxLayout()  # the composer fills the column, centred like the thread
        centred.addStretch(1)
        centred.addWidget(composer, 100)
        centred.addStretch(1)
        layout.addLayout(centred)

        self.prompt.submitted.connect(self.send)
        self.prompt.textChanged.connect(
            lambda: self.prompt.commands.show_for(self.prompt.toPlainText())
        )
        self.send_button.clicked.connect(self.send)
        self.cancel_button.clicked.connect(self.cancel)
        QShortcut(QKeySequence("Escape"), self, self._escape)
        self.prompt.installEventFilter(self)
        self.prompt.history = agent.prompt_history()
        search = self.search_bar.edit
        search.textChanged.connect(self._search_changed)
        search.older.connect(lambda: self._show_match(self._step(older=True), keep=True))
        search.newer.connect(lambda: self._show_match(self._step(older=False), keep=True))
        search.accepted.connect(self._close_search)
        search.cancelled.connect(lambda: self._close_search(restore=True))

        self._restore()
        self.add_bubble("assistant", _note("ui.chat.welcome"))
        self.show_reply(AgentReply(legacy=agent.opening_brief()))
        for notice in notices:  # e.g. a connector enabled but unusable on this computer
            self.add_bubble("assistant", _note(notice))
        if connectors is not None:  # connectors installed since the configuration (#47)
            for offer in connectors.pending:
                self._append(ConnectorCard(offer, connectors), indent=False)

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
            elif isinstance(item, ActionCard):
                lines.append(f"card: {item.label.text()} {item.status.text()}")
        return "\n".join(lines)

    def cards(self) -> list[ActionCard]:
        return [item for item in self.items if isinstance(item, ActionCard)]

    @property
    def connector_cards(self) -> list[ConnectorCard]:
        return [item for item in self.items if isinstance(item, ConnectorCard)]

    def add_bubble(self, role: str, html: str, moment: datetime | None = None) -> Bubble:
        bubble = Bubble(role, html, moment)
        bubble.set_style(self._prefix(role), self._theme, self.timestamps)
        self._append(bubble, indent=role == "user")
        return bubble

    def set_style(self, terminal: bool, theme: Theme, timestamps: bool = False) -> None:
        """Theme colours in messages, optional time of each message; terminal style:
        speaker prefixes, every message on the left (the monospace font and the shapes
        come from the style sheet)."""
        self.terminal = terminal
        self.timestamps = timestamps
        self._theme = theme
        for widget, spacer, width in self._rows:
            spacer.changeSize(0 if terminal else width, 0, QSizePolicy.Policy.Fixed)
            if isinstance(widget, Bubble):
                widget.set_style(self._prefix(widget.role), theme, timestamps)
        self.thread_layout.invalidate()

    def _prefix(self, role: str) -> str:
        if not self.terminal:
            return ""
        if role == "user":
            return f"<b>{escape(t('ui.chat.terminal_user'))}</b>"
        return (
            f'<b style="color: {self._theme.accent}">{escape(t("ui.chat.terminal_assistant"))}</b>'
        )

    def add_card(self, card: Card) -> ActionCard:
        widget = ActionCard(card, self._agent, self._projects)
        widget.decided.connect(self._card_decided)
        self._append(widget, indent=False)
        return widget

    def show_reply(self, reply: AgentReply) -> None:
        if reply.reset:
            self.clear_thread()
        html = agent_reply_html(reply)
        if self._pending is not None:
            self._pending.set_html(html)
            self._pending = None
        else:
            self.add_bubble("assistant", html)
        if reply.quit:
            self.quit_requested.emit()
        for card in reply.cards:
            self.add_card(card)

    def clear_thread(self) -> None:
        """Remove every message and card (new or forgotten conversation)."""
        self.items.clear()
        self._rows.clear()
        self._pending = None
        self.trimmed_note.hide()
        while self.thread_layout.count() > FIRST_ROW:
            self._delete_row(FIRST_ROW)

    def _delete_row(self, index: int) -> None:
        item = self.thread_layout.takeAt(index)
        if item is not None and isinstance(row := item.layout(), QLayout):
            _delete_layout(row)

    def _restore(self) -> None:
        messages = self._agent.recent_messages()
        if not messages:
            return
        self.add_bubble("assistant", _note("ui.chat.restored"))
        for message in messages:
            moment = _local_time(message.created_at)
            if message.role == "user":
                self.add_bubble("user", _escape_lines(message.content), moment)
            else:
                self.add_bubble("assistant", model_text_html(message.content), moment)

    def _append(self, widget: QWidget, indent: bool) -> None:
        """Assistant items leave room on the right, user messages on the left (chat style)."""
        self.items.append(widget)
        width = USER_INDENT if indent else ASSISTANT_INDENT
        spacer = QSpacerItem(0 if self.terminal else width, 0, QSizePolicy.Policy.Fixed)
        self._rows.append((widget, spacer, width))
        row = QHBoxLayout()
        if indent:
            row.addItem(spacer)
        row.addWidget(widget, 1)
        if not indent:
            row.addItem(spacer)
        self.thread_layout.addLayout(row)
        while len(self.items) > MAX_THREAD_ITEMS:  # keep the window light
            self.items.pop(0)
            self._rows.pop(0)
            self._delete_row(FIRST_ROW)
            self.trimmed_note.show()

    def _range_changed(self, _minimum: int, maximum: int) -> None:
        if self._follow:
            self.scroll_area.verticalScrollBar().setValue(maximum)

    def _value_changed(self, value: int) -> None:
        # Scrolling up to reread stops following; coming back to the bottom resumes it.
        self._follow = value >= self.scroll_area.verticalScrollBar().maximum() - FOLLOW_MARGIN

    def _card_decided(self, decision: object) -> None:
        if isinstance(decision, Decision):
            if decision.reset:
                self.clear_thread()
                self.add_bubble("assistant", _note(decision.status))
            elif decision.replacement is not None:
                self.add_card(decision.replacement)
            if decision.then is not None and not self.busy:
                self._follow = True
                self.run_plan(decision.then)
        self.changed.emit()

    # --- turn -------------------------------------------------------------------

    def send(self) -> None:
        message = self.prompt.toPlainText().strip()
        if not message or self.busy:
            return
        self.prompt.clear()
        if self._agent.allowed(message):  # a labelled message is never kept (T-CHAT-03)
            self.prompt.history.add(message)
        self._follow = True  # a new message always shows the end of the thread
        self.add_bubble("user", _escape_lines(message))
        self.submit(message)

    def submit(self, message: str) -> None:
        """Run one turn for a message already shown (menu commands use it too)."""
        self._follow = True
        self.run_plan(self._agent.prepare(message))  # `prepare` is local and fast

    def run_plan(self, plan: AgentPlan) -> None:
        """Finish at once, or run the model or tk on the worker with a pending bubble."""
        if not plan.needs_worker:
            self._show(self._agent.finish(plan, None))
            return
        token = CancelToken()
        self._token = token
        self._pending = self.add_bubble("assistant", "")
        self._pending.start_typing()
        self._set_busy(True)
        run_in_background(
            lambda report: self._agent.run(plan, lambda: token.cancelled, report),
            lambda result: self._done(token, plan, result),
            self._failed,
            token,
            lambda text: self._partial(token, text),
        )

    def _partial(self, token: CancelToken, text: object) -> None:
        """Streamed reply text (T-STREAM-01): shown as it comes, replaced when done."""
        if token is self._token and self._pending is not None and isinstance(text, str):
            self._pending.set_html(model_text_html(text))  # the thread follows its growth

    def cancel(self) -> None:
        """Nothing is created by a cancelled turn: cards are built only in `finish`."""
        if self._token is None:
            return
        self._token.cancel()
        self._token = None
        self._set_busy(False)
        if self._pending is not None:
            self._pending.set_html(_note("ui.conversation.cancelled"))
            self._pending = None

    def _done(self, token: CancelToken, plan: AgentPlan, result: object) -> None:
        if token is not self._token:
            return
        self._token = None
        self._set_busy(False)
        self._show(self._agent.finish(plan, result))  # type: ignore[arg-type]

    def _show(self, reply: AgentReply) -> None:
        self.show_reply(reply)
        if reply.cards or reply.tame is not None:  # tk may have changed tasks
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

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt override
        # Escape inside the prompt cancels too (the prompt has the focus most of the time).
        if (
            watched is self.prompt
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() == Qt.Key.Key_Escape
        ):
            self._escape()
            return True
        return super().eventFilter(watched, event)

    def _escape(self) -> None:
        """Closes the command list, else leaves the history for the draft, else cancels."""
        if self.prompt.commands.isVisible():
            self.prompt.commands.hide()
        elif self.prompt.history.browsing:
            self.prompt.recall(self.prompt.history.restore())
        else:
            self.cancel()

    # --- history search (Ctrl+R) ---------------------------------------------------

    def open_history_search(self) -> None:
        """Ctrl+R: opens the search bar, or shows an older match when it is open."""
        if self._search is not None:
            self._show_match(self._step(older=True), keep=True)
            return
        self._search = self.prompt.history.search_session(self.prompt.toPlainText())
        self.search_bar.edit.clear()
        self.search_bar.show_status(found=True)
        self.search_bar.show()
        self.search_bar.edit.setFocus()

    def _search_changed(self, query: str) -> None:
        if self._search is not None:
            self._show_match(self._search.find(query))

    def _step(self, older: bool) -> str | None:
        if self._search is None:
            return None
        return self._search.older() if older else self._search.newer()

    def _show_match(self, match: str | None, keep: bool = False) -> None:
        """The match in the prompt; no match: the draft (or, when stepping, the current)."""
        if self._search is None or (match is None and keep):
            return
        self.prompt.recall(match if match is not None else self._search.draft)
        self.search_bar.show_status(found=match is not None)

    def _close_search(self, restore: bool = False) -> None:
        if self._search is None:
            return
        if restore:
            self.prompt.recall(self._search.draft)
        self._search = None
        self.search_bar.hide()
        self.prompt.setFocus()


def _delete_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item is not None and (widget := item.widget()) is not None:
            widget.hide()  # gone at once; the deletion itself waits for the event loop
            widget.deleteLater()
    layout.deleteLater()


def _local_time(stored: str) -> datetime | None:
    """Stored UTC time (ISO 8601) in the local time zone; None when unreadable."""
    try:
        return datetime.fromisoformat(stored).astimezone()
    except ValueError:
        return None


def _with_prefix(prefix: str, html: str) -> str:
    """Prefix on the first line of the message, like a terminal prompt."""
    if not prefix:
        return html
    if html.startswith("<p>"):
        return f"<p>{prefix} {html[3:]}"
    return f"<p>{prefix}</p>{html}"


def _escape_lines(text: str) -> str:
    return "<p>" + escape(text).replace("\n", "<br>") + "</p>"


def _note(key: str, **params: object) -> str:
    """Short assistant text in italics, escaped."""
    return f"<p><i>{escape(t(key).format(**params))}</i></p>"
