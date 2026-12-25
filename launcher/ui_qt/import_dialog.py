"""r8.0 本地资源导入弹窗（Qt 版）。

选择本地文件（.jar / .zip / .mrpack / .png 等）→ 选目标分类 → 目标目录由
``services.resolve_kind_dir`` 解析并显示；复制/导入走后台线程
``runner.submit``，结果用中文反馈。
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QPlainTextEdit, QVBoxLayout,
)

from .. import launch_profile as lp
from .. import resource_import as resmod
from . import services as svc
from .theme import PALETTE, stylesheet

#: (kind, 中文标签)
CATEGORY_OPTIONS = [
    ("mods", "模组"),
    ("resourcepacks", "资源包"),
    ("shaderpacks", "光影包"),
    ("saves", "地图"),
]

FILE_FILTER = "资源文件 (*.jar *.zip *.mrpack *.png *.zip);;所有文件 (*.*)"


def _opaque(dialog: QDialog) -> None:
    from PySide6.QtGui import QColor, QPalette

    dialog.setObjectName("Page")
    dialog.setStyleSheet(stylesheet())
    palette = dialog.palette()
    palette.setColor(QPalette.Window, QColor(PALETTE["base"]))
    dialog.setPalette(palette)
    dialog.setAttribute(Qt.WA_StyledBackground, True)
    dialog.setAutoFillBackground(True)


class ImportDialog(QDialog):
    """本地资源文件导入：分类目录由安装目标解析，复制动作在后台线程执行。"""

    def __init__(self, cfg: dict, runner=None, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.runner = runner
        # 目标条目：当前活动实例；缺字段先规范化，避免 KeyError
        self.item, _warns = lp.normalize_version_item(svc.active_instance(cfg))
        self.report: dict = {}

        self.setWindowTitle("导入本地资源")
        self.setMinimumSize(560, 480)
        _opaque(self)
        self._build_ui()
        self._connect()
        self._refresh_target_dir()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        title = QLabel("导入本地资源文件")
        title.setObjectName("CardTitle")
        layout.addWidget(title)

        hint = QLabel("支持模组 .jar、资源包/光影/地图 .zip、整合包 .mrpack、皮肤 .png；默认复制，不移动源文件。")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        file_row = QHBoxLayout()
        file_label = QLabel("本地文件：")
        file_label.setObjectName("Muted")
        self.file_edit = QLineEdit()
        self.file_browse_btn = QPushButton("浏览…")
        file_row.addWidget(file_label)
        file_row.addWidget(self.file_edit, 1)
        file_row.addWidget(self.file_browse_btn)
        layout.addLayout(file_row)

        cat_row = QHBoxLayout()
        cat_label = QLabel("目标分类：")
        cat_label.setObjectName("Muted")
        self.category_combo = QComboBox()
        for kind, label in CATEGORY_OPTIONS:
            self.category_combo.addItem(label, kind)
        cat_row.addWidget(cat_label)
        cat_row.addWidget(self.category_combo)
        cat_row.addStretch(1)
        layout.addLayout(cat_row)

        dir_row = QHBoxLayout()
        dir_label = QLabel("目标目录：")
        dir_label.setObjectName("Muted")
        self.dir_label = QLabel("—")
        self.dir_label.setObjectName("Muted")
        self.dir_label.setWordWrap(True)
        dir_row.addWidget(dir_label)
        dir_row.addWidget(self.dir_label, 1)
        layout.addLayout(dir_row)

        self.result_view = QPlainTextEdit()
        self.result_view.setReadOnly(True)
        self.result_view.setPlaceholderText("导入结果会显示在这里。")
        layout.addWidget(self.result_view, 1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("Muted")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.import_button = QPushButton("导入")
        self.import_button.setObjectName("Primary")
        self.close_button = QPushButton("关闭")
        buttons.addWidget(self.import_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

    def _connect(self) -> None:
        self.file_browse_btn.clicked.connect(self._browse_file)
        self.category_combo.currentIndexChanged.connect(lambda _i: self._refresh_target_dir())
        self.import_button.clicked.connect(self._start_import)
        self.close_button.clicked.connect(self.reject)

    # ---------------------------------------------------------------- 目标目录
    def _current_kind(self) -> str:
        return str(self.category_combo.currentData() or "mods")

    def _refresh_target_dir(self) -> None:
        target_dir = svc.resolve_kind_dir(self.cfg, self.item, self._current_kind())
        self.dir_label.setText(target_dir or "（当前实例没有可解析的安装目录）")

    # ---------------------------------------------------------------- 文件选择
    def _browse_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择要导入的文件", filter=FILE_FILTER)
        if path:
            self.file_edit.setText(path)

    # ---------------------------------------------------------------- 导入
    def _start_import(self) -> None:
        src = self.file_edit.text().strip()
        if not src:
            self._show_status("请先选择要导入的本地文件。", danger=True)
            return
        if not os.path.isfile(src):
            self._show_status(f"文件不存在：{src}", danger=True)
            return

        kind = self._current_kind()
        imp_item = {
            "category": kind,
            "path": os.path.abspath(src),
            "name": os.path.basename(src),
            "kind": "file",
        }
        game_dir = svc.game_dir(self.cfg)
        self.import_button.setEnabled(False)
        self._show_status("正在导入…")

        def work(progress):
            return resmod.import_items([imp_item], game_dir, mode="copy", conflict="rename")

        def on_done(report: dict) -> None:
            self.import_button.setEnabled(True)
            self.report = report or {}
            self.result_view.setPlainText(resmod.report_text(self.report))
            imported = len(self.report.get("imported", []))
            failed = len(self.report.get("failed", []))
            self._show_status(
                f"导入完成：成功 {imported} 项，失败 {failed} 项。",
                danger=failed > 0,
            )

        def on_failed(message: str) -> None:
            self.import_button.setEnabled(True)
            self.result_view.setPlainText(message)
            self._show_status("导入失败。", danger=True)

        if self.runner is not None:
            self.runner.submit(work, on_done=on_done, on_failed=on_failed, label="import")
        else:
            # 测试/无后台线程池时的兜底：同步执行，异常不崩界面
            try:
                on_done(work(lambda *_a: None))
            except Exception as exc:  # noqa: BLE001
                on_failed(f"{type(exc).__name__}: {exc}")

    def _show_status(self, text: str, danger: bool = False) -> None:
        self.status_label.setObjectName("StatusDanger" if danger else "Muted")
        self.status_label.setText(text)
