"""UI19 游戏版本下载页：官方清单 + 四类分组（可折叠）+ 加载器弹窗 + 安装进度区。

清单与安装全部走线程池；UI 只消费信号。分组键复用 ``versions.version_group_key``，
保证与旧 Tk 界面同一套判定（正式/预览/远古/愚人节）。

r8.0 增量（本文件是唯一允许改动的页面文件）：
* 左栏分组可折叠/展开，折叠后该组不进表格行；计数始终保留在分组标题上；
* 表格最前加一列 16–20px 类型图标，素材来自 ``version_icons``（官方方块贴图，
  缺失画灰阶方块占位并标注「图标未缓存」）；
* 页面内「当前安装」进度区：版本名 + QProgressBar + 阶段文本 + 取消/收起，
  由主控转发的 ``on_install_started / on_install_progress / on_install_finished`` 驱动。
"""
from __future__ import annotations

import sys

#: 目录输入框的示例路径（按平台给出真实可用的样子）
DIR_PLACEHOLDER = "/Users/你的用户名/Qingyao/游戏版本" if sys.platform == "darwin" else "D:\\Qingyao\\游戏版本"

from PySide6.QtCore import QModelIndex, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QHeaderView,
    QFileDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QProgressBar, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from .. import config as cfg_mod
from .. import installer, versions as ver_mod
from . import images, scroll, version_icons
from .workers import TaskRunner

#: 类型列中文名（键 = 清单里的 ``type`` 原值）
TYPE_LABELS = {
    "release": "正式版",
    "snapshot": "预览版",
    "old_beta": "远古版",
    "old_alpha": "远古版",
    "april_fools": "愚人节版",
}

GROUP_LABELS = (
    ("release", "正式版"),
    ("snapshot", "预览版"),
    ("old", "远古版"),
    ("april_fools", "愚人节版"),
    ("other", "其他"),
)
LOADERS = (("", "原版"), ("fabric", "Fabric"), ("forge", "Forge"),
           ("neoforge", "NeoForge"), ("quilt", "Quilt"))
SEP = "\\"  # Windows 路径分隔符（预览文案用）

ICON_SIZE = 18  # 类型图标列小图标（16–20px 区间）
BUTTON_COLUMN = 4  # 「安装」按钮所在列（前置图标列后右移一列）


class LoaderPickerDialog(QDialog):
    """加载器选择：五项图标 key 互不相同（原版走官方贴图，其余走品牌缓存）。"""

    def __init__(self, game_dir: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("选择模组加载器")
        self.setMinimumWidth(460)
        self.game_dir = game_dir
        self.selected = ""
        layout = QVBoxLayout(self)
        hint = QLabel("原版使用官方方块贴图；Fabric / Forge / NeoForge / Quilt 使用运行时缓存的品牌图标。")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        row = QHBoxLayout()
        self.icon_keys: list[str] = []
        self.buttons: dict[str, QPushButton] = {}
        for loader_id, label in LOADERS:
            button = QPushButton(label)
            button.setCheckable(True)
            button.setIconSize(QSize(40, 40))
            button.setIcon(images.loader_qicon(loader_id or "vanilla", 40, game_dir))
            key = loader_id or "vanilla"
            self.icon_keys.append(key)
            self.buttons[loader_id] = button
            button.clicked.connect(lambda _c=False, lid=loader_id: self._choose(lid))
            row.addWidget(button)
        self.buttons[""].setChecked(True)
        layout.addLayout(row)

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)

    def _choose(self, loader_id: str) -> None:
        self.selected = loader_id
        for key, button in self.buttons.items():
            button.setChecked(key == loader_id)


