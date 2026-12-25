"""r8.0 启动版本选择弹窗（Qt 版）。

从已安装版本里挑一个作为本次启动版本；选中后写 ``cfg["launch"]["version"]`` 并落盘。
没有已安装版本时，确定按钮禁用，如实提示先去下载页安装。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
)

from .. import config as cfg_mod
from . import services as svc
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


class VersionSelectDialog(QDialog):
    """已安装版本列表单选；确定后写回配置并保存。"""

    def __init__(self, cfg: dict, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.selected_version = ""
        self.installed = list(svc.installed_versions(cfg) or [])
        self.current = svc.launch_version(cfg)

        self.setWindowTitle("选择启动版本")
        self.setMinimumSize(480, 420)
        _opaque(self)
        self._build_ui()
        self._connect()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        title = QLabel("选择要启动的版本")
        title.setObjectName("CardTitle")
        layout.addWidget(title)

        hint = QLabel("列表来自当前游戏目录下已安装的版本；选中后只修改启动版本，不切换实例目录。")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget, 1)

        self.empty_label = QLabel("还没有已安装版本，请先去『游戏版本下载』页安装。")
        self.empty_label.setObjectName("StatusWarn")
        self.empty_label.setWordWrap(True)
        self.empty_label.setVisible(not self.installed)
        layout.addWidget(self.empty_label)

        for version_id in self.installed:
            label = version_id
            if version_id == self.current:
                label = f"{version_id}（当前）"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, version_id)
            self.list_widget.addItem(item)
            if version_id == self.current:
                self.list_widget.setCurrentItem(item)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.ok_button = QPushButton("确定")
        self.ok_button.setObjectName("Primary")
        self.cancel_button = QPushButton("取消")
        buttons.addWidget(self.ok_button)
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)

        self.ok_button.setEnabled(bool(self.installed))

    def _connect(self) -> None:
        self.ok_button.clicked.connect(self._accept)
        self.cancel_button.clicked.connect(self.reject)
        self.list_widget.itemDoubleClicked.connect(lambda _item: self._accept())

    def _accept(self) -> None:
        current_item = self.list_widget.currentItem()
        if current_item is None:
            return
        self.selected_version = str(current_item.data(Qt.UserRole) or "")
        if not self.selected_version:
            return
        self.cfg.setdefault("launch", {})["version"] = self.selected_version
        try:
            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001
            pass
        self.accept()
