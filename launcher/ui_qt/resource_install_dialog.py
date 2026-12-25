"""r8.8：点资源条目 → 选版本 → 装到当前实例。

为什么改成对话框（用户 r8.8 定稿）：

* 原来右侧常驻一块「选择左侧条目查看版本」的空面板，没点条目时白占地方，用户明确要求去掉；
* 列表行尾的「下载」按钮也去掉 —— 点和装分两步更容易看清在装哪一个版本；
* 点条目 → 弹窗里列该资源支持的版本（版本 / 兼容 MC / 发布时间），并提前把
  **required 前置**列出来（例如 Iris 会写「前置：Sodium … 会一起装」），再点「安装」。
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QVBoxLayout,
)

from .. import resource_browser
from . import scroll
from . import services as svc
from .resource_models import VersionListModel, VersionRowDelegate


class ResourceInstallDialog(QDialog):
    """选版本 + 看前置 + 安装。"""

    def __init__(self, cfg: dict, runner, category: str, hit: dict, target_dir: str,
                 describe: str, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.runner = runner
        self.category = category
        self.hit = dict(hit or {})
        self.target_dir = target_dir
        self.describe = describe
        self._versions: list[dict] = []
        self._deps: list[dict] = []
        self._busy = False

        self.setWindowTitle(f"安装 · {self.hit.get('title') or '资源'}")
        self.setMinimumSize(720, 560)
        self._build_ui()
        self.reload_versions()

    # ---------------------------------------------------------------- 界面
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(10)

        title = QLabel(str(self.hit.get("title") or "未命名资源"))
        title.setObjectName("HeroTitle")
        outer.addWidget(title)
        sub = QLabel(" · ".join(p for p in (
            str(self.hit.get("author") or "").strip(),
            str(self.hit.get("downloads_text") or "").strip(),
            resource_browser.CATEGORY_LABELS.get(self.category, self.category),
        ) if p))
        sub.setObjectName("Muted")
        outer.addWidget(sub)

        target = QLabel(f"装到：{self.describe or self.target_dir or '未确定'}")
        target.setObjectName("Muted")
        target.setWordWrap(True)
        outer.addWidget(target)

        self.table = scroll.CoalescedTableView()
        self.model = VersionListModel(self)
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.apply_scroll_hygiene(row_height=44)
        self.delegate = VersionRowDelegate(self.table, self)
        self.table.setItemDelegate(self.delegate)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.resizeSection(0, 200)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        header.resizeSection(2, 120)
        self.table.selectionModel().currentRowChanged.connect(self._on_row_changed)
        outer.addWidget(self.table, 1)

        self.dep_label = QLabel("选中一个版本后，这里会显示需要一起装的前置。")
        self.dep_label.setObjectName("Muted")
        self.dep_label.setWordWrap(True)
        outer.addWidget(self.dep_label)

        self.status_label = QLabel("")
        self.status_label.setObjectName("StatusText")
        self.status_label.setWordWrap(True)
        outer.addWidget(self.status_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.setObjectName("Ghost")
        self.cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(self.cancel_btn)
        self.install_btn = QPushButton("安装")
        self.install_btn.setEnabled(False)
        self.install_btn.clicked.connect(self.on_install)
        buttons.addWidget(self.install_btn)
        outer.addLayout(buttons)

    # ---------------------------------------------------------------- 版本
    def reload_versions(self) -> None:
        filters = self._filters()
        self.status_label.setText("正在获取版本列表…")

        def work(progress):
            progress(0, 0, "获取版本列表…")
            return svc.mod_versions(str(self.hit.get("id") or self.hit.get("project_id") or ""),
                                    game_version=filters["game_version"],
                                    loader=filters["loader"])

        def done(versions) -> None:
            self._versions = list(versions or [])
            # VersionListModel 自己负责「版本 / 兼容 / 发布时间」三列，直接喂原始 dict
            self.model.set_rows(self._versions)
            rows = self._versions
            if rows:
                self.status_label.setText(f"共 {len(rows)} 个版本，选一行再点安装。")
            else:
                self.status_label.setText("这个资源没有适配当前 MC 版本/加载器的版本。")
            self._refresh_button()

        def failed(message: str) -> None:
            self.status_label.setText(f"版本列表获取失败：{str(message).splitlines()[0]}")

        self.runner.submit(work, on_done=done, on_failed=failed, label="dialog-versions")

    @staticmethod
    def _compat(version: dict) -> str:
        games = [str(g) for g in (version.get("game_versions") or [])]
        loaders = [str(l).capitalize() for l in (version.get("loaders") or [])]
        head = " / ".join(games[:3]) + ("…" if len(games) > 3 else "")
        return " · ".join(p for p in (head, " / ".join(loaders[:2])) if p)

    @staticmethod
    def _released(version: dict) -> str:
        stamp = str(version.get("date_published") or "")[:16].replace("T", " ")
        return stamp or "—"

    def _filters(self) -> dict:
        version = ""
        loader = ""
        try:
            from .. import config as cfg_mod

            launch = self.cfg.get("launch") or {}
            version = str(launch.get("version") or "")
            loader = str(launch.get("loader") or "")
        except Exception:  # noqa: BLE001
            pass
        return {"game_version": version, "loader": loader}

    # ---------------------------------------------------------------- 交互
    def _current_version(self) -> dict | None:
        row = self.table.currentIndex().row()
        if 0 <= row < len(self._versions):
            return self._versions[row]
        return None

    def _on_row_changed(self, current, _previous) -> None:
        self.delegate.selected_row = current.row()
        version = self._current_version()
        self._deps = []
        if version is None:
            self.dep_label.setText("选中一个版本后，这里会显示需要一起装的前置。")
            self._refresh_button()
            return
        self.dep_label.setText("正在检查前置…")
        filters = self._filters()

        def work(progress):
            from .. import mod_deps

            return mod_deps.resolve(version, filters["game_version"], filters["loader"],
                                    self.target_dir)

        def done(deps) -> None:
            self._deps = list(deps or [])
            if self._deps:
                names = "、".join(d["title"] for d in self._deps)
                self.dep_label.setText(f"需要先装前置（{len(self._deps)} 个）：{names}　→ 点安装会一起装。")
            else:
                self.dep_label.setText("这个版本没有必需的前置。")
            self._refresh_button()

        def failed(_message: str) -> None:
            self.dep_label.setText("前置检查失败（不影响安装，缺前置时游戏可能起不来）。")
            self._refresh_button()

        self.runner.submit(work, on_done=done, on_failed=failed, label="dialog-deps")
        self._refresh_button()

    def _refresh_button(self) -> None:
        self.install_btn.setEnabled(self._current_version() is not None and not self._busy)

    def on_install(self) -> None:
        version = self._current_version()
        if version is None or self._busy:
            return
        self._busy = True
        self._refresh_button()
        self.status_label.setText("正在安装…")
        filters = self._filters()
        target = self.target_dir
        deps = list(self._deps)

        def work(progress):
            installed = []
            for dep in deps:
                progress(0, 0, f"先装前置：{dep['title']}")
                try:
                    from .. import mod_deps

                    dep_version = mod_deps.fetch_version(dep["version_id"])
                    installed.append(svc.download_mod_version(dep_version, target, timeout=90))
                except Exception as exc:  # noqa: BLE001
                    progress(0, 0, f"前置 {dep['title']} 失败：{type(exc).__name__}")
            progress(0, 0, "下载主文件…")
            main = svc.download_mod_version(version, target, timeout=90)
            return installed, main

        def done(result) -> None:
            self._busy = False
            self._refresh_button()
            deps_done, path = result if isinstance(result, tuple) else ([], result)
            extra = f"（含 {len(deps_done)} 个前置）" if deps_done else ""
            self.status_label.setText(f"安装完成{extra}：{path}")
            self.install_btn.setText("完成")
            self.accept()

        def failed(message: str) -> None:
            self._busy = False
            self._refresh_button()
            self.status_label.setText(f"安装失败：{str(message).splitlines()[0]}")

        self.runner.submit(work, on_done=done, on_failed=failed, label="dialog-install")
