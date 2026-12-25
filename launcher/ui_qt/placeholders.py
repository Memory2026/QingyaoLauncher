"""UI19 占位页：本阶段未迁移的页面（外观 / 设置 / 资源）。

不留空白：明确写清“正在迁移”和回退方式（``main.py --ui tk``）。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QWidget


class PlaceholderPage(QWidget):
    def __init__(self, title: str, detail: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        heading = QLabel(title)
        heading.setObjectName("HeroTitle")
        body = QLabel(detail)
        body.setObjectName("Muted")
        body.setWordWrap(True)
        tip = QLabel("旧界面仍完整可用：命令行运行 python main.py --ui tk 即可打开 Tk 版。")
        tip.setObjectName("Muted")
        tip.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(body)
        layout.addSpacing(6)
        layout.addWidget(tip)
        layout.addStretch(1)
        outer.addWidget(card)
        outer.addStretch(1)


def personalize_page() -> PlaceholderPage:
    return PlaceholderPage(
        "外观（本阶段未迁移）",
        "背景图、背景遮罩、背景音乐等外观项仍在旧 Tk 界面；Qt 版下一批接手同一份 config.json。",
    )


def settings_page() -> PlaceholderPage:
    return PlaceholderPage(
        "设置（本阶段未迁移）",
        "Java 路径、内存、JVM 参数、游戏目录、下载源等设置项仍在旧 Tk 界面；"
        "Qt 版暂时沿用 config.json 中的现有值，下一阶段补齐编辑入口。",
    )


def resources_page() -> PlaceholderPage:
    return PlaceholderPage(
        "资源中心（本阶段未迁移）",
        "模组 / 整合包 / 数据包 / 资源包 / 光影包 / 地图仍在旧 Tk 界面；"
        "这些分类在旧界面「游戏版本下载」页左侧资源分类里也能进入。",
    )
