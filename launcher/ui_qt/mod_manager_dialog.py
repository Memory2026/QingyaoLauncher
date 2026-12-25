"""r9.2 已装模组管理（Qt）。

完整启动器都有的一块：列出 <游戏目录>/mods 里已经装上的 jar，能当场
启用 / 禁用 / 删除 / 打开文件夹，不用再自己进目录翻。

禁用靠改扩展名（``xxx.jar`` <-> ``xxx.jar.disabled``），启动器加载时
只认 .jar，所以禁用后游戏就不会加载它，文件也不会丢。
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from .. import localfiles
from . import services as svc
from .theme import PALETTE, stylesheet

DISABLED_SUFFIX = ".disabled"


def _fmt_size(size: int) -> str:
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GB"


def scan_mods(mods_dir: str) -> list[dict]:
    """扫 mods 目录，返回 [{name, file, enabled, size}]，按文件名排序。"""
    items: list[dict] = []
    try:
        names = sorted(os.listdir(mods_dir))
    except OSError:
        return items
    for name in names:
        path = os.path.join(mods_dir, name)
        if not os.path.isfile(path):
            continue
        lower = name.lower()
        if lower.endswith(".jar"):
            enabled = True
        elif lower.endswith(".jar" + DISABLED_SUFFIX):
            enabled = False
        else:
            continue  # 只认 jar，txt/配置之类的不列
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        display = name[:-len(DISABLED_SUFFIX)] if not enabled else name
        items.append({"name": display, "file": path, "enabled": enabled, "size": size})
    return items


class ModManagerDialog(QDialog):
    """已装模组列表 + 启用/禁用/删除/打开文件夹。"""

    def __init__(self, cfg: dict, game_dir: str = "", parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.game_dir = str(game_dir or svc.game_dir(cfg) or "").strip()
        self.mods_dir = os.path.join(self.game_dir, "mods") if self.game_dir else ""

        self.setObjectName("Page")
        self.setStyleSheet(stylesheet())
        self.setWindowTitle("已装模组")
        self.setMinimumSize(700, 460)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        palette = self.palette()
        palette.setColor(QPalette.Window, QColor(PALETTE["base"]))
        self.setPalette(palette)

        self._build_ui()
        self.refresh()

    # ---------------------------------------------------------------- 界面
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)

        head = QLabel(f"模组目录：{self.mods_dir or '（还没设置游戏目录）'}")
        head.setObjectName("Muted")
        head.setWordWrap(True)
        outer.addWidget(head)

        self.tree = QTreeWidget()
        self.tree.setObjectName("ModTree")
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["模组文件", "状态", "大小"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.tree.setStyleSheet(
            f"QTreeWidget::item:selected {{ background: {PALETTE.get('bamboo', '#2f6f9f')}; color: #ffffff; }}")
        self.tree.itemSelectionChanged.connect(self._sync_buttons)
        self.tree.itemDoubleClicked.connect(lambda *_: self.toggle_selected())
        outer.addWidget(self.tree, 1)

        self.status_label = QLabel("双击一行可以启用 / 禁用。")
        self.status_label.setObjectName("Muted")
        self.status_label.setWordWrap(True)
        outer.addWidget(self.status_label)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.toggle_btn = QPushButton("启用 / 禁用")
        self.delete_btn = QPushButton("删除")
        self.refresh_btn = QPushButton("刷新")
        self.open_btn = QPushButton("打开模组文件夹")
        self.close_btn = QPushButton("关闭")
        self.toggle_btn.clicked.connect(self.toggle_selected)
        self.delete_btn.clicked.connect(self.delete_selected)
        self.refresh_btn.clicked.connect(self.refresh)
        self.open_btn.clicked.connect(self.open_folder)
        self.close_btn.clicked.connect(self.accept)
        row.addWidget(self.toggle_btn)
        row.addWidget(self.delete_btn)
        row.addWidget(self.refresh_btn)
        row.addWidget(self.open_btn)
        row.addStretch(1)
        row.addWidget(self.close_btn)
        outer.addLayout(row)

    # ---------------------------------------------------------------- 数据
    def refresh(self) -> None:
        self.tree.clear()
        self._items = scan_mods(self.mods_dir) if self.mods_dir else []
        for mod in self._items:
            item = QTreeWidgetItem([mod["name"], "已启用" if mod["enabled"] else "已禁用",
                                    _fmt_size(mod["size"])])
            item.setData(0, Qt.UserRole, mod["file"])
            if not mod["enabled"]:
                item.setForeground(1, Qt.gray)
            self.tree.addTopLevelItem(item)
        enabled = sum(1 for m in self._items if m["enabled"])
        if not self.mods_dir:
            self.status_label.setText("还没设置游戏目录，先去设置里挑一个。")
        elif not self._items:
            self.status_label.setText("mods 目录里还没有模组。装完之后回这里刷新即可。")
        else:
            self.status_label.setText(f"共 {len(self._items)} 个模组，已启用 {enabled} 个。")
        self._sync_buttons()

    def _selected_path(self) -> str:
        items = self.tree.selectedItems()
        if not items:
            return ""
        return str(items[0].data(0, Qt.UserRole) or "")

    def _sync_buttons(self) -> None:
        has = bool(self._selected_path())
        self.toggle_btn.setEnabled(has)
        self.delete_btn.setEnabled(has)
        self.open_btn.setEnabled(bool(self.mods_dir))

    # ---------------------------------------------------------------- 操作
    def toggle_selected(self) -> None:
        path = self._selected_path()
        if not path:
            return
        try:
            if path.lower().endswith(DISABLED_SUFFIX):
                target = path[:-len(DISABLED_SUFFIX)]
                os.replace(path, target)
                msg = f"已启用：{os.path.basename(target)}"
            else:
                target = path + DISABLED_SUFFIX
                os.replace(path, target)
                msg = f"已禁用：{os.path.basename(path)}"
        except OSError as exc:
            self.status_label.setText(f"改名失败：{exc}")
            return
        self.refresh()
        self.status_label.setText(msg)

    def delete_selected(self) -> None:
        path = self._selected_path()
        if not path:
            return
        name = os.path.basename(path)
        answer = QMessageBox.question(
            self, "删除模组", f"确定删除 {name} 吗？删了要重新下载。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        try:
            localfiles.delete_path(path, self.mods_dir)
        except Exception as exc:  # noqa: BLE001
            self.status_label.setText(f"删除失败：{type(exc).__name__}: {exc}")
            return
        self.refresh()
        self.status_label.setText(f"已删除：{name}")

    def open_folder(self) -> None:
        if not self.mods_dir:
            return
        try:
            os.makedirs(self.mods_dir, exist_ok=True)
            localfiles.open_folder(self.mods_dir)
        except Exception as exc:  # noqa: BLE001
            self.status_label.setText(f"打开失败：{type(exc).__name__}: {exc}")
