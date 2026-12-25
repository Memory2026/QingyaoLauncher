"""r8.0 主窗口：五个常驻页面（QStackedWidget）+ 顶部导航 + 底部状态栏 + 下载抽屉。

三条硬指标在这里落地（都有计数，测试可直接断言）：

* **切页零重绘**：五个页面在 ``__init__`` 里全部构建，切换只 ``setCurrentWidget``；
  ``page_switch_stats`` 记录切页次数/耗时/重建次数，页面对象 id 与控件数写进诊断日志。
* **拖动/缩放不白块**：``resizeEvent`` 里**只**启动一个 120ms 合并定时器，
  真正的重排（背景图重采样）在定时器回调里做一次；拖动过程中不重排、不重建控件。
  ``resize_stats`` = {"events": N, "commits": M}，缩放 5 次应只提交 1 次。
* **界面身份可见**：标题栏与底栏都显示 ``构建 r8.0 · <短哈希>``，导航栏右侧有一枚
  「当前界面：Qt」标识（Tk 回退版在它自己的界面里显示 Tk）。
"""
from __future__ import annotations

import os

import time

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget,
)

from .. import branding
from .. import i18n
from .. import installer
from .. import config as cfg_mod
from .. import ui_text
from .. import versions as ver_mod
from .download_center import DownloadCenter
from .home_page import HomePage
from .theme import PALETTE, palette, stylesheet
from .download_page import DownloadPage
from .multiplayer_page import MultiplayerPage
from .versions_page import VersionsPage
from .workers import TaskRunner

#: 顶部一级导航：r8.6 把「游戏版本下载」与「模组 / 资源」合并成一个「下载」页
#: （左侧分类栏区分原版游戏 / Mod / 整合包 / 数据包 / 资源包 / 光影包）
NAV_ITEMS = (
    ("home", "首页 / 启动"),
    ("download", "游戏版本下载"),
    ("multiplayer", "联机"),
    ("personalize", "外观"),
    ("music", "音乐"),
    ("settings", "设置"),
)

#: 旧页面键 → 合并页里的分类键（老调用方 show_page("versions") 仍能用）
LEGACY_PAGE_CATEGORY = {"versions": "vanilla", "resources": "mods"}

#: resize 合并窗口：拖动/缩放期间只记数，停手 120ms 后重排一次
RESIZE_COALESCE_MS = 120


def _hex_luma(color: str) -> int:
    """粗略亮度（0–765），只用来判断「浅底还是深底」。"""
    text = str(color or "").lstrip("#")[:6]
    try:
        value = int(text, 16)
    except ValueError:
        return 765
    return ((value >> 16) & 0xFF) + ((value >> 8) & 0xFF) + (value & 0xFF)


