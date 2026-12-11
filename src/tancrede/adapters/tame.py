"""Tasks in the person's TAME list, through the `tk` command (SPEC §16).

TAME's database is never opened: reads use `tk status:all export` (Taskwarrior JSON),
writes run `tk` commands on one task by uuid, titles always after `--`. Commands are
argument lists, never a shell line, so a title cannot become an option or a command.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

from tancrede.domain.errors import StaleVersion, TaskStoreError
from tancrede.domain.projects import Project, ProjectStatus, Task, TaskStatus
from tancrede.domain.text import normalize
from tancrede.persistence.tame_link_repository import TameLinkRepository

log = logging.getLogger(__name__)

TIMEOUT_S = 15
# CREATE_NO_WINDOW (Win32 process creation flags): `tk` is a console program, and from
# tancrede-ui, which has no console, Windows opened a terminal window for every call.
NO_WINDOW = 0x08000000
CACHE_S = 2.0  # several reads in one turn share one export
PROVENANCE = "tame"
INBOX_KEY = ""  # tasks without a project
TW_DATE = "%Y%m%dT%H%M%SZ"

Runner = Callable[[Sequence[str]], str]
TYPED_COLUMNS = 90  # characters per line of the chat column in a monospace font
TYPED_TIMEOUT_S = 60  # a command typed by the person (`/tk`): large reports, slow disks
POLL_S = 0.2  # how often a typed command checks for Cancel


@dataclass(frozen=True)
class TkOutput:
    """What a typed `tk` command printed (stdout then stderr) and its exit code."""

    text: str
    exit_code: int | None  # None: stopped (Cancel or timeout)
    timed_out: bool = False


class TameCli:
    """Runs `tk` with an argument list; non-zero exit → `TaskStoreError` (code only)."""

    def __init__(self, command: str = "tk", home: Path | None = None) -> None:
        self._command = command
        self._env = dict(os.environ, NO_COLOR="1")
        if home is not None:
            self._env["TAME_HOME"] = str(home)
        # Typed commands are shown in the chat column: UTF-8 text, tables at its width.
        self._typed_env = dict(self._env, PYTHONIOENCODING="utf-8", COLUMNS=str(TYPED_COLUMNS))

    def __call__(self, args: Sequence[str]) -> str:
        action = args[1] if args and args[0] != "add" and len(args) > 1 else args[0]
        try:
            done = subprocess.run(  # noqa: S603 - argument list, no shell
                [self._command, *args],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=self._env,
                timeout=TIMEOUT_S,
                check=False,
                creationflags=NO_WINDOW if sys.platform == "win32" else 0,
            )
        except FileNotFoundError:
            raise TaskStoreError("tame_missing", command=self._command) from None
        except subprocess.TimeoutExpired:
            raise TaskStoreError("tame_timeout", action=action) from None
        if done.returncode != 0:
            log.warning("tame.failed", extra={"code": done.returncode})
            raise TaskStoreError("tame_failed", action=action, exit_code=done.returncode)
        return done.stdout

    def typed(
        self,
        args: Sequence[str],
        answer: str = "",
        cancelled: Callable[[], bool] = lambda: False,
        timeout: float = TYPED_TIMEOUT_S,
    ) -> TkOutput:
        """Run what the person typed after `/tk`, exactly; `answer` goes to tk's questions.

        Still an argument list, never a shell line: only `tk` can run. Without `answer`,
        tk reads end of input at its confirmation question and does nothing.
        """
        try:
            process = subprocess.Popen(  # noqa: S603 - argument list, no shell
                [self._command, *args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=self._typed_env,
                creationflags=NO_WINDOW if sys.platform == "win32" else 0,
            )
        except FileNotFoundError:
            raise TaskStoreError("tame_missing", command=self._command) from None
        pending: str | None = answer
        waited = 0.0
        while True:
            try:
                out, err = process.communicate(pending, timeout=POLL_S)
                break
            except subprocess.TimeoutExpired:
                pending = None  # the answer is written once
                waited += POLL_S
                if cancelled() or waited >= timeout:
                    process.kill()
                    out, err = process.communicate()
                    return TkOutput(_joined(out, err), None, timed_out=waited >= timeout)
        log.info("tame.typed", extra={"code": process.returncode})
        return TkOutput(_joined(out, err), process.returncode)


@dataclass(frozen=True)
class TameTask:
    uuid: str
    description: str
    project: str  # INBOX_KEY when none
    status: str  # pending, completed
    started: bool
    due: str | None  # local ISO date
    version: int
    changed: str | None = None  # local ISO date of `modified`


def parse_export(text: str) -> list[TameTask]:
    """Tasks of a Taskwarrior JSON export; deleted ones are left out."""
    try:
        data: object = json.loads(text or "[]")
    except ValueError:
        raise TaskStoreError("tame_unreadable") from None
    if not isinstance(data, list):
        raise TaskStoreError("tame_unreadable")
    tasks: list[TameTask] = []
    for raw in cast(list[object], data):
        if not isinstance(raw, dict):
            continue
        item = cast(dict[str, Any], raw)
        status = str(item.get("status", ""))
        if status not in {"pending", "completed"} or not item.get("uuid"):
            continue
        tasks.append(
            TameTask(
                uuid=str(item["uuid"]),
                description=str(item.get("description", "")),
                project=str(item.get("project") or INBOX_KEY),
                status=status,
                started=bool(item.get("start")),
                due=_local_date(item.get("due")),
                version=_version(item),
                changed=_local_date(item.get("modified")),
            )
        )
    return tasks


def _local_date(value: object) -> str | None:
    if not value:
        return None
    try:
        moment = datetime.strptime(str(value), TW_DATE).replace(tzinfo=UTC)
    except ValueError:
        return None
    return moment.astimezone().date().isoformat()


def _version(item: Mapping[str, Any]) -> int:
    """Content hash: `modified` alone has one-second steps, two changes may share it."""
    fields = ["description", "status", "project", "due", "start", "modified"]
    canonical = json.dumps([item.get(name) for name in fields], ensure_ascii=False)
    return int(hashlib.sha256(canonical.encode()).hexdigest()[:15], 16)


def tame_project_name(title: str) -> str:
    """TAME project names have no spaces: they become dashes (`Projet Orion` → `Projet-Orion`)."""
    name = re.sub(r"\s+", "-", title.strip())
    if not name or name.startswith(".") or name.endswith(".") or ".." in name:
        raise TaskStoreError("tame_invalid_project", project=title)
    return name


class TameTaskStore:
    """`TaskStore` over `tk`; ids and project status come from `TameLinkRepository`."""

    def __init__(
        self,
        run: Runner,
        links: TameLinkRepository,
        inbox_title: str,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._run = run
        self._links = links
        self._inbox_title = inbox_title
        self._clock = clock
        self._lock = threading.Lock()
        self._cache: tuple[float, list[TameTask]] | None = None

    # --- reading --------------------------------------------------------------

    def refresh(self) -> None:
        with self._lock:
            self._cache = None

    def _tasks(self) -> list[TameTask]:
        with self._lock:
            now = self._clock()
            if self._cache is None or now - self._cache[0] > CACHE_S:
                self._cache = (now, parse_export(self._run(["status:all", "export"])))
            return self._cache[1]

    def _project_names(self) -> list[str]:
        names = {task.project for task in self._tasks()} | set(self._links.local_projects())
        return sorted(names, key=lambda n: (n != INBOX_KEY, n.casefold()))

    def _project(self, name: str) -> Project:
        status, stamp = self._links.project_state(name)
        versions = sorted(t.version for t in self._tasks() if t.project == name)
        canonical = json.dumps([status, stamp, versions])
        return Project(
            id=self._links.id_for("project", name),
            title=name or self._inbox_title,
            status=ProjectStatus(status) if status else ProjectStatus.ACTIVE,
            version=int(hashlib.sha256(canonical.encode()).hexdigest()[:15], 16),
        )

    def _task(self, task: TameTask) -> Task:
        if task.status == "completed":
            status = TaskStatus.DONE
        else:
            status = TaskStatus.IN_PROGRESS if task.started else TaskStatus.TODO
        return Task(
            id=self._links.id_for("task", task.uuid),
            project_id=self._links.id_for("project", task.project),
            title=task.description,
            status=status,
            due=task.due,
            version=task.version,
            provenance=PROVENANCE,
            changed=task.changed,
        )

    def list_projects(self) -> list[Project]:
        return [self._project(name) for name in self._project_names()]

    def get_project(self, project_id: int) -> Project | None:
        name = self._links.key_of("project", project_id)
        if name is None or (name != INBOX_KEY and name not in self._project_names()):
            return None
        return self._project(name)

    def find_project(self, title: str) -> Project | None:
        wanted = normalize(title)
        for name in self._project_names():
            label = name or self._inbox_title
            if wanted in {normalize(label), normalize(label.replace("-", " "))}:
                return self._project(name)
        if normalize(title) == normalize(self._inbox_title):
            return self._project(INBOX_KEY)
        return None

    def list_tasks(self, project_id: int) -> list[Task]:
        name = self._links.key_of("project", project_id)
        found = [self._task(t) for t in self._tasks() if t.project == name]
        return sorted(found, key=lambda t: (t.due is None, t.due or "", t.id))

    def get_task(self, task_id: int) -> Task | None:
        found = self._tame_task(task_id)
        return self._task(found) if found else None

    def _tame_task(self, task_id: int) -> TameTask | None:
        uuid = self._links.key_of("task", task_id)
        return next((t for t in self._tasks() if t.uuid == uuid), None)

    # --- writing (inside ProposalService.confirm, after refresh) ---------------

    def create_project(self, title: str) -> Project:
        name = INBOX_KEY if normalize(title) == normalize(self._inbox_title) else None
        if name is None:
            name = tame_project_name(title)
            self._links.set_project_status(name, ProjectStatus.ACTIVE.value)
        return self._project(name)

    def set_project_status(self, project_id: int, version: int, status: ProjectStatus) -> None:
        project = self.get_project(project_id)
        if project is None or project.version != version:
            raise StaleVersion("target_changed", target=f"project:{project_id}")
        name = self._links.key_of("project", project_id) or INBOX_KEY
        self._links.set_project_status(name, status.value)

    def add_task(
        self, project_id: int, version: int, title: str, due: str | None, provenance: str
    ) -> Task:
        project = self.get_project(project_id)
        if project is None or project.version != version:
            raise StaleVersion("target_changed", target=f"project:{project_id}")
        name = self._links.key_of("project", project_id) or INBOX_KEY
        before = {t.uuid for t in self._tasks()}
        args = ["add"]
        if name:
            args.append(f"project:{name}")
        if due:
            args.append(f"due:{date.fromisoformat(due).isoformat()}")
        self._run([*args, "--", title])
        self.refresh()
        created = [t for t in self._tasks() if t.uuid not in before and t.description == title]
        if not created:
            raise TaskStoreError("tame_task_not_found")
        return self._task(created[0])

    def update_task(self, task_id: int, version: int, changes: Mapping[str, str | None]) -> None:
        current = self._tame_task(task_id)
        if current is None or current.version != version:
            raise StaleVersion("target_changed", target=f"task:{task_id}")
        modify: list[str] = []
        if "due" in changes:
            due = changes["due"]
            modify.append(f"due:{date.fromisoformat(due).isoformat()}" if due else "due:")
        if changes.get("title"):
            modify += ["--", str(changes["title"])]
        if modify:
            self._run([current.uuid, "modify", *modify])
        if "status" in changes:
            self._set_status(current, TaskStatus(changes["status"]))
        self.refresh()

    def _set_status(self, task: TameTask, status: TaskStatus) -> None:
        if task.status == "completed":
            if status is not TaskStatus.DONE:
                raise TaskStoreError("tame_cannot_reopen")
            return
        match status:
            case TaskStatus.DONE:
                self._run([task.uuid, "done", "--yes"])
            case TaskStatus.IN_PROGRESS if not task.started:
                self._run([task.uuid, "start", "--yes"])
            case TaskStatus.TODO if task.started:
                self._run([task.uuid, "stop"])
            case _:
                pass


def _joined(out: str | None, err: str | None) -> str:
    return "\n".join(part.rstrip() for part in (out or "", err or "") if part.strip())
