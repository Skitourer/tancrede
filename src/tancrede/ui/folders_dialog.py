"""Settings › Folders: the folders Tancrède may read, and the paths it must skip (R2)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from tancrede.i18n import t

type FolderChooser = Callable[[QWidget, str], str]  # parent, title → folder ("" if none)


def choose_folder(parent: QWidget, title: str) -> str:
    return QFileDialog.getExistingDirectory(parent, title)


class FoldersDialog(QDialog):
    def __init__(
        self,
        allowed: Sequence[Path],
        excluded: Sequence[Path],
        parent: QWidget | None = None,
        chooser: FolderChooser = choose_folder,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("ui.folders.title"))
        self.resize(560, 420)
        self._chooser = chooser
        self.allowed_list = self._list(allowed)
        self.excluded_list = self._list(excluded)
        intro = QLabel(t("ui.folders.intro"))
        intro.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(QLabel(t("ui.folders.allowed")))
        layout.addWidget(self.allowed_list)
        layout.addLayout(self._buttons(self.allowed_list))
        layout.addWidget(QLabel(t("ui.folders.excluded")))
        layout.addWidget(self.excluded_list)
        layout.addLayout(self._buttons(self.excluded_list))
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.save_button = box.addButton(
            t("ui.folders.save"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    @staticmethod
    def _list(paths: Sequence[Path]) -> QListWidget:
        widget = QListWidget()
        widget.addItems([str(p) for p in paths])
        return widget

    def _buttons(self, target: QListWidget) -> QHBoxLayout:
        add = QPushButton(t("ui.folders.add"))
        add.clicked.connect(partial(self.add_folder, target))
        remove = QPushButton(t("ui.folders.remove"))
        remove.clicked.connect(partial(self.remove_selected, target))
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch()
        return row

    def add_folder(self, target: QListWidget) -> None:
        folder = self._chooser(self, t("ui.folders.choose"))
        if folder and str(Path(folder)) not in _texts(target):
            target.addItem(str(Path(folder)))

    def remove_selected(self, target: QListWidget) -> None:
        for item in target.selectedItems():
            target.takeItem(target.row(item))

    @property
    def allowed(self) -> list[Path]:
        return [Path(text) for text in _texts(self.allowed_list)]

    @property
    def excluded(self) -> list[Path]:
        return [Path(text) for text in _texts(self.excluded_list)]


def _texts(widget: QListWidget) -> list[str]:
    return [widget.item(row).text() for row in range(widget.count())]
