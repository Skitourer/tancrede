"""Background work off the UI thread (SPEC §7): `QThreadPool`, cancellation by token."""

from __future__ import annotations

import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class CancelToken:
    """Set by the UI; a cancelled task's result is dropped when it arrives."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(object)


class _Task(QRunnable):
    def __init__(self, work: Callable[[], object], signals: _Signals) -> None:
        super().__init__()
        self._work = work
        self.signals = signals

    def run(self) -> None:
        try:
            result = self._work()
        except Exception as exc:  # reported to the UI thread, never swallowed
            self.signals.failed.emit(exc)
            return
        self.signals.done.emit(result)


def run_in_background(
    work: Callable[[], object],
    on_done: Callable[[object], None],
    on_failed: Callable[[Exception], None],
    token: CancelToken,
) -> _Signals:
    """Run `work` in the global pool; callbacks run on the UI thread unless cancelled."""
    signals = _Signals()

    def done(result: object) -> None:
        if not token.cancelled:
            on_done(result)

    def failed(error: Exception) -> None:
        if not token.cancelled:
            on_failed(error)

    signals.done.connect(done)
    signals.failed.connect(failed)
    QThreadPool.globalInstance().start(_Task(work, signals))
    return signals  # the caller keeps it alive until the task ends
