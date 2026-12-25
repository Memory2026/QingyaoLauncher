"""UI19 下载中心：左下角入口 toggle + 底部任务条 + 详情抽屉。

安装任务在 QThreadPool 里跑，进度通过 installer 的 callback dict 回传信号；
关闭抽屉不取消任务（与旧界面行为一致），入口保留进度角标。
"""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from .. import installer
from .workers import TaskRunner

STATUS_TEXT = {"queued": "排队中", "running": "下载中", "done": "已完成", "failed": "失败",
               "cancelled": "已取消"}


import os as _os

from .. import i18n as _i18n

_STATUS_STAGE = {"done": "完成", "failed": "失败", "cancelled": "已取消"}


def _size_text(value: float) -> str:
    v = float(value or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if v < 1024 or unit == "GB":
            return f"{v:.1f} {unit}" if unit != "B" else f"{int(v)} B"
        v /= 1024
    return f"{v:.1f} GB"


def _duration_text(seconds: float) -> str:
    seconds = int(max(0, seconds))
    if seconds < 60:
        return f"{seconds} 秒"
    minutes, sec = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} 分 {sec} 秒" if sec else f"{minutes} 分"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} 小时 {minutes} 分"


class DownloadCenter(QFrame):
    """下载中心：入口按钮在左下角，展开后显示任务列表与阶段详情。"""

    task_changed = Signal()
    #: r8.0：把进度转给「游戏版本下载」页的当前安装区
    #: (task_id, version_id, current, total, text, status)
    task_progress = Signal(str, str, int, int, str, str)

    def __init__(self, runner: TaskRunner, parent=None) -> None:
        super().__init__(parent)
        self.runner = runner
        self.tasks: dict[str, dict] = {}
        self.seq = 0
        self.visible = False
        self._build_ui()

    def _build_ui(self) -> None:
        self.setObjectName("DownloadDrawer")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(8)
        header = QHBoxLayout()
        self.title = QLabel("下载中心 · 暂无任务")
        self.title.setObjectName("CardTitle")
        self.close_btn = QPushButton("收起")
        self.close_btn.clicked.connect(self.hide_drawer)
        header.addWidget(self.title, 1)
        header.addWidget(self.close_btn)
        outer.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        # r8.1：不再设 WA_OpaquePaintEvent —— 实测它会让 Qt 跳过擦背景，
        # 空区域/行外区域画成整块黑、切页残留上一页像素（表格上已复现并修正）。
        # 防残影靠 ScrollPerPixel + 合并滚轮事件，底色交给 QSS。
        scroll.viewport().setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.list_host = QWidget()
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch(1)
        scroll.setWidget(self.list_host)
        outer.addWidget(scroll, 1)
        self.setVisible(False)
        self.setMaximumHeight(240)

    # ---------------- 入口 ----------------
    def toggle(self) -> None:
        if self.visible:
            self.hide_drawer()
        else:
            self.show_drawer()

    def show_drawer(self) -> None:
        self.visible = True
        self.setVisible(True)

    def hide_drawer(self) -> None:
        self.visible = False
        self.setVisible(False)

    # ---------------- 任务 ----------------
    def start_install(self, version_id: str, loader_id: str, game_dir: str) -> str:
        game_dir = str(game_dir or "").strip()
        if not game_dir:
            try:
                from .. import disk_utils

                game_dir = disk_utils.default_install_dir(None)
            except Exception:  # noqa: BLE001
                game_dir = ""
        if game_dir:
            try:
                import os as _os

                _os.makedirs(game_dir, exist_ok=True)
            except OSError:
                pass
        self.seq += 1
        task_id = f"dl{self.seq}"
        row = self._add_row(task_id, version_id, loader_id)
        self.tasks[task_id] = {"version": version_id, "loader": loader_id, "status": "running",
                               "row": row, "started": time.time(), "task": None}

        def work(progress):
            callback = {
                "setStatus": lambda text: progress(0, 0, str(text)),
                "setProgress": lambda value: progress(int(value or 0), 0, ""),
                "setMax": lambda total: progress(0, int(total or 0), ""),
                # r9.3：mclib 已被 installer 包了一层，能拿到「正在下哪个文件」
                "onFileStart": lambda path, _url=None: progress(
                    0, -1, f"正在下载 {_os.path.basename(str(path))}"),
            }
            if loader_id:
                return installer.install_loader(loader_id, version_id, game_dir, callback=callback)
            return installer.install_vanilla(version_id, game_dir, callback=callback)

        def on_progress(current: int, total: int, text: str) -> None:
            self._update_progress(task_id, current, total, text)

        def done(result) -> None:
            self._set_status(task_id, "done", f"已完成：{result}")

        def failed(message: str) -> None:
            self._set_status(task_id, "failed", f"失败：{message.splitlines()[0]}")

        task = self.runner.submit(work, on_done=done, on_failed=failed, on_progress=on_progress,
                                  label=f"install:{version_id}")
        self.tasks[task_id]["task"] = task
        self.show_drawer()
        return task_id

    def _refresh_title(self) -> None:
        running = self._count_running()
        total = len(self.tasks)
        if not total:
            self.title.setText(_i18n.tpl("下载中心 · 暂无任务"))
        else:
            self.title.setText(_i18n.tpl("下载中心 · {total} 个任务（{running} 个进行中）",
                                        total=total, running=running))
        self.task_changed.emit()

    def entry_text(self) -> str:
        """左下角入口按钮的文字：没任务就只写「下载中心」，有任务才报数。"""
        running = self._count_running()
        total = len(self.tasks)
        if not total:
            return _i18n.tr("下载中心")
        return _i18n.tpl("下载中心 · {total} 个任务（{running} 个进行中）",
                         total=total, running=running)

    def _add_row(self, task_id: str, version_id: str, loader_id: str) -> dict:
        frame = QFrame()
        frame.setObjectName("Card")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
        head = QHBoxLayout()
        name = QLabel(f"{version_id}　{loader_id or '原版'}")
        name.setObjectName("CardTitle")
        status = QLabel("下载中…")
        status.setObjectName("Muted")
        cancel = QPushButton("取消")
        retry = QPushButton("重试")
        retry.setVisible(False)
        cancel.clicked.connect(lambda _c=False, t=task_id: self.cancel_task(t))
        retry.clicked.connect(lambda _c=False, t=task_id: self.retry_task(t))
        head.addWidget(name, 1)
        head.addWidget(status)
        head.addWidget(cancel)
        head.addWidget(retry)
        layout.addLayout(head)
        # r9.3：这里不再画第二条进度条（页内「当前安装」才是唯一主进度条），
        # 改用一行「阶段 + 百分比 + 速度」，抽屉里也能看清到哪一步。
        stage_line = QLabel("阶段：准备中")
        stage_line.setObjectName("Muted")
        stage_line.setWordWrap(True)
        layout.addWidget(stage_line)
        self.list_layout.insertWidget(self.list_layout.count() - 1, frame)
        return {"frame": frame, "status": status, "stage": stage_line, "bar": None,
                "cancel": cancel, "retry": retry, "name": name}

    def _update_progress(self, task_id: str, current: int, total: int, text: str) -> None:
        task = self.tasks.get(task_id)
        if not task:
            return
        # r9.2：取消后线程里还会零星回调，这里直接丢掉，别让进度条继续动
        if task.get("status") != "running":
            return
        row = task["row"]
        # r9.2：补速度与剩余时间，跟完整启动器一样能看出还要多久
        speed_text = self._speed_text(task, current, total)
        percent = ""
        if total and total > 0:
            percent = f"{min(100, int(current * 100 / total))}%"
        stage = str(text or "").strip()
        parts = [p for p in (percent, stage, speed_text) if p]
        row["status"].setText("　".join(parts) if parts else "下载中…")
        self._refresh_title()
        # r9.3：主进度条在页内「当前安装」区，这里只把真实数值转发过去
        self.task_progress.emit(task_id, str(task.get("version") or ""),
                                int(current or 0), int(total or 0), str(text or ""), "running")

    def _speed_text(self, task: dict, current: int, total: int) -> str:
        """按两次回调的差值估算速度与剩余时间；样本太短就返回空串。"""
        import time as _time

        now = _time.time()
        last = task.get("_sample")
        task["_sample"] = (now, int(current or 0))
        if not last:
            return ""
        last_t, last_c = last
        gap = now - last_t
        if gap < 0.8:
            return ""
        delta = int(current or 0) - int(last_c or 0)
        if delta <= 0:
            return ""
        speed = delta / gap
        parts = [f"{_size_text(speed)}/s"]
        if total and total > current and speed > 0:
            left = (total - current) / speed
            parts.append(f"剩余 {_duration_text(left)}")
        return " · ".join(parts)

    def _set_status(self, task_id: str, status: str, text: str) -> None:
        task = self.tasks.get(task_id)
        if not task:
            return
        task["status"] = status
        row = task["row"]
        row["status"].setText(text)
        row["cancel"].setVisible(False)
        row["retry"].setVisible(status == "failed")
        if row.get("stage") is not None:
            row["stage"].setText(f"阶段：{_STATUS_STAGE.get(status, text)}")
        self._refresh_title()
        self.task_progress.emit(task_id, str(task.get("version") or ""), 0, 0, text,
                                str(status))
        self.task_changed.emit()

    def _count_running(self) -> int:
        return sum(1 for t in self.tasks.values() if t["status"] == "running")

    def cancel_task(self, task_id: str) -> None:
        task = self.tasks.get(task_id)
        if not task:
            return
        if task.get("task") is not None:
            task["task"].cancel()
        self._set_status(task_id, "cancelled", "已取消（已下载的文件保留）")
        # 定格：抽屉里已经没有进度条，这里只把阶段行改成「已取消」
        row = task["row"]
        if row.get("bar") is not None:
            row["bar"].setRange(0, 1)
            row["bar"].setValue(0)
        if row.get("stage") is not None:
            row["stage"].setText("阶段：已取消")

    def cancel_version(self, version_id: str) -> str:
        """按版本号取消该版本正在进行的安装任务；返回被取消的 task_id（无则空串）。

        「游戏版本下载」页的取消按钮只知道自己装的是哪个版本，不知道下载中心的 task_id，
        这个方法是两者之间唯一的桥。
        """
        target = str(version_id or "")
        for task_id, task in list(self.tasks.items()):
            if str(task.get("version") or "") == target and task.get("status") == "running":
                self.cancel_task(task_id)
                return task_id
        return ""

    def retry_task(self, task_id: str) -> None:
        task = self.tasks.get(task_id)
        if not task:
            return
        self.tasks.pop(task_id, None)
        row = task["row"]
        row["frame"].setParent(None)
        self.start_install(task["version"], task["loader"], "")

    def summary_text(self) -> str:
        running = self._count_running()
        if not self.tasks:
            return _i18n.tpl("下载中心 · 暂无任务")
        return _i18n.tpl("下载中心 · {total} 个任务（{running} 个进行中）",
                         total=len(self.tasks), running=running)
