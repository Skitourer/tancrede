"""Settings › Outlook: the actions Tancrède may propose, and the person's mail domains."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from tancrede.app.outlook_settings import REVERSIBLE_ACTIONS, STRONG_ACTIONS, parse_domains
from tancrede.domain.errors import InvalidInput
from tancrede.i18n import t


class OutlookDialog(QDialog):
    def __init__(
        self,
        actions: Sequence[str],
        domains: Sequence[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("ui.outlook.title"))
        self.resize(600, 640)
        self.checks: dict[str, QCheckBox] = {}
        layout = QVBoxLayout(self)
        layout.addWidget(self._label(t("ui.outlook.intro")))
        layout.addWidget(self._group("reversible", REVERSIBLE_ACTIONS, actions))
        layout.addWidget(self._group("strong", STRONG_ACTIONS, actions))
        layout.addWidget(QLabel(t("ui.outlook.domains")))
        self.domains_edit = QLineEdit(", ".join(domains))
        self.domains_edit.setPlaceholderText("orion.example, helios.example")
        layout.addWidget(self.domains_edit)
        layout.addWidget(self._label(t("ui.outlook.domains_help")))
        self.error = self._label("")
        self.error.setStyleSheet("color: #b3261e;")
        layout.addWidget(self.error)
        layout.addStretch()
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.save_button = box.addButton(
            t("ui.outlook.save"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)
        self.domains: list[str] = list(domains)

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        return label

    def _group(self, name: str, keys: Sequence[str], checked: Sequence[str]) -> QGroupBox:
        group = QGroupBox(t(f"ui.outlook.{name}"))
        column = QVBoxLayout(group)
        column.addWidget(self._label(t(f"ui.outlook.{name}_help")))
        for key in keys:
            check = QCheckBox(t(f"ui.outlook.action_{key}"))
            check.setChecked(key in checked)
            column.addWidget(check)
            self.checks[key] = check
        return group

    @property
    def chosen_actions(self) -> list[str]:
        return [key for key, check in self.checks.items() if check.isChecked()]

    def accept(self) -> None:
        """Domains are checked here, so a typo is fixed without losing the other choices."""
        try:
            self.domains = parse_domains(self.domains_edit.text())
        except InvalidInput as exc:
            self.error.setText(str(exc))
            return
        super().accept()