class InstallOptionsDialog(QDialog):
    """r8.9：点「安装」直接出这个框 —— 先选加载器，再确认装到哪个目录。

    加载器默认「原版」（官方 vanillar 安装），目录默认取默认安装目录 / 当前实例目录，
    可以直接改、可以点浏览选，也可以一键恢复默认。确定后主控才真正开始下载。
    """

    def __init__(self, version_id: str, loader_id: str = "", game_dir: str = "",
                 default_dir: str = "", parent=None, runner=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"安装 {version_id}")
        self.setMinimumWidth(560)
        self.version_id = str(version_id)
        self.default_dir = str(default_dir or game_dir or "")
        # r9.0：打开时不预选任何加载器 —— 必须自己点一个（含「原版」），「开始安装」才解锁。
        # None = 还没选；"" = 选中「原版」（空串就是原版的键），两者必须区分开
        self.loader_id: str | None = None
        self.runner = runner
        self.game_dir = str(game_dir or default_dir or "")
        self._icon_dir = str(game_dir or default_dir or "")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        title = QLabel(f"安装 {self.version_id}")
        title.setObjectName("CardTitle")
        layout.addWidget(title)

        step1 = QLabel("1 · 先点一个加载器（新手点「原版」就是官方原版游戏）")
        step1.setObjectName("Muted")
        layout.addWidget(step1)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.loader_buttons: dict[str, QPushButton] = {}
        hints = {"": "官方版本文件", "fabric": "Fabric 模组", "forge": "Forge 模组",
                 "neoforge": "NeoForge 模组", "quilt": "Quilt 模组"}
        for lid, label in LOADERS:
            button = QPushButton(f" {label}")
            button.setCheckable(True)
            button.setIconSize(QSize(28, 28))
            button.setIcon(images.loader_qicon(lid or "vanilla", 28, self._icon_dir))
            button.setToolTip(f"{label} · {hints.get(lid, '')}")
            button.clicked.connect(lambda _c=False, x=lid: self._pick_loader(x))
            self.loader_buttons[lid] = button
            row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        self._pick_loader(loader_id if str(loader_id or "") else None)

        step2 = QLabel("2 · 选安装目录（默认目录已填好，可直接改）")
        step2.setObjectName("Muted")
        layout.addWidget(step2)

        dir_row = QHBoxLayout()
        self.dir_edit = QLineEdit(str(game_dir or self.default_dir))
        self.dir_edit.setPlaceholderText(DIR_PLACEHOLDER)
        self.dir_edit.textChanged.connect(self._refresh_preview)
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse)
        restore = QPushButton("恢复默认")
        restore.setObjectName("Ghost")
        restore.setEnabled(bool(self.default_dir))
        restore.clicked.connect(lambda: self.dir_edit.setText(self.default_dir))
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(browse)
        dir_row.addWidget(restore)
        layout.addLayout(dir_row)

        self.preview_label = QLabel("")
        self.preview_label.setObjectName("Muted")
        self.preview_label.setWordWrap(True)
        layout.addWidget(self.preview_label)
        self._refresh_preview()

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, parent=self)
        self.ok_button = box.button(QDialogButtonBox.Ok)
        self.ok_button.setText("开始安装")
        box.button(QDialogButtonBox.Cancel).setText("取消")
        box.accepted.connect(self._on_accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)
        self._refresh_ok_state()
        self._prefetch_icons()

    # ---------------------------------------------------------------- 图标
    def _prefetch_icons(self) -> None:
        """后台补齐真图标（原版官方方块贴图 / 各加载器品牌图），拿到就换上去。"""
        if self.runner is None:
            return

        def work(progress):
            from .. import loader_icons

            got: list[str] = []
            for lid, _label in LOADERS:
                try:
                    if lid:
                        loader_icons.ensure_loader_icon(lid)
                    else:
                        loader_icons.ensure_vanilla_icon()
                    got.append(lid)
                except Exception:  # noqa: BLE001 - 图标失败不影响安装
                    continue
            return got

        def done(_got) -> None:
            images.icon_cache_clear()
            for lid, button in self.loader_buttons.items():
                button.setIcon(images.loader_qicon(lid or "vanilla", 28, self._icon_dir))

        try:
            self.runner.submit(work, on_done=done, label="loader-icons")
        except Exception:  # noqa: BLE001
            pass

    def _refresh_ok_state(self) -> None:
        has = self.loader_id is not None and self.loader_id in self.loader_buttons
        if hasattr(self, "ok_button"):
            self.ok_button.setEnabled(has)
            self.ok_button.setToolTip("" if has else "先点一个加载器")

    # ---------------------------------------------------------------- 内部
    def _pick_loader(self, loader_id) -> None:
        """选择加载器；传 None 表示「还没选」，此时开始安装不可点。"""
        self.loader_id = None if loader_id is None else str(loader_id)
        for lid, button in self.loader_buttons.items():
            button.setChecked(self.loader_id is not None and lid == self.loader_id)
        self._refresh_ok_state()
        if hasattr(self, "preview_label"):
            self._refresh_preview()

    def _browse(self) -> None:
        picked = QFileDialog.getExistingDirectory(self, "选择安装目录",
                                                 self.dir_edit.text().strip() or self.default_dir)
        if picked:
            self.dir_edit.setText(picked)

    def _refresh_preview(self) -> None:
        folder = self.dir_edit.text().strip()
        chosen = self.loader_id or ""
        loader_label = dict(LOADERS).get(chosen, chosen or "原版")
        folder = folder.rstrip("\\/")
        tail = "versions" + SEP + self.version_id + (f"（{loader_label}）" if chosen else "")
        if folder:
            self.preview_label.setText(f"将装到：{folder}{SEP}{tail}")
        else:
            self.preview_label.setText("还没填安装目录。")
        if self.default_dir and folder and folder != self.default_dir:
            self.preview_label.setText(
                self.preview_label.text() + f"　·　默认目录是 {self.default_dir}")

    def _on_accept(self) -> None:
        if self.loader_id is None or self.loader_id not in self.loader_buttons:
            QMessageBox.information(self, "还没选加载器", "先点一个加载器（新手选「原版」就是官方原版游戏）。")
            return
        folder = self.dir_edit.text().strip()
        if not folder:
            QMessageBox.information(self, "缺安装目录", "请先填写或选择一个安装目录。")
            return
        self.game_dir = folder
        self.accept()


