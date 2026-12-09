"""Pending proposals, applied only on explicit confirmation (R3, T-ACT-01)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from tancrede.domain.errors import InvalidInput, SourceUnavailable, StaleVersion, TaskStoreError
from tancrede.i18n import t
from tancrede.services.project_service import ProjectService
from tancrede.services.proposal_service import ProposalService
from tancrede.ui.presenters import describe_proposal


class ProposalView(QWidget):
    changed = Signal()

    def __init__(
        self,
        proposals: ProposalService,
        projects: ProjectService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._proposals = proposals
        self._projects = projects
        self.pending = QListWidget()
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.confirm_button = QPushButton(t("ui.proposals.confirm"))
        self.reject_button = QPushButton(t("ui.proposals.reject"))
        row = QHBoxLayout()
        row.addWidget(self.message, 1)
        row.addWidget(self.reject_button)
        row.addWidget(self.confirm_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.pending)
        layout.addLayout(row)
        self.confirm_button.clicked.connect(self.confirm)
        self.reject_button.clicked.connect(self.reject)
        self.refresh()

    def refresh(self) -> None:
        self.pending.clear()
        for proposal in self._proposals.pending():
            text = describe_proposal(proposal, self._projects.project, self._projects.task)
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, proposal.id)
            self.pending.addItem(item)
        if self.pending.count():
            self.pending.setCurrentRow(0)
        has_items = self.pending.count() > 0
        self.confirm_button.setEnabled(has_items)
        self.reject_button.setEnabled(has_items)
        if not has_items and not self.message.text():
            self.message.setText(t("ui.proposals.none"))

    def confirm(self) -> None:
        proposal_id = self._selected()
        if proposal_id is None:
            return
        try:
            result = self._proposals.confirm(proposal_id)
        except StaleVersion:
            self.message.setText(t("ui.proposals.gone"))
        # TAME refused, Outlook closed, or a strong action that only the chat dialog runs
        # (#38): nothing applied
        except (TaskStoreError, SourceUnavailable, InvalidInput) as error:
            self.message.setText(t("tasks.failed", message=error))
        else:
            if result.applied:
                key = "ui.proposals.applied"
            else:
                key = "ui.proposals.stale" if result.replacement else "ui.proposals.gone"
            self.message.setText(t(key))
        self._after_change()

    def reject(self) -> None:
        proposal_id = self._selected()
        if proposal_id is not None:
            self._proposals.reject(proposal_id)
            self.message.clear()
            self._after_change()

    def _selected(self) -> int | None:
        item = self.pending.currentItem()
        return int(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _after_change(self) -> None:
        self.refresh()
        self.changed.emit()
