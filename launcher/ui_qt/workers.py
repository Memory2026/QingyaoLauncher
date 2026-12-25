"""UI19 后台任务：下载 / 安装 / 网络请求一律走线程池，UI 线程只收信号。

Qt 的 ``QThreadPool + QRunnable`` 配合 Signal 即可；禁止在界面线程里做阻塞 IO，
这是“切页/操作不卡”的关键（同时也不再把网络耗时塞进 Tk 的单一事件循环）。
"""
from __future__ import annotations

import traceback
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class TaskSignals(QObject):
    progress = Signal(int, int, str)  # 当前值 / 总量 / 状态文案（0/0 表示仅状态）
    done = Signal(object)             # 返回值
    failed = Signal(str)              # 用户可读错误 + 追踪（已脱敏由调用方处理）
    finished = Signal()


class Task(QRunnable):
    """把 ``fn(progress_cb)`` 放到线程池执行；progress_cb(cur, total, text) 直接转发给 UI。"""

    def __init__(self, fn: Callable[..., object], label: str = "") -> None:
        super().__init__()
        self.fn = fn
        self.label = label
        self.signals = TaskSignals()
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True

    def run(self) -> None:  # noqa: D401 - Qt 接口
        def _progress(current=None, total=None, text="") -> None:
            if self.cancelled:
                return
            self.signals.progress.emit(int(current or 0), int(total or 0), str(text or ""))

        try:
            result = self.fn(_progress)
        except Exception as exc:  # noqa: BLE001 - 后台异常只回报，不崩界面
            detail = traceback.format_exc(limit=4)
            try:
                self.signals.failed.emit(f"{type(exc).__name__}: {exc}\n{detail}")
            except RuntimeError:
                pass
        else:
            if not self.cancelled:
                try:
                    self.signals.done.emit(result)
                except RuntimeError:
                    pass
        finally:
            try:
                self.signals.finished.emit()
            except RuntimeError:
                pass


class TaskRunner(QObject):
    """线程池封装：submit 后自动连接回调，UI 侧拿到的是主线程信号。"""

    def __init__(self, parent: QObject | None = None, max_threads: int = 4) -> None:
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, int(max_threads)))
        self._tasks: list[Task] = []

    def submit(self, fn: Callable[..., object], *, on_done=None, on_failed=None,
               on_progress=None, label: str = "") -> Task:
        task = Task(fn, label=label)
        if on_progress is not None:
            task.signals.progress.connect(on_progress)
        if on_done is not None:
            task.signals.done.connect(on_done)
        if on_failed is not None:
            task.signals.failed.connect(on_failed)
        task.signals.finished.connect(lambda t=task: self._forget(t))
        self._tasks.append(task)
        self.pool.start(task)
        return task

    def _forget(self, task: Task) -> None:
        if task in self._tasks:
            self._tasks.remove(task)

    def stop_all(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        self.pool.clear()
        self.pool.waitForDone(1500)
