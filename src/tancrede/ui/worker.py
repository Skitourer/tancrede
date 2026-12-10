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
    partial = Signal(object)  # progress sent while the work runs (streamed text)


# Signals of running tasks. A caller that replaces its reference (new turn, closed view)
# would otherwise let Python delete them while the task still emits ("Signal source has
# been deleted"). Released on the UI thread once the last signal has been delivered.
_running: set[_Signals] = set()


type Work = Callable[[Callable[[object], None]], object]


class _Task(QRunnable):
    def __init__(self, work: Work, signals: _Signals) -> None:
        super().__init__()
        self._work = work
        self.signals = signals

    def run(self) -> None:
        try:
            result = self._work(self.signals.partial.emit)
        except Exception as exc:  # reported to the UI thread, never swallowed
            self.signals.failed.emit(exc)
            return
        self.signals.done.emit(result)


def run_in_background(
    work: Work,
    on_done: Callable[[object], None],
    on_failed: Callable[[Exception], None],
    token: CancelToken,
    on_partial: Callable[[object], None] | None = None,
) -> _Signals:
    """Run `work(report)` in the global pool; `report` sends progress to `on_partial`.

    Callbacks run on the UI thread unless cancelled.
    """
    signals = _Signals()

    def partial(value: object) -> None:
        if on_partial is not None and not token.cancelled:
            on_partial(value)

    signals.partial.connect(partial)

    def done(result: object) -> None:
        _running.discard(signals)
        if not token.cancelled:
            on_done(result)

    def failed(error: Exception) -> None:
        _running.discard(signals)
        if not token.cancelled:
            on_failed(error)

    signals.done.connect(done)
    signals.failed.connect(failed)
    _running.add(signals)
    QThreadPool.globalInstance().start(_Task(work, signals))
    return signals
