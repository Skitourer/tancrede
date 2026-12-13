"""Strong confirmation of an action that leaves the mailbox or cannot be undone (#38).

Shows the exact action as Outlook holds it, never model text: recipients with external
and never-seen addresses marked, full body, attachments. The confirm button names the
action, has no keyboard default and stays disabled for a few seconds; never-seen
addresses need an explicit tick.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from tancrede.domain.proposals import ActionKind
from tancrede.domain.strong_actions import Recipient, StrongPreview
from tancrede.i18n import t

# Product choice (#38): long enough to read the recipients before the button works,
# short enough not to annoy.
CONFIRM_DELAY_MS = 3000
ENTER_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter)


def confirm_label(preview: StrongPreview) -> str:
    """The exact action on the button, e.g. "Send to 3 people"."""
    count = len(preview.recipients)
    match preview.kind:
        case ActionKind.MAIL_SEND:
            return t("ui.strong.send").format(count=count)
        case ActionKind.MEETING_INVITE:
            return t("ui.strong.invite").format(count=count)
        case ActionKind.MEETING_RESPOND:
            return t("ui.strong.respond").format(response=_response(preview))
        case ActionKind.EVENT_DELETE:
            effect = dict(preview.details).get("effect", "delete")
            return t(f"ui.strong.event_{effect}").format(count=count)
        case _:
            return t("ui.strong.delete")


def _response(preview: StrongPreview) -> str:
    raw = dict(preview.details).get("response", "")
    return t(f"ui.strong.response_{raw}") if raw else ""


def recipient_text(recipient: Recipient) -> str:
    """One recipient line: field, name and address, then its warnings."""
    who = f"{recipient.name} <{recipient.address}>" if recipient.name else recipient.address
    marks = [t("ui.strong.external")] if recipient.external else []
    if recipient.unknown:
        marks.append(t("ui.strong.unknown"))
    suffix = f"  ⚠ {', '.join(marks)}" if marks else ""
    return f"{t(f'ui.strong.field_{recipient.field}')} : {who}{suffix}"


class StrongConfirmDialog(QDialog):
    """Accepted only from the confirm button, once enabled."""

    def __init__(self, preview: StrongPreview, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.preview = preview
        self.setWindowTitle(t("ui.strong.title"))
        self.setModal(True)
        layout = QVBoxLayout(self)
        intro = QLabel(t("ui.strong.intro"))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        layout.addLayout(self._summary())
        self.body = QPlainTextEdit(preview.body)
        self.body.setReadOnly(True)
        if preview.body:
            layout.addWidget(QLabel(t("ui.strong.body")))
            layout.addWidget(self.body)
        else:
            self.body.hide()
        self.accept_unknown = QCheckBox(t("ui.strong.accept_unknown"))
        self.accept_unknown.setVisible(bool(preview.unknown))
        self.accept_unknown.toggled.connect(self._update)
        layout.addWidget(self.accept_unknown)
        self.wait = QLabel(t("ui.strong.wait"))
        layout.addWidget(self.wait)
        layout.addLayout(self._buttons())
        self._ready = False
        QTimer.singleShot(CONFIRM_DELAY_MS, self._unlock)
        self._update()

    def _summary(self) -> QFormLayout:
        form = QFormLayout()
        if self.preview.recipients:
            lines = "\n".join(recipient_text(r) for r in self.preview.recipients)
            form.addRow(t("ui.strong.recipients"), _plain(lines))
        if self.preview.subject:
            form.addRow(t("ui.strong.subject"), _plain(self.preview.subject))
        for key, value in self.preview.details:
            if key == "response":
                shown = _response(self.preview)
            elif key == "effect":
                shown = t(f"ui.strong.effect_{value}")
            else:
                shown = value
            form.addRow(t(f"ui.strong.detail_{key}"), _plain(shown))
        if self.preview.kind is ActionKind.MAIL_SEND:
            files = ", ".join(self.preview.attachments) or t("ui.strong.none")
            form.addRow(t("ui.strong.attachments"), _plain(files))
        return form

    def _buttons(self) -> QHBoxLayout:
        self.cancel_button = QPushButton(t("ui.strong.cancel"))
        self.confirm_button = QPushButton(confirm_label(self.preview))
        for button in (self.cancel_button, self.confirm_button):
            button.setAutoDefault(False)  # Enter must never confirm
            button.setDefault(False)
        self.cancel_button.clicked.connect(self.reject)
        self.confirm_button.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.cancel_button)
        row.addWidget(self.confirm_button)
        return row

    @property
    def accepted_unknown(self) -> bool:
        return bool(self.preview.unknown) and self.accept_unknown.isChecked()

    def _unlock(self) -> None:
        self._ready = True
        self.wait.hide()
        self._update()

    def _update(self) -> None:
        unknown_ok = not self.preview.unknown or self.accept_unknown.isChecked()
        self.confirm_button.setEnabled(self._ready and unknown_ok)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt override
        if event.key() in ENTER_KEYS:
            event.ignore()  # swallowed: QDialog would otherwise press a default button
            return
        super().keyPressEvent(event)


def _plain(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)  # Outlook content, never markup
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label
