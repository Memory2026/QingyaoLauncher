"""r8.0 自检报告弹窗（Qt 版）。

后台线程跑 ``diagnostics.qt_environment_report()``，纯文本结果填进只读
``QPlainTextEdit``；跑的过程中显示「检测中…」，界面不卡。检测失败把原因
显示在文本框里，而不是卡死或抛异常。
"""
from __future__ import annotations

import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from .. import diagnostics
from .theme import PALETTE, stylesheet


def _opaque(dialog: QDialog) -> None:
    from PySide6.QtGui import QColor, QPalette

    dialog.setObjectName("Page")
    dialog.setStyleSheet(stylesheet())
    palette = dialog.palette()
    palette.setColor(QPalette.Window, QColor(PALETTE["base"]))
    dialog.setPalette(palette)
    dialog.setAttribute(Qt.WA_StyledBackground, True)
    dialog.setAutoFillBackground(True)


class SelfCheckDialog(QDialog):
    """环境自检报告：后台采集，只读文本展示，支持复制与重新检测。"""

    result_ready = Signal(str)

    def __init__(self, cfg: dict, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self._thread: threading.Thread | None = None
        self._finished = False

        self.setWindowTitle("自检报告")
        self.setMinimumSize(640, 520)
        _opaque(self)
        self._build_ui()
        self._connect()
        self._start_report()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        title = QLabel("启动器环境自检")
        title.setObjectName("CardTitle")
        layout.addWidget(title)

        hint = QLabel("检测内容：PySide6 / Qt 版本、平台插件、屏幕与 DPI、主题与素材目录；不发起网络下载。")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setPlainText("检测中…")
        layout.addWidget(self.report, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.copy_button = QPushButton("复制")
        self.recheck_button = QPushButton("重新检测")
        self.close_button = QPushButton("关闭")
        buttons.addWidget(self.copy_button)
        buttons.addWidget(self.recheck_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

    def _connect(self) -> None:
        self.result_ready.connect(self._on_report)
        self.copy_button.clicked.connect(self.copy_report)
        self.recheck_button.clicked.connect(self.recheck)
        self.close_button.clicked.connect(self.reject)

    # ---------------------------------------------------------------- 后台采集
    def _start_report(self) -> None:
        self._finished = False
        self.report.setPlainText("检测中…")

        def work() -> None:
            try:
                text = diagnostics.qt_environment_report()
            except BaseException as exc:  # noqa: BLE001 - 任何失败都转成可读文本，不崩界面
                text = f"自检失败：{type(exc).__name__}: {exc}"
            self.result_ready.emit(str(text))

        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()

    def _on_report(self, text: str) -> None:
        self._finished = True
        self.report.setPlainText(text or "（自检未返回内容）")

    # ---------------------------------------------------------------- 按钮动作
    def copy_report(self) -> None:
        from PySide6.QtWidgets import QApplication

        try:
            QApplication.clipboard().setText(self.report.toPlainText())
        except Exception:  # noqa: BLE001
            pass

    def recheck(self) -> None:
        self._start_report()
