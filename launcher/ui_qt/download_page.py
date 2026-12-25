"""UI23（r8.6）合并「下载」页：原版游戏 + 社区资源共用一个入口。

版式参考用户给的 PCL 截图（左侧一级分类、右侧分组），但**不照抄**：
* 左侧分类是本文档自己的六项（原版游戏 / Mod / 整合包 / 数据包 / 资源包 / 光影包），
  每一项右侧带真实条数徽标（原版=已载入版本数，资源=当前结果条数）；
* 原版游戏用横向分组 chips（正式/预览/远古/愚人节，带计数）代替竖排分组栏，
  右栏就多出一整列给表格；
* 顶部「最新版本」快捷卡：直接给最新正式版 + 发布时间 + 一键安装，
  不用先滚列表找；
* 记住上次停在哪个分类（写 cfg["ui"]["download_category"]），下次打开直接回来。

实现上不复制任何逻辑：内部就是 ``VersionsPage`` 与 ``ResourcesPage`` 两个既有页面，
这里只做「分类栏 + 分组 chips + 最新版本卡 + 状态行」的编排与显隐。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .. import i18n
from . import services as svc
from .resources_page import ResourcesPage
from .versions_page import VersionsPage

#: 一级分类：(键, 名称, 右侧说明)
CATEGORIES = (
    ("vanilla", "原版游戏", "官方清单 · 版本与加载器"),
    ("mods", "模组", "Modrinth · 模组"),
    ("modpacks", "整合包", "Modrinth · 整合包"),
    ("saves", "地图", "Modrinth · 世界存档"),
    ("datapacks", "数据包", "Modrinth · 数据包"),
    ("resourcepacks", "资源包", "Modrinth · 资源包"),
    ("shaderpacks", "光影包", "Modrinth · 光影"),
)

#: 原版游戏的分组 chips（与 versions_page.GROUP_LABELS 同序，键一致）
CHIP_GROUPS = (
    ("release", "正式版"),
    ("snapshot", "预览版"),
    ("old", "远古版"),
    ("april_fools", "愚人节版"),
)

DEFAULT_CATEGORY = "vanilla"


class DownloadPage(QWidget):
    """下载：左侧分类 + 右侧原版游戏 / 社区资源（共用一套加载态与安装流程）。"""

    log_message = Signal(str)
    #: 分类切换（原版游戏 / 模组 / 地图 / …），窗口据此刷新底部状态栏口径
    category_changed = Signal(str)

    def __init__(self, cfg: dict, runner, parent=None, diag=None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self.cfg = cfg
        self.runner = runner
        self.diag = diag
        self.category = DEFAULT_CATEGORY
        self._chips: dict[str, QPushButton] = {}
        self._build_ui()
        self._apply_category(self._remembered_category(), remember=False)

    # ---------------------------------------------------------------- 翻译
    def retranslate(self) -> None:
        """r9.3：左栏分类与标题按语言重刷（QListWidgetItem 不在 apply_tree 覆盖范围内）。"""
        try:
            self.rail_title.setText(i18n.tr("游戏版本"))
            for key, item in self._category_items.items():
                item.setText(i18n.tr(self._category_labels.get(key, item.text())))
            for i in range(self.category_list.count()):
                it = self.category_list.item(i)
                if it is not None and it.data(Qt.UserRole) == "__sep__":
                    it.setText(i18n.tr("── 社区资源 ──"))
        except Exception:  # noqa: BLE001 - 翻译失败不影响分类功能
            pass

    # ---------------------------------------------------------------- 构建
    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(14)

        rail = QFrame()
        rail.setObjectName("Card")
        rail.setFixedWidth(196)
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(10, 12, 10, 12)
        rail_title = QLabel("游戏版本")
        self.rail_title = rail_title
        rail_title.setObjectName("CardTitle")
        rail_layout.addWidget(rail_title)
        self.category_list = QListWidget()
        self.category_list.setObjectName("GroupList")
        self._category_items: dict[str, QListWidgetItem] = {}
        self._category_labels: dict[str, str] = {}
        for key, label, _hint in CATEGORIES:
            if key == "mods":
                # 原版游戏 = 官方版本；下面这些是社区资源。分隔做成「标题行 + 上边距」，
                # 一眼能看出是分组分界，不再是一行跟选项长得一样的灰字。
                sep = QListWidgetItem("── 社区资源 ──")
                sep.setFlags(Qt.NoItemFlags)  # 不可选中、不可点，纯分组标题
                sep.setData(Qt.UserRole, "__sep__")
                sep.setSizeHint(__import__("PySide6.QtCore", fromlist=["QSize"]).QSize(0, 34))
                self.category_list.addItem(sep)
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, key)
            self._category_items[key] = item
            self._category_labels[key] = label
            self.category_list.addItem(item)
        self.category_list.currentRowChanged.connect(self._on_category_row_changed)
        rail_layout.addWidget(self.category_list, 1)

        outer.addWidget(rail)

        right = QVBoxLayout()
        right.setSpacing(10)

        head = QHBoxLayout()
        self.title_label = QLabel("原版游戏")
        self._category_labels = {}
        self.title_label.setObjectName("CardTitle")
        head.addWidget(self.title_label)
        self.sub_label = QLabel("")
        self.sub_label.setObjectName("Muted")
        head.addWidget(self.sub_label, 1)
        right.addLayout(head)

        # 分组改用版本页顶部可折叠的分组条（默认全部收起），这里不再单列 chips
        self.chip_row = QWidget()
        self.chip_row.setVisible(False)

        # 最新版本快捷卡（只有原版游戏显示）
        self.latest_card = QFrame()
        self.latest_card.setObjectName("Card")
        latest_layout = QHBoxLayout(self.latest_card)
        latest_layout.setContentsMargins(14, 10, 14, 10)
        latest_layout.setSpacing(10)
        badge = QLabel("最新版本")
        badge.setObjectName("CardTitle")
        latest_layout.addWidget(badge)
        self.latest_label = QLabel("正在读取清单…")
        self.latest_label.setObjectName("Muted")
        latest_layout.addWidget(self.latest_label, 1)
        self.latest_btn = QPushButton("安装")
        self.latest_btn.setObjectName("Ghost")
        self.latest_btn.setEnabled(False)
        self.latest_btn.clicked.connect(self._install_latest)
        latest_layout.addWidget(self.latest_btn)
        right.addWidget(self.latest_card)

        self.versions_page = VersionsPage(self.cfg, self.runner, diag=self.diag)
        self.versions_page.set_rail_visible(False)
        self.versions_page.groups_changed.connect(self._sync_groups)
        self.resources_page = ResourcesPage(self.cfg, self.runner, diag=self.diag)
        self.resources_page.set_rail_visible(False)
        self.resources_page.log_message.connect(self.log_message)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.versions_page)   # index 0
        self.stack.addWidget(self.resources_page)  # index 1
        right.addWidget(self.stack, 1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("Muted")
        right.addWidget(self.status_label)
        outer.addLayout(right, 1)
        self._sync_groups()

    # ---------------------------------------------------------------- 分类
    def _remembered_category(self) -> str:
        try:
            value = str(((self.cfg.get("ui") or {}).get("download_category")) or "")
        except Exception:  # noqa: BLE001
            value = ""
        return value if value in dict.fromkeys(k for k, _l, _h in CATEGORIES) else DEFAULT_CATEGORY

    def _remember_category(self) -> None:
        try:
            self.cfg.setdefault("ui", {})["download_category"] = self.category
            from .. import config as cfg_mod

            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001
            pass

    def _on_category_row_changed(self, row: int) -> None:
        item = self.category_list.item(row)
        if item is None:
            return
        self._apply_category(str(item.data(Qt.UserRole) or DEFAULT_CATEGORY))

    def _apply_category(self, key: str, remember: bool = True) -> None:
        key = key if key in self._category_items else DEFAULT_CATEGORY
        self.category = key
        label = dict((k, l) for k, l, _h in CATEGORIES).get(key, key)
        hint = dict((k, h) for k, _h2, h in CATEGORIES).get(key, "")
        self.title_label.setText(label)
        self.sub_label.setText(hint)
        item = self._category_items.get(key)
        if item is not None and self.category_list.currentItem() is not item:
            self.category_list.blockSignals(True)
            self.category_list.setCurrentItem(item)
            self.category_list.blockSignals(False)
        vanilla = key == "vanilla"
        self.chip_row.setVisible(False)
        self.latest_card.setVisible(vanilla)
        self.stack.setCurrentWidget(self.versions_page if vanilla else self.resources_page)
        if vanilla:
            self._sync_groups()
        else:
            self.resources_page.select_category(key)
            self._sync_groups()  # 顺手把底部状态行切到资源口径，避免残留「已载入 N 个版本」
        self.category_changed.emit(key)
        if remember:
            self._remember_category()

    # ---------------------------------------------------------------- 分组 chips
    def _on_chip_clicked(self, key: str) -> None:
        self.versions_page.select_group(key)
        self._sync_groups()

    def _sync_groups(self) -> None:
        """把分组计数 / 选中态 / 最新版本卡同步到 chips 上。"""
        if not hasattr(self, "versions_page"):
            return
        pass  # 计数与选中态由版本页的折叠分组条自己维护
        latest = self.versions_page.latest_release()
        if latest:
            version_id = str(latest.get("id") or "")
            released = str(latest.get("releaseTime") or latest.get("release_time") or "")[:10]
            self.latest_label.setText(f"{version_id} · {released}" if released else version_id)
            self.latest_btn.setEnabled(bool(version_id))
            self._latest_version = version_id
        else:
            self.latest_label.setText("清单还没载入（点下面「刷新版本清单」）")
            self.latest_btn.setEnabled(False)
            self._latest_version = ""
        # 版本条数由版本页自己的「已载入 N 个版本（来源：…）」提示报，这里不再重复一遍
        self.status_label.setText("")

    def _install_latest(self) -> None:
        version_id = getattr(self, "_latest_version", "")
        if version_id:
            self.versions_page.install_version(version_id)

    # ---------------------------------------------------------------- 对外
    def show_category(self, key: str) -> None:
        self._apply_category(key)

    def refresh(self) -> None:
        """切回本页：只对齐状态，不重建控件、不重发请求。"""
        if self.category == "vanilla":
            self.versions_page.refresh()
            self._sync_groups()
        else:
            self.resources_page.refresh()