class VersionRowModel(scroll.VersionTableModel):
    """版本模型：前置类型图标列，行数据兼容旧 3 元组 (id, type, released)。

    继承 ``scroll.VersionTableModel`` 以保持既有 isinstance 断言；分组键在
    ``set_rows`` 时算好并随缓存走，绘制图标时不重新解码文件（version_icons 常驻缓存）。
    """

    HEADERS = ("", "版本", "类型", "发布时间", "操作")

    def __init__(self, parent=None, game_dir_provider=None) -> None:
        super().__init__(parent)
        self._kinds: list[str] = []
        self._game_dir_provider = game_dir_provider or (lambda: "")

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.HEADERS)

    def set_rows(self, rows: list) -> None:
        self.beginResetModel()
        self._rows = []
        self._kinds = []
        for row in rows:
            if len(row) == 3:
                version_id, vtype, released = row
                kind = ver_mod.version_group_key({"type": vtype, "id": version_id})
            else:
                version_id, kind, vtype, released = row
            self._rows.append((str(version_id), str(vtype), str(released)))
            self._kinds.append(kind)
        self.endResetModel()

    def data(self, index, role=Qt.DisplayRole):  # noqa: N802
        if not index.isValid() or index.row() >= len(self._rows):
            return None
        col = index.column()
        version_id, vtype, released = self._rows[index.row()]
        if role == Qt.DecorationRole and col == 0:
            pixmap, _tip = version_icons.version_icon_pixmap(
                self._kinds[index.row()], ICON_SIZE, self._game_dir_provider())
            return pixmap
        if role == Qt.ToolTipRole and col == 0:
            return version_icons.version_icon_tooltip(self._kinds[index.row()],
                                                      self._game_dir_provider())
        if role == Qt.DisplayRole:
            if col == 1:
                return version_id
            if col == 2:
                return TYPE_LABELS.get(str(vtype).lower(), vtype)
            if col == 3:
                return released
            return None
        if role == Qt.UserRole:  # 给 delegate 取版本 id 用
            return version_id
        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignVCenter | Qt.AlignLeft)
        return None


class InstallButtonDelegate(scroll.InstallButtonDelegate):
    """「安装」列按钮 delegate：按钮列随图标前置右移到第 4 列。"""

    def __init__(self, view=None, parent=None) -> None:
        super().__init__(view, parent)

    def editorEvent(self, event, model, option, index):  # noqa: N802
        from PySide6.QtCore import QEvent

        if index.column() != BUTTON_COLUMN:
            return False
        rect = self._button_rect(option)
        if event.type() == QEvent.MouseMove:
            self._hover_row = index.row() if rect.contains(event.position().toPoint()) else -1
            return False
        if event.type() == QEvent.MouseButtonRelease and rect.contains(event.position().toPoint()):
            version_id = str(model.data(index, Qt.UserRole) or "")
            self._hover_row = -1
            if version_id:
                self.clicked.emit(version_id)
            return True
        return False


#: mclib 的 setStatus 文案 → 中文阶段（认不出就原样显示）
_STAGE_WORDS = (
    ("download", "下载文件"),
    ("extract", "解压"),
    ("install", "写入安装"),
    ("check", "校验文件"),
    ("fetch", "获取清单"),
    ("load", "读取清单"),
    ("java", "检查 Java"),
)


def _stage_label(text: str) -> str:
    """把回调文案收敛成一个能看懂的中文阶段；带文件名的直接保留文件名。"""
    text = str(text or "").strip()
    if not text:
        return "进行中"
    if text.startswith("正在下载"):
        return "下载文件 · " + text[len("正在下载"):].strip()
    low = text.lower()
    for key, label in _STAGE_WORDS:
        if key in low:
            return label
    return text[:60]


