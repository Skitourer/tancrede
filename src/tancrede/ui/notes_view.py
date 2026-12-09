"""Versioned notes: entry, edit, history, local search without model (T-NOTE-01)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from tancrede.domain.errors import ExcludedByClassification, InvalidInput, StaleVersion
from tancrede.domain.notes import Note
from tancrede.i18n import t
from tancrede.services.note_service import NoteService


class NotesView(QWidget):
    def __init__(self, notes: NoteService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._notes = notes
        self._current: Note | None = None

        self.search = QLineEdit()
        self.search.setPlaceholderText(t("ui.notes.search"))
        self.note_list = QListWidget()
        self.new_button = QPushButton(t("ui.notes.new"))
        self.editor = QPlainTextEdit()
        self.save_button = QPushButton(t("ui.notes.save"))
        self.history = QListWidget()
        self.message = QLabel()
        self.message.setWordWrap(True)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(self.search)
        left_layout.addWidget(self.note_list)
        left_layout.addWidget(self.new_button)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.addWidget(self.editor, 3)
        row = QHBoxLayout()
        row.addWidget(self.message, 1)
        row.addWidget(self.save_button)
        right_layout.addLayout(row)
        right_layout.addWidget(QLabel(t("ui.notes.history")))
        right_layout.addWidget(self.history, 1)
        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 2)
        QVBoxLayout(self).addWidget(splitter)

        self.search.textChanged.connect(self.refresh)
        self.note_list.currentItemChanged.connect(self._select_note)
        self.history.currentItemChanged.connect(self._select_revision)
        self.new_button.clicked.connect(self.new_note)
        self.save_button.clicked.connect(self.save)
        QShortcut(QKeySequence("Ctrl+S"), self, self.save)
        self.refresh()

    def refresh(self) -> None:
        query = self.search.text().strip()
        notes = self._notes.search(query) if query else self._notes.list()
        self.note_list.blockSignals(True)
        self.note_list.clear()
        for note in notes:
            item = QListWidgetItem(note.title or "…")
            item.setData(Qt.ItemDataRole.UserRole, note.id)
            self.note_list.addItem(item)
            if self._current and note.id == self._current.id:
                self.note_list.setCurrentItem(item)
        self.note_list.blockSignals(False)

    def new_note(self) -> None:
        self._current = None
        self.note_list.clearSelection()
        self.history.clear()
        self.editor.clear()
        self.editor.setReadOnly(False)
        self.editor.setFocus()
        self.message.clear()

    def save(self) -> None:
        if self.editor.isReadOnly():  # an old version is displayed
            return
        text = self.editor.toPlainText()
        try:
            if self._current is None:
                note = self._notes.create(text)
            else:
                note = self._notes.edit(self._current.id, self._current.version, text)
        except InvalidInput:
            self.message.setText(t("ui.notes.empty"))
            return
        except StaleVersion:
            self.message.setText(t("ui.notes.stale"))
            return
        except ExcludedByClassification:
            self.message.setText(t("ui.notes.excluded"))
            return
        self._current = note
        self.refresh()
        self._load_history(note)
        self.message.setText(t("ui.notes.saved", version=note.version))

    def _select_note(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        note = self._notes.get(int(item.data(Qt.ItemDataRole.UserRole)))
        if note is None:
            return
        self._current = note
        self.editor.setPlainText(note.text)
        self.editor.setReadOnly(False)
        self.message.clear()
        self._load_history(note)

    def _load_history(self, note: Note) -> None:
        self.history.blockSignals(True)
        self.history.clear()
        for revision in reversed(self._notes.history(note.id)):
            item = QListWidgetItem(
                t("ui.notes.version", version=revision.version, date=revision.created_at)
            )
            item.setData(Qt.ItemDataRole.UserRole, revision.snapshot)
            item.setData(Qt.ItemDataRole.UserRole + 1, revision.version)
            self.history.addItem(item)
        self.history.blockSignals(False)

    def _select_revision(self, item: QListWidgetItem | None) -> None:
        if item is None or self._current is None:
            return
        latest = int(item.data(Qt.ItemDataRole.UserRole + 1)) == self._current.version
        self.editor.setPlainText(str(item.data(Qt.ItemDataRole.UserRole)))
        self.editor.setReadOnly(not latest)
        self.message.setText("" if latest else t("ui.notes.read_only"))
