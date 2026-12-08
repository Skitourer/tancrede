"""Central conversation: large prompt area, sourced answer, cancel (SPEC §2 item 1)."""

from __future__ import annotations

from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from tancrede.i18n import t
from tancrede.models import ModelResponse
from tancrede.services.conversation_service import ConversationService, PreparedQuestion
from tancrede.ui.presenters import answer_html
from tancrede.ui.worker import CancelToken, run_in_background


class ConversationView(QWidget):
    def __init__(self, conversation: ConversationService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._conversation = conversation
        self._token: CancelToken | None = None
        self._signals: object = None

        self.answer = QTextBrowser()
        self.answer.setOpenLinks(False)
        self.status = QLabel()
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText(t("ui.conversation.placeholder"))
        self.prompt.setMinimumHeight(120)
        self.send_button = QPushButton(t("ui.conversation.send"))
        self.cancel_button = QPushButton(t("ui.conversation.cancel"))
        self.cancel_button.setEnabled(False)

        buttons = QHBoxLayout()
        buttons.addWidget(self.status, 1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.send_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.answer, 3)
        layout.addWidget(self.prompt, 1)
        layout.addLayout(buttons)

        self.send_button.clicked.connect(self.send)
        self.cancel_button.clicked.connect(self.cancel)
        QShortcut(QKeySequence("Ctrl+Return"), self, self.send)
        QShortcut(QKeySequence("Escape"), self, self.cancel)

    @property
    def busy(self) -> bool:
        return self._token is not None

    def send(self) -> None:
        question = self.prompt.toPlainText().strip()
        if not question or self.busy:
            return
        prepared = self._conversation.prepare(question)  # local and fast
        token = CancelToken()
        self._token = token
        self._set_busy(True)
        self._signals = run_in_background(
            lambda: self._conversation.call_model(prepared),
            lambda response: self._show(token, prepared, response),
            self._failed,
            token,
        )

    def cancel(self) -> None:
        if self._token is None:
            return
        self._token.cancel()
        self._token = None
        self._set_busy(False)
        self.status.setText(t("ui.conversation.cancelled"))

    def _show(self, token: CancelToken, prepared: PreparedQuestion, response: object) -> None:
        if token is not self._token:
            return
        model_response = response if isinstance(response, ModelResponse) else None
        answer = self._conversation.finish(prepared, model_response)
        self.answer.setHtml(answer_html(answer))
        self._token = None
        self._set_busy(False)
        self.status.clear()

    def _failed(self, error: Exception) -> None:
        self._token = None
        self._set_busy(False)
        self.status.setText(type(error).__name__)

    def _set_busy(self, busy: bool) -> None:
        self.send_button.setEnabled(not busy)
        self.cancel_button.setEnabled(busy)
        self.prompt.setReadOnly(busy)
        if busy:
            self.status.setText(t("ui.conversation.running"))