class VersionsPage(QWidget):
    """左分组（可折叠）+ 右版本表 + 安装进度区。"""

    install_requested = Signal(str, str)  # 版本 id, 加载器 id
    install_cancel_requested = Signal(str)  # 版本 id（主控接线后真正中止下载）
    #: r8.6：合并「下载」页后，外层分类栏要跟着刷分组计数 / 最新版本卡
    groups_changed = Signal()

    def __init__(self, cfg: dict, runner: TaskRunner, parent=None, diag=None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self.cfg = cfg
        self.runner = runner
        self.diag = diag
        self.versions: list[dict] = []
        self.current_group = "release"
        #: 当前展开的分组键；空字符串 = 全部收起（r8.7：默认收起，点分组条才展开）
        self._expanded = ""
        self._counts: dict[str, int] = {}
        self._collapsed: set[str] = set()
        self._active_task: dict | None = None
        #: r8.1：当前模型里的行签名（相同就跳过 set_rows，切页不再重置模型 → 不闪、不跳回顶部）
        self._rows_signature: tuple = ()
        self._rows_signature_group = ""
        #: r8.1：是否正在后台拉清单（防重复请求）
        self._loading = False
        self._build_ui()
        cached = ver_mod.load_version_cache("official")
        if cached and cached.get("versions"):
            self.set_versions(cached["versions"], source_label="本地缓存")
        else:
            # 本地没缓存：先挂「正在加载」占位，全量就绪后一次性放出（不先显示空表格再回填）
            self._show_loading("正在加载版本清单…")

    def _game_dir(self) -> str:
        try:
            return cfg_mod.get_active_instance(self.cfg).get("game_dir", "") or ""
        except Exception:  # noqa: BLE001
            return ""

    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(14)

        rail = QFrame()
        rail.setObjectName("Card")
        rail.setFixedWidth(190)
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(10, 12, 10, 12)
        title = QLabel("版本分组")
        title.setObjectName("CardTitle")
        rail_layout.addWidget(title)
        self.group_list = QListWidget()
        self.group_list.setObjectName("GroupList")
        self.group_items: dict[str, QListWidgetItem] = {}
        for key, label in GROUP_LABELS:
            item = QListWidgetItem(label)
            self.group_items[key] = item
            self.group_list.addItem(item)
        # 分组标题一开始就带 ▾ 和计数（0），别在加载态里露一排没内容的裸文字
        for key, label in GROUP_LABELS:
            self._refresh_group_item(key, label)
        self.group_list.setCurrentRow(0)
        self.group_list.currentRowChanged.connect(self._on_group_changed)
        self.group_list.itemClicked.connect(self._on_group_item_clicked)
        rail_layout.addWidget(self.group_list, 1)
        self.rail = rail
        outer.addWidget(rail)

        right = QVBoxLayout()
        right.setSpacing(10)
        toolbar = QHBoxLayout()
        self.source_combo = QComboBox()
        self.source_combo.addItem("官方源", "official")
        self.source_combo.addItem("BMCLAPI 镜像", "bmclapi")
        self.refresh_btn = QPushButton("刷新版本清单")
        self.refresh_btn.clicked.connect(lambda: self.load_versions(force=True))
        # r9.3：顶栏的「选择加载器 / 加载器：原版」整排去掉 —— 加载器从 r8.9 起
        # 只在点「安装」后的弹框里选，这里再放一份只会让人以为整页被锁成原版。
        # 属性保留为空引用，避免外部旧代码 hasattr 判断炸掉。
        self.loader_btn = None
        self.loader_label = None
        toolbar.addWidget(self.source_combo)
        toolbar.addWidget(self.refresh_btn)
        toolbar.addStretch(1)
        self.source_hint = QLabel("")
        self.source_hint.setObjectName("Muted")
        toolbar.addWidget(self.source_hint)
        right.addLayout(toolbar)

        # r8.7：分组折叠条（默认全部收起）。每条 = 一个分组名 + 条数，点开才铺版本表。
        self.section_bar = QWidget()
        section_layout = QHBoxLayout(self.section_bar)
        section_layout.setContentsMargins(0, 2, 0, 2)
        section_layout.setSpacing(8)
        self.section_buttons: dict[str, QPushButton] = {}
        for key, label in GROUP_LABELS:
            button = QPushButton(f"▸ {label}（0）")
            button.setObjectName("GroupSection")
            button.setCheckable(True)
            button.clicked.connect(lambda _c=False, k=key: self.toggle_group(k))
            self.section_buttons[key] = button
            section_layout.addWidget(button)
        section_layout.addStretch(1)
        right.addWidget(self.section_bar)

        # UI19.3：QTableView+model+delegate（虚拟化，只画可见行）；r8.0 前置类型图标列
        self.table = scroll.CoalescedTableView()
        self.model = VersionRowModel(self, game_dir_provider=self._game_dir)
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.resizeSection(0, 38)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        header.resizeSection(2, 96)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        header.resizeSection(3, 150)
        header.setSectionResizeMode(4, QHeaderView.Fixed)
        header.resizeSection(4, 92)
        self.install_delegate = InstallButtonDelegate(self.table, self)
        self.install_delegate.clicked.connect(self.install_version)
        self.table.setItemDelegateForColumn(BUTTON_COLUMN, self.install_delegate)
        self.table.apply_scroll_hygiene()
        self.table.scroll_log = self._log_scroll

        # r8.1：列表区做成「加载态 / 列表」二选一。用户在加载期间只看到明确的
        # 「正在加载版本清单…」，等整份清单和行数据全部就位，再一次性切到表格，
        # 从根上消掉「先出内容又消失」「滚到一半空白」的观感。
        self.loading_panel = QFrame()
        self.loading_panel.setObjectName("Card")
        loading_layout = QVBoxLayout(self.loading_panel)
        loading_layout.setContentsMargins(28, 28, 28, 28)
        loading_layout.setSpacing(10)
        self.loading_label = QLabel("正在加载版本清单…")
        self.loading_label.setObjectName("CardTitle")
        self.loading_bar = QProgressBar()
        self.loading_bar.setRange(0, 0)  # 忙碌态：不伪造进度百分比
        self.loading_bar.setTextVisible(False)
        self.loading_hint = QLabel("整份清单就绪后一次性显示；滚动只移动视口，不再边滚边加载。")
        self.loading_hint.setObjectName("Muted")
        self.loading_hint.setWordWrap(True)
        loading_layout.addStretch(1)
        loading_layout.addWidget(self.loading_label)
        loading_layout.addWidget(self.loading_bar)
        loading_layout.addWidget(self.loading_hint)
        loading_layout.addStretch(1)

        # r8.7：分组收起的占位区（不放表，避免「收起」还露出半截列表）
        self.collapsed_panel = QFrame()
        self.collapsed_panel.setObjectName("Card")
        collapsed_layout = QVBoxLayout(self.collapsed_panel)
        collapsed_layout.setContentsMargins(28, 28, 28, 28)
        collapsed_layout.setSpacing(8)
        collapsed_layout.addStretch(1)
        collapsed_title = QLabel("版本列表已收起")
        collapsed_title.setObjectName("CardTitle")
        self.collapsed_hint = QLabel("点上面的「正式版 / 预览版 / 远古版 / 愚人节版」展开该分组，再点一行安装。")
        self.collapsed_hint.setObjectName("Muted")
        self.collapsed_hint.setWordWrap(True)
        collapsed_layout.addWidget(collapsed_title)
        collapsed_layout.addWidget(self.collapsed_hint)
        collapsed_layout.addStretch(1)

        self.view_stack = QStackedWidget()
        self.view_stack.addWidget(self.loading_panel)   # index 0
        self.view_stack.addWidget(self.table)           # index 1
        self.view_stack.addWidget(self.collapsed_panel)  # index 2
        right.addWidget(self.view_stack, 1)

        # r8.0：当前安装进度区（常驻，无任务时显示「暂无安装任务」）
        self.progress_card = QFrame()
        self.progress_card.setObjectName("Card")
        progress_layout = QVBoxLayout(self.progress_card)
        head = QHBoxLayout()
        self.progress_title = QLabel("当前安装")
        self.progress_title.setObjectName("CardTitle")
        head.addWidget(self.progress_title)
        head.addStretch(1)
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setObjectName("Ghost")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_install)
        self.collapse_btn = QPushButton("收起")
        self.collapse_btn.setObjectName("Ghost")
        self.collapse_btn.setCheckable(True)
        self.collapse_btn.toggled.connect(self._toggle_progress_body)
        head.addWidget(self.cancel_btn)
        head.addWidget(self.collapse_btn)
        progress_layout.addLayout(head)
        self.progress_body = QWidget()
        body_layout = QVBoxLayout(self.progress_body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        self.progress_version = QLabel("暂无安装任务")
        self.progress_version.setObjectName("StatusText")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        # r9.3：阶段单独一行（下载客户端 / 资源文件 / 加载器 …），百分比留在条上
        self.progress_stage = QLabel("阶段：空闲")
        self.progress_stage.setObjectName("StatusText")
        self.progress_stage.setWordWrap(True)
        self.progress_text = QLabel("")
        self.progress_text.setObjectName("Muted")
        self.progress_text.setWordWrap(True)
        body_layout.addWidget(self.progress_version)
        body_layout.addWidget(self.progress_stage)
        body_layout.addWidget(self.progress_bar)
        body_layout.addWidget(self.progress_text)
        progress_layout.addWidget(self.progress_body)
        # r8.8：小窗口下这张卡会把版本列表挤成两行，这里给它封顶高度，
        # 长错误信息只占两行、完整内容放进 tooltip，列表永远优先
        self.progress_bar.setFixedHeight(14)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("%p%")
        self.progress_text.setMaximumHeight(36)
        self.progress_card.setMaximumHeight(148)
        self.progress_card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        right.addWidget(self.progress_card)

        self.hint = QLabel("清单为空时点击「刷新版本清单」；安装走后台线程，可继续切页。")
        self.hint.setObjectName("Muted")
        right.addWidget(self.hint)
        outer.addLayout(right, 1)

    # ---------------- 合并「下载」页用的外接口 ----------------
    def set_rail_visible(self, visible: bool) -> None:
        """合并页里隐藏本页自带的「版本分组」竖栏（分组改用横向 chips 展示）。"""
        self.rail.setVisible(bool(visible))

    def select_group(self, key: str) -> None:
        """按分组键切换（chips 点击 → 走和其它入口同一条 currentRowChanged 逻辑）。"""
        keys = [k for k, _label in GROUP_LABELS]
        if key not in keys:
            return
        row = keys.index(key)
        if key in self._collapsed:
            self._collapsed.discard(key)
            self._refresh_group_item(key, dict(GROUP_LABELS).get(key, key))
        self.group_list.setCurrentRow(row)
        self.current_group = key
        self.render_current_group()

    # ---------------- r8.7 分组折叠 ----------------
    def toggle_group(self, key: str) -> None:
        """点分组条：同一条再点 = 收起；点别的 = 收起旧的、展开新的（只展开一个）。"""
        if key not in dict(GROUP_LABELS):
            return
        if self._expanded == key:
            self._expanded = ""
            self._refresh_sections()
            self.view_stack.setCurrentWidget(self.collapsed_panel)
            return
        self._expanded = key
        self.select_group(key)
        self._refresh_sections()
        if self.versions:
            self.view_stack.setCurrentWidget(self.table)

    def collapse_all(self) -> None:
        self._expanded = ""
        self._refresh_sections()
        if self.versions:
            self.view_stack.setCurrentWidget(self.collapsed_panel)

    def _refresh_sections(self) -> None:
        for key, label in GROUP_LABELS:
            button = self.section_buttons.get(key)
            if button is None:
                continue
            count = int(self._counts.get(key, 0) or 0)
            mark = "▾" if self._expanded == key else "▸"
            button.setText(f"{mark} {label}（{count}）")
            button.setChecked(self._expanded == key)
            button.setVisible(not (key == "other" and count == 0))

    def group_count(self, key: str) -> int:
        return int(self._counts.get(key, 0) or 0)

    def latest_release(self) -> dict:
        """最新正式版（清单里 release 分组、发布时间最新的一条）。"""
        best = {}
        for item in self.versions:
            if str(item.get("type") or "") != "release":
                continue
            stamp = str(item.get("releaseTime") or item.get("release_time") or "")
            if not best or stamp > str(best.get("releaseTime") or best.get("release_time") or ""):
                best = item
        return best

    # ---------------- 数据 ----------------
    def _show_loading(self, text: str = "正在加载版本清单…") -> None:
        """切到加载态（列表区只显示这一块，不露出半成品表格）。"""
        self.loading_label.setText(text)
        self.loading_hint.setText("整份清单就绪后一次性显示；滚动只移动视口，不再边滚边加载。")
        self.view_stack.setCurrentWidget(self.loading_panel)

    def _show_table(self) -> None:
        """整份数据已就位：有展开的分组就切回表格，否则停在「已收起」页。"""
        if self._expanded:
            self.view_stack.setCurrentWidget(self.table)
        else:
            self.view_stack.setCurrentWidget(self.collapsed_panel)

    def ensure_loaded(self) -> None:
        """r9.3：进页面若没有清单就自己拉一次，不让用户先看到一排 0。"""
        if self.versions or self._loading:
            return
        self.load_versions(force=False)

    @staticmethod
    def _fail_reason(error: str) -> str:
        """把底层报错翻成人话：网络 / 镜像 / 解析三类分开。"""
        text = str(error or "")
        low = text.lower()
        if any(k in low for k in ("timed out", "timeout", "urlopen", "connection",
                                  "network", "getaddrinfo", "ssl", "608", "10054")):
            return f"网络连不上（{text.splitlines()[0][:80]}）→ 检查网络/代理，或把来源换成 BMCLAPI 镜像"
        if "json" in low or "decode" in low:
            return f"返回的不是有效清单（{text.splitlines()[0][:80]}）→ 换镜像再试"
        return f"{text.splitlines()[0][:120] if text else '未知错误'}"

    def load_versions(self, force: bool = False) -> None:
        if self._loading:
            return  # 已有请求在跑，不叠第二次
        source = self.source_combo.currentData() or "official"
        if not force:
            cached = ver_mod.load_version_cache(source)
            if cached and cached.get("versions"):
                self.set_versions(cached["versions"], source_label="本地缓存")
                return
        if not self.versions:
            self._show_loading("正在加载版本清单…")
        self._loading = True
        self.refresh_btn.setEnabled(False)
        self.hint.setText("正在获取版本清单…")

        def work(progress):
            progress(0, 0, "获取版本清单…")
            return ver_mod.fetch_version_list_safe(source)

        def done(result):
            self._loading = False
            versions, used_source, error = result
            self.refresh_btn.setEnabled(True)
            if error:
                reason = self._fail_reason(error)
                if not self.versions:
                    self._show_loading("版本清单获取失败")
                    self.loading_label.setText(f"版本清单获取失败：{reason}")
                    self.loading_hint.setText("点上方「刷新版本清单」重试，或把来源切到 BMCLAPI 镜像。")
                self.hint.setText(f"清单获取失败：{reason}")
                try:
                    if getattr(self, "source_hint", None):
                        self.source_hint.setText("清单未加载")
                except Exception:  # noqa: BLE001
                    pass
                return
            ver_mod.save_version_cache(used_source, versions, used_source)
            self.set_versions(versions, source_label=used_source)
            self.hint.setText(f"版本清单已更新：{len(versions)} 条（来源：{used_source}）")
            try:
                if getattr(self, "source_hint", None):
                    self.source_hint.setText(f"{len(versions)} 条 · {used_source}")
            except Exception:  # noqa: BLE001
                pass

        def failed(message: str) -> None:
            self._loading = False
            self.refresh_btn.setEnabled(True)
            if not self.versions:
                self._show_loading("版本清单获取失败")
                self.loading_label.setText(f"版本清单获取失败：{message.splitlines()[0]}")
            self.hint.setText(f"清单获取失败：{message.splitlines()[0]}")

        self.runner.submit(work, on_done=done, on_failed=failed, label="version-list")

    def set_versions(self, versions: list[dict], source_label: str = "") -> None:
        """整份清单一次性装进来：先算好全部行，再一次性显示（中间不露空表）。"""
        self.versions = list(versions or [])
        self._counts = {}
        for version in self.versions:
            key = ver_mod.version_group_key(version)
            self._counts[key] = self._counts.get(key, 0) + 1
        for key, label in GROUP_LABELS:
            self._refresh_group_item(key, label)
        self._refresh_sections()
        self._rows_signature = ()          # 数据换了，强制重建一次行
        self.render_current_group(force=True)
        if self.versions:
            self._show_table()
        if source_label:
            self.hint.setText(f"已载入 {len(self.versions)} 个版本（来源：{source_label}）")

    def _refresh_group_item(self, key: str, label: str) -> None:
        item = self.group_items[key]
        count = self._counts.get(key, 0)
        prefix = "▸ " if key in self._collapsed else "▾ "
        item.setText(f"{prefix}{label}（{count}）")
        item.setHidden(key == "other" and count == 0)
        if key == GROUP_LABELS[-1][0]:
            # 最后一个分组刷完 → 整轮计数已就位，通知外层（合并页的 chips/最新版本卡）
            self.groups_changed.emit()

    def _on_group_changed(self, row: int) -> None:
        if 0 <= row < len(GROUP_LABELS):
            self.current_group = GROUP_LABELS[row][0]
            self.render_current_group()

    def _on_group_item_clicked(self, item: QListWidgetItem) -> None:
        row = self.group_list.row(item)
        if not (0 <= row < len(GROUP_LABELS)):
            return
        key = GROUP_LABELS[row][0]
        # 点当前已选中的分组 → 折叠/展开切换；点其它分组 → 仅切换选中项。
        if self.group_list.currentRow() == row:
            self._toggle_group(key)

    def _toggle_group(self, key: str) -> None:
        if key in self._collapsed:
            self._collapsed.discard(key)
        else:
            self._collapsed.add(key)
        label = dict(GROUP_LABELS).get(key, key)
        self._refresh_group_item(key, label)
        self.render_current_group()

    def render_current_group(self, force: bool = False) -> None:
        if self.current_group in self._collapsed:
            if self._rows_signature != () or force:
                self.model.set_rows([])
                self._rows_signature = ()
                self._rows_signature_group = self.current_group
                self.table.scrollToTop()
            return
        items = [v for v in self.versions if ver_mod.version_group_key(v) == self.current_group]
        rows: list[tuple[str, str, str, str]] = []
        for version in items:
            released = str(version.get("releaseTime") or version.get("time") or "")
            rows.append((
                str(version.get("id") or ""),
                ver_mod.version_group_key(version),
                str(version.get("type") or ""),
                released.replace("T", " ")[:16],
            ))
        signature = tuple(rows)
        if not force and signature == self._rows_signature and \
                self._rows_signature_group == self.current_group:
            # 内容一模一样：不动模型、不重置、不跳回顶部 —— 切回本页时列表原样在那儿
            return
        bar = self.table.verticalScrollBar()
        keep_offset = (not force) and self._rows_signature_group == self.current_group
        offset = bar.value()
        self.model.set_rows(rows)
        self._rows_signature = signature
        self._rows_signature_group = self.current_group
        if keep_offset:
            bar.setValue(min(offset, bar.maximum()))
        else:
            self.table.scrollToTop()

    def refresh(self) -> None:
        """切回本页时调用：**只**对齐内容，不重建控件、不重置模型、不跳动滚动位置。

        已经有数据 → 比对行签名，一样就什么都不做（之前的实现每次都 set_rows + 滚回顶部，
        这就是「列表加载出来又消失」的直接原因）。
        没有数据 → 后台拉一次，加载期间页面显示「正在加载版本清单…」。
        """
        if self.versions:
            self.render_current_group()
        elif not self._loading:
            self.load_versions()

    def _log_scroll(self, stats: dict) -> None:
        """滚动诊断：合并了几条 wheel、提交一次、可见行数（实机排查残影用）。"""
        if self.diag is None:
            return
        try:
            self.diag.write(
                "info", "滚动帧",
                page="versions",
                commits=stats.get("commits"),
                merged_wheel_events=stats.get("merged_events"),
                delta_px=stats.get("last_delta_px"),
                visible_rows=stats.get("visible_rows"),
                total_rows=self.model.rowCount(),
            )
        except Exception:  # noqa: BLE001
            pass

    # ---------------- 操作 ----------------
    def pick_loader(self) -> None:
        """r9.3 起顶栏不再有这一排，保留入口给旧调用方（选择结果只写配置）。"""
        dialog = LoaderPickerDialog(self._game_dir(), self)
        if dialog.exec() == QDialog.Accepted:
            self.set_loader(dialog.selected)

    def set_loader(self, loader_id: str) -> None:
        self.cfg.setdefault("launch", {})["loader"] = loader_id
        if self.loader_label is not None:
            label = dict(LOADERS).get(loader_id, loader_id or "原版")
            self.loader_label.setText(f"加载器：{label}")
        try:
            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001
            pass

    def install_version(self, version_id: str) -> None:
        """发安装请求。r8.9 起加载器不再从 cfg 带，统一在安装弹窗里选（默认原版）。"""
        self.install_requested.emit(version_id, "")

    # ---------------- 安装进度区（主控转发驱动） ----------------
    def on_install_started(self, version_id: str, loader_id: str = "") -> None:
        self._active_task = {"version_id": str(version_id), "loader_id": str(loader_id or "")}
        self.progress_version.setText(str(version_id))
        self.progress_bar.setRange(0, 0)  # 待定总额，先进入忙碌态
        self.progress_bar.setValue(0)
        self.progress_text.setText("准备安装…")
        try:
            self.progress_stage.setText("阶段：准备安装")
        except Exception:  # noqa: BLE001
            pass
        self.progress_bar.setVisible(True)
        self.progress_text.setVisible(True)
        self.cancel_btn.setEnabled(True)

    def on_install_progress(self, current: int, total: int, text: str) -> None:
        """r9.3：页内这条是唯一主进度条，写清「到哪一步、哪个文件、百分之几」。"""
        if self._active_task is None:
            return
        text = str(text or "").strip()
        if total and int(total) > 0:
            self.progress_bar.setRange(0, int(total))
            self.progress_bar.setValue(max(0, int(current)))
            self.progress_bar.setFormat("%p%")
        elif int(total or 0) < 0:
            pass  # -1 = 只换了文件，总量沿用上一次，不打回不确定态
        else:
            self.progress_bar.setRange(0, 0)
        if text:
            self.progress_text.setText(text)
        try:
            self.progress_stage.setText(f"阶段：{_stage_label(text)}")
        except Exception:  # noqa: BLE001
            pass

    def on_install_finished(self, version_id: str, ok: bool, message: str) -> None:
        self._active_task = None
        # r9.2：结束态无论成功/失败/取消都换成确定范围，避免 0,0 的滚动动画继续动
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100 if ok else 0)
        self.progress_text.setText(str(message or ("安装完成" if ok else "安装失败")))
        try:
            stage = "安装完成" if ok else ("已取消" if "取消" in str(message) else "安装失败")
            self.progress_stage.setText(f"阶段：{stage}")
        except Exception:  # noqa: BLE001
            pass
        self.cancel_btn.setEnabled(False)

    def _cancel_install(self) -> None:
        version_id = self._active_task["version_id"] if self._active_task else ""
        if version_id:
            self.install_cancel_requested.emit(version_id)

    def _toggle_progress_body(self, collapsed: bool) -> None:
        self.progress_body.setVisible(not collapsed)
        self.collapse_btn.setText("展开" if collapsed else "收起")
