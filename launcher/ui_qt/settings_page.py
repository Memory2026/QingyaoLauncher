"""UI19.8 设置页（Qt 真页面）：游戏目录 / Java / 内存 / 下载源 / 并发 / 渲染 / 代理。

约束（沿用冻结期口径）：
* 只做**已经存在、而且真的被其它模块读取**的配置项，不摆没接线的新开关：
  - 游戏目录 → ``download.install_game_dir``（``disk_utils.default_install_dir`` 读取）
  - Java 路径 → ``java.executable_path``（``java_detect.resolve_java`` 读取）
  - 内存 → ``launch.memory_mb``（启动参数拼装读取）
  - 下载源 → ``version.source``（版本清单 fetched 源）
  - 并发 → ``download.concurrency``（本页改动后会立刻调整 ``TaskRunner`` 线程数）
  - 渲染模式 → ``ui.render_mode``（``render_pipeline.normalize_mode`` / ``mode_behavior`` 读取）
  - 代理 → ``download.proxy``（``modrinth.set_proxy_from_cfg`` 读取，装/搜资源走它）
* 页面完全不透明（淡影修复的前提），保存后写 config.json 并给出中文反馈。
"""
from __future__ import annotations

import sys

#: 目录输入框的示例路径（按平台给出真实可用的样子）
DIR_PLACEHOLDER = "/Users/你的用户名/Qingyao/游戏版本" if sys.platform == "darwin" else "D:\\Qingyao\\游戏版本"

import os
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from .. import branding
from .. import config as cfg_mod
from .. import i18n
from .. import disk_utils, java_detect
from .theme import PALETTE

SOURCE_LABELS = (("official", "官方源"), ("bmclapi", "BMCLAPI 镜像"))
RENDER_LABELS = (
    ("standard", "标准"),
    ("compatibility", "兼容（强制整页刷新）"),
    ("performance", "低配（少画背景）"),
    ("light_list", "轻量列表"),
)

DIR_HELP = (
    "默认位置是本启动器专属目录（Windows 上是 D:\\Qingyao\\游戏版本，macOS 上是 ~/Qingyao/游戏版本；旧版 MC离线启动器 目录若已存在会沿用）；首选盘不可用会自动回退到用户目录。"
    "如果选择的是官方启动器的 .minecraft，会再确认一次——两个启动器共用同一目录容易互相覆盖。"
)


