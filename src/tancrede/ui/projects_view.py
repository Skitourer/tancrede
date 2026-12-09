"""Project memory: projects and tasks. Every change becomes a proposal (R3)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from tancrede.domain.errors import InvalidInput
from tancrede.domain.projects import TaskStatus
from tancrede.domain.proposals import NEW_PROJECT, Action, ActionKind
from tancrede.i18n import t
from tancrede.services.project_service import ProjectService
from tancrede.services.proposal_service import ProposalService
from tancrede.ui.presenters import status_label

TextPrompt = Callable[[str], str | None]
ChoicePrompt = Callable[[str, list[str]], str | None]


class ProjectsView(QWidget):
    proposal_created = Signal()

    def __init__(
        self,
        projects: ProjectService,
        proposals: ProposalService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._projects = projects
        self._proposals = proposals
        # Replaceable in tests; dialogs by default.
        self.ask_text: TextPrompt = self._dialog_text
        self.ask_choice: ChoicePrompt = self._dialog_choice

        self.project_list = QListWidget()
        self.tasks = QTreeWidget()
        self.tasks.setHeaderLabels(t("ui.projects.columns").split("|"))
        self.tasks.setRootIsDecorated(False)
        self.tasks.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tasks.header().setStretchLastSection(False)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.new_project_button = QPushButton(t("ui.projects.new_project"))
        self.add_task_button = QPushButton(t("ui.projects.add_task"))
        self.status_button = QPushButton(t("ui.projects.task_status"))
        self.due_button = QPushButton(t("ui.projects.task_due"))

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(self.project_list)
        left_layout.addWidget(self.new_project_button)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.addWidget(self.tasks)
        row = QHBoxLayout()
        for button in (self.add_task_button, self.status_button, self.due_button):
            row.addWidget(button)
        right_layout.addLayout(row)
        right_layout.addWidget(self.message)
        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 2)
        QVBoxLayout(self).addWidget(splitter)

        self.project_list.currentItemChanged.connect(self._load_tasks)
        self.new_project_button.clicked.connect(self.propose_project)
        self.add_task_button.clicked.connect(self.propose_task)
        self.status_button.clicked.connect(self.propose_task_status)
        self.due_button.clicked.connect(self.propose_task_due)
        self.refresh()

    def refresh(self) -> None:
        selected = self._selected_project()
        self.project_list.blockSignals(True)
        self.project_list.clear()
        for project in self._projects.projects():
            label = f"{project.title} ({status_label(project.status.value)})"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, project.id)
            self.project_list.addItem(item)
            if project.id == selected:
                self.project_list.setCurrentItem(item)
        self.project_list.blockSignals(False)
        self._load_tasks()

    def propose_project(self) -> None:
        title = self.ask_text(t("ui.projects.project_title"))
        if title is not None:
            self._propose(NEW_PROJECT, Action(ActionKind.CREATE_PROJECT, {"title": title}))

    def propose_task(self) -> None:
        project_id = self._selected_project()
        if project_id is None:
            self.message.setText(t("ui.projects.select_project"))
            return
        title = self.ask_text(t("ui.projects.task_title"))
        if title is None:
            return
        due = self.ask_text(t("ui.projects.due_prompt"))
        params = {"title": title, "due": due or None}
        self._propose(f"project:{project_id}", Action(ActionKind.ADD_TASK, params))

    def propose_task_status(self) -> None:
        task_id = self._selected_task()
        if task_id is None:
            self.message.setText(t("ui.projects.select_task"))
            return
        labels = {status_label(s.value): s.value for s in TaskStatus}
        choice = self.ask_choice(t("ui.projects.status_prompt"), list(labels))
        if choice is not None:
            action = Action(ActionKind.SET_TASK, {"status": labels[choice]})
            self._propose(f"task:{task_id}", action)

    def propose_task_due(self) -> None:
        task_id = self._selected_task()
        if task_id is None:
            self.message.setText(t("ui.projects.select_task"))
            return
        due = self.ask_text(t("ui.projects.due_prompt"))
        if due is not None:
            self._propose(f"task:{task_id}", Action(ActionKind.SET_TASK, {"due": due or None}))

    def _propose(self, target: str, action: Action) -> None:
        try:
            self._proposals.propose(target, action)
        except InvalidInput as exc:
            self.message.setText(t("ui.projects.invalid", error=exc))
            return
        self.message.setText(t("ui.projects.proposed"))
        self.proposal_created.emit()

    def _selected_project(self) -> int | None:
        item = self.project_list.currentItem()
        return int(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _selected_task(self) -> int | None:
        item = self.tasks.currentItem()
        return int(item.data(0, Qt.ItemDataRole.UserRole)) if item else None

    def _load_tasks(self, *_: object) -> None:
        self.tasks.clear()
        project_id = self._selected_project()
        if project_id is None:
            return
        for task in self._projects.tasks(project_id):
            values = [
                task.title,
                status_label(task.status.value),
                task.due or "",
                str(task.version),
            ]
            item = QTreeWidgetItem(values)
            item.setData(0, Qt.ItemDataRole.UserRole, task.id)
            self.tasks.addTopLevelItem(item)

    def _dialog_text(self, label: str) -> str | None:
        text, ok = QInputDialog.getText(self, t("ui.title"), label)
        return text if ok else None

    def _dialog_choice(self, label: str, items: list[str]) -> str | None:
        choice, ok = QInputDialog.getItem(self, t("ui.title"), label, items, 0, False)
        return choice if ok else None