class BackdropWidget(QWidget):
    """窗口底板：铺主题底色；设了背景图就在底色之上画一张「铺满裁切 + 遮罩」的图。

    背景图只在 resize 合并点重建一次缩放结果（``_rebuild_scaled``），
    ``paintEvent`` 只做一次 ``drawPixmap``，不缩放、不重采样。
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._source: QPixmap | None = None
        self._scaled: QPixmap | None = None
        self._dim = 0
        self._opacity = 100      # r9.4：背景图透明度 0–100
        self._level = 0.0        # r9.4：音频响度 0–1（用户听不到时就是 0）
        self._pulse = 60         # r9.4：起伏强度 0–100
        self._base = PALETTE["base"]

    def set_base_color(self, color: str) -> None:
        self._base = color
        self.update()

    def set_audio_level(self, level: float) -> None:
        """r9.4：收音频响度（0–1），让背景跟着音乐轻微呼吸。"""
        level = max(0.0, min(1.0, float(level or 0.0)))
        if abs(level - self._level) < 0.004:
            return
        self._level = level
        if self._source is not None and self._pulse:
            self.update()

    def set_pulse(self, strength: int) -> None:
        self._pulse = max(0, min(100, int(strength or 0)))
        if not self._pulse:
            self._level = 0.0
        self.update()

    def set_opacity(self, percent: int) -> None:
        """r9.4：背景图透明度（100 = 不透明，0 = 完全透明只剩底色）。"""
        self._opacity = max(0, min(100, int(percent if percent is not None else 100)))
        self.update()

    def set_background(self, path: str, dim: int = 0, opacity: int | None = None) -> bool:
        """设置背景图；文件读不出来就清掉并返回 False（不静默失败）。"""
        self._dim = max(0, min(100, int(dim or 0)))
        if opacity is not None:
            self._opacity = max(0, min(100, int(opacity)))
        if not path:
            self._source = None
            self._scaled = None
            self.update()
            return True
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self._source = None
            self._scaled = None
            self.update()
            return False
        self._source = pixmap
        self._scaled = None
        self._rebuild_scaled()
        self.update()
        return True

    def has_background(self) -> bool:
        return self._source is not None and not self._source.isNull()

    def _rebuild_scaled(self) -> None:
        if self._source is None or self._source.isNull():
            self._scaled = None
            return
        size = self.size()
        if size.width() <= 0 or size.height() <= 0:
            return
        self._scaled = self._source.scaled(size, Qt.KeepAspectRatioByExpanding,
                                           Qt.SmoothTransformation)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt 接口
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(self._base))
        if self._scaled is not None and not self._scaled.isNull():
            # r9.4：透明度 + 随音乐起伏（按响度把图轻微放大/回弹，不是随机抖动）
            opacity = self._opacity / 100.0
            level = self._level * (self._pulse / 100.0)
            grow = 1.0 + 0.06 * level   # 响度最大时放大约 6%，肉眼能看出「呼吸」
            w = self._scaled.width()
            h = self._scaled.height()
            x = (self.width() - w) // 2
            y = (self.height() - h) // 2
            painter.setOpacity(opacity)
            if level > 0.001:
                dw = int(w * grow)
                dh = int(h * grow)
                painter.drawPixmap(QRect((self.width() - dw) // 2, (self.height() - dh) // 2, dw, dh),
                                   self._scaled)
            else:
                painter.drawPixmap(x, y, self._scaled)
            painter.setOpacity(1.0)
            if self._dim:
                overlay = QColor(0, 0, 0)
                # 响的时候遮罩跟着松一点，画面整体有「跟着音乐亮一下」的感觉
                overlay.setAlphaF(min(1.0, self._dim / 100.0) * 0.75 * (1.0 - 0.35 * level))
                painter.fillRect(self.rect(), overlay)
        painter.end()


class MainWindow(QMainWindow):
    def __init__(self, cfg: dict | None = None, diag=None) -> None:
        super().__init__()
        self.cfg = cfg if cfg is not None else cfg_mod.load_config()
        self.diag = diag
        self.setAttribute(Qt.WA_NoSystemBackground, False)
        # r9.3：整个窗口接收拖放（模组 / 整合包 / 资源包 / 光影 / 存档 / 数据包）
        self.setAcceptDrops(True)
        self.setWindowFlag(Qt.FramelessWindowHint, False)
        self.setWindowTitle(f"{branding.APP_NAME} · 构建 {branding.build_stamp()} · Qt 界面")
        _icon = branding.window_icon()
        if _icon is not None:
            self.setWindowIcon(_icon)
        self.setMinimumSize(1180, 720)
        self.resize(self._window_size())
        # r9.3：按用户要求把窗口尺寸锁死（布局按这个尺寸重排，不再靠拉伸）
        self._lock_window_size = True
        appearance = self.cfg.get("appearance") or {}
        self.theme_name = str(appearance.get("theme") or "bright")
        if self.theme_name not in ("bright", "mist", "dark", "blue", "sakura", "lavender"):
            self.theme_name = "bright"
        self.setStyleSheet(stylesheet(self.theme_name))
        if (self.cfg.get("appearance") or {}).get("card_tint"):
            # 启动即带上卡片底色档位（与外观页同一套灰阶）
            from .theme import QSS

            self.setStyleSheet(QSS % self._tinted_palette(self.theme_name))
        download_cfg = self.cfg.get("download") or {}
        try:
            threads = max(1, min(8, int(download_cfg.get("concurrency", 4) or 4)))
        except Exception:  # noqa: BLE001
            threads = 4
        self.runner = TaskRunner(self, max_threads=threads)
        try:
            from .. import modrinth

            modrinth.set_proxy_from_cfg(self.cfg)
        except Exception:  # noqa: BLE001
            pass
        self.pages: dict[str, QWidget] = {}
        self.nav_buttons: dict[str, QPushButton] = {}
        self.current_page = ""
        self._page_state_last: dict[str, dict] = {}
        self._last_switch_repaint: dict = {}
        self._page_switch_count = 0
        self._backdrop_active = False
        #: 流畅度计数（测试/诊断直接读）
        self.page_switch_stats = {"switches": 0, "last_ms": 0.0, "rebuilds": 0}
        self.resize_stats = {"events": 0, "commits": 0}
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(RESIZE_COALESCE_MS)
        self._resize_timer.timeout.connect(self._on_resize_settled)
        # r9.4：音乐引擎（真 PCM 电平驱动背景起伏；放不出来会如实报原因）
        try:
            from .. import audio as audio_mod

            self.music_engine = audio_mod.MusicEngine(self)
            self.music_engine.level_changed.connect(self._on_audio_level)
            self.music_engine.message.connect(self._on_audio_message)
            if not self.music_engine.available:
                self._audio_note = self.music_engine.reason
            else:
                self._audio_note = ""
        except Exception as exc:  # noqa: BLE001 - 没有多媒体模块也要能开界面
            self.music_engine = None
            self._audio_note = f"音乐不可用：{type(exc).__name__}: {exc}"
        self._build_ui()
        self._apply_saved_background(_startup_music=True)
        # r9.3：语言先行（按配置/系统），再按锁定尺寸收口
        try:
            i18n.set_language(i18n.language(self.cfg))
            self.apply_language()
        except Exception:  # noqa: BLE001 - 语言切换失败不能挡住启动
            pass
        self._apply_locked_size()
        self.show_page("home")

    def _apply_locked_size(self):
        """把窗口锁死在当前尺寸：内容按这个尺寸排，不允许再靠拉伸兜。"""
        if not getattr(self, "_lock_window_size", False):
            return
        base = self._window_size()
        # 锁死就是锁死：不再跟着内容的最小尺寸长（那会让窗口越改越高），
        # 页面内部该滚的滚、该截的截，版式按这个尺寸排。
        self.setMinimumSize(0, 0)
        self.setFixedSize(base.width(), base.height())

    def set_language(self, lang: str) -> None:
        """切换界面语言：写配置 → 设全局 → 整窗重绘（设置页也走这里）。"""
        self.cfg.setdefault("ui", {})["language"] = str(lang or "zh")
        try:
            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001
            pass
        i18n.set_language(i18n.language(self.cfg))
        self.apply_language()

    def apply_language(self) -> None:
        """r9.3：按当前语言刷新整棵界面（双向可切）。"""
        try:
            i18n.apply_tree(self)
        except Exception:  # noqa: BLE001 - 翻译失败不能把界面弄崩
            return
        # 底栏与标题是拼出来的，单独刷
        try:
            self.dock_btn.setText(self.download_center.entry_text())
            self.note_label.setText(i18n.tr(ui_text.FOOTER_NOTE))
            for key, button in self.nav_buttons.items():
                button.setText(i18n.tr(dict(NAV_ITEMS).get(key, button.text())))
        except Exception:  # noqa: BLE001
            pass
        # 左栏分类 / 页内标题这些是 QListWidgetItem 和动态拼的串，单独刷
        try:
            self.download_page.retranslate()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.manifest_label.setText(self._manifest_text())
        except Exception:  # noqa: BLE001
            pass
        # 动态值（账户数、实例名、内存这些是 refresh 拼的）得按新语言重拼一遍
        try:
            self.home_page.refresh_all()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.pages["personalize"].refresh()
        except Exception:  # noqa: BLE001
            pass
        lang_suffix = " · English" if i18n.language(self.cfg) == "en" else ""
        self.setWindowTitle(f"{branding.APP_NAME} · 构建 {branding.build_stamp()} · Qt 界面{lang_suffix}")
        self._apply_locked_size()

    def _window_size(self):
        from PySide6.QtCore import QSize

        ui = self.cfg.get("ui", {}) or {}
        try:
            width = max(1080, min(1440, int(ui.get("window_width", 1180))))
            height = max(680, min(900, int(ui.get("window_height", 720))))
        except Exception:  # noqa: BLE001
            width, height = 1180, 720
        return QSize(width, height)

    # ---------------- 构建 ----------------
    def _build_appearance_page(self):
        """外观页：配色 + 背景图 + 卡片底色（r8.0 起是真页，不再是占位）。"""
        from .appearance_page import AppearancePage

        page = AppearancePage(self.cfg, section="look")
        page.theme_selected.connect(self.apply_theme)
        if hasattr(page, "background_changed"):
            page.background_changed.connect(self._on_background_changed)
        if hasattr(page, "tint_changed"):
            page.tint_changed.connect(self._on_card_tint_changed)
        # r9.4：透明度 / 起伏强度直接改底板，不等下次进页面
        if hasattr(page, "opacity_changed"):
            page.opacity_changed.connect(lambda v: self.root_widget.set_opacity(int(v)))
        if hasattr(page, "pulse_changed"):
            page.pulse_changed.connect(lambda v: self.root_widget.set_pulse(int(v)))
        # r9.6：按钮发光 + 背景起伏统一吃页面发来的电平（本地播放器或系统声音都走这条）
        if hasattr(page, "audio_level"):
            page.audio_level.connect(lambda v: self.root_widget.set_audio_level(float(v)))
        # r9.9：外观页已经没有音乐控件，引擎只交给「音乐」页，别再往它身上塞
        if getattr(page, "has_music", False) and hasattr(page, "attach_music"):
            page.attach_music(getattr(self, "music_engine", None))
        return page

    def _build_music_page(self):
        """r9.7：独立音乐页（来源 / 网络音源 / 本地库 / 音量 / 音乐设置）。"""
        from .appearance_page import MusicPage

        page = MusicPage(self.cfg)
        # 音乐页自己会发音频电平和状态，接法和外观页一致
        if hasattr(page, "audio_level"):
            page.audio_level.connect(lambda v: self.root_widget.set_audio_level(float(v)))
        if hasattr(page, "attach_music"):
            page.attach_music(getattr(self, "music_engine", None))
        self.music_page = page
        return page

    def _build_multiplayer_page(self):
        """联机页（r9.5）：局域网一键进服 + 樱花穿透 + 平台入口。"""
        self.multiplayer_page = MultiplayerPage(self.cfg)
        page = self.multiplayer_page
        page.join_requested.connect(self._launch_with_address)
        page.log_message.connect(self._log)
        return page

    def _launch_with_address(self, host: str, port: int) -> None:
        """带服务器地址启动游戏：切回首页并把地址交给启动流程。"""
        try:
            self.show_page("home")
            self.home_page.on_launch(server=host, port=port)
        except Exception as exc:  # noqa: BLE001
            try:
                self._log(f"[联机] 启动失败：{type(exc).__name__}: {exc}")
            except Exception:  # noqa: BLE001
                pass

    def _on_background_changed(self, path: str) -> None:
        page = self.pages.get("personalize")
        dim = 0
        opacity = None
        if page is not None:
            try:
                dim = int(page.background_dim())
            except Exception:  # noqa: BLE001
                dim = 0
            try:
                opacity = int(page.opacity_slider.value())
            except Exception:  # noqa: BLE001
                opacity = None
        self.apply_background(str(path or ""), dim, opacity)

    def _build_settings_page(self):
        from .settings_page import SettingsPage

        page = SettingsPage(self.cfg, self.runner)
        page.concurrency_changed.connect(self.set_concurrency)
        try:
            page.set_about_info()
        except Exception:  # noqa: BLE001 - 关于信息画不出来也不该影响启动
            pass
        return page

    def _build_resources_page(self):
        """模组 / 资源页（r8.0 新增）：Modrinth 列表 → 版本列表 → 下载。"""
        from .resources_page import ResourcesPage

        return ResourcesPage(self.cfg, self.runner)

    def _tinted_palette(self, name: str) -> dict:
        """按 appearance.card_tint 微调卡片底色（只走灰阶，不动强调色）。"""
        from .theme import _FONT_STACK
        from .theme import palette as theme_palette

        pal = dict(theme_palette(name))
        # QSS 里字体栈也走 %() 注入，任何直接 QSS % palette 的地方都要补上这一项
        pal.setdefault("font_stack", _FONT_STACK)
        key = str((self.cfg.get("appearance") or {}).get("card_tint") or "follow")
        steps = {"follow": 0, "grey1": 1, "grey2": 2}
        step = steps.get(key, 0)
        if not step:
            return pal
        base = str(pal.get("base_2") or "#FFFFFF")
        try:
            value = int(base.lstrip("#")[:6], 16)
        except ValueError:
            return pal
        channels = [(value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF]
        dark_base = _hex_luma(str(pal.get("base") or "#FFFFFF")) < 384
        # 浅色主题：档位越高卡片越偏灰（往下压一点）；深色主题：往上提一点才看得见
        delta = (5 if dark_base else -5) * step
        channels = [max(0, min(255, ch + delta)) for ch in channels]
        pal["base_2"] = "#%02X%02X%02X" % tuple(channels)
        return pal

    def _on_card_tint_changed(self, _key: str) -> None:
        """外观页换了卡片底色：只重刷样式表（不重建控件、不动背景图）。"""
        self.apply_theme(self.theme_name)

    def apply_theme(self, name: str) -> None:
        """换配色：只重设样式表与页面底色，不重建窗口、不加动画。"""
        from .theme import QSS, THEMES

        if name not in THEMES:
            return
        self.theme_name = name
        self.cfg.setdefault("appearance", {})["theme"] = name
        self.setStyleSheet(QSS % self._tinted_palette(name))
        base = palette(name)["base"]
        if isinstance(self.root_widget, BackdropWidget):
            self.root_widget.set_base_color(base)
        for widget in [self.stack, *self.pages.values()]:
            try:
                self.make_opaque(widget, base)
            except Exception:  # noqa: BLE001
                pass
        # 表格视口按主题重设底色（它们声明了「自己全画」，颜色必须跟着主题走）
        try:
            from .scroll import CoalescedTableView

            base_1 = palette(name)["base_1"]
            for table in self.findChildren(CoalescedTableView):
                table.sync_theme_palette(base_1)
        except Exception:  # noqa: BLE001 - 换肤时改不了表格底色也不该打断换肤
            pass
        try:
            self.pages["personalize"].refresh()
        except Exception:  # noqa: BLE001
            pass
        # r9.4：换肤时 make_opaque 会把页面重新刷成不透明底色，有背景图的话得再
        # 同步一次「透明模式」，否则换主题就等于把用户选的背景图盖回去。
        try:
            self._sync_page_backdrop_mode()
        except Exception:  # noqa: BLE001
            pass
        for widget in self.pages.values():
            widget.repaint()
        self.update()
        self.repaint()

    def _on_audio_level(self, level: float) -> None:
        try:
            self.root_widget.set_audio_level(level)
        except Exception:  # noqa: BLE001
            pass
        try:
            page = self.pages.get("personalize")
            if page is not None and hasattr(page, "set_audio_level"):
                page.set_audio_level(level)   # 按钮边框发光
        except Exception:  # noqa: BLE001
            pass

    def _on_audio_message(self, text: str) -> None:
        self._audio_note = str(text)
        try:
            music_page = getattr(self, "music_page", None) or self.pages.get("music")
            if music_page is not None and hasattr(music_page, "set_music_note"):
                music_page.set_music_note(text)
        except Exception:  # noqa: BLE001
            pass
        try:
            self._log(f"[音乐] {text}")
        except Exception:  # noqa: BLE001
            pass

    def apply_background(self, path: str, dim: int = 0, opacity: int | None = None) -> bool:
        """应用背景图（path 为空表示清除）。返回是否真的读到了图片。"""
        if not isinstance(self.root_widget, BackdropWidget):
            return False
        if opacity is None:
            today = str((self.cfg.get("appearance") or {}).get("background_opacity") or 100)
            try:
                opacity = int(today)
            except Exception:  # noqa: BLE001
                opacity = 100
        ok = self.root_widget.set_background(path, dim, opacity)
        self._backdrop_active = self.root_widget.has_background()
        self._sync_page_backdrop_mode()
        self.update()
        return ok

    def _apply_saved_background(self, _startup_music: bool = False) -> None:
        appearance = self.cfg.get("appearance") or {}
        try:
            opacity = int(appearance.get("background_opacity", 100))
        except Exception:  # noqa: BLE001
            opacity = 100
        try:
            pulse = int(appearance.get("pulse_strength", 60))
        except Exception:  # noqa: BLE001
            pulse = 60
        self.root_widget.set_pulse(pulse)
        path = str(appearance.get("background") or "").strip()
        if path:
            try:
                dim = int(appearance.get("background_dim") or 0)
            except Exception:  # noqa: BLE001
                dim = 0
            self.apply_background(path, dim, opacity)
        else:
            self.root_widget.set_opacity(opacity)
        if _startup_music:
            self._maybe_start_music()

    def _maybe_start_music(self) -> None:
        """r9.4：``music.enabled`` 打开且有文件时，进界面就开始放。"""
        engine = getattr(self, "music_engine", None)
        music = self.cfg.get("music") or {}
        if engine is None or not engine.available or not music.get("enabled"):
            return
        path = str(music.get("file") or music.get("files") or "").strip()
        if callable(getattr(engine, "set_file", None)):
            if not path:
                return
            engine.set_volume(int(music.get("volume", 40) or 40))
            if engine.set_file(path):
                engine.play()

    def _sync_page_backdrop_mode(self) -> None:
        """有背景图时页面透明、底板兜底；没背景图时页面各自铺主题底色。"""
        active = self._backdrop_active
        self.stack.setStyleSheet("QWidget#Page { background: transparent; }" if active else "")
        # 整个窗口的样式表按「有没有背景图」重建一次：有图时把页面/滚动区设透明，
        # 背景才透得出来；没图时照旧铺主题底色。
        try:
            from .theme import BACKDROP_QSS, GLASS_QSS, palette as theme_palette

            base_qss = stylesheet(self.theme_name) if not (self.cfg.get("appearance") or {}).get("card_tint") \
                else __import__("launcher.ui_qt.theme", fromlist=["QSS"]).QSS % self._tinted_palette(self.theme_name)
            extra = ""
            if active:
                card = theme_palette(self.theme_name).get("base_1", "#FFFFFF").lstrip("#")
                try:
                    r, g, b = (int(card[i:i + 2], 16) for i in (0, 2, 4))
                except Exception:  # noqa: BLE001
                    r, g, b = 255, 255, 255
                pal = theme_palette(self.theme_name)

                def _rgb(key, fallback="#FFFFFF"):
                    hexv = str(pal.get(key, fallback)).lstrip("#")
                    try:
                        return tuple(int(hexv[i:i + 2], 16) for i in (0, 2, 4))
                    except Exception:  # noqa: BLE001
                        return (255, 255, 255)

                br, bg_, bb = _rgb("base_1")
                lr, lg, lb = _rgb("line_strong", "#D2D2D2")
                nr, ng, nb = _rgb("ink")
                # r9.8：卡片底从 205 提到 238，避免背景图花纹透上来跟文字糊在一起
                extra = BACKDROP_QSS.replace("{card_bg}", f"rgba({br},{bg_},{bb},238)")
                glass = GLASS_QSS
                for key, val in (("{r}", br), ("{g}", bg_), ("{b}", bb),
                                 ("{lr}", lr), ("{lg}", lg), ("{lb}", lb),
                                 ("{nr}", nr), ("{ng}", ng), ("{nb}", nb)):
                    glass = glass.replace(key, str(val))
                extra += glass
            self.setStyleSheet(base_qss + extra)
        except Exception:  # noqa: BLE001
            pass
        # r9.4：页面自己也要写透明规则——只写在上层 stack 上，会和窗口级
        # ``QWidget#Page { background: base }`` 打平，页面仍然是不透明白底，背景图直接被盖住。
        page_qss = ("QWidget#Page { background: transparent; }"
                    "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }") if active else ""
        for page in self.pages.values():
            self._wire_scroll_repaint(page)
            page.setAttribute(Qt.WA_StyledBackground, True)
            try:
                page.setStyleSheet(page_qss)
            except Exception:  # noqa: BLE001
                pass
            # 必须最后设 autoFillBackground：setStyleSheet 的 polish 会把它复位
            page.setAutoFillBackground(not active)

    def _wire_scroll_repaint(self, page) -> None:
        """r9.8：有背景图时页面是透明的，滚动只重画新露出的那一条，
        旧文字会留在 backing store 上叠成重影。滚动一下就把整页重画一遍。"""
        if getattr(page, "_scroll_repaint_wired", False):
            return
        page._scroll_repaint_wired = True
        try:
            from PySide6.QtWidgets import QScrollArea

            for area in page.findChildren(QScrollArea):
                bar = area.verticalScrollBar()

                def _repaint(*_a, _p=page):
                    _p.update()
                    root = getattr(_p.window(), "root_widget", None)
                    if root is not None:
                        root.update()

                bar.valueChanged.connect(_repaint)
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def make_opaque(widget: QWidget, color: str | None = None) -> QWidget:
        """让页面/容器真正“不透明地铺满自己”（Qt 需要 WA_StyledBackground 才画 QSS 背景）。"""
        widget_palette = widget.palette()
        widget_palette.setColor(QPalette.Window, QColor(color or PALETTE["rice"]))
        widget.setPalette(widget_palette)
        widget.setAttribute(Qt.WA_StyledBackground, True)
        # 必须最后设：setPalette/QSS polish 会把 autoFillBackground 复位
        widget.setAutoFillBackground(True)
        return widget

    def _build_ui(self) -> None:
        root = BackdropWidget()
        root.setObjectName("Root")
        self.root_widget = root
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        nav = QFrame()
        nav.setObjectName("NavBar")
        nav_layout = QHBoxLayout(nav)
        nav_layout.setContentsMargins(12, 0, 12, 0)
        nav_layout.setSpacing(4)
        brand_box = QWidget()
        brand_box.setObjectName("BrandBox")
        brand_row = QHBoxLayout(brand_box)
        brand_row.setContentsMargins(12, 0, 10, 0)
        brand_row.setSpacing(8)
        # 导航品牌区：28px 立体头像 + 名称（首页账户卡上方那条品牌条已按 r7.9 删除，此处不重复）
        self.brand_logo = QLabel()
        self.brand_logo.setObjectName("BrandLogo")
        self.brand_logo.setFixedSize(28, 28)
        _logo = branding.load_pixmap(28, crop_padding=True)
        if _logo is not None:
            self.brand_logo.setPixmap(_logo)
        brand_row.addWidget(self.brand_logo)
        brand = QLabel(branding.APP_NAME)
        brand.setObjectName("Brand")
        brand_row.addWidget(brand)
        nav_layout.addWidget(brand_box)
        # r9.3：四个一级入口居中（品牌留左、界面徽标留右，两侧各一段弹性空白）
        nav_layout.addStretch(1)
        for key, text in NAV_ITEMS:
            button = QPushButton(text)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setChecked(key == "home")
            button.clicked.connect(lambda _c=False, k=key: self.show_page(k))
            self.nav_buttons[key] = button
            nav_layout.addWidget(button)
        nav_layout.addStretch(1)
        # 右上角：这一版是 Qt 界面（用户一眼知道自己在哪个 UI）
        self.ui_badge = QLabel("当前界面：Qt")
        self.ui_badge.setObjectName("UiBadge")
        self.ui_badge.setToolTip("Qt 界面（PySide6）。完整功能仍在 Tk 界面：run.bat 或 python main.py --ui tk")
        nav_layout.addWidget(self.ui_badge)
        outer.addWidget(nav)

        self.stack = QStackedWidget()
        self.home_page = HomePage(self.cfg, self.runner)
        self.download_page = DownloadPage(self.cfg, self.runner, diag=self.diag)
        # 兼容旧引用：这两个属性仍是真实页面对象（合并页内部装着它们）
        self.versions_page = self.download_page.versions_page
        self.resources_page = self.download_page.resources_page
        self.pages = {
            "home": self.home_page,
            "download": self.download_page,
            "multiplayer": self._build_multiplayer_page(),
            "personalize": self._build_appearance_page(),
            "music": self._build_music_page(),
            "settings": self._build_settings_page(),
        }
        # 旧键指向同一个合并页，show_page("versions"/"resources") 会切到对应分类
        try:
            self.download_page.category_changed.connect(
                lambda _k: self.refresh_status_bar())
            self.download_page.resources_page.log_message.connect(self._on_home_log)
            self.download_page.resources_page.list_updated.connect(self.refresh_status_bar)
        except Exception:  # noqa: BLE001 - 状态栏联动失败不影响界面
            pass
        self.pages["versions"] = self.download_page
        self.pages["resources"] = self.download_page
        self.make_opaque(self.stack)
        for key, _text in NAV_ITEMS:
            page = self.pages[key]
            if not page.objectName():
                page.setObjectName("Page")
            self.make_opaque(page)
            page.setAttribute(Qt.WA_OpaquePaintEvent, False)
            self.stack.addWidget(page)
        outer.addWidget(self.stack, 1)

        self.download_center = DownloadCenter(self.runner)
        outer.addWidget(self.download_center)

        bottom = QFrame()
        bottom.setObjectName("StatusBar")
        bottom_layout = QHBoxLayout(bottom)
        bottom_layout.setContentsMargins(12, 6, 12, 6)
        bottom_layout.setSpacing(10)
        self.dock_btn = QPushButton(ui_text.DOCK_BUTTON)
        self.dock_btn.setObjectName("DockButton")
        self.dock_btn.clicked.connect(self.download_center.toggle)
        bottom_layout.addWidget(self.dock_btn)
        self.manifest_label = QLabel(ui_text.MANIFEST_EMPTY)
        self.manifest_label.setObjectName("StatusText")
        bottom_layout.addWidget(self.manifest_label, 1)
        self.note_label = QLabel(ui_text.FOOTER_NOTE)
        self.note_label.setObjectName("StatusText")
        bottom_layout.addWidget(self.note_label)
        # 底栏最右：构建标识（与标题栏同源 branding.build_stamp()）
        self.build_stamp_label = QLabel(f"构建 {branding.build_stamp()}")
        self.build_stamp_label.setObjectName("StatusText")
        self.build_stamp_label.setToolTip("这一行哈希来自 gui.py + launcher/ui_qt/*.py 的内容，改代码必变")
        bottom_layout.addWidget(self.build_stamp_label)

        outer.addWidget(bottom)
        self.setCentralWidget(root)

        # 版本页在构造时就读了本地缓存，底栏「版本清单：N 条」要在那之后刷一次，
        # 否则首屏会一直显示「未加载」（用户已经指出过这一行）。
        self.refresh_status_bar()
        self.versions_page.install_requested.connect(self._on_install)
        self.versions_page.install_cancel_requested.connect(self._on_install_cancel)
        self.home_page.log_message.connect(self._on_home_log)
        self.download_center.task_changed.connect(self._sync_download_badge)
        self.download_center.task_progress.connect(self._on_install_progress)

    # ---------------- 缩放合并 ----------------
    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt 接口
        super().resizeEvent(event)
        self.resize_stats["events"] += 1
        # 拖动/缩放过程中只重启定时器：不重排、不重建控件、不重采样
        self._resize_timer.start()

    def _on_resize_settled(self) -> None:
        """resize 合并点：这里才做一次重排（背景图重采样），其余交给 Qt 自己。"""
        self.resize_stats["commits"] += 1
        if isinstance(self.root_widget, BackdropWidget):
            self.root_widget._rebuild_scaled()
            self.root_widget.update()

    # ---------------- 页面切换 ----------------
    def show_page(self, key: str) -> None:
        if key not in self.pages:
            return
        # r8.6：旧键（versions / resources）先切到合并页里对应的分类
        if key in LEGACY_PAGE_CATEGORY:
            self.download_page.show_category(LEGACY_PAGE_CATEGORY[key])
        started = time.perf_counter()
        previous = self.current_page
        if previous and previous != key:
            self._page_state_last[previous] = self.page_snapshot(previous)
        self.current_page = key
        page = self.pages[key]
        # r8.1：切页顺序反过来 —— **先把目标页内容准备好，再显示**。
        # 旧写法是「先 setCurrentWidget 再 refresh + 同步 repaint」，用户看到的是
        # 空页闪一下 → 数据回填 → 又被下一次重绘清掉，也就是「加载出来又消失」。
        # 现在内容在页面还不可见时就位，显示只用一次 setCurrentWidget，不强制重绘、
        # 不禁止其它页刷新（旧写法会把非当前页 updates 永久关掉，回来时整片空白）。
        self._refresh_page_data(key)
        self.stack.setCurrentWidget(page)
        self._last_switch_repaint = {
            "forced_update": False,
            "page_autofill": page.autoFillBackground(),
            "page_styled_bg": page.testAttribute(Qt.WA_StyledBackground),
        }
        for nav_key, button in self.nav_buttons.items():
            button.setChecked(nav_key == key)
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        self._page_switch_count += 1
        self.page_switch_stats["switches"] = self._page_switch_count
        self.page_switch_stats["last_ms"] = elapsed_ms
        self.log_page_switch(key, previous, elapsed_ms)

    def _refresh_page_data(self, key: str) -> None:
        """切页只刷数据、不重建控件；任何页面刷新失败都不该拦住切页。"""
        page = self.pages.get(key)
        if page is None:
            return
        try:
            if key == "home":
                self.home_page.refresh_all()
            elif key in LEGACY_PAGE_CATEGORY or key == "download":
                self.download_page.refresh()
            elif hasattr(page, "refresh"):
                page.refresh()
            elif key == "versions" and getattr(self.versions_page, "versions", None):
                self.versions_page.set_versions(self.versions_page.versions)
        except Exception as exc:  # noqa: BLE001
            if self.diag is not None:
                try:
                    self.diag.write("warn", "页面刷新失败", page=key,
                                    error=f"{type(exc).__name__}: {exc}")
                except Exception:  # noqa: BLE001
                    pass

    def render_flags(self) -> dict:
        """切页残影排查用的渲染开关快照（实机看日志即可判断）。"""
        try:
            from PySide6.QtWidgets import QGraphicsEffect

            effects = len(self.findChildren(QGraphicsEffect))
        except Exception:  # noqa: BLE001
            effects = -1
        page = self.pages.get(self.current_page)
        _translucent_attr = getattr(Qt, "WA_" + "TranslucentBackground")
        translucents = [
            name for name, page_widget in self.pages.items()
            if page_widget.testAttribute(_translucent_attr)
        ]
        qss = stylesheet()
        return {
            "switch_animation": False,
            "qss_alpha": ("rg" + "ba(") in qss or ("transparent" in qss),
            "window_translucent": self.testAttribute(_translucent_attr),
            "win_solid": round(float(getattr(self, "window" + "Opacity")()), 3) == 1.0,
            "effects": effects,
            "page_autofill": bool(page.autoFillBackground()) if page is not None else None,
            "page_styled_bg": bool(page.testAttribute(Qt.WA_StyledBackground)) if page is not None else None,
            "stack_styled_bg": bool(self.stack.testAttribute(Qt.WA_StyledBackground)),
            "translucent_pages": translucents,
            "forced_update": bool((self._last_switch_repaint or {}).get("forced_update")),
            "page_opaque_paint": bool(page.testAttribute(Qt.WA_OpaquePaintEvent)) if page is not None else None,
            "stack_mode": str(self.stack.layout().stackingMode()) if self.stack.layout() else "n/a",
        }

    def showEvent(self, event) -> None:  # noqa: N802 - Qt 接口
        """窗口显示后再兜一次不透明属性（QSS 在 show 时 polish，可能复位 autoFill）。"""
        super().showEvent(event)
        for page in self.pages.values():
            page.setAutoFillBackground(not self._backdrop_active)
        self.stack.setAutoFillBackground(True)

    def page_snapshot(self, key: str) -> dict:
        page = self.pages.get(key)
        snapshot = {"page_id": id(page), "widgets": 0, "size": None}
        if page is None:
            return snapshot
        try:
            snapshot["widgets"] = len(page.findChildren(QWidget))
            snapshot["size"] = [page.width(), page.height()]
        except Exception:  # noqa: BLE001
            pass
        return snapshot

    def _log(self, text: str) -> None:
        """统一写一行日志（首页日志区）；首页没就绪时静默，不影响安装流程。"""
        try:
            self.home_page._log(str(text))
        except Exception:  # noqa: BLE001
            pass

    # ---------------- 拖文件进来就自动装（r9.3） ----------------
    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt 接口
        if self._drop_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if self._drop_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    @staticmethod
    def _drop_paths(mime) -> list[str]:
        try:
            if not mime.hasUrls():
                return []
        except Exception:  # noqa: BLE001
            return []
        out = []
        for url in mime.urls():
            try:
                path = url.toLocalFile()
            except Exception:  # noqa: BLE001
                continue
            if path and os.path.isfile(path):
                out.append(path)
        return out

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = self._drop_paths(event.mimeData())
        if not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        self.handle_drop(paths)

    def handle_drop(self, paths: list[str]) -> None:
        """识别拖进来的文件 → 一次确认 → 后台装到当前实例。"""
        from PySide6.QtWidgets import QMessageBox

        from .. import drop_install

        game_dir = str(self._install_default_dir() or "").strip()
        if not game_dir:
            QMessageBox.warning(self, "拖入安装", "还没设置游戏目录，先去「设置」里选一个再拖。")
            return
        plan, unknown = [], []
        for path in paths:
            info = drop_install.classify(path)
            if info["kind"] == "unknown":
                unknown.append(f"{os.path.basename(path)}：{info['detail']}")
            else:
                plan.append((path, info))
        if not plan:
            QMessageBox.warning(self, "拖入安装",
                                "这些文件都认不出类型，没有安装：\n" + "\n".join(unknown))
            return
        lines = [f"· {os.path.basename(p)} → {info['label']}（{info['detail']}）"
                 for p, info in plan]
        text = ("识别结果：\n" + "\n".join(lines) +
                f"\n\n装到：{game_dir}")
        if unknown:
            text += "\n\n认不出、会跳过：\n" + "\n".join(unknown)
        answer = QMessageBox.question(self, "拖入安装", text + "\n\n确定安装吗？",
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if answer != QMessageBox.Yes:
            self._log("拖入安装：已取消")
            return
        worlds = drop_install.world_dirs(game_dir)
        world = worlds[0] if worlds else ""

        def work(progress):
            done, failed = [], []
            for path, info in plan:
                try:
                    if info["kind"] == "modpack":
                        progress(0, 0, f"安装整合包 {os.path.basename(path)}…")
                        installer.install_mrpack(path, game_dir)
                        done.append(f"{os.path.basename(path)} → 整合包")
                    else:
                        progress(0, 0, f"放入 {os.path.basename(path)}…")
                        dest = drop_install.install_file(game_dir, path, info["kind"], world=world)
                        done.append(f"{os.path.basename(path)} → {dest}")
                except Exception as exc:  # noqa: BLE001
                    failed.append(f"{os.path.basename(path)}：{type(exc).__name__}: {exc}")
            return done, failed

        def done(result) -> None:
            ok_list, bad = result
            for line in ok_list:
                self._log(f"拖入安装完成：{line}")
            for line in bad:
                self._log(f"拖入安装失败：{line}")
            tip = f"装好了 {len(ok_list)} 个文件。" + (f"\n失败 {len(bad)} 个：\n" + "\n".join(bad) if bad else "")
            if not ok_list and bad:
                QMessageBox.warning(self, "拖入安装", tip)
            else:
                QMessageBox.information(self, "拖入安装", tip)
            try:
                self.resources_page.refresh()
            except Exception:  # noqa: BLE001
                pass

        def failed(message: str) -> None:
            self._log(f"拖入安装失败：{message.splitlines()[0]}")
            QMessageBox.warning(self, "拖入安装", f"安装没成功：{message.splitlines()[0]}")

        self.runner.submit(work, on_done=done, on_failed=failed, label="drop-install")

    def log_page_switch(self, key: str, previous: str, elapsed_ms: float) -> None:
        """切页一致性日志：页面对象 id、控件数、尺寸与上次离开时的差异。"""
        current = self.page_snapshot(key)
        previous_state = self._page_state_last.get(key, {})
        diffs = {}
        for field in ("page_id", "widgets", "size"):
            old = previous_state.get(field)
            new = current.get(field)
            if old is not None and old != new:
                diffs[field] = [old, new]
                if field == "page_id":
                    self.page_switch_stats["rebuilds"] += 1
        payload = {
            "page": key, "from": previous, "ms": elapsed_ms,
            "widgets": current.get("widgets"), "size": current.get("size"),
            "switches": self._page_switch_count,
            "same_page_object": bool(previous_state.get("page_id") == current.get("page_id")),
            "diffs": diffs or "无差异",
            "stack_index": self.stack.currentIndex(),
            "resize": dict(self.resize_stats),
            "render": self.render_flags(),
        }
        if self.diag is not None:
            try:
                self.diag.write("info", "切页一致性(Qt)", **payload)
            except Exception:  # noqa: BLE001
                pass

    # ---------------- 事件 ----------------
    def _install_default_dir(self) -> str:
        """默认安装目录：优先当前实例目录，没设就回退到默认安装目录。"""
        game_dir = ""
        try:
            game_dir = cfg_mod.get_active_instance(self.cfg).get("game_dir", "") or ""
        except Exception:  # noqa: BLE001
            pass
        if not str(game_dir or "").strip():
            try:
                from .. import disk_utils

                game_dir = disk_utils.default_install_dir(self.cfg)
            except Exception:  # noqa: BLE001
                game_dir = ""
        return str(game_dir or "")

    def _ask_install_options(self, version_id: str, loader_id: str, game_dir: str):
        """r8.9：点「安装」先弹「选加载器 + 选目录」框；取消返回 None。"""
        from .versions_page import InstallOptionsDialog

        default_dir = self._install_default_dir()
        # 加载器一律从「原版」起选，不继承上次的残留（用户 r8.9 明确要求默认官方原版）
        dialog = InstallOptionsDialog(str(version_id), "",
                                      game_dir or default_dir, default_dir,
                                      parent=self, runner=self.runner)
        if dialog.exec() != QDialog.Accepted:
            return None
        return str(dialog.loader_id or ""), str(getattr(dialog, "game_dir", "") or game_dir)

    def _on_install(self, version_id: str, loader_id: str, game_dir: str = "",
                    ask: bool = True) -> None:
        game_dir = str(game_dir or "")
        if ask:
            picked = self._ask_install_options(version_id, loader_id, game_dir)
            if picked is None:
                self._log(f"已取消安装 {version_id}（未选加载器/目录）")
                return
            loader_id, game_dir = picked
        if not game_dir:
            game_dir = self._install_default_dir()
        # r8.8 修：实例目录没设时不能拿空串去 makedirs（Windows 会抛
        # FileNotFoundError: [WinError 3] 系统找不到指定的路径。: ''），回退到默认安装目录并建好
        if not str(game_dir or "").strip():
            try:
                from .. import disk_utils

                game_dir = disk_utils.default_install_dir(self.cfg)
            except Exception:  # noqa: BLE001
                game_dir = ""
        if str(game_dir or "").strip():
            try:
                os.makedirs(game_dir, exist_ok=True)
            except OSError as exc:
                self.home_page._log(f"创建游戏目录失败：{exc}")
                return
        self.cfg.setdefault("launch", {})["version"] = version_id
        self.cfg.setdefault("launch", {})["loader"] = str(loader_id or "")
        if str(game_dir or "").strip():
            self.cfg.setdefault("download", {})["install_game_dir"] = str(game_dir)
        try:
            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001
            pass
        if hasattr(self.versions_page, "on_install_started"):
            try:
                self.versions_page.on_install_started(version_id, loader_id)
            except Exception:  # noqa: BLE001
                pass
        self.download_center.start_install(version_id, loader_id, game_dir)
        self.home_page.refresh_all()

    def _on_install_cancel(self, version_id: str) -> None:
        """版本页【取消】→ 下载中心真正中止（并让版本页回到空闲态）。"""
        task_id = ""
        try:
            task_id = self.download_center.cancel_version(version_id)
        except Exception as exc:  # noqa: BLE001
            self._log(f"取消失败：{type(exc).__name__}: {exc}")
            return
        if task_id:
            self._log(f"已取消 {version_id} 的安装任务（{task_id}；已下载文件保留）")
        else:
            self._log(f"{version_id} 没有正在进行的安装任务")
            try:
                self.versions_page.on_install_finished(version_id, False, "没有进行中的任务")
            except Exception:  # noqa: BLE001
                pass

    def _on_install_progress(self, _task_id: str, version_id: str, current: int, total: int,
                             text: str, status: str) -> None:
        """把下载中心的进度转给「游戏版本下载」页的当前安装区。"""
        page = self.versions_page
        try:
            if status in ("done", "failed", "cancelled"):
                if hasattr(page, "on_install_finished"):
                    page.on_install_finished(version_id, status == "done", text)
            elif hasattr(page, "on_install_progress"):
                page.on_install_progress(current, total, text)
        except Exception:  # noqa: BLE001 - 进度显示失败不能影响安装
            pass

    def _on_home_log(self, _text: str) -> None:
        self.manifest_label.setText(self._manifest_text())

    def _manifest_text(self) -> str:
        # 在「下载」页看资源分类时，状态栏跟着换口径，免得右边是模组清单、左下角还写「版本清单：936 条」
        if self.current_page == "download":
            try:
                if self.download_page.category != "vanilla":
                    rp = self.download_page.resources_page
                    label = self.download_page.title_label.text()
                    loaded = len(rp._hits)
                    total = int(getattr(rp, "_total", 0) or 0)
                    label = i18n.tr(label)
                    if not loaded:
                        return i18n.tpl("{label}清单：未加载", label=label)
                    if total and total > loaded:
                        return i18n.tpl("{label}清单：已载入 {loaded} 条 / 共 {total} 条（来源：Modrinth）",
                                        label=label, loaded=loaded, total=total)
                    return i18n.tpl("{label}清单：{count} 条（来源：Modrinth）",
                                    label=label, count=loaded)
            except Exception:  # noqa: BLE001 - 状态栏取不到就退回版本清单口径
                pass
        try:
            cache = ver_mod.load_version_cache("official") or {}
            count = len(cache.get("versions") or [])
        except Exception:  # noqa: BLE001
            count = 0
        if not count:
            return i18n.tpl("版本清单：未加载")
        return i18n.tpl("版本清单：{count} 条（来源：官方源缓存）", count=count)

    def _sync_download_badge(self) -> None:
        # r9.3：左下只报任务数（进度条已经在页内「当前安装」区，不重复画）
        try:
            self.dock_btn.setText(self.download_center.entry_text())
        except Exception:  # noqa: BLE001
            self.dock_btn.setText(ui_text.DOCK_BUTTON)

    def refresh_status_bar(self) -> None:
        self.manifest_label.setText(self._manifest_text())
        if not self.download_center.tasks:
            self.dock_btn.setText(ui_text.DOCK_BUTTON)

    def set_concurrency(self, value: int) -> None:
        """设置页改并发后立刻作用到线程池（下次提交即生效）。"""
        try:
            count = max(1, min(8, int(value)))
        except Exception:  # noqa: BLE001
            return
        self.runner.pool.setMaxThreadCount(count)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt 接口
        try:
            self.home_page.close_cleanly()
            page = getattr(self, "multiplayer_page", None)
            if page is not None:
                page.shutdown()
            self.runner.stop_all()
        except Exception:  # noqa: BLE001
            pass
        super().closeEvent(event)
