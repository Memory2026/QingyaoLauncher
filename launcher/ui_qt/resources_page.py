"""r8.0 模组 / 资源页（Qt 迁移）。

流程沿用 r7.9 定稿：**点条目 → 打开版本列表 → 选中某个版本行 → 【下载】可用**，
不做「点一下直接装最新版」。

边界口径：
* 列表搜索、版本清单、文件下载全部走 ``runner.submit``（后台线程），UI 线程不发网络请求；
* 落盘目录由服务层 ``svc.resolve_kind_dir`` → ``install_targets`` 解析，页面不自己拼
  ``game_dir + "/mods"``；
* 图标走 ``svc.icon_pixmap``（本地缓存 + 解码计数），滚动过程中不重新解码；
* 皮肤分类当前没有已接入的在线源，如实显示「未接入」，不伪造结果。
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QInputDialog, QMessageBox,
    QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)

from .. import resource_browser
from . import scroll
from .resource_models import (
    ModCardDelegate, ModListModel,
)
from . import services as svc

PAGE_SIZE = 20


class ResourcesPage(QWidget):
    """左侧分类栏 + 中间资源列表 + 右侧版本 / 下载面板。"""

    log_message = Signal(str)
    #: 列表数据有更新（首屏/加载更多/切分类），窗口据此刷新底部状态栏
    list_updated = Signal()

    def __init__(self, cfg: dict, runner, parent=None, diag=None) -> None:
        super().__init__(parent)
        self.setObjectName("Page")
        self.cfg = cfg
        self.runner = runner
        self.diag = diag

        # ---- 页面状态（不建控件时也先有一份） ----
        self.category = "mods"
        self._hits: list[dict] = []
        self._total = 0
        self._offset = 0
        self._page = 0          # r9.2：页码（从 0 起），「上一页 / 下一页」用它算 offset
        self._loading = False
        self._current_hit: dict | None = None
        self._versions: list[dict] = []
        self._busy = False
        self._busy_version = False
        self._done = False
        self._failed = False
        self._blocked_reason = ""

        self._build_ui()
        self._refresh_option_widgets()
        self.refresh()

    # ---------------------------------------------------------------- 构建
    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(14)

        # 左侧分类栏
        rail = QFrame()
        rail.setObjectName("Card")
        rail.setFixedWidth(176)
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(10, 12, 10, 12)
        rail_title = QLabel("资源分类")
        rail_title.setObjectName("CardTitle")
        rail_layout.addWidget(rail_title)
        self.category_list = QListWidget()
        self.category_list.setObjectName("GroupList")
        self._category_items: dict[str, QListWidgetItem] = {}
        for key in resource_browser.CATEGORY_ORDER:
            label = resource_browser.CATEGORY_LABELS.get(key, key)
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, key)
            self._category_items[key] = item
            self.category_list.addItem(item)
        self.category_list.setCurrentRow(0)
        self.category_list.currentRowChanged.connect(self._on_category_changed)
        rail_layout.addWidget(self.category_list, 1)
        self.rail = rail
        outer.addWidget(rail)

        # 中间列
        center = QVBoxLayout()
        center.setSpacing(10)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索名称 / 关键词，回车搜索…")
        self.search_edit.returnPressed.connect(self.reload)
        toolbar.addWidget(self.search_edit, 1)

        self.version_combo = QComboBox()
        self.version_combo.setEditable(True)
        self.version_combo.setMinimumWidth(120)
        self.version_combo.setToolTip("游戏版本（选「全部版本」＝不限版本）")
        toolbar.addWidget(self.version_combo)

        self.loader_combo = QComboBox()
        self.loader_combo.setMinimumWidth(110)
        toolbar.addWidget(self.loader_combo)

        self.type_combo = QComboBox()
        self.type_combo.setMinimumWidth(120)
        toolbar.addWidget(self.type_combo)
        center.addLayout(toolbar)

        # 主列表
        self.table = scroll.CoalescedTableView()
        self.model = ModListModel(self)
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.apply_scroll_hygiene(row_height=78)  # r8.6 三行版式
        self.card_delegate = ModCardDelegate(self.table, self)
        self.table.setItemDelegateForColumn(0, self.card_delegate)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        # r8.8：行尾不再放「下载」按钮，点整行就弹版本选择框
        self.table.selectionModel().currentRowChanged.connect(self._on_current_row_changed)
        center.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        self.load_more_btn = QPushButton("下一页")
        self.load_more_btn.clicked.connect(self.next_page)
        self.prev_btn = QPushButton("上一页")
        self.prev_btn.clicked.connect(self.prev_page)
        self.prev_btn.setEnabled(False)
        self.page_label = QLabel("第 1 页 / 共 1 页")
        self.page_label.setObjectName("Muted")
        self.count_label = QLabel("第 0 条 / 共 0 条")
        self.count_label.setObjectName("Muted")
        self.source_label = QLabel("")
        self.source_label.setObjectName("Muted")
        bottom.addWidget(self.prev_btn)
        bottom.addWidget(self.load_more_btn)
        bottom.addWidget(self.page_label)
        self.import_btn = QPushButton("导入本地文件…")
        self.import_btn.clicked.connect(self.open_import_dialog)
        self.mods_btn = QPushButton("管理已装模组")
        self.mods_btn.clicked.connect(self.open_mod_manager)
        bottom.addWidget(self.count_label, 1)
        bottom.addWidget(self.import_btn)
        bottom.addWidget(self.mods_btn)
        bottom.addWidget(self.source_label)
        center.addLayout(bottom)

        # 底部状态行：原来这块在右侧面板里，面板拆掉后放在列表下面
        self.status_label = QLabel("点任意条目即可查看可装版本。")
        self.status_label.setObjectName("Muted")
        self.status_label.setWordWrap(True)
        center.addWidget(self.status_label)

        outer.addLayout(center, 1)
        # r8.8：不再留一块常驻的「选择左侧条目查看版本」空面板 —— 点条目直接弹版本选择框


    # ---------------------------------------------------------------- 选项刷新
    def _refresh_option_widgets(self) -> None:
        """分类切换后重建加载器 / 类型下拉；不发网络请求。"""
        meta = resource_browser.category_meta(self.category)

        self.loader_combo.blockSignals(True)
        self.loader_combo.clear()
        for key, label in resource_browser.loader_options(self.category):
            self.loader_combo.addItem(label, key)
        self.loader_combo.blockSignals(False)

        self.type_combo.blockSignals(True)
        self.type_combo.clear()
        for key, label in resource_browser.type_options(self.category):
            self.type_combo.addItem(label, key)
        self.type_combo.blockSignals(False)

        # 游戏版本下拉：已安装版本 + 当前启动版本；可手填
        self.version_combo.blockSignals(True)
        self.version_combo.clear()
        # r9.3：第一项「全部版本」并设为默认 —— 和「全部加载器 / 全部类型」一个口径，
        # 不再一打开就把结果偷偷锁在当前启动版本上。
        self.version_combo.addItem("全部版本", "")
        versions = svc.installed_versions(self.cfg)
        current_ver = str(((self.cfg.get("launch") or {}).get("version")) or "")
        for v in versions:
            self.version_combo.addItem(v)
        if current_ver and current_ver not in versions:
            self.version_combo.addItem(current_ver)
        self.version_combo.setCurrentIndex(0)
        self.version_combo.blockSignals(False)

        online = bool(meta.get("online"))
        self.load_more_btn.setEnabled(online)
        self.search_edit.setEnabled(online)

    # ---------------------------------------------------------------- 搜索
    # ---------------- 合并「下载」页用的外接口 ----------------
    def set_rail_visible(self, visible: bool) -> None:
        """合并页里隐藏本页自带的「资源分类」竖栏（分类由合并页的左侧栏统一管）。"""
        self.rail.setVisible(bool(visible))

    def select_category(self, key: str) -> None:
        """按分类键切换（合并页左侧分类栏点击 → 走同一条 currentRowChanged 逻辑）。"""
        item = self._category_items.get(str(key))
        if item is None:
            return
        self.category_list.setCurrentItem(item)

    def _filters(self) -> dict:
        game_version = self.selected_game_version()
        loader = self.loader_combo.currentData()
        type_key = self.type_combo.currentData()
        return {"game_version": game_version, "loader": loader, "type_key": type_key}

    def _on_category_changed(self, _row: int) -> None:
        item = self.category_list.currentItem()
        if item is None:
            return
        key = str(item.data(Qt.UserRole) or self.category)
        if key == self.category:
            return
        self.category = key
        self._refresh_option_widgets()
        self.reload()

    def reload(self) -> None:
        """回车 / 换分类：回到第 1 页重新拉清单。"""
        self._offset = 0
        self._page = 0
        self._current_hit = None
        self._versions = []
        self._fetch_page(append=False)

    def next_page(self) -> None:
        """下一页：r9.2 起按页取（每页 20 条），不再只是往下堆。"""
        if self._loading:
            return
        if self._total and (self._page + 1) * PAGE_SIZE >= self._total:
            return
        self._page += 1
        self._fetch_page(append=False)

    def prev_page(self) -> None:
        if self._loading or self._page <= 0:
            return
        self._page -= 1
        self._fetch_page(append=False)

    def goto_page(self, page: int) -> None:
        page = max(0, int(page))
        if self._total:
            page = min(page, max(0, (self._total - 1) // PAGE_SIZE))
        if page == self._page:
            return
        self._page = page
        self._fetch_page(append=False)

    # 兼容旧入口（滚动到底自动加载 / 旧测试调用）
    def load_more(self) -> None:
        self.next_page()

    def open_import_dialog(self) -> None:
        """r9.2：接上早就写好却没入口的「导入本地文件」弹窗。"""
        from .import_dialog import ImportDialog

        dialog = ImportDialog(self.cfg, getattr(self, "runner", None), parent=self)
        try:
            dialog.category_combo.setCurrentText(self.category) if hasattr(dialog, "category_combo") else None
        except Exception:  # noqa: BLE001 - 分类预选失败不影响导入
            pass
        dialog.exec()

    def open_mod_manager(self) -> None:
        """r9.2：已装模组管理（列表 / 启用禁用 / 删除 / 打开文件夹）。"""
        from .mod_manager_dialog import ModManagerDialog

        dialog = ModManagerDialog(self.cfg, parent=self)
        dialog.exec()

    def selected_game_version(self) -> str | None:
        """当前选中的游戏版本；「全部版本」（或手填空）返回 None = 不限。"""
        text = self.version_combo.currentText().strip()
        if not text or text in ("全部版本", "All versions"):
            return None
        return text

    def _update_page_label(self) -> None:
        pages = max(1, (self._total + PAGE_SIZE - 1) // PAGE_SIZE) if self._total else 1
        self.page_label.setText(f"第 {self._page + 1} 页 / 共 {pages} 页")
        self.prev_btn.setEnabled(self._page > 0)
        self.load_more_btn.setEnabled(
            bool(resource_browser.category_meta(self.category).get("online"))
            and (self._total == 0 or (self._page + 1) * PAGE_SIZE < self._total))

    def _fetch_page(self, append: bool) -> None:
        meta = resource_browser.category_meta(self.category)
        if not meta.get("online"):
            # 皮肤等未接入在线源的分类：如实说明，不发请求、不伪造列表。
            self.model.clear()
            self._hits = []
            self._total = 0
            self._update_count_label()
            self.status_label.setText(
                f"{meta.get('label', self.category)}：未接入在线数据源（本地列表暂未接入 Qt 页）。"
            )
            self.source_label.setText("")
            return

        if self._loading:
            return
        self._loading = True
        self.load_more_btn.setEnabled(False)
        self.prev_btn.setEnabled(False)
        self.status_label.setText("正在获取资源清单…")

        query = self.search_edit.text().strip()
        filters = self._filters()
        offset = self._page * PAGE_SIZE

        def work(progress):
            progress(0, 0, "获取资源清单…")
            return svc.search_mods(
                category=self.category, query=query,
                game_version=filters["game_version"], loader=filters["loader"],
                type_key=filters["type_key"], limit=PAGE_SIZE, offset=offset)

        def done(result) -> None:
            self._loading = False
            self.load_more_btn.setEnabled(bool(meta.get("online")))
            hits, total = result
            hits = list(hits or [])
            self._total = int(total or 0)
            self._hits = hits
            self.model.set_rows(hits)
            self._offset = offset + len(hits)
            self._update_count_label()
            self._update_page_label()
            self.list_updated.emit()
            source = ""
            if hits:
                source = str(hits[0].get("source") or "")
            self.source_label.setText(f"来源：{source or meta.get('label', self.category)}")
            if hits:
                self.status_label.setText(
                    f"第 {self._page + 1} 页 · 本页 {len(self._hits)} 条 / 共 {self._total or '?'} 条，点条目看版本")
                self._prefetch_icons()
            else:
                self.status_label.setText("清单为空：没有匹配的资源，可调整关键词 / 版本 / 加载器后重试。")

        def failed(message: str) -> None:
            self._loading = False
            self._update_page_label()
            reason = str(message or "").splitlines()[0]
            self.status_label.setText(f"清单获取失败：{reason}（可换源重试）")

        self.runner.submit(work, on_done=done, on_failed=failed, label="resource-search")

    def _prefetch_icons(self, limit: int = 60) -> None:
        """把当前列表前 N 条的图标抓到本地缓存，抓完重绘列表（不联网就不动）。

        图标只来自数据源给的 icon_url，缓存走 ``resource_browser.download_icon``；
        失败静默跳过，行里落占位块，不影响列表与下载。
        """
        urls: list[str] = []
        for hit in self._hits[:limit]:
            url = str(hit.get("icon_url") or "")
            if url and url.lower().startswith(("http://", "https://")):
                urls.append(url)
        if not urls:
            return

        def work(progress):
            got = 0
            for index, url in enumerate(urls, 1):
                progress(index, len(urls), "获取图标…")
                try:
                    resource_browser.download_icon(url, timeout=10)
                    got += 1
                except Exception:  # noqa: BLE001 - 单张失败不影响其他
                    continue
            return got

        def done(count) -> None:
            if count:
                self.table.viewport().update()

        self.runner.submit(work, on_done=done, on_failed=lambda _m: None, label="resource-icons")

    def _update_count_label(self) -> None:
        self.count_label.setText(f"第 {len(self._hits)} 条 / 共 {self._total} 条")

    # ---------------------------------------------------------------- 点条目 → 弹窗选版本
    def _on_current_row_changed(self, current, _previous) -> None:
        if not current.isValid():
            return
        self.open_install_dialog(current.row())

    def open_install_dialog(self, row: int) -> None:
        """点条目就弹「版本选择 + 前置 + 安装」对话框（r8.8 去掉右侧常驻面板）。"""
        hit = self.model.row_at(row)
        if hit is None:
            return
        kind = self.category
        try:
            target_dir, describe = self._resolve_target()
        except Exception as exc:  # noqa: BLE001
            self.status_label.setText(f"目标目录解析失败：{type(exc).__name__}: {exc}")
            return
        if kind == "datapacks":
            target_dir = self._pick_datapack_dir(target_dir)
            if not target_dir:
                self.status_label.setText("数据包要装进某个存档：请先选择目标存档（saves/<存档>/datapacks）。")
                return
            describe = f"{describe} · 存档：{os.path.basename(os.path.dirname(target_dir))}"
        if not target_dir:
            self.status_label.setText("落盘目录为空：先在设置里指定游戏目录，或先在首页选择版本。")
            return
        from .resource_install_dialog import ResourceInstallDialog

        dialog = ResourceInstallDialog(self.cfg, self.runner, kind, hit,
                                       target_dir, describe, parent=self)
        dialog.exec()
        self.status_label.setText(f"已处理：{hit.get('title')}")

    # ---------------------------------------------------------------- 目标目录
    def _resolve_target(self) -> tuple[str, str]:
        """返回 (落盘目录, 目标描述文案)；目录来自 install_targets，页面不拼接路径。"""
        kind = self.category
        filters = self._filters()
        mc = str(filters.get("game_version") or "")
        loader = str(filters.get("loader") or "")
        target_dir = svc.resolve_online_dir(self.cfg, kind, game_version=mc, loader=loader)
        describe = svc.describe_online_target(self.cfg, kind, game_version=mc, loader=loader)
        return target_dir, describe

    def _pick_datapack_dir(self, base_target: str) -> str:
        """列出 saves/ 下的存档让用户选，返回 saves/<存档>/datapacks；取消返回空串。"""
        saves_root = os.path.join(base_target, "saves")
        names: list[str] = []
        if os.path.isdir(saves_root):
            names = sorted(name for name in os.listdir(saves_root)
                           if os.path.isdir(os.path.join(saves_root, name)))
        if not names:
            QMessageBox.information(
                self, "没有可用存档",
                f"{saves_root} 下还没有存档。先开游戏创建一个世界，再回来装数据包。")
            return ""
        picked, ok = QInputDialog.getItem(
            self, "选择目标存档", "数据包装进哪个世界（saves/<存档>/datapacks）：",
            names, 0, False)
        if not ok or not picked:
            return ""
        target = os.path.join(saves_root, picked, "datapacks")
        os.makedirs(target, exist_ok=True)
        return target

    def refresh(self) -> None:
        """切回本页：只重绘 / 刷新状态，不重建控件、不重新发网络请求。

        唯一例外是**第一次**进入：这时还没有任何清单，补一次后台拉取（走线程池，
        不阻塞滚动，界面先显示「正在获取资源清单…」骨架）。之后每次切回都只重绘。
        """
        self.update()
        self.repaint()
        if not getattr(self, "_loaded_once", False):
            self._loaded_once = True
            try:
                self.reload()
            except Exception as exc:  # noqa: BLE001 - 首拉失败只提示，不影响切页
                self.status_label.setText(f"清单获取失败：{type(exc).__name__}: {exc}（可换源重试）")
