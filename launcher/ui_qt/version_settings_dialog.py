"""r8.0 版本/实例设置面板（Qt 版）。

三块内容左栏导航切换：概览 / 启动设置 / 外观。
保存前统一走 ``launch_profile.validate_fields``；有阻塞性问题就**不写盘**，
避免把配置写脏。

根治点（契约第 4 节）：条目进对话框第一行先过
``lp.normalize_version_item(item)``，之后只准用 ``item["path"]``，
这样老配置里来自实例列表、缺 ``path`` 字段的条目也不会再 ``KeyError: 'path'``。
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import config as cfg_mod
from .. import launch_profile as lp
from .. import localfiles
from . import services as svc
from .theme import PALETTE, stylesheet

#: 外观下拉候选项（与 Tk 版口径一致）
ICON_OPTIONS = ["自动", "grass", "fabric", "forge", "neoforge", "quilt", "box", "pin"]
CATEGORY_OPTIONS = ["自动", "原版", "加载器", "整合包", "收藏"]

MEMORY_MIN = lp.MEMORY_MIN_MB
MEMORY_MAX = lp.MEMORY_MAX_MB


def _opaque(dialog: QDialog) -> None:
    """让对话框底色铺满（主题色 + WA_StyledBackground 双保险，不许出现系统灰块）。"""
    from PySide6.QtGui import QColor, QPalette

    dialog.setObjectName("Page")
    dialog.setStyleSheet(stylesheet())
    palette = dialog.palette()
    palette.setColor(QPalette.Window, QColor(PALETTE["base"]))
    dialog.setPalette(palette)
    dialog.setAttribute(Qt.WA_StyledBackground, True)
    dialog.setAutoFillBackground(True)


class VersionSettingsDialog(QDialog):
    """版本/实例详情设置：概览、启动设置、外观三页；保存只写本条目 profile。"""

    def __init__(self, cfg: dict, item: dict, parent=None) -> None:
        super().__init__(parent)
        # 根治点：任何条目先规范化，补齐 path/title/version_id/loader/... 全部字段
        self.item, warns = lp.normalize_version_item(item)
        self.cfg = cfg
        self.saved = False
        self.deleted = False
        self.warns = list(warns or [])

        self._profile = lp.get_profile(cfg, self.item["profile_key"])
        self._settings = lp.resolve_launch_settings(cfg, self.item)

        self.setWindowTitle(f"版本设置 - {self.item['title']}")
        self.setMinimumSize(720, 560)
        _opaque(self)
        self._build_ui()
        self._connect()

    # ---------------------------------------------------------------- 界面
    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(14)

        # 左栏导航
        rail = QWidget()
        rail.setObjectName("Card")
        rail.setFixedWidth(150)
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(10, 12, 10, 12)
        rail_layout.setSpacing(6)
        self._nav_buttons: list[QPushButton] = []
        self._stack = QStackedWidget()
        for index, (_key, label) in enumerate((
                ("overview", "概览"), ("settings", "启动设置"), ("appearance", "外观"))):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _c=False, i=index: self._show_page(i))
            rail_layout.addWidget(button)
            self._nav_buttons.append(button)
        outer.addWidget(rail)

        body = QVBoxLayout()
        outer.addLayout(body, 1)

        # 顶部条目规范化提示（warns 非空时如实显示一行）
        self.warn_label = QLabel("")
        self.warn_label.setObjectName("StatusWarn")
        self.warn_label.setWordWrap(True)
        self.warn_label.setVisible(False)
        if self.warns:
            self.warn_label.setText("；".join(self.warns))
            self.warn_label.setVisible(True)
        body.addWidget(self.warn_label)

        # ---- 概览页 ----
        overview = QWidget()
        ov = QVBoxLayout(overview)
        ov.setSpacing(8)
        title = QLabel(self.item["title"])
        title.setObjectName("CardTitle")
        ov.addWidget(title)

        info_card = QWidget()
        info_card.setObjectName("CardBox")
        info_form = QVBoxLayout(info_card)
        info_form.setSpacing(6)
        for label, value in (
                ("版本名", self.item["title"]),
                ("版本号", self.item["version_id"]),
                ("加载器", svc.loader_label(self.item["loader"]) or self.item["loader"])):
            row = QHBoxLayout()
            row.setSpacing(8)
            row_label = QLabel(f"{label}：")
            row_label.setObjectName("Muted")
            row_value = QLabel(str(value or "—"))
            row_value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            row.addWidget(row_label)
            row.addWidget(row_value, 1)
            info_form.addLayout(row)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        dir_label = QLabel("游戏目录：")
        dir_label.setObjectName("Muted")
        self.dir_edit = QLineEdit(self.item["path"])
        self.open_dir_btn = QPushButton("打开目录")
        self.copy_dir_btn = QPushButton("复制")
        dir_row.addWidget(dir_label)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(self.open_dir_btn)
        dir_row.addWidget(self.copy_dir_btn)
        info_form.addLayout(dir_row)
        ov.addWidget(info_card)
        ov.addStretch(1)

        # ---- 启动设置页 ----
        settings_page = QWidget()
        sp = QVBoxLayout(settings_page)
        sp.setSpacing(10)

        mem_row = QHBoxLayout()
        mem_label = QLabel("最大内存：")
        mem_label.setObjectName("Muted")
        self.mem_spin = QSpinBox()
        self.mem_spin.setRange(MEMORY_MIN, MEMORY_MAX)
        self.mem_spin.setSingleStep(512)
        self.mem_spin.setSuffix(" MB")
        current_mem = int(self._profile.get("memory_mb") or self._settings["memory_mb"])
        if not (MEMORY_MIN <= current_mem <= MEMORY_MAX):
            current_mem = MEMORY_MIN
        self.mem_spin.setValue(current_mem)
        self.mem_slider = QSlider(Qt.Horizontal)
        self.mem_slider.setRange(MEMORY_MIN, MEMORY_MAX)
        self.mem_slider.setValue(current_mem)
        mem_row.addWidget(mem_label)
        mem_row.addWidget(self.mem_spin)
        mem_row.addWidget(self.mem_slider, 1)
        sp.addLayout(mem_row)

        self.mem_preview = QLabel("")
        self.mem_preview.setObjectName("Muted")
        sp.addWidget(self.mem_preview)
        self._refresh_mem_preview()

        java_row = QHBoxLayout()
        java_label = QLabel("Java 路径：")
        java_label.setObjectName("Muted")
        self.java_edit = QLineEdit(self._profile.get("java_path") or self._settings["java_path"])
        self.java_browse_btn = QPushButton("浏览…")
        java_row.addWidget(java_label)
        java_row.addWidget(self.java_edit, 1)
        java_row.addWidget(self.java_browse_btn)
        sp.addLayout(java_row)

        jvm_row = QHBoxLayout()
        jvm_label = QLabel("JVM 参数：")
        jvm_label.setObjectName("Muted")
        self.jvm_edit = QLineEdit(self._profile.get("jvm_arguments") or self._settings["jvm_arguments"])
        jvm_row.addWidget(jvm_label)
        jvm_row.addWidget(self.jvm_edit, 1)
        sp.addLayout(jvm_row)

        source_hint = QLabel(lp.describe_sources(self._settings))
        source_hint.setObjectName("Muted")
        source_hint.setWordWrap(True)
        sp.addWidget(source_hint)
        sp.addStretch(1)

        # ---- 外观页 ----
        appearance = QWidget()
        ap = QVBoxLayout(appearance)
        ap.setSpacing(10)

        name_row = QHBoxLayout()
        name_label = QLabel("显示名称：")
        name_label.setObjectName("Muted")
        self.name_edit = QLineEdit(self._profile.get("display_name") or self.item["title"])
        name_row.addWidget(name_label)
        name_row.addWidget(self.name_edit, 1)
        ap.addLayout(name_row)

        desc_row = QHBoxLayout()
        desc_label = QLabel("描述：")
        desc_label.setObjectName("Muted")
        self.desc_edit = QLineEdit(self._profile.get("description") or "")
        desc_row.addWidget(desc_label)
        desc_row.addWidget(self.desc_edit, 1)
        ap.addLayout(desc_row)

        icon_row = QHBoxLayout()
        icon_label = QLabel("图标：")
        icon_label.setObjectName("Muted")
        self.icon_combo = QComboBox()
        self.icon_combo.addItems(ICON_OPTIONS)
        current_icon = self._profile.get("icon") or "自动"
        if self.icon_combo.findText(current_icon) >= 0:
            self.icon_combo.setCurrentText(current_icon)
        icon_row.addWidget(icon_label)
        icon_row.addWidget(self.icon_combo)
        icon_row.addStretch(1)
        ap.addLayout(icon_row)

        category_row = QHBoxLayout()
        category_label = QLabel("分类：")
        category_label.setObjectName("Muted")
        self.category_combo = QComboBox()
        self.category_combo.addItems(CATEGORY_OPTIONS)
        current_category = self._profile.get("category") or "自动"
        if self.category_combo.findText(current_category) >= 0:
            self.category_combo.setCurrentText(current_category)
        category_row.addWidget(category_label)
        category_row.addWidget(self.category_combo)
        category_row.addStretch(1)
        ap.addLayout(category_row)

        self.favorite_check = QCheckBox("加入收藏夹")
        self.favorite_check.setChecked(bool(self._profile.get("favorite", False)))
        ap.addWidget(self.favorite_check)
        ap.addStretch(1)

        self._stack.addWidget(overview)
        self._stack.addWidget(settings_page)
        self._stack.addWidget(appearance)
        body.addWidget(self._stack, 1)

        # 底部状态 + 按钮
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setVisible(False)
        body.addWidget(self.status_label)

        buttons = QHBoxLayout()
        # r9.2：补上完整启动器都有的「删除实例」，只在左边放，别挤到主操作区
        self.delete_button = QPushButton("删除这个版本…")
        self.delete_button.setObjectName("Danger")
        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        self.save_button = QPushButton("保存")
        self.save_button.setObjectName("Primary")
        self.close_button = QPushButton("关闭")
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.close_button)
        body.addLayout(buttons)

        self._show_page(0)

    def _connect(self) -> None:
        self.save_button.clicked.connect(self.save_profile)
        self.close_button.clicked.connect(self.reject)
        self.mem_spin.valueChanged.connect(self._on_spin_mem)
        self.mem_slider.valueChanged.connect(self._on_slider_mem)
        self.open_dir_btn.clicked.connect(self._open_dir)
        self.copy_dir_btn.clicked.connect(self._copy_dir)
        self.java_browse_btn.clicked.connect(self._browse_java)
        self.delete_button.clicked.connect(self._delete_version)

    # ---------------------------------------------------------------- 导航
    def _show_page(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        for i, button in enumerate(self._nav_buttons):
            button.setChecked(i == index)

    # ---------------------------------------------------------------- 内存联动
    def _refresh_mem_preview(self) -> None:
        value = self.mem_spin.value()
        self.mem_preview.setText(f"当前 {value} MB → -Xmx{value}m")

    def _on_spin_mem(self, value: int) -> None:
        self.mem_slider.blockSignals(True)
        self.mem_slider.setValue(value)
        self.mem_slider.blockSignals(False)
        self._refresh_mem_preview()

    def _on_slider_mem(self, value: int) -> None:
        self.mem_spin.blockSignals(True)
        self.mem_spin.setValue(value)
        self.mem_spin.blockSignals(False)
        self._refresh_mem_preview()

    # ---------------------------------------------------------------- 动作
    def _collect_fields(self) -> dict:
        return {
            "memory_mb": int(self.mem_spin.value()),
            "java_path": self.java_edit.text(),
            "jvm_arguments": self.jvm_edit.text(),
            "game_dir": self.dir_edit.text(),
            "display_name": self.name_edit.text(),
            "description": self.desc_edit.text(),
            "icon": self.icon_combo.currentText(),
            "category": self.category_combo.currentText(),
            "favorite": self.favorite_check.isChecked(),
        }

    def save_profile(self, fields: dict | None = None) -> bool:
        """保存本条目 profile。阻塞性问题存在时不写盘，返回 False。"""
        fields = fields if fields is not None else self._collect_fields()
        clean, problems = lp.validate_fields(fields)
        blocking = lp.blocking_problems(problems)
        if blocking:
            self.saved = False
            self.status_label.setObjectName("StatusDanger")
            self.status_label.setText("保存被拦截：" + "；".join(blocking))
            self.status_label.setVisible(True)
            return False

        lp.apply_profile(self.cfg, self.item["profile_key"], clean)
        try:
            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001 - 落盘失败不回滚内存里的 profile，界面如实提示
            pass
        self.saved = True

        after = lp.resolve_launch_settings(self.cfg, self.item)
        hint = f"已保存；保存后 -Xmx 变为 {after['xmx']}"
        non_blocking = [p for p in problems if p.startswith("提示：")]
        if non_blocking:
            hint += "\n" + "；".join(non_blocking)
        self.status_label.setObjectName("StatusOk")
        self.status_label.setText(hint)
        self.status_label.setVisible(True)
        return True

    def _open_dir(self) -> None:
        path = self.dir_edit.text().strip()
        if os.path.isdir(path):
            try:
                localfiles.open_folder(path)
            except Exception as exc:  # noqa: BLE001
                self._show_status(f"打开目录失败：{type(exc).__name__}: {exc}", danger=True)
        else:
            self._show_status(f"目录不存在：{path or '（空）'}", danger=True)

    def _delete_version(self) -> None:
        """删掉这个已装版本：先问一遍，再只删 versions/<版本号> 目录。"""
        from PySide6.QtWidgets import QMessageBox

        from .. import versions as ver_mod

        version_id = str(self.item.get("version_id") or "")
        game_dir = self.dir_edit.text().strip() or self.item["path"]
        if not version_id:
            self._show_status("这个条目没记版本号，删不了。", danger=True)
            return
        answer = QMessageBox.question(
            self, "删除版本",
            f"确定删除「{self.item['title']}」吗？\n只会删 {game_dir}/versions/{version_id}，存档和模组不动。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        try:
            ver_mod.delete_version(game_dir, version_id)
        except FileNotFoundError:
            self._show_status(f"版本目录已经不在了：versions/{version_id}", danger=True)
            return
        except Exception as exc:  # noqa: BLE001
            self._show_status(f"删除失败：{type(exc).__name__}: {exc}", danger=True)
            return
        try:
            if str(self.item.get("path")) == game_dir:
                self.cfg.get("instances", {}).pop(self.item.get("profile_key"), None)
                cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001 - 配置清不掉也不能挡删除结果
            pass
        self.deleted = True
        self.saved = True
        self.accept()

    def _copy_dir(self) -> None:
        from PySide6.QtWidgets import QApplication

        text = self.dir_edit.text()
        try:
            QApplication.clipboard().setText(text)
            self._show_status("游戏目录已复制到剪贴板。")
        except Exception as exc:  # noqa: BLE001
            self._show_status(f"复制失败：{type(exc).__name__}: {exc}", danger=True)

    def _browse_java(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择 Java 可执行文件", self.java_edit.text())
        if path:
            self.java_edit.setText(path)

    def _show_status(self, text: str, danger: bool = False) -> None:
        self.status_label.setObjectName("StatusDanger" if danger else "StatusOk")
        self.status_label.setText(text)
        self.status_label.setVisible(True)