class SettingsPage(QWidget):
    """设置页：所有输入落到 config.json，保存后立即生效。"""

    concurrency_changed = Signal(int)
    saved = Signal()

    def __init__(self, cfg: dict, runner=None, parent=None, confirm=None, pick_dir=None,
                 pick_file=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.runner = runner
        self._confirm = confirm
        self._pick_dir = pick_dir
        self._pick_file = pick_file
        self._java_candidates: list[dict] = []
        self._java_signals = JavaScanSignals(self)
        self._java_signals.found.connect(self._apply_java_candidates)
        # r8.7：后台任务（备份 / 更新）的回执走这条，不经过 Java 下拉框
        self._task_signals = JavaScanSignals(self)
        self._task_signals.found.connect(self._apply_task_result)
        self._build_ui()
        self.reload_from_cfg()

    # ---------------- 界面 ----------------
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 12)
        outer.setSpacing(10)

        title = QLabel("设置")
        title.setObjectName("HeroTitle")
        outer.addWidget(title)
        subtitle = QLabel("改动会写进 config.json，保存后立即生效。")
        subtitle.setObjectName("Muted")
        outer.addWidget(subtitle)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        # 离屏/实机都不能留未绘制区域：viewport 自己填底色，body 也填
        scroll.viewport().setAttribute(Qt.WA_OpaquePaintEvent, True)
        scroll.viewport().setAutoFillBackground(True)
        vp_palette = scroll.viewport().palette()
        vp_palette.setColor(vp_palette.ColorRole.Window, QColor(PALETTE["base"]))
        scroll.viewport().setPalette(vp_palette)
        body = QWidget()
        body.setObjectName("Page")
        body.setAutoFillBackground(True)
        body_palette = body.palette()
        body_palette.setColor(body_palette.ColorRole.Window, QColor(PALETTE["base"]))
        body.setPalette(body_palette)
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 6, 0)
        column.setSpacing(10)

        column.addWidget(self._build_dir_card())
        column.addWidget(self._build_java_card())
        column.addWidget(self._build_download_card())
        column.addWidget(self._build_render_card())
        column.addWidget(self._build_proxy_card())
        column.addWidget(self._build_update_card())
        # r9.4：用户明确「不翻译成英文，只把英文翻译成中文」——界面固定中文，
        # 语言切换卡撤掉；外部英文数据统一走 launcher/localize.py。
        column.addWidget(self._build_about_card())
        column.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        bottom = QHBoxLayout()
        self.feedback = QLabel("")
        self.feedback.setObjectName("Muted")
        self.feedback.setWordWrap(True)
        bottom.addWidget(self.feedback, 1)
        self.save_button = QPushButton("保存设置")
        self.save_button.setObjectName("Primary")
        self.save_button.setMinimumHeight(38)
        bottom.addWidget(self.save_button)
        outer.addLayout(bottom)

        self.save_button.clicked.connect(self.save)

    def _card(self, title: str, help_text: str = "") -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(6)
        heading = QLabel(title)
        heading.setObjectName("CardTitle")
        layout.addWidget(heading)
        if help_text:
            hint = QLabel(help_text)
            hint.setObjectName("Muted")
            hint.setWordWrap(True)
            layout.addWidget(hint)
        return card, layout

    @staticmethod
    def _muted(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Muted")
        label.setWordWrap(True)
        return label

    def _build_update_card(self) -> QFrame:
        """r8.7：启动器自更新（清单 URL → 检查 → 下载校验 → 替换重启）。"""
        card, layout = self._card(
            "启动器更新",
            "填自己的更新清单地址（JSON，含 version / url / sha256），点检查更新即可；"
            "没填就只提示未配置，不假装检查过。",
        )
        row = QHBoxLayout()
        self.update_edit = QLineEdit()
        self.update_edit.setPlaceholderText("https://…/qingyao-update.json")
        row.addWidget(self.update_edit, 1)
        self.update_check_btn = QPushButton("检查更新")
        self.update_check_btn.setObjectName("Ghost")
        self.update_check_btn.clicked.connect(self._on_check_update)
        row.addWidget(self.update_check_btn)
        self.update_apply_btn = QPushButton("下载并更新")
        self.update_apply_btn.setObjectName("Ghost")
        self.update_apply_btn.setEnabled(False)
        self.update_apply_btn.clicked.connect(self._on_apply_update)
        row.addWidget(self.update_apply_btn)
        layout.addLayout(row)
        self.update_status = self._muted("当前版本：" + branding.APP_RELEASE)
        layout.addWidget(self.update_status)
        return card

    def _on_check_update(self) -> None:
        from .. import updater

        try:
            self.cfg.setdefault("update", {})["manifest_url"] = self.update_edit.text().strip()
            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001
            pass
        info = updater.check(self.cfg)
        self._update_info = info if info.get("ok") else {}
        self.update_status.setText(str(info.get("message") or "检查失败"))
        self.update_apply_btn.setEnabled(bool(info.get("ok") and info.get("newer")))

    def _on_apply_update(self) -> None:
        from .. import updater

        info = getattr(self, "_update_info", {}) or {}
        if not info.get("newer"):
            self.update_status.setText("没有可更新的版本。")
            return
        root = updater.app_root()
        try:
            zip_path = updater.download_and_stage(
                info, updater.update_work_dir(root),
                progress=lambda d, t, text: self.update_status.setText(text))
            bat = updater.apply(zip_path, root)
        except Exception as exc:  # noqa: BLE001
            self.update_status.setText(f"更新失败：{type(exc).__name__}: {exc}")
            return
        self.update_status.setText(f"已写好更新脚本，退出后自动替换并重启：{bat}")
        QMessageBox.information(
            self, "准备更新",
            "更新脚本已启动。请关闭启动器（或点确定后手动退出），它会自动替换文件并重新打开。")

    def _apply_task_result(self, _found: list, message: str) -> None:
        if hasattr(self, "dir_status"):
            self.dir_status.setText(message)
        if hasattr(self, "backup_btn"):
            self.backup_btn.setEnabled(True)

    def _on_backup_instance(self) -> None:
        """把当前实例打包成 zip 放到 <数据目录>/backup/。"""
        from .. import localfiles

        try:
            inst = cfg_mod.get_active_instance(self.cfg)
            game_dir = str(inst.get("game_dir") or "")
        except Exception:  # noqa: BLE001
            game_dir = ""
        if not game_dir or not os.path.isdir(game_dir):
            self.dir_status.setText("当前实例目录不存在，先设置游戏目录。")
            return
        out_dir = os.path.join(cfg_mod.project_root(), "backup")
        os.makedirs(out_dir, exist_ok=True)
        name = f"{os.path.basename(game_dir.rstrip(os.sep))}-{time.strftime('%Y%m%d-%H%M%S')}.zip"
        target = os.path.join(out_dir, name)
        self.backup_btn.setEnabled(False)
        self.dir_status.setText("正在备份实例（含存档）…")

        def work() -> None:
            try:
                path = localfiles.backup_instance(game_dir, target, include_saves=True)
                self._task_signals.found.emit([], f"实例已备份：{path}")
            except Exception as exc:  # noqa: BLE001
                self._task_signals.found.emit([], f"备份失败：{type(exc).__name__}: {exc}")

        threading.Thread(target=work, daemon=True).start()

    def _build_language_card(self) -> QFrame:
        """r9.3 的界面语言卡；r9.4 起不再挂到设置页（界面固定中文），方法留着供测试/兼容读取。"""
        card, layout = self._card("界面语言", "切换后立即重绘整个界面，并写进 config.json 的 ui.language。")
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel("语言")
        label.setObjectName("Muted")
        self.lang_combo = QComboBox()
        for key, name in i18n.LANGS:
            self.lang_combo.addItem(name, key)
        self.lang_combo.addItem("跟随系统（auto）", "auto")
        self.lang_combo.setMinimumWidth(180)
        self.lang_combo.currentIndexChanged.connect(self._on_language_changed)
        row.addWidget(label)
        row.addWidget(self.lang_combo)
        row.addStretch(1)
        layout.addLayout(row)
        self.lang_status = QLabel("")
        self.lang_status.setObjectName("Muted")
        self.lang_status.setWordWrap(True)
        layout.addWidget(self.lang_status)
        return card

    def _on_language_changed(self, _index: int = 0) -> None:
        value = str(self.lang_combo.currentData() or "auto")
        self.cfg.setdefault("ui", {})["language"] = value
        try:
            cfg_mod.save_config(self.cfg)
        except Exception as exc:  # noqa: BLE001
            self.lang_status.setText(f"写配置失败：{exc}")
            return
        win = self.window()
        if hasattr(win, "set_language"):
            win.set_language(value)
        else:
            i18n.set_language(value)
            i18n.apply_tree(win)
        self.lang_status.setText(
            "已切到 English；没收录的句子仍是中文（下一版继续补）。" if i18n.language(self.cfg) == "en"
            else "已切回中文。")

    def _build_about_card(self) -> QFrame:
        """关于：版本号 + 青瑶小字 + 程序所在目录 + 配置文件路径 + 当前主题。"""
        card, box = self._card("关于")

        self.about_title = QLabel()
        self.about_title.setObjectName("HeroTitle")
        box.addWidget(self.about_title)

        self.about_cn = QLabel()
        self.about_cn.setObjectName("BrandCN")
        box.addWidget(self.about_cn)

        self.about_dir = QLabel()
        self.about_dir.setObjectName("Muted")
        self.about_dir.setWordWrap(True)
        self.about_dir.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.about_dir)

        self.about_cfg = QLabel()
        self.about_cfg.setObjectName("Muted")
        self.about_cfg.setWordWrap(True)
        self.about_cfg.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.about_cfg)

        self.about_theme = QLabel()
        self.about_theme.setObjectName("Muted")
        box.addWidget(self.about_theme)
        self.set_about_info()
        return card

    def set_about_info(self) -> None:
        """把版本/目录/配置路径填进关于卡；任何一项取不到就写“未知”，绝不抛错。"""
        from .. import branding

        try:
            version_label = branding.VERSION_LABEL
        except Exception:  # noqa: BLE001
            version_label = "Qingyao"
        try:
            cn_name = branding.APP_NAME_CN
        except Exception:  # noqa: BLE001
            cn_name = "青瑶"
        try:
            program = branding.program_dir()
        except Exception:  # noqa: BLE001
            program = "未知"
        try:
            cfg_path = cfg_mod.config_path()
        except Exception:  # noqa: BLE001
            cfg_path = "未知"
        try:
            theme = str((self.cfg.get("appearance") or {}).get("theme") or "bright")
        except Exception:  # noqa: BLE001
            theme = "bright"
        for name, text in (
            ("about_title", version_label),
            ("about_cn", cn_name),
            ("about_dir", f"程序目录：{program}"),
            ("about_cfg", f"配置文件：{cfg_path}"),
            ("about_theme", f"当前主题：{theme}（默认明亮 = 白底）"),
        ):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setText(text)

    def _build_dir_card(self) -> QFrame:
        card, layout = self._card("游戏目录", DIR_HELP)
        row = QHBoxLayout()
        self.dir_edit = QLineEdit()
        self.dir_edit.setPlaceholderText(DIR_PLACEHOLDER)
        row.addWidget(self.dir_edit, 1)
        self.dir_browse = QPushButton("选择文件夹…")
        self.dir_browse.setObjectName("Ghost")
        row.addWidget(self.dir_browse)
        self.dir_default = QPushButton("恢复默认")
        self.dir_default.setObjectName("Ghost")
        row.addWidget(self.dir_default)
        layout.addLayout(row)
        backup_row = QHBoxLayout()
        self.backup_btn = QPushButton("备份当前实例")
        self.backup_btn.setObjectName("Ghost")
        self.backup_btn.clicked.connect(self._on_backup_instance)
        backup_row.addWidget(self.backup_btn)
        backup_row.addStretch(1)
        layout.addLayout(backup_row)
        self.dir_status = self._muted("")
        layout.addWidget(self.dir_status)
        self.dir_browse.clicked.connect(self._on_browse_dir)
        self.dir_default.clicked.connect(self._on_default_dir)
        self.dir_edit.textChanged.connect(lambda _t: self.check_dir(quiet=True))
        return card

    def _build_java_card(self) -> QFrame:
        card, layout = self._card(
            "Java 与内存",
            "启动器会先用手动选择的 Java，没有才自动探测游戏目录附近的运行时。内存过大会让 32 位 Java 直接起不来。",
        )
        row = QHBoxLayout()
        self.java_combo = QComboBox()
        self.java_combo.addItem("（自动探测）", "")
        row.addWidget(self.java_combo, 1)
        self.java_detect_btn = QPushButton("重新探测")
        self.java_detect_btn.setObjectName("Ghost")
        row.addWidget(self.java_detect_btn)
        self.java_manual_btn = QPushButton("手动选择 java…")
        self.java_manual_btn.setObjectName("Ghost")
        row.addWidget(self.java_manual_btn)
        # r8.7：一条龙装 Java —— 按当前实例的 MC 版本挑 8/17/21，从 Adoptium 下到启动器自己的 runtime/
        self.java_install_btn = QPushButton("自动安装 Java")
        self.java_install_btn.setObjectName("Ghost")
        row.addWidget(self.java_install_btn)
        layout.addLayout(row)
        self.java_status = self._muted("尚未探测。")
        layout.addWidget(self.java_status)

        mem_row = QHBoxLayout()
        mem_row.addWidget(QLabel("最大内存 (MB)："))
        self.memory_spin = QSpinBox()
        self.memory_spin.setRange(512, 65536)
        self.memory_spin.setSingleStep(256)
        self.memory_spin.setMinimumWidth(120)
        mem_row.addWidget(self.memory_spin)
        mem_row.addStretch(1)
        layout.addLayout(mem_row)

        self.java_detect_btn.clicked.connect(lambda: self.detect_java())
        self.java_manual_btn.clicked.connect(self._on_pick_java)
        self.java_install_btn.clicked.connect(self._on_auto_install_java)
        return card

    def _current_mc_version(self) -> str:
        """当前实例选中的 MC 版本（没选就给空，由 java_install 兜底到 21）。"""
        try:
            from .. import config as cfg_mod

            version = cfg_mod.get_active_instance(self.cfg).get("last_version") or ""
            if version:
                return str(version).split("-")[0]
            versions = (self.cfg.get("version") or {}).get("selected") or ""
            return str(versions)
        except Exception:  # noqa: BLE001
            return ""

    def _on_auto_install_java(self) -> None:
        """后台下载安装 Java，成功后直接写进 java.executable_path 并刷新下拉框。"""
        from .. import java_install
        from .. import config as cfg_mod

        mc_version = self._current_mc_version()
        major = java_install.recommended_major(mc_version)
        root = java_install.runtime_root(cfg_mod.project_root())
        self.java_install_btn.setEnabled(False)
        self.java_status.setText(f"正在准备 Java {major}（对应 MC {mc_version or '未选择'}）…")
        signals = self._java_signals

        def work() -> None:
            try:
                java_path = java_install.install(
                    major, root,
                    progress=lambda done, total, text: signals.found.emit([], f"{text}"),
                )
                self.cfg.setdefault("java", {})["executable_path"] = java_path
                cfg_mod.save_config(self.cfg)
                signals.found.emit([], f"Java {major} 已装好：{java_path}")
            except Exception as exc:  # noqa: BLE001
                signals.found.emit([], f"Java 安装失败：{type(exc).__name__}: {exc}")

        threading.Thread(target=work, daemon=True).start()

    def _build_download_card(self) -> QFrame:
        card, layout = self._card(
            "下载",
            "官方源最稳；国内网络慢时用 BMCLAPI 镜像。并发数越大越吃带宽，网络差时别调高。",
        )
        row = QHBoxLayout()
        row.addWidget(QLabel("版本下载源："))
        self.source_combo = QComboBox()
        for key, label in SOURCE_LABELS:
            self.source_combo.addItem(label, key)
        row.addWidget(self.source_combo)
        row.addSpacing(16)
        row.addWidget(QLabel("并发下载数："))
        self.concurrency_spin = QSpinBox()
        self.concurrency_spin.setRange(1, 8)
        self.concurrency_spin.setMinimumWidth(96)
        row.addWidget(self.concurrency_spin)
        row.addStretch(1)
        layout.addLayout(row)
        return card

    def _build_render_card(self) -> QFrame:
        card, layout = self._card(
            "渲染模式",
            "标准即可。只有老机器花屏、或切页/滚动异常时才需要换兼容或低配（这一项由渲染管线读取，两个界面共用同一份配置）。",
        )
        row = QHBoxLayout()
        row.addWidget(QLabel("渲染模式："))
        self.render_combo = QComboBox()
        for key, label in RENDER_LABELS:
            self.render_combo.addItem(label, key)
        row.addWidget(self.render_combo)
        row.addStretch(1)
        layout.addLayout(row)
        return card

    def _build_proxy_card(self) -> QFrame:
        card, layout = self._card(
            "网络代理（可选）",
            "只影响启动器自己的资源搜索与下载请求，不改系统代理。留空表示直连。",
        )
        row = QHBoxLayout()
        self.proxy_edit = QLineEdit()
        self.proxy_edit.setPlaceholderText("例如 http://127.0.0.1:7890（留空＝直连）")
        row.addWidget(self.proxy_edit, 1)
        layout.addLayout(row)
        return card

    # ---------------- 读取/写入配置 ----------------
    def reload_from_cfg(self) -> None:
        try:
            if hasattr(self, "update_edit"):
                self.update_edit.setText(
                    str((self.cfg.get("update") or {}).get("manifest_url") or ""))
        except Exception:  # noqa: BLE001
            pass
        cfg = self.cfg or {}
        download = cfg.get("download") or {}
        ui = cfg.get("ui") or {}
        launch = cfg.get("launch") or {}
        version = cfg.get("version") or {}

        saved_dir = str(download.get("install_game_dir") or "").strip()
        self.dir_edit.setText(saved_dir or disk_utils.default_install_dir(cfg))
        self.memory_spin.setValue(self._as_int(launch.get("memory_mb", 2048), 2048))
        self.concurrency_spin.setValue(self._as_int(download.get("concurrency", 4), 4))
        self._select(self.source_combo, str(version.get("source") or "official"))
        self._select(self.render_combo, str(ui.get("render_mode") or "standard"))
        self.proxy_edit.setText(str(download.get("proxy") or ""))
        try:
            if hasattr(self, "lang_combo"):
                idx = self.lang_combo.findData(str(ui.get("language") or "zh"))
                self.lang_combo.blockSignals(True)
                self.lang_combo.setCurrentIndex(idx if idx >= 0 else 0)
                self.lang_combo.blockSignals(False)
        except Exception:  # noqa: BLE001
            pass
        self.check_dir(quiet=True)

    @staticmethod
    def _as_int(value, fallback: int) -> int:
        try:
            return int(value)
        except Exception:  # noqa: BLE001
            return fallback

    @staticmethod
    def _select(combo: QComboBox, key: str) -> None:
        index = combo.findData(key)
        combo.setCurrentIndex(index if index >= 0 else 0)

    # ---------------- 目录 ----------------
    def _game_dir(self) -> str:
        # 这里保持“用户原样输入”：相对路径要能被 validate_game_dir 拒绝，
        # 而不是被 abspath 悄悄拼成当前工作目录下的路径。
        return self.dir_edit.text().strip().strip('"')

    def _on_default_dir(self) -> None:
        path, ok, reason = disk_utils.dedicated_dir_status()
        target = path if ok else disk_utils.fallback_dedicated_dir()
        self.dir_edit.setText(target)
        note = "" if ok else f"{reason}已改成回退位置。"
        self.dir_status.setText(note + "恢复默认位置；保存后生效。")

    def _on_browse_dir(self) -> None:
        if self._pick_dir is not None:
            chosen = self._pick_dir()
        else:
            chosen = QFileDialog.getExistingDirectory(self, "选择游戏目录", self.dir_edit.text().strip())
        if not chosen:
            return
        chosen = os.path.abspath(str(chosen).strip())
        if os.path.basename(chosen).lower() == ".minecraft" and not self._ask_use_dotminecraft(chosen):
            self.dir_status.setText("已取消：没有改用 .minecraft 目录。")
            return
        self.dir_edit.setText(chosen)
        self.check_dir(quiet=False)

    def _ask_use_dotminecraft(self, path: str) -> bool:
        question = (
            f"{path}\n\n这看起来是官方启动器的 .minecraft 目录。\n"
            "共用同一个目录时，两边装的版本/模组可能互相覆盖。确定用它吗？"
        )
        if self._confirm is not None:
            return bool(self._confirm(question))
        answer = QMessageBox.question(self, "确认使用 .minecraft 目录", question,
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return answer == QMessageBox.Yes

    def check_dir(self, quiet: bool = True) -> tuple[bool, str]:
        """校验目录可用性（不创建、不写盘），把结论显示在卡片里。"""
        path = self._game_dir()
        if not path:
            self.dir_status.setText("还没填游戏目录。")
            return False, "还没填游戏目录。"
        ok, message, norm = disk_utils.validate_game_dir(path, create=False)
        if ok and norm:
            others = disk_utils.detect_other_launcher_dir(norm)
            if others:
                message += f"注意：这个目录里有其他启动器的文件（{', '.join(others)}），不要和它们共用。"
        self.dir_status.setText(message)
        return ok, message

    # ---------------- Java ----------------
    def _on_pick_java(self) -> None:
        if self._pick_file is not None:
            chosen = self._pick_file()
        else:
            chosen = QFileDialog.getOpenFileName(self, "选择 java 可执行文件", "", "java（java;java.exe）;;所有文件 (*)")[0]
        if not chosen:
            return
        chosen = os.path.abspath(str(chosen).strip())
        info = java_detect.run_java_version(chosen)
        if not info:
            self.java_status.setText(f"这个文件没能跑出版本信息：{chosen}（确认是可执行的 java）。")
            return
        self.cfg.setdefault("java", {})["executable_path"] = chosen
        label = f"手动：Java {info.get('major')}（{info.get('version_text')}）"
        self.java_combo.insertItem(0, label, chosen)
        self.java_combo.setCurrentIndex(0)
        self.java_status.setText(f"已选择 {chosen}；保存后生效。")

    def detect_java(self) -> None:
        game_dir = self._game_dir() or None
        self.java_status.setText("正在探测 Java…")

        def work() -> None:
            try:
                found = java_detect.find_java_candidates(game_dir)
            except Exception as exc:  # noqa: BLE001
                found = []
                message = f"探测失败：{type(exc).__name__}"
            else:
                message = f"找到 {len(found)} 个可用 Java。" if found else "没找到 Java：可以手动选择 java.exe。"
            self._java_signals.found.emit(found, message)

        threading.Thread(target=work, daemon=True).start()

    def _apply_java_candidates(self, found: list, message: str) -> None:
        self._java_candidates = list(found or [])
        current = self.java_combo.currentData()
        self.java_combo.blockSignals(True)
        self.java_combo.clear()
        self.java_combo.addItem("（自动探测）", "")
        manual = str((self.cfg.get("java") or {}).get("executable_path") or "")
        if manual:
            self.java_combo.addItem(f"手动：{manual}", manual)
        for item in self._java_candidates:
            label = f"Java {item.get('major')} · {item.get('version_text')} · {item.get('path')}"
            self.java_combo.addItem(label, item.get("path"))
        index = self.java_combo.findData(current) if current else 0
        self.java_combo.setCurrentIndex(index if index >= 0 else 0)
        self.java_combo.blockSignals(False)
        self.java_status.setText(message)

    # ---------------- 保存 ----------------
    def collect(self) -> tuple[dict, list[str]]:
        """只做取值，不写盘；返回 (待写入的配置片段, 需要提示的问题)。"""
        notes: list[str] = []
        path = self._game_dir()
        ok, message, norm = disk_utils.validate_game_dir(path, create=False) if path else (False, "请选择游戏目录。", "")
        if not ok:
            # 校验不过就什么都不改，避免“提示失败但配置已被写脏”
            return {"ok": False, "path": path}, [message]
        ui = self.cfg.setdefault("ui", {})
        launch = self.cfg.setdefault("launch", {})
        version = self.cfg.setdefault("version", {})
        download = self.cfg.setdefault("download", {})
        java = self.cfg.setdefault("java", {})

        download["install_game_dir"] = norm or os.path.abspath(path)
        launch["memory_mb"] = int(self.memory_spin.value())
        download["concurrency"] = int(self.concurrency_spin.value())
        version["source"] = str(self.source_combo.currentData() or "official")
        ui["render_mode"] = str(self.render_combo.currentData() or "standard")
        proxy = self.proxy_edit.text().strip()
        download["proxy"] = proxy
        java["executable_path"] = str(self.java_combo.currentData() or "")
        return {"ok": ok, "path": norm or path}, notes

    def save(self) -> bool:
        info, notes = self.collect()
        if notes:
            self.feedback.setText("没有保存：" + notes[0])
            self.dir_status.setText(notes[0])
            return False
        try:
            cfg_mod.save_config(self.cfg)
        except Exception as exc:  # noqa: BLE001
            self.feedback.setText(f"保存失败：{exc}")
            return False
        try:
            from .. import modrinth

            modrinth.set_proxy_from_cfg(self.cfg)
        except Exception:  # noqa: BLE001
            pass
        concurrency = int(self.cfg.get("download", {}).get("concurrency", 4) or 4)
        self.concurrency_changed.emit(concurrency)
        self.feedback.setText(
            f"已保存：目录 {info['path']}；内存 {self.memory_spin.value()} MB；"
            f"并发 {concurrency}；下载源 {self.source_combo.currentText()}。"
        )
        self.saved.emit()
        return True


class JavaScanSignals(QObject):
    """后台探测 Java 的结果回主线程。"""

    found = Signal(object, str)
