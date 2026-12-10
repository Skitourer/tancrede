"""Background tasks outlive the caller's reference (bug "Signal source has been deleted")."""

from __future__ import annotations

import gc
import threading
from collections.abc import Callable

from pytestqt.qtbot import QtBot

from tancrede.ui.worker import CancelToken, run_in_background


def test_task_reports_after_the_caller_dropped_its_reference(qtbot: QtBot) -> None:
    release = threading.Event()
    partials: list[object] = []
    results: list[object] = []

    def work(report: Callable[[object], None]) -> object:
        release.wait(5)
        report("partial text")
        return "done"

    signals = run_in_background(
        work, results.append, lambda _error: None, CancelToken(), partials.append
    )
    del signals  # a new turn replaces the reference the chat kept
    gc.collect()
    release.set()

    qtbot.waitUntil(lambda: results == ["done"], timeout=5000)
    assert partials == ["partial text"]


def test_cancelled_task_ends_quietly(qtbot: QtBot) -> None:
    release = threading.Event()
    finished = threading.Event()
    token = CancelToken()
    results: list[object] = []

    def work(report: Callable[[object], None]) -> object:
        release.wait(5)
        report("late text")
        finished.set()
        return "late"

    run_in_background(work, results.append, lambda _error: None, token, results.append)
    token.cancel()
    gc.collect()
    release.set()

    qtbot.waitUntil(finished.is_set, timeout=5000)
    qtbot.wait(100)
    assert results == []
