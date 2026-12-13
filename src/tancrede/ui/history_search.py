"""Ctrl+R bar above the prompt: search the person's past messages, like PowerShell."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QWidget

from tancrede.i18n import t


class SearchEdit(QLineEdit):
    """Up or Ctrl+R: older match; Down: newer; Enter: take it; Escape: give up."""

    older = Signal()
    newer = Signal()
    accepted = Signal()
    cancelled = Signal()

    def event(self, event: QEvent) -> bool:
        # Escape must reach keyPressEvent instead of the chat's cancel shortcut.
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and isinstance(event, QKeyEvent)
            and event.key() == Qt.Key.Key_Escape
        ):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt override
        key = event.key()
        control = event.modifiers() & Qt.KeyboardModifier.ControlModifier
        if key == Qt.Key.Key_Up or (key == Qt.Key.Key_R and control):
            self.older.emit()
        elif key == Qt.Key.Key_Down:
            self.newer.emit()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.accepted.emit()
        elif key == Qt.Key.Key_Escape:
            self.cancelled.emit()
        else:
            super().keyPressEvent(event)
            return
        event.accept()


class HistorySearchBar(QWidget):
    """Hidden until Ctrl+R; the match itself is shown in the prompt."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("historySearch")
        self.edit = SearchEdit()
        self.edit.setPlaceholderText(t("ui.chat.search_placeholder"))
        self.status = QLabel()
        self.status.setObjectName("muted")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.addWidget(QLabel(t("ui.chat.search_label")))
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.status)
        self.hide()

    def show_status(self, found: bool) -> None:
        self.status.setText(
            "" if found or not self.edit.text().strip() else t("ui.chat.search_none")
        )
