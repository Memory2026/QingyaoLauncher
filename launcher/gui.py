"""中文 tkinter 图形界面（PC 宽屏布局版 · 白底灰阶明亮主题）。

本轮改造范围（只动界面层，不重写底层业务）：
- 桌面 PC 宽屏骨架：左侧窄导航（首页/版本/模组/实例/账户/设置）+ 顶部品牌与当前实例/账户状态
  + 右侧内容栈 + 底部状态条；首页为启动台（实例/版本/Java/内存/账户/启动按钮/精简日志）。
- 原五个标签页的全部控件与回调原样保留，迁入新内容区，通过左侧导航切换，功能不丢失。
- 原创白底 + 灰阶明度阶梯 + 中性深墨灰强调的 ttk 主题，仅使用 Python 标准库 tkinter/ttk；
  外观页（原「个性化」）可选本地背景图（Pillow 为可选增强，缺失时回退 tkinter 原生 PNG/GIF），不复制第三方素材；界面固定为不透明，不再提供整窗透明度设置。
- 耗时操作仍全部走后台线程 + queue 回主线程，业务方法（on_* / refresh_* / _sync_*）保持不变。

说明：本界面在 Linux 云主机仅做 py_compile / import / Xvfb headless 实例化冒烟；
GUI 实际观感与 Windows 行为以用户实机 run.bat / 自检.bat 为准。
"""
from __future__ import annotations

import hashlib
import json
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from datetime import datetime
import zipfile
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

from . import (
    check,
    config as cfg_mod,
    diagnostics as diag_mod,
    disk_utils,
    game_language,
    install_targets,
    installer,
    instances as inst_mod,
    java_detect,
    loader_icons,
    localfiles,
    local_versions,
    mc_icons,
    ms_auth,
    music_player as music_mod,
    mod_updates,
    modrinth,
    resource_browser,
    resource_drag,
    resource_import,
    versions as ver_mod,
    world_sources,
)
from . import render_pipeline
from . import ui_text
from . import tk_theme
from . import branding
from . import default_skin
from . import avatar_policy
from . import official_skins
from . import skin_cache
from . import pixel_avatar
from . import external_auth, launcher as game_launcher
from . import version_picker as vp

TYPE_LABELS = ver_mod.TYPE_LABELS
LOADER_LABELS = {"fabric": "Fabric", "forge": "Forge", "quilt": "Quilt", "neoforge": "NeoForge"}
DOWNLOAD_STAGE_GROUPS = (
    ("game", "游戏本体", "Minecraft 版本文件、客户端 jar、版本 JSON"),
    ("loader", "加载器", "Fabric / Forge / NeoForge / Quilt 等加载器文件"),
    ("libraries", "依赖库", "libraries 目录中的运行库与依赖"),
    ("assets", "资源文件", "assets 目录中的贴图、语言、音效等资源"),
    ("install", "安装与校验", "解压、校验、安装和完成状态"),
)
# 临时占位品牌名；最终名称确定后只改 launcher.config.APP_NAME。
LAUNCHER_NAME = cfg_mod.APP_NAME

# 新建/保存离线账户时的用户名规则：3-16 位，仅英文字母、数字、下划线、连字符。
OFFLINE_USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,16}$")
OFFLINE_USERNAME_RULE_TEXT = "离线用户名只能使用英文字母、数字、下划线或连字符（3–16 位）"

# ---------------------------------------------------------------------------
# 原创配色：白底 + 灰阶明度阶梯 + 中性深墨灰强调（仅用于本界面，不取自任何启动器素材）；无绿色/蓝色/棕色色相。
# ---------------------------------------------------------------------------
# r7.7 起：用户可自证的构建标识。启动器窗口标题与底栏都会显示，
# 用来 3 秒判断“有没有换成新包”，不再靠肉眼比对界面细节。
APP_RELEASE = branding.APP_RELEASE   # r8.0 起单一来源在 branding（Tk/Qt 共用）


def build_stamp() -> str:
    """返回 ``r8.0 · <gui.py + ui_qt/*.py 的 SHA256 前 8 位>``（委托 branding，单一来源）。"""
    return branding.build_stamp()


PALETTE = {
    "ink": "#FFFFFF",        # 顶栏/侧栏底：白
    "ink_2": "#F5F6F7",      # 浅底悬停
    "ink_3": "#E4E4E4",      # 浅底按下
    "bamboo": "#2B2F33",     # 中性深墨灰：强调/选中态
    "bamboo_d": "#1F2226",   # 深墨灰：强调按钮悬停
    "bamboo_l": "#D2D2D2",   # 浅灰：描边/高亮
    "pale": "#F5F6F7",       # 浅灰底/胶囊
    "rice": "#FFFFFF",       # 窗口底：白
    "card": "#FFFFFF",       # 卡片底：白
    "line": "#E6E6E6",       # 卡片描边
    "text": "#1B1B1B",       # 主文字
    "muted": "#6B7280",      # 次要文字（与 Qt 侧同一个冷灰实色）
    "warn": "#3D3D3D",       # 提示色（灰阶）
    "danger": "#3D3D3D",     # 停止/危险色（灰阶）
}

THEME_DEFAULT = "明亮灰阶（默认）"
THEME_CHOICES = [THEME_DEFAULT, "clam", "vista", "default"]

# 顶部一级分类导航：key 与显示文字（几何字符为通用字形，不使用外部图标）。
# UI18.1.2：顶部去掉「资源」「账户」两个入口——资源分类已在「游戏版本下载」页左侧提供，
# 三种登录方式已在首页提供；页面本身仍保留（由页内按钮/首页入口进入），只删导航入口。
NAV_ITEMS = [
    ("home", "▶ 首页/启动"),
    ("versions", "⬇ 游戏版本下载"),
    ("personalize", "✦ 外观"),
    ("settings", "⚙ 设置"),
]

# 没有顶部入口的页面切过去时，高亮它的上级入口，避免出现“没有任何选中态”。
NAV_HIGHLIGHT_FALLBACK = {
    "resources": "versions",
    "mods": "versions",
    "accounts": "home",
}

# 页面构建顺序独立于顶部一级导航：instances（已下载版本选择）不在顶部栏显示，
# 但仍由首页快捷入口和“更多”菜单进入，避免删除页面或破坏既有功能。
PAGE_ORDER = [
    "home",
    "versions",
    "instances",
    "resources",
    "accounts",
    "personalize",
    "settings",
]

FONT_UI = ("Microsoft YaHei UI", 10)
FONT_BOLD = ("Microsoft YaHei UI", 10, "bold")
FONT_TITLE = ("Microsoft YaHei UI", 15, "bold")
FONT_SUB = ("Microsoft YaHei UI", 9)
FONT_HERO = ("Microsoft YaHei UI", 12, "bold")
FONT_LAUNCH = ("Microsoft YaHei UI", 15, "bold")
FONT_MONO = ("Consolas", 9)

# 背景图显示模式（key, 界面文案）
BG_MODES = [
    ("cover", "填充覆盖（居中裁剪）"),
    ("contain", "适应窗口（留边）"),
    ("stretch", "拉伸（可能变形）"),
    ("tile", "平铺重复"),
    ("center", "原始大小居中"),
]

# 内置背景预设均为运行时用 Pillow 生成的纯色/几何纹理，不包含 Mojang 或他人版权素材。
# r7.2：旧版预设含全高竖条/短横段/网格线，实机上被误认为背景断裂；缓存文件名带版本号，
# 使 Windows 本地已生成的旧 PNG 不会继续被复用。
BG_PRESET_CACHE_VERSION = "r72clean"
BG_PRESETS = [
    ("none", "基础纯色（无图）"),
    ("bamboo_mist", "中性浅灰渐变（默认）"),
    ("system_default", "系统默认（浅灰阶）"),
    ("ink_blue", "深炭灰"),
    ("charcoal", "中炭灰"),
    ("warm_white", "暖白灰"),
    ("bamboo_geometric", "灰阶几何"),
    ("custom", "自定义本地图片"),
]

# 渲染策略不是完整渲染引擎替换：当前主界面仍是 Python + tkinter。
# 这些模式只调整重绘强度、背景特效、列表/日志限量和滚动增量策略。
RENDER_MODES = [
    ("standard", "标准模式（默认）", "完整 Tk 原生绘制、背景特效与常规列表数量。"),
    ("performance", "性能/低配模式", "关闭背景图与高成本特效，减少日志和版本列表渲染量。"),
    ("compatibility", "兼容/强制刷新模式", "切页、展开、滚动后主动同步几何并刷新 Canvas，减少鼠标触碰才显示。"),
    ("light_list", "轻量列表模式", "版本/资源列表首屏限量并滚动增量加载，降低低配电脑重建压力。"),
]
RENDER_MODE_DEFAULT = "standard"
RENDER_MODE_LABELS = {key: label for key, label, _desc in RENDER_MODES}

# 刷新合并窗口（毫秒）：同一页面在窗口内的多次刷新请求只真正重绘一次。
# 参考成熟启动器的“一帧只画一次”策略；Tk 没有 GPU 合成，只能靠合并 + 显隐减少重绘量。
REFRESH_COALESCE_MS = 120


class BgHostLabel(tk.Label):
    """滚动页内容容器：本质是 Label，可在卡片间隙绘制自定义背景图；
    补齐 grid 列/行配置别名，兼容各页面 builder 里的 parent.columnconfigure。"""

    def columnconfigure(self, index, **kw):
        return self.grid_columnconfigure(index, **kw)

    def rowconfigure(self, index, **kw):
        return self.grid_rowconfigure(index, **kw)


class LauncherApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        # r7.9：根窗口底色跟随主题。Tk 根窗默认底是系统色，窗口拉伸时先露出一圈
        # 系统灰再被页面盖住，视觉上就是"拖动时闪一下"；这里先铺主题底再建页面。
        try:
            self.root.configure(bg=PALETTE["pale"])
        except Exception:  # noqa: BLE001 - mock root 或未映射窗口忽略
            pass
        self.cfg = cfg_mod.load_config()
        # Tk 回退版：启动时按 config.appearance.theme 归位四套视觉方案（旧值/缺省 → bright）
        try:
            tk_theme.apply_to_palette(PALETTE, tk_theme.read_theme(self.cfg))
        except Exception:  # noqa: BLE001
            pass
        # UI18 一次性视觉迁移：旧配置若仍是“无背景”，首次进入时改用干净的中性浅灰默认预设；
        # 用户之后手动选择 none/自定义图片时，不再覆盖。
        _ui_cfg = self.cfg.setdefault("ui", {})
        if (not _ui_cfg.get("background_image")
                and _ui_cfg.get("background_preset", "none") == "none"
                and not _ui_cfg.get("ui18_bg_migrated")):
            _ui_cfg["background_preset"] = "bamboo_mist"
            _ui_cfg["ui18_bg_migrated"] = True
            try:
                cfg_mod.save_config(self.cfg)
            except Exception:  # noqa: BLE001
                pass
        self.q: queue.Queue = queue.Queue()
        self.proc = None
        self.versions: list[dict] = []
        self.version_all_versions: list[dict] = []
        self.version_ids: list[str] = []
        self._version_fetch_generation = 0
        self._version_fetching = False
        self._version_fetch_source = ""
        self._version_fetch_type = None
        self._version_fetch_pending = None
        self._version_fetch_manual = False
        self._last_version_success_log_key = ""
        self._last_version_success_log_at = 0.0
        self.java_candidates: list[dict] = []
        self.instance_items: list[dict] = []
        self.installed_items: list[str] = []
        self.account_items: list[dict] = []
        self.mod_hits: list[dict] = []
        self.local_items: list[dict] = []

        # 个性化：自定义背景图
        self.bg_photos: dict[str, tk.PhotoImage] = {}
        self._bg_after: dict[str, str] = {}
        self._bg_all_after: str | None = None
        self._bg_save_after: str | None = None
        self._bg_rendering: set[str] = set()
        self._bg_photo_cache: dict[tuple, tk.PhotoImage] = {}
        self.render_mode = self._normalize_render_mode(self.cfg.get("ui", {}).get("render_mode"))
        if self.render_mode == RENDER_MODE_DEFAULT and bool(self.cfg.get("ui", {}).get("performance_mode", False)):
            self.render_mode = "performance"
        self._perf_mode = self.render_mode == "performance"
        self._compatibility_mode = self.render_mode == "compatibility"
        self._light_list_mode = self.render_mode == "light_list"
        self.render_stats = {
            "mode": self.render_mode,
            "page_switches": 0,
            "last_page": "",
            "last_switch_ms": 0.0,
            "last_widget_count": 0,
            "last_version_rows": 0,
            "last_list_items": 0,
            "last_repaint_pumped": False,
        }
        self.diag = diag_mod.Diagnostics(app=self)
        # UI18.1.2 渲染管线：脏标记 + 合并帧调度 + 分层重绘 + 图片引用常驻。
        # 参考成熟启动器的通用思路（分层/显隐/合并刷新），不复制其素材或代码。
        self.image_refs = render_pipeline.ImageRefCache()
        self.layer_buffer = render_pipeline.LayerBuffer()
        self.back_buffer = render_pipeline.PageBackBuffer()
        self.render_pipeline = render_pipeline.RenderPipeline(
            mode=self.render_mode,
            renderer=self._render_regions,
            schedule=self._schedule_render_frame,
        )
        if hasattr(self, "image_refs"):
            self.diag.write("info", "渲染管线启用",
                            mode=self.render_mode,
                            coalesce_ms=self.render_pipeline.coalesce_ms,
                            regions=list(render_pipeline.REGIONS))
        self._init_started_at = time.perf_counter()
        try:
            self.root.report_callback_exception = self._report_tk_exception
        except Exception:  # noqa: BLE001
            pass

        # 下载中心 / 版本安装任务
        self.download_tasks: dict[str, dict] = {}
        self.download_current_id: str | None = None
        self.download_panel_visible = False
        self.download_panel_expanded = False
        self._download_seq = 0
        self._download_tree_rows: dict[str, str] = {}
        self._dl_render_after: dict[str, str] = {}
        self._icon_cache: dict[tuple[str, int], tk.PhotoImage] = {}

        # 版本下载页：r7 起四个分组默认全部收起；手动展开状态仅在本次会话内存中保留，
        # 刷新/重渲染只读取该状态，不强制把正式版写回展开。
        self.version_group_expanded: dict[str, bool] = {}
        # 已渲染行数（r7.8 增量追加用；0/缺失表示还没渲染过）
        self.version_group_rendered: dict[str, int] = {}
        self.version_group_bodies: dict[str, ttk.Frame] = {}
        self.version_group_headers: dict[str, tuple[ttk.Frame, ttk.Label]] = {}
        self.version_group_items: dict[str, list[dict]] = {}
        self.version_group_visible_limit: dict[str, int] = {}
        # r7.8：滚动/拖动期间禁止重绘的守卫，以及版本分组「增量追加」的渲染进度
        self._wheel_scrolling = False
        self._wheel_events = 0
        self._wheel_settle_after = None
        self._bg_skipped_while_scroll = 0
        self._redraw_skipped_while_scroll = 0
        self._scroll_geometry_sig: dict[str, tuple] = {}
        self._scroll_geometry_skipped = 0
        self.version_group_sig: dict[str, tuple] = {}
        self.version_installed_ids: set[str] = set()
        # r7.3：切回版本页时用渲染签名跳过无变化的卡片重建；滚动增量加载加锁与节流。
        self._version_last_render_signature: tuple | None = None
        self._version_increment_loading = False
        self._version_increment_after: str | None = None
        self._version_loading_frame: ttk.Frame | None = None
        self._version_error_frame: ttk.Frame | None = None
        self._version_loading_bar: ttk.Progressbar | None = None
        # UI18.1：缓存键必须包含分组，避免草方块/命令方块/石头/黄金块串图。
        self._version_icon_cache: dict[tuple[str, int], tk.PhotoImage] = {}
        self._grass_texture_paths: dict[str, str] | None = None
        self._grass_texture_scanned_dir: str | None = None

        # 导航/页面状态
        self.current_page = "home"
        # 切页一致性：记录已进入过的页面、离开时的滚动位置与控件快照（仅比对，不重建）。
        self._page_shown_once: set[str] = set()
        self._page_scroll_state: dict[str, float] = {}
        self._page_scroll_after: dict[str, str | None] = {}
        self._page_scroll_hooks: dict[str, object] = {}
        self._page_state_last: dict[str, dict] = {}
        self.bg_applied_key: dict[str, tuple] = {}
        self.nav_buttons: dict[str, ttk.Button] = {}
        self.nav_bar: ttk.Frame | None = None
        self.nav_canvas: tk.Canvas | None = None
        self.pages: dict[str, ttk.Frame] = {}
        self.page_inners: dict[str, ttk.Frame] = {}
        self.page_canvases: dict[str, tk.Canvas] = {}
        self.page_window_ids: dict[str, int] = {}
        self.page_bg_items: dict[str, int] = {}
        self.page_rails: dict[str, ttk.Frame | None] = {}
        # r7.8 拖动白闪治理：<Configure> 尺寸守卫 + 拖动期延后重绘（详见 _on_root_configure）
        self._configure_size_cache: dict[str, tuple[int, int]] = {}
        self._configure_applied_count = 0
        self._configure_skipped_count = 0
        self._root_geometry: tuple[int, int] | None = None
        self._window_moving = False
        self._window_move_events = 0
        self._window_resize_events = 0
        self._move_settle_after = None
        self._deferred_after_move: set[str] = set()
        # 版本页 / 资源页的页内二级分类
        self.version_panels: dict[str, ttk.Frame] = {}
        self.version_rail_buttons: dict[str, ttk.Button] = {}
        self.resource_panels: dict[str, ttk.Frame] = {}
        self.resource_rail_buttons: dict[str, ttk.Button] = {}
        self.resource_status_vars: dict[str, tk.StringVar] = {}
        self.resource_path_vars: dict[str, tk.StringVar] = {}
        # 底部状态条变量提前创建（首页/版本页构建时即引用）
        self.status_var = tk.StringVar(value="版本清单：未加载")
        # 首页“启动状态”只反映游戏进程；版本清单/下载等全局消息仍显示在底部状态条。
        self.launch_status_var = tk.StringVar(value="未启动")

        root.title(LAUNCHER_NAME)
        # r7.7：原生标题栏直接带构建标识，用户一眼确认是否新包。
        root.title(f"{LAUNCHER_NAME} · 构建 {build_stamp()}")
        # r7.8：主窗 <Configure> 只用来识别「纯移动 / 真实缩放」，拖动期间不做任何昂贵重绘。
        try:
            root.bind("<Configure>", self._on_root_configure, add="+")
        except Exception:  # noqa: BLE001
            pass
        # 紧凑固定启动台：优先 1180x720；长列表在页面内部滚动，不通过拉高窗口解决。
        # 旧版本的 1440x900 / 1280x820 等偏大默认值迁移到紧凑尺寸。
        w = int(self.cfg.get("ui", {}).get("window_width", 1180) or 1180)
        h = int(self.cfg.get("ui", {}).get("window_height", 720) or 720)
        if (w, h) in {(1440, 900), (1280, 820), (1366, 768), (1200, 760)}:
            w, h = 1180, 720
        # 防止异常配置把窗口放到过小或过大；仍保持固定不可缩放。
        w = max(1080, min(1240, w))
        h = max(680, min(780, h))
        try:
            root.update_idletasks()
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h) // 2)
            root.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:  # noqa: BLE001
            root.geometry(f"{w}x{h}")
        # 保持既有紧凑固定尺寸；标题栏仍可拖动移动，不额外加尺寸守卫。
        root.resizable(False, False)
        root.minsize(w, h)
        root.maxsize(w, h)

        _saved_theme = self.cfg.get("ui", {}).get("theme", THEME_DEFAULT)
        self._apply_theme(_saved_theme if _saved_theme in THEME_CHOICES else THEME_DEFAULT)
        _build_started = time.perf_counter()
        self._build_ui()
        self.diag.stage("build_ui", (time.perf_counter() - _build_started) * 1000,
                        widget_count=len(self.root.winfo_children()))
        self.music_player = music_mod.MusicPlayer(self.root, self.cfg, self._log)
        self._restore_background()
        self._restore_music_settings()
        _refresh_started = time.perf_counter()
        self._refresh_all()
        self.diag.stage("refresh_all", (time.perf_counter() - _refresh_started) * 1000)
        self._update_top_status()
        self.root.after(150, self._drain)
        self.root.after_idle(lambda: self._force_page_redraw("home"))
        self.root.after(180, lambda: self._force_page_redraw("home"))
        self.root.after(420, lambda: self._log_home_visibility("startup"))
        self.root.after(650, self._prefetch_download_entry_icon)

    # ---------------- 主题（原创白底灰阶，仅 ttk 标准样式） ----------------

    def _setup_theme(self, base: str = "clam") -> None:
        style = ttk.Style()
        try:
            style.theme_use(base)
        except Exception:  # noqa: BLE001
            try:
                style.theme_use("clam")
            except Exception:  # noqa: BLE001
                pass

        def cfg(name: str, **kw) -> None:
            try:
                style.configure(name, **kw)
            except Exception:  # noqa: BLE001
                pass

        p = PALETTE
        cfg(".", background=p["rice"], foreground=p["text"], font=FONT_UI, bordercolor=p["line"])
        cfg("TFrame", background=p["rice"])
        cfg("Page.TFrame", background=p["rice"])
        # Card.TFrame：卡片内部的无边框容器（行/按钮组）；CardBox.TFrame：带描边的卡片外框
        cfg("Card.TFrame", background=p["card"])
        cfg("CardBox.TFrame", background=p["card"], bordercolor=p["line"], relief="solid", borderwidth=1)
        cfg("TopBar.TFrame", background=p["rice"])
        cfg("BottomBar.TFrame", background=p["rice"])
        cfg("Sidebar.TFrame", background=p["ink"])

        cfg("TLabel", background=p["rice"], foreground=p["text"], font=FONT_UI)
        cfg("Card.TLabel", background=p["card"], foreground=p["text"])
        cfg("CardTitle.TLabel", background=p["card"], foreground=p["text"], font=FONT_BOLD)
        cfg("CardMuted.TLabel", background=p["card"], foreground=p["muted"], font=FONT_SUB)
        cfg("TopTitle.TLabel", background=p["rice"], foreground=p["text"], font=FONT_TITLE)
        cfg("TopSub.TLabel", background=p["rice"], foreground=p["muted"], font=FONT_SUB)
        cfg("HeroStatus.TLabel", background=p["card"], foreground=p["bamboo_d"], font=FONT_HERO)
        cfg("StatusBar.TLabel", background=p["rice"], foreground=p["text"], font=FONT_SUB)
        cfg("BottomHint.TLabel", background=p["rice"], foreground=p["muted"], font=FONT_SUB)
        cfg("DownloadEntry.TButton", background=p["card"], foreground=p["text"], bordercolor=p["line"],
            relief="solid", borderwidth=1, padding=(8, 5), font=FONT_SUB, focuscolor=p["bamboo_l"])
        cfg("DownloadEntryActive.TButton", background=p["bamboo_l"], foreground=p["text"],
            bordercolor=p["bamboo"], relief="solid", borderwidth=1, padding=(8, 5),
            font=FONT_BOLD, focuscolor=p["bamboo"])
        try:
            style.map("DownloadEntry.TButton",
                      background=[("active", p["bamboo_l"]), ("pressed", p["bamboo_l"])],
                      bordercolor=[("active", p["bamboo"])])
            style.map("DownloadEntryActive.TButton",
                      background=[("active", p["bamboo"]), ("pressed", p["bamboo_d"])])
        except Exception:  # noqa: BLE001
            pass
        cfg("SideBrand.TLabel", background=p["ink"], foreground="#1B1B1B", font=FONT_BOLD)
        cfg("SideSub.TLabel", background=p["ink"], foreground="#6D6D6D", font=FONT_SUB)

        # 左侧导航按钮（选中态）：扁平、左对齐、统一高度；选中用深墨灰实底 + 加粗
        cfg("Nav.TButton", background=p["ink"], foreground="#1B1B1B", borderwidth=0, relief="flat",
            padding=(18, 12), anchor="w", font=FONT_UI, focuscolor=p["bamboo_l"])
        cfg("NavActive.TButton", background=p["bamboo"], foreground=p.get("on_accent", "#FFFFFF"), borderwidth=0, relief="flat",
            padding=(18, 12), anchor="w", font=FONT_BOLD, focuscolor=p["bamboo_l"])
        try:
            style.map("Nav.TButton",
                      background=[("active", p["ink_2"]), ("pressed", p["ink_3"])],
                      foreground=[("active", "#1B1B1B")])
            style.map("NavActive.TButton",
                      background=[("active", p["bamboo_d"]), ("pressed", p["bamboo_d"])])
        except Exception:  # noqa: BLE001
            pass

        # 顶部一级分类栏：白底，按钮等宽等高、扁平；选中项用深墨灰强调。
        cfg("NavBar.TFrame", background=p["ink"])
        cfg("TopNav.TButton", background=p["ink"], foreground="#1B1B1B", borderwidth=0,
            relief="flat", padding=(12, 8), font=FONT_BOLD, focuscolor=p["bamboo_l"])
        # 图1 选中态：白底黑字 + 细边框（不是蓝绿实心块）；默认 bright 下强调色仍为 #2B2F33。
        cfg("TopNavActive.TButton", background=p["card"], foreground=p["text"], bordercolor="#C9CDD1",
            relief="solid", borderwidth=1, padding=(14, 7), font=FONT_BOLD, focuscolor=p["bamboo_l"])
        cfg("TopNavMenubutton.TMenubutton", background=p["ink"], foreground="#1B1B1B",
            borderwidth=0, relief="flat", padding=(11, 8), font=FONT_BOLD, focuscolor=p["bamboo_l"])
        try:
            style.map("TopNav.TButton",
                      background=[("active", p["ink_2"]), ("pressed", p["ink_3"])],
                      foreground=[("active", "#1B1B1B")])
            style.map("TopNavActive.TButton",
                      background=[("active", p["pale"]), ("pressed", p["ink_3"])],
                      bordercolor=[("active", p["bamboo_l"]), ("focus", p["bamboo"])])
            style.map("TopNavMenubutton.TMenubutton",
                      background=[("active", p["ink_2"]), ("pressed", p["ink_3"])],
                      foreground=[("active", "#1B1B1B")])
        except Exception:  # noqa: BLE001
            pass

        # 页面内左侧二级分类栏：卡片底、左对齐、选中深墨灰实底
        cfg("Rail.TButton", background=p["card"], foreground=p["text"], borderwidth=0,
            relief="flat", padding=(14, 10), anchor="w", font=FONT_UI, focuscolor=p["bamboo_l"])
        cfg("RailActive.TButton", background=p["bamboo"], foreground=p.get("on_accent", "#FFFFFF"), borderwidth=0,
            relief="flat", padding=(14, 10), anchor="w", font=FONT_BOLD, focuscolor=p["bamboo_l"])
        cfg("RailGroup.TLabel", background=p["card"], foreground=p["muted"], font=FONT_SUB)
        try:
            style.map("Rail.TButton",
                      background=[("active", p["bamboo_l"]), ("pressed", p["bamboo_l"])],
                      foreground=[("active", p["bamboo_d"])])
            style.map("RailActive.TButton",
                      background=[("active", p["bamboo_d"]), ("pressed", p["bamboo_d"])])
        except Exception:  # noqa: BLE001
            pass

        # 普通按钮 / 强调按钮 / 启动大按钮 / 停止按钮：统一扁平描边与主次层级
        cfg("TButton", background=p["pale"], foreground=p["text"], bordercolor=p["line"],
            relief="flat", borderwidth=1, padding=(12, 7), font=FONT_UI, focuscolor=p["bamboo_l"])
        cfg("Accent.TButton", background=p["bamboo"], foreground=p.get("on_accent", "#FFFFFF"), relief="flat",
            borderwidth=0, padding=(16, 8), font=FONT_BOLD, focuscolor=p["bamboo_l"])
        cfg("Launch.TButton", background=p["bamboo"], foreground=p.get("on_accent", "#FFFFFF"), relief="flat",
            padding=(38, 15), font=FONT_LAUNCH, borderwidth=0, focuscolor=p["bamboo_l"])
        # 图1 停止按钮：白底灰边描边按钮（不再是深/红实底），与深墨灰主按钮形成主次。
        cfg("Stop.TButton", background=p["card"], foreground=p["text"], bordercolor=p["line"],
            relief="solid", borderwidth=1, padding=(24, 13), font=FONT_BOLD, focuscolor=p["bamboo_l"])
        # 密集次要按钮（输入框同行/按钮行）与危险操作幽灵按钮，统一层级与尺寸
        cfg("Small.TButton", background=p["pale"], foreground=p["text"], relief="flat",
            bordercolor=p["line"], borderwidth=1, padding=(11, 5), font=FONT_UI, focuscolor=p["bamboo_l"])
        cfg("DangerGhost.TButton", background=p["pale"], foreground=p["danger"], relief="flat",
            bordercolor="#D2D2D2", borderwidth=1, padding=(13, 7), font=FONT_UI, focuscolor=p["danger"])
        try:
            style.map("TButton",
                      background=[("active", "#E4E4E4"), ("pressed", "#D2D2D2")],
                      bordercolor=[("active", p["bamboo_l"]), ("focus", p["bamboo"])])
            style.map("Accent.TButton",
                      background=[("active", p["bamboo_d"]), ("pressed", p["bamboo_d"])])
            style.map("Launch.TButton",
                      background=[("disabled", "#E4E4E4"), ("active", "#1F2226"), ("pressed", "#1F2226")],
                      foreground=[("disabled", "#6D6D6D")])
            style.map("Stop.TButton",
                      background=[("disabled", p["pale"]), ("active", p["pale"]), ("pressed", p["ink_3"])],
                      foreground=[("disabled", p["muted"]), ("active", p["text"])],
                      bordercolor=[("disabled", p["line"]), ("active", p["bamboo_l"]), ("focus", p["bamboo"])])
            style.map("Small.TButton",
                      background=[("active", "#E4E4E4"), ("pressed", "#D2D2D2")],
                      bordercolor=[("active", p["bamboo_l"]), ("focus", p["bamboo"])])
            style.map("DangerGhost.TButton",
                      background=[("active", "#F5F6F7"), ("pressed", "#E4E4E4")],
                      foreground=[("active", "#3D3D3D"), ("pressed", "#3D3D3D")],
                      bordercolor=[("active", p["danger"]), ("focus", p["danger"])])
            # 首页快捷入口磁贴：等宽等高、统一内边距与主次层级
            cfg("Tile.TButton", background=p["pale"], foreground=p["text"], relief="flat",
                bordercolor=p["bamboo_l"], borderwidth=1, padding=(10, 13), font=FONT_BOLD,
                focuscolor=p["bamboo"])
            style.map("Tile.TButton",
                      background=[("active", "#F5F6F7"), ("pressed", "#E4E4E4")],
                      bordercolor=[("active", p["bamboo"]), ("focus", p["bamboo"])])

            # 首页右侧背景图上的中性实色卡：Tk 普通控件不支持逐控件真透明，
            # 这里用白色/浅灰实色卡底 + 细边框 + 深色文字保证可读，不再叠半透明遮罩。
            cfg("HomeDark.TFrame", background=p["card"], bordercolor=p["line"],
                relief="solid", borderwidth=1)
            cfg("HomeDarkTitle.TLabel", background=p["card"], foreground=p["text"], font=FONT_BOLD)
            cfg("HomeDarkLabel.TLabel", background=p["card"], foreground=p["text"], font=FONT_UI)
            cfg("HomeDarkMuted.TLabel", background=p["card"], foreground=p["muted"], font=FONT_SUB)
            cfg("HomeGhost.TButton", background="#F5F6F7", foreground="#1B1B1B", relief="flat",
                bordercolor="#E6E6E6", borderwidth=1, padding=(10, 7), font=FONT_BOLD,
                focuscolor="#2B2F33")
            style.map("HomeGhost.TButton",
                      background=[("active", "#E4E4E4"), ("pressed", "#D2D2D2")],
                      foreground=[("active", "#1B1B1B"), ("pressed", "#1B1B1B")],
                      bordercolor=[("active", p["bamboo_l"]), ("focus", p["bamboo_l"])])

            # 首页账户卡：三种登录方式切换按钮（图1：选中灰底黑字细边，未选白底灰边）。
            cfg("Mode.TButton", background=p["card"], foreground=p["text"], bordercolor=p["line"],
                relief="solid", borderwidth=1, padding=(14, 7), font=FONT_UI, focuscolor=p["bamboo_l"])
            cfg("ModeActive.TButton", background=p["ink_3"], foreground=p["text"], bordercolor="#B8BCC0",
                relief="solid", borderwidth=1, padding=(14, 7), font=FONT_BOLD, focuscolor=p["bamboo"])
            style.map("Mode.TButton",
                      background=[("active", p["pale"]), ("pressed", p["ink_3"])],
                      bordercolor=[("active", p["bamboo_l"]), ("focus", p["bamboo"])])
            style.map("ModeActive.TButton",
                      background=[("active", p["ink_3"]), ("pressed", p["ink_3"])],
                      bordercolor=[("active", "#9AA0A6"), ("focus", p["bamboo"])])
            # 启动卡脚注区右侧的低调次要小按钮（版本选择/版本设置：保留功能与回调，不抢主按钮视觉）。
            cfg("FootSmall.TButton", background=p["card"], foreground=p["muted"], bordercolor=p["line"],
                relief="solid", borderwidth=1, padding=(10, 4), font=FONT_SUB, focuscolor=p["bamboo_l"])
            style.map("FootSmall.TButton",
                      background=[("active", p["pale"]), ("pressed", p["ink_3"])],
                      foreground=[("active", p["text"]), ("pressed", p["text"])],
                      bordercolor=[("active", p["bamboo_l"]), ("focus", p["bamboo"])])
            # 账户卡头部品牌大标题（Qingyao）。
            cfg("HomeBrand.TLabel", background=p["card"], foreground=p["text"], font=FONT_TITLE)
        except Exception:  # noqa: BLE001
            pass

        # 输入控件：统一白底、1px 描边、聚焦深墨灰描边与光标色
        cfg("TEntry", fieldbackground=p["card"], background=p["card"], foreground=p["text"],
            bordercolor=p["line"], lightcolor=p["line"], darkcolor=p["line"], relief="solid",
            borderwidth=1, padding=5, insertcolor=p["bamboo_d"])
        cfg("TCombobox", fieldbackground=p["card"], background=p["card"], foreground=p["text"],
            bordercolor=p["line"], lightcolor=p["line"], darkcolor=p["line"], relief="solid",
            borderwidth=1, padding=5, insertcolor=p["bamboo_d"])
        cfg("TSpinbox", fieldbackground=p["card"], background=p["card"], foreground=p["text"],
            bordercolor=p["line"], lightcolor=p["line"], darkcolor=p["line"], relief="solid",
            borderwidth=1, padding=4, insertcolor=p["bamboo_d"])
        try:
            style.map("TEntry", bordercolor=[("focus", p["bamboo"])],
                      lightcolor=[("focus", p["bamboo"])], darkcolor=[("focus", p["bamboo"])])
            style.map("TCombobox", bordercolor=[("focus", p["bamboo"])],
                      lightcolor=[("focus", p["bamboo"])], darkcolor=[("focus", p["bamboo"])],
                      fieldbackground=[("readonly", "#FFFFFF"), ("disabled", "#F5F6F7")],
                      foreground=[("readonly", p["text"]), ("disabled", p["muted"])],
                      selectbackground=[("readonly", p["bamboo"])],
                      selectforeground=[("readonly", "#ffffff")])
        except Exception:  # noqa: BLE001
            pass
        try:
            self.root.option_add("*Toplevel.background", p["rice"])
        except Exception:  # noqa: BLE001
            pass
        # 下拉弹层与原生 Listbox（实例列表 / 本地文件列表）配色，保持与主题一致
        try:
            opt = style.master.option_add
            opt("*TCombobox*Listbox.background", p["card"])
            opt("*TCombobox*Listbox.foreground", p["text"])
            opt("*TCombobox*Listbox.selectBackground", p["bamboo"])
            opt("*TCombobox*Listbox.selectForeground", "#ffffff")
            opt("*TCombobox*Listbox.font", FONT_UI)
            opt("*TCombobox*Listbox.borderWidth", 1)
            opt("*Listbox.background", p["card"])
            opt("*Listbox.foreground", p["text"])
            opt("*Listbox.selectBackground", p["bamboo"])
            opt("*Listbox.selectForeground", "#ffffff")
            opt("*Listbox.borderWidth", 1)
            opt("*Listbox.relief", "solid")
            opt("*Listbox.font", FONT_UI)
        except Exception:  # noqa: BLE001
            pass

        cfg("TCheckbutton", background=p["rice"], foreground=p["text"], font=FONT_UI)
        try:
            style.map("TCheckbutton", indicatorcolor=[("selected", p["bamboo"]), ("active", p["bamboo_l"])])
        except Exception:  # noqa: BLE001
            pass

        # 分组卡片：统一 1px 描边、内边距与标题层级
        cfg("Card.TLabelframe", background=p["card"], bordercolor=p["line"], relief="solid",
            borderwidth=1, padding=12)
        cfg("Card.TLabelframe.Label", background=p["card"], foreground=p["bamboo_d"], font=FONT_BOLD)
        # 首页主启动英雄卡：略强调描边，形成视觉重心（不改布局）
        cfg("HeroCard.TFrame", background=p["card"], bordercolor=p["bamboo_l"], relief="solid", borderwidth=1)

        # 表格 / 进度条 / 滚动条 / 分隔线
        cfg("Treeview", background=p["card"], fieldbackground=p["card"], foreground=p["text"],
            rowheight=26, bordercolor=p["line"], font=FONT_UI, padding=4)
        cfg("Treeview.Heading", background=p["pale"], foreground=p["text"], font=FONT_BOLD, padding=6)
        try:
            style.map("Treeview", background=[("selected", p["bamboo"])],
                      foreground=[("selected", "#ffffff")])
            style.map("Treeview.Heading", background=[("active", p["pale"])])
        except Exception:  # noqa: BLE001
            pass
        cfg("Horizontal.TProgressbar", troughcolor="#E4E4E4", background=p["bamboo"],
            bordercolor=p["line"], lightcolor=p["bamboo_l"], darkcolor=p["bamboo_d"], thickness=10)
        cfg("Vertical.TScrollbar", troughcolor=p["rice"], background="#D2D2D2", arrowcolor=p["text"], width=10)
        cfg("Horizontal.TScrollbar", troughcolor=p["rice"], background="#D2D2D2", arrowcolor=p["text"], height=10)
        cfg("TSeparator", background=p["line"])

        # 所有 Toplevel 弹窗外层使用与主界面一致的浅灰底，避免系统默认灰边。
        if not getattr(self, "_toplevel_bg_patched", False):
            original_toplevel = tk.Toplevel

            class _StyledToplevel(original_toplevel):
                def __init__(self, *args, **kwargs):
                    super().__init__(*args, **kwargs)
                    try:
                        self.configure(bg=p["rice"])
                    except Exception:  # noqa: BLE001
                        pass

            tk.Toplevel = _StyledToplevel
            self._toplevel_bg_patched = True

    def _apply_theme(self, name: str) -> None:
        """设置页切换主题：默认灰阶主题走自定义样式；其余基础主题在其上叠加自定义配色。"""
        try:
            if name == THEME_DEFAULT:
                self._setup_theme("clam")
            else:
                try:
                    ttk.Style().theme_use(name)
                except Exception:  # noqa: BLE001
                    pass
                self._setup_theme(name)
        except Exception:  # noqa: BLE001
            try:
                self._setup_theme("clam")
            except Exception:  # noqa: BLE001
                pass
        # r5：主题样式重建后，若当前有自定义背景图，重新叠加卡片联动底色；无图则保持主题实色。
        self._apply_card_tint()
        # r6：主题重建后同步首页局部衬底/文字配色，避免样式被主题覆盖。
        self._apply_home_glass()

    def _build_theme_scheme_card(self, parent: ttk.Frame) -> None:
        """外观页顶部：四套视觉方案 2×2 网格，点击即切换并写回 config.json 的 appearance.theme。"""
        card = self._section(parent, ui_text.THEME_CARD_TITLE)
        card.columnconfigure(0, weight=1, uniform="scheme")
        card.columnconfigure(1, weight=1, uniform="scheme")
        self.theme_scheme_cards: dict[str, tk.Frame] = {}
        self.theme_scheme_status_var = tk.StringVar()
        current = tk_theme.read_theme(self.cfg)
        for idx, key in enumerate(tk_theme.THEME_ORDER):
            row, col = divmod(idx, 2)
            swatch_bg, swatch_accent = tk_theme.THEME_SWATCHES[key]
            cell = tk.Frame(card, bg=PALETTE["card"], relief="solid", borderwidth=1,
                            padx=12, pady=10, cursor="hand2")
            cell.grid(row=row, column=col, sticky="ew", padx=6, pady=6)
            sw_row = tk.Frame(cell, bg=PALETTE["card"])
            sw_row.pack(fill="x", pady=(0, 8))
            tk.Frame(sw_row, bg=swatch_bg, width=34, height=22, relief="solid",
                     borderwidth=1).pack(side="left", padx=(0, 8))
            tk.Frame(sw_row, bg=swatch_accent, width=34, height=22, relief="solid",
                     borderwidth=1).pack(side="left")
            ttk.Label(cell, text=tk_theme.THEME_LABELS[key],
                      style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(cell, text=tk_theme.THEME_DESCRIPTIONS[key], style="CardMuted.TLabel",
                      wraplength=360, justify="left").pack(anchor="w", pady=(4, 0))

            def _bind_click(widget, k=key):
                widget.bind("<Button-1>", lambda _e, kk=k: self._on_select_scheme(kk))
                for ch in widget.winfo_children():
                    _bind_click(ch, k)

            _bind_click(cell)
            self.theme_scheme_cards[key] = cell
        ttk.Label(card, textvariable=self.theme_scheme_status_var, style="CardMuted.TLabel",
                  wraplength=760, justify="left").grid(row=2, column=0, columnspan=2,
                                                       sticky="w", padx=4, pady=(6, 0))
        self._refresh_theme_scheme_selection(current)

    def _refresh_theme_scheme_selection(self, current: str) -> None:
        current = tk_theme.normalize(current)
        for key, cell in getattr(self, "theme_scheme_cards", {}).items():
            try:
                if key == current:
                    cell.configure(bg=PALETTE["pale"], borderwidth=2,
                                   highlightbackground=PALETTE["bamboo"])
                else:
                    cell.configure(bg=PALETTE["card"], borderwidth=1,
                                   highlightbackground=PALETTE["line"])
            except Exception:  # noqa: BLE001
                pass
        self.theme_scheme_status_var.set(
            ui_text.THEME_STATUS_FMT.format(name=tk_theme.THEME_LABELS[current]))

    def _on_select_scheme(self, key: str) -> None:
        key = tk_theme.write_theme(self.cfg, key)
        # 盖 schema=2 章：否则下次启动 migrate_appearance 会把无 schema 的新选方案当旧配置强制归位 bright
        try:
            self.cfg.setdefault("appearance", {})[cfg_mod.APPEARANCE_SCHEMA_KEY] = cfg_mod.APPEARANCE_SCHEMA
        except Exception:  # noqa: BLE001
            pass
        try:
            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001
            pass
        tk_theme.apply_to_palette(PALETTE, key)
        try:
            self._apply_theme(THEME_DEFAULT)
        except Exception:  # noqa: BLE001
            pass
        try:
            self._apply_background_all()
        except Exception:  # noqa: BLE001
            pass
        self._refresh_theme_scheme_selection(key)
        try:
            self.diag.write("info", "外观主题切换", theme=key)
        except Exception:  # noqa: BLE001
            pass

    # ---------------- 界面骨架：顶栏 / 侧栏 / 内容栈 / 底栏 ----------------

    def _build_ui(self) -> None:
        # 顶部不再构建独立信息条：窗口标题栏下方直接是主导航栏；账户/实例/状态在首页卡片内展示。
        self._build_navbar()
        self._build_body()
        self._build_bottombar()

        # 全局鼠标滚轮（在可见页面的滚动画布上滚动；文本/列表/表格保留原生滚轮）
        self.root.bind_all("<MouseWheel>", self._on_mousewheel)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._show_page("home")

    def _build_navbar(self) -> None:
        """顶部一级分类栏：只放模块入口与选中态；具体文件操作仍在对应页面内。"""
        bar = ttk.Frame(self.root, style="NavBar.TFrame")
        bar.pack(side="top", fill="x")
        self.nav_bar = bar

        # 导航栏左侧不再放重复品牌文字：原生窗口标题栏/任务栏已显示品牌图标与标题，
        # 账户卡大标题显示当前角色名；分类区在中部居中显示。
        # r6：“更多”不再固定在窗口最右侧，而是放在最后一个导航项（设置）右侧同一行，
        # 菜单对象、菜单项与回调保持不变；窄窗口横向滚动时它随导航项一起移动。
        canvas = tk.Canvas(bar, height=48, bg=PALETTE["ink"], highlightthickness=0, borderwidth=0)
        canvas.pack(side="left", fill="x", expand=True, padx=(14, 0))
        self.nav_canvas = canvas
        nav_inner = ttk.Frame(canvas, style="NavBar.TFrame")
        nav_win = canvas.create_window((0, 0), window=nav_inner, anchor="nw")
        center_frame = ttk.Frame(nav_inner, style="NavBar.TFrame")
        center_frame.pack(anchor="center", pady=6)

        def _sync_nav_width(event) -> None:
            if not self._configure_size_changed("navbar", event):
                return
            try:
                canvas.itemconfigure(nav_win, width=event.width)
            except Exception:  # noqa: BLE001
                pass

        canvas.bind("<Configure>", _sync_nav_width)
        nav_inner.bind("<Configure>",
                       lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))

        for key, text in ui_text.NAV:
            btn = ttk.Button(center_frame, text=text, style="TopNav.TButton",
                             command=lambda k=key: self._show_page(k))
            btn.pack(side="left", padx=6, pady=0)
            self.nav_buttons[key] = btn

        # 「更多」菜单仍保留资源/账户入口，避免删掉顶部按钮后功能无处可进。
        # 父容器改为 center_frame：与“设置”导航按钮同一行、紧邻其右侧；不使用 side=right，
        # 避免在宽窗口中孤零零贴到窗口右边缘。
        more = tk.Menubutton(center_frame, text="更多 ▾", bg=PALETTE["ink"], fg="#1B1B1B",
                             activebackground=PALETTE["ink_2"], activeforeground="#1B1B1B",
                             relief="flat", borderwidth=0, font=FONT_BOLD, padx=12, pady=8,
                             indicatoron=False, cursor="hand2")
        more.pack(side="left", padx=(12, 0), pady=0)
        menu = tk.Menu(more, tearoff=0, bg=PALETTE["card"], fg=PALETTE["text"],
                       activebackground=PALETTE["bamboo_l"], activeforeground=PALETTE["bamboo_d"],
                       borderwidth=1, relief="solid")
        for label, cmd in [
            ("版本选择（已下载）", lambda: self._show_page("instances")),
            ("资源中心（模组/整合包/地图）", lambda: self._show_page("resources")),
            ("账户与皮肤", lambda: self._show_page("accounts")),
            ("环境自检", self.on_self_check),
            ("打开配置目录", self.on_open_config_dir),
            ("保存日志", self.on_save_log),
            ("打开实例目录", self.on_open_instance_dir),
            ("备份当前实例", self.on_backup),
            ("从备份恢复", self.on_restore),
            ("高级导入整合包", self.on_import_advanced),
        ]:
            menu.add_command(label=label, command=cmd)
        more.configure(menu=menu)

    def _build_body(self) -> None:
        body = ttk.Frame(self.root, style="Page.TFrame")
        self.body_frame = body
        body.pack(side="top", fill="both", expand=True)

        # 内容栈：顶部一级分类切换；版本/资源页内部再用左侧二级分类栏
        content = ttk.Frame(body, style="Page.TFrame")
        content.pack(side="top", fill="both", expand=True)
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, weight=1)

        for key in PAGE_ORDER:
            outer = ttk.Frame(content, style="Page.TFrame")
            outer.grid(row=0, column=0, sticky="nsew")
            outer.rowconfigure(0, weight=1)
            # 系统级重绘（窗口还原/移动/被遮挡后）也同步一次几何，不再依赖鼠标事件。
            outer.bind("<Expose>", lambda _e, k=key: self._on_page_expose(k), add="+")
            self.pages[key] = outer

            if key in ("versions", "resources"):
                outer.columnconfigure(0, minsize=160, weight=0)
                outer.columnconfigure(1, weight=1)
                rail = ttk.Frame(outer, style="Card.TFrame")
                rail.grid(row=0, column=0, sticky="ns", padx=(8, 4), pady=8)
                right = ttk.Frame(outer, style="Page.TFrame")
                right.grid(row=0, column=1, sticky="nsew", padx=(4, 8), pady=8)
                right.grid_rowconfigure(0, weight=1)
                right.grid_columnconfigure(0, weight=1)
                inner = self._make_scroll_page(right, key)
                self.page_rails[key] = rail
            else:
                # 首页为固定启动台布局，不显示纵向滚动条；其余页面保留滚动容器。
                inner = self._make_scroll_page(outer, key, scrollable=(key != "home"))
                self.page_rails[key] = None

            self.page_inners[key] = inner

        self._safe_build_page("home", self._build_home_page, self.page_inners["home"])
        self._safe_build_page("versions", self._build_versions_page, self.page_inners["versions"], rail=self.page_rails["versions"])
        self._safe_build_page("resources", self._build_resources_page, self.page_inners["resources"], rail=self.page_rails["resources"])
        self._safe_build_page("instances", self._build_instances_page, self.page_inners["instances"])
        self._safe_build_page("accounts", self._build_accounts_page, self.page_inners["accounts"])
        self._safe_build_page("personalize", self._build_personalize_page, self.page_inners["personalize"])
        self._safe_build_page("settings", self._build_settings_page, self.page_inners["settings"])

    def _safe_build_page(self, key: str, builder, *args, **kwargs) -> None:
        """单个页面构建失败只记日志并在页内提示，不让整个进程退出码 1。"""
        try:
            builder(*args, **kwargs)
        except BaseException as exc:  # noqa: BLE001 - 页面隔离：任何异常都不拖垮主窗口
            try:
                self.diag.write("error", f"页面构建失败：{key}", error=exc)
            except Exception:  # noqa: BLE001
                pass
            inner = self.page_inners.get(key)
            if inner is not None:
                try:
                    ttk.Label(
                        inner,
                        text=f"页面「{key}」构建失败：{type(exc).__name__}: {exc}（已跳过，其他页面仍可使用）",
                        style="CardMuted.TLabel", wraplength=760, justify="left",
                    ).pack(anchor="w", padx=16, pady=16)
                except Exception:  # noqa: BLE001
                    pass

    def _build_bottombar(self) -> None:
        # UI18 下载中心：底部紧凑任务卡 + 可展开阶段详情；默认不占位，有任务时 pack 在状态条上方。
        self.download_panel = ttk.Frame(self.root, style="CardBox.TFrame", padding=0)
        header = ttk.Frame(self.download_panel, style="Card.TFrame", padding=(12, 8))
        header.pack(fill="x")

        self.download_icon_label = ttk.Label(header, text="⬇", width=4, anchor="center",
                                             font=("Microsoft YaHei UI", 20, "bold"))
        self.download_icon_label.pack(side="left", padx=(0, 10))

        middle = ttk.Frame(header, style="Card.TFrame")
        middle.pack(side="left", fill="x", expand=True)
        title_row = ttk.Frame(middle, style="Card.TFrame")
        title_row.pack(fill="x")
        self.download_title_var = tk.StringVar(value="暂无下载任务")
        ttk.Label(title_row, textvariable=self.download_title_var, style="CardTitle.TLabel",
                  anchor="w").pack(side="left")
        self.download_status_badge_var = tk.StringVar(value="")
        ttk.Label(title_row, textvariable=self.download_status_badge_var, style="CardMuted.TLabel",
                  anchor="w").pack(side="left", padx=(10, 0))
        progress_row = ttk.Frame(middle, style="Card.TFrame")
        progress_row.pack(fill="x", pady=(4, 0))
        self.download_progress_row = progress_row
        self.download_progress = ttk.Progressbar(progress_row, mode="determinate", length=260)
        self.download_progress.pack(side="left")
        self.download_pct_var = tk.StringVar(value="")
        ttk.Label(progress_row, textvariable=self.download_pct_var, style="CardMuted.TLabel",
                  width=7, anchor="w").pack(side="left", padx=(8, 0))
        self.download_count_var = tk.StringVar(value="")
        ttk.Label(progress_row, textvariable=self.download_count_var, style="CardMuted.TLabel",
                  anchor="w").pack(side="left", padx=(10, 0))

        actions = ttk.Frame(header, style="Card.TFrame")
        actions.pack(side="right", padx=(8, 0))
        self.download_actions = actions
        self.download_detail_btn = ttk.Button(actions, text="查看详情 ▸", style="Small.TButton",
                                               command=self._toggle_download_panel)
        self.download_detail_btn.pack(side="left", padx=(0, 6))
        self.download_open_btn = ttk.Button(actions, text="前往版本选择", style="Small.TButton",
                                            command=self._open_downloaded_version, state="disabled")
        self.download_open_btn.pack(side="left", padx=(0, 6))
        self.download_retry_btn = ttk.Button(actions, text="重试失败项", style="Small.TButton",
                                              command=self._retry_current_download, state="disabled")
        self.download_retry_btn.pack(side="left", padx=(0, 6))
        self.download_cancel_btn = ttk.Button(actions, text="取消任务", style="Small.TButton",
                                              command=self._cancel_current_download, state="disabled")
        self.download_cancel_btn.pack(side="left")

        self.download_detail_frame = ttk.Frame(self.download_panel, style="Card.TFrame", padding=(12, 8))
        self.download_target_var = tk.StringVar(value="")
        ttk.Label(self.download_detail_frame, textvariable=self.download_target_var,
                  style="CardMuted.TLabel", wraplength=1050, justify="left").pack(anchor="w", pady=(0, 6))
        stage_row = ttk.Frame(self.download_detail_frame, style="Card.TFrame")
        self.download_stage_row = stage_row
        stage_row.pack(fill="x", pady=(0, 6))
        stage_canvas = tk.Canvas(stage_row, height=220, highlightthickness=0,
                                 bg=PALETTE["card"])
        stage_sb = ttk.Scrollbar(stage_row, orient="vertical", command=stage_canvas.yview)
        self.download_stage_frame = ttk.Frame(stage_canvas, style="Card.TFrame")
        self.download_stage_frame.bind(
            "<Configure>", lambda _e: stage_canvas.configure(scrollregion=stage_canvas.bbox("all"))
        )
        stage_canvas.create_window((0, 0), window=self.download_stage_frame, anchor="nw")
        stage_canvas.configure(yscrollcommand=stage_sb.set)
        stage_canvas.pack(side="left", fill="both", expand=True)
        stage_sb.pack(side="right", fill="y")
        self.download_current_file_var = tk.StringVar(value="")
        ttk.Label(self.download_detail_frame, textvariable=self.download_current_file_var,
                  style="CardMuted.TLabel", wraplength=1050, justify="left").pack(anchor="w", pady=(6, 0))
        self.download_empty_btn = ttk.Button(
            self.download_detail_frame, text="去下载游戏版本", style="Accent.TButton",
            command=self._go_download_versions_from_center)

        # 兼容旧回调：保留隐藏 Treeview 作为任务行数据容器，不再作为可见界面。
        self.download_tree = ttk.Treeview(
            self.download_panel, columns=("status", "name", "detail"), show="headings", height=7
        )
        for tag, color in [
            ("waiting", PALETTE["muted"]),
            ("running", PALETTE["bamboo_d"]),
            ("done", "#2B2F33"),
            ("failed", PALETTE["danger"]),
            ("skipped", "#3D3D3D"),
        ]:
            self.download_tree.tag_configure(tag, foreground=color)

        self.bottom_bar = ttk.Frame(self.root, style="BottomBar.TFrame")
        self.bottom_bar.pack(side="bottom", fill="x")
        ttk.Separator(self.bottom_bar, orient="horizontal").pack(fill="x", side="top")
        inner = ttk.Frame(self.bottom_bar, style="BottomBar.TFrame")
        inner.pack(fill="x", padx=12, pady=6)

        # 左下角下载中心入口：图标按用户要求使用像素风镐子（assets/logo/pickaxe.png），
        # 不再使用草方块；草方块仍保留在游戏版本/下载任务等语义位置。
        entry_wrap = ttk.Frame(inner, style="BottomBar.TFrame")
        entry_wrap.pack(side="left", padx=(0, 12))
        self.download_entry_btn = ttk.Button(
            entry_wrap, text="下载中心", style="DownloadEntry.TButton",
            compound="left", command=self._toggle_download_center)
        self.download_entry_btn.pack(side="left")
        self.download_entry_badge = tk.Label(
            entry_wrap, text="", bg=PALETTE["danger"], fg="#ffffff",
            font=("Microsoft YaHei UI", 8, "bold"), padx=4, pady=1, borderwidth=0)
        self._attach_tooltip(self.download_entry_btn, "打开下载中心：查看任务、阶段进度、失败重试和目标目录")
        try:
            self._update_download_entry(None)
        except Exception:  # noqa: BLE001 - 图标初始化失败不影响底栏
            pass

        # r5：状态标签左对齐、左右留白充足，长文本不被相邻下载入口/右侧说明裁切；
        # 完整值走 tooltip，空间不足时由 Tk 自行截断但悬停可看全。
        self.status_label = ttk.Label(inner, textvariable=self.status_var,
                                      style="StatusBar.TLabel")
        self.status_label.pack(side="left", fill="x", expand=True, padx=(10, 8), anchor="w")
        try:
            self._attach_tooltip(self.status_label, lambda: self.status_var.get())
        except Exception:  # noqa: BLE001
            pass
        # UI18.1：移除底部装饰性空进度槽；真实下载进度在下载中心任务卡中显示。
        ttk.Label(inner, text=ui_text.FOOTER_NOTE,
                  style="BottomHint.TLabel").pack(side="right", padx=(8, 10))
        # r7.7：底栏常驻构建标识（r7.7 · 短哈希），与窗口标题一致，便于截图自证。
        self.build_stamp_var = tk.StringVar(value=f"构建 {build_stamp()}")
        self.build_stamp_label = ttk.Label(inner, textvariable=self.build_stamp_var,
                                           style="BottomHint.TLabel")
        self.build_stamp_label.pack(side="right", padx=(8, 0))

    # ---------------- r7.8 拖动白闪治理：<Configure> 尺寸守卫 ----------------

    def _configure_size_changed(self, key: str, event) -> bool:
        """``<Configure>`` 只关心尺寸：纯位置移动（x/y 变、w/h 不变）直接返回 False。

        根因：Windows 上移动窗口会持续派发 ``<Configure>``；旧实现每次都对 Canvas
        重新 ``itemconfigure``/改 ``scrollregion``/重排背景，拖动时叠加成重绘风暴，
        表现就是“跟着鼠标慢 + 内容区发白”。
        """
        try:
            size = (int(getattr(event, "width", 0) or 0), int(getattr(event, "height", 0) or 0))
        except Exception:  # noqa: BLE001
            return True
        if size[0] <= 1 or size[1] <= 1:
            return False
        last = self._configure_size_cache.get(key)
        if last == size:
            self._configure_skipped_count += 1
            return False
        self._configure_size_cache[key] = size
        self._configure_applied_count += 1
        return True

    def _theme_toplevel(self, parent=None) -> tk.Toplevel:
        """r7.9：所有弹窗统一铺项目底色。

        Tk 的 Toplevel 默认底是系统色（Windows 上是白/浅灰），窗口拉伸或内容重排时
        会先露出这块默认底再被控件盖住，看起来就是「闪一下白」。这里统一在构造时就
        设成页面底色，配合内容区的 CardBox 卡片，拉伸/切页不会再有白块漏出来。
        """
        win = tk.Toplevel(self.root if parent is None else parent)
        try:
            win.configure(bg=PALETTE["pale"])
        except Exception:  # noqa: BLE001 - mock 控件或无 display 时忽略
            pass
        return win

    def _on_root_configure(self, event=None) -> None:
        """主窗 Configure：区分「纯移动」与「真实缩放」。

        - 纯移动：只登记移动状态并重置 trailing 定时器，**不**重绘、不重建、不 update；
        - 真实缩放：登记一次合并的脏标记，交给渲染管线在空闲帧统一处理。
        """
        try:
            size = (int(event.width), int(event.height))
        except Exception:  # noqa: BLE001
            return
        prev = self._root_geometry
        if prev == size:
            self._begin_window_move()
            return
        self._root_geometry = size
        self._window_resize_events += 1
        key = getattr(self, "current_page", "")
        if key:
            try:
                self._mark_render("content", f"root_resize:{key}")
            except Exception:  # noqa: BLE001
                pass
            # 尺寸真变了才需要重算背景（且有按尺寸缓存），拖动中不做任何事。
            try:
                self._schedule_bg_apply(key)
            except Exception:  # noqa: BLE001
                pass

    def _begin_window_move(self, delay_ms: int = 160) -> None:
        """标记“正在拖动”，并把一切重绘延后到停止 160ms 后统一补一次。"""
        self._window_moving = True
        self._window_move_events = int(getattr(self, "_window_move_events", 0)) + 1
        prev = getattr(self, "_move_settle_after", None)
        if prev is not None:
            try:
                self.root.after_cancel(prev)
            except Exception:  # noqa: BLE001
                pass
            self._move_settle_after = None
        try:
            self._move_settle_after = self.root.after(
                max(80, int(delay_ms)), self._end_window_move)
        except Exception:  # noqa: BLE001
            self._window_moving = False

    def _end_window_move(self) -> None:
        """拖动停止：一次性补齐拖动期间被推迟的几何同步与背景贴图。"""
        self._move_settle_after = None
        self._window_moving = False
        pending = sorted(self._deferred_after_move)
        self._deferred_after_move.clear()
        for key in pending:
            try:
                self._sync_scroll_page_height(key)
            except Exception:  # noqa: BLE001
                pass
            try:
                self._apply_bg_to_page(key)
            except Exception:  # noqa: BLE001
                pass
        if pending:
            try:
                self._redraw_page_now(getattr(self, "current_page", pending[0]))
            except Exception:  # noqa: BLE001
                pass

    def _defer_during_move(self, key: str) -> bool:
        """若正在拖动，则把 key 记入待补队列并返回 True（调用方应立即返回）。"""
        if not getattr(self, "_window_moving", False):
            return False
        if key:
            self._deferred_after_move.add(key)
        return True

    def _make_scroll_page(self, parent: ttk.Frame, key: str, scrollable: bool = True) -> tk.Widget:
        """为页面创建纵向滚动画布，返回内部内容容器（BgHostLabel，可在空隙绘制背景图）。"""
        if not scrollable:
            # 固定首页也使用 Canvas 背景图元 + 普通 Frame 内容层，避免 Label 背景图
            # 在 Windows 切页重绘时覆盖/遮挡子控件（此前需鼠标移动才刷新）。
            canvas = tk.Canvas(parent, bg=PALETTE["rice"], highlightthickness=0, borderwidth=0)
            canvas.pack(fill="both", expand=True)
            inner = BgHostLabel(canvas, bg=PALETTE["rice"], padx=0, pady=0)
            bg_item = canvas.create_image(0, 0, anchor="nw", tags="page-bg")
            win_id = canvas.create_window((0, 0), window=inner, anchor="nw")

            def _sync_fixed_home(event=None) -> None:
                # r7.8：只有尺寸真的变了才重排；纯位置移动（拖动）不触发任何重绘。
                if event is not None and not self._configure_size_changed(f"{key}:fixed", event):
                    return
                if getattr(self, "_window_moving", False):
                    self._defer_during_move(key)
                    return
                try:
                    canvas.itemconfigure(win_id, width=canvas.winfo_width(),
                                         height=canvas.winfo_height())
                    canvas.configure(scrollregion=canvas.bbox("all"))
                except Exception:  # noqa: BLE001
                    pass
                self._schedule_bg_apply(key)

            canvas.bind("<Configure>", _sync_fixed_home)
            inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
            # Tk 9.0/Windows 下最小化恢复、切页或 Map 后可能出现控件已创建但未重绘；
            # 只在映射/可见性变化时做一次轻量同步，不绑定高频 Motion 或全量刷新。
            # 系统级 Map/Visibility 只登记内容层脏标记，由统一帧调度合并成一帧；
            # 不再直接 _force_page_redraw（那会在切页时叠加 2–3 次整页重绘 → 卡顿）。
            canvas.bind("<Map>", lambda _e, k=key: self._mark_render("content", f"map:{k}"))
            canvas.bind("<Visibility>", lambda _e, k=key: self._mark_render("content", f"visibility:{k}"))
            inner.bind("<Map>", lambda _e, k=key: self._mark_render("content", f"inner_map:{k}"))
            self.page_canvases[key] = canvas
            self.page_bg_items[key] = bg_item
            self.page_window_ids[key] = win_id
            return inner

        canvas = tk.Canvas(parent, bg=PALETTE["rice"], highlightthickness=0, borderwidth=0)
        inner = BgHostLabel(canvas, bg=PALETTE["rice"], padx=0, pady=0)
        bg_item = canvas.create_image(0, 0, anchor="nw", tags="page-bg")
        win_id = canvas.create_window((0, 0), window=inner, anchor="nw")

        def _sync_height() -> None:
            try:
                req_h = inner.winfo_reqheight()
                canvas.itemconfigure(win_id, height=max(canvas.winfo_height(), req_h))
                bbox = canvas.bbox(win_id)
                canvas.configure(scrollregion=bbox or (0, 0, inner.winfo_width(), req_h))
            except Exception:  # noqa: BLE001
                pass

        def _after_scroll() -> None:
            # r6：滚动条拖动只同步滚动区域几何；不主动重绘/切页/加载，Tk 原生滚动负责绘制。
            try:
                _sync_height()
            except Exception:  # noqa: BLE001
                pass

        def _scrollbar_command(*args) -> None:
            canvas.yview(*args)
            _after_scroll()
            self._schedule_page_scroll_settle(key, 80)

        sb = ttk.Scrollbar(parent, orient="vertical", command=_scrollbar_command)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        self.page_window_ids[key] = win_id
        self.page_bg_items[key] = bg_item

        # 仅更新滚动区域；背景图放在 Canvas 图元上，避免 Label 容器图片覆盖/重绘子控件。
        def _on_inner_cfg(event) -> None:
            _sync_height()

        inner.bind("<Configure>", _on_inner_cfg)
        inner.bind("<Map>", lambda _e, k=key: (
            self._sync_scroll_page_height(k),
            self.root.after_idle(lambda: self._force_page_redraw(k)),
        ))

        def _on_canvas_cfg(event, k=key, c=canvas, wid=win_id) -> None:
            # r7.8：拖动窗口只改变窗口位置，Canvas 尺寸没变；这类 Configure 直接丢弃，
            # 不再 itemconfigure/scrollregion/重贴背景（否则拖动时叠加成重绘风暴 + 白闪）。
            if not self._configure_size_changed(f"{k}:canvas", event):
                return
            if getattr(self, "_window_moving", False):
                self._defer_during_move(k)
                return
            try:
                c.itemconfigure(wid, width=event.width)
                req_h = inner.winfo_reqheight()
                c.itemconfigure(wid, height=max(event.height, req_h))
                _sync_height()
            except Exception:  # noqa: BLE001
                pass
            self._schedule_bg_apply(k)

        canvas.bind("<Configure>", _on_canvas_cfg)
        canvas.bind("<Map>", lambda _e, k=key: (
            self._sync_scroll_page_height(k),
            self.root.after_idle(lambda: self._force_page_redraw(k)),
        ))
        self.page_canvases[key] = canvas
        return inner

    def _sync_scroll_page_height(self, key: str, force: bool = False) -> None:
        """按活动面板自然高度同步滚动容器（r7.8：几何未变直接跳过，且不再同步刷新）。

        旧实现每次都调用 ``canvas.update_idletasks()`` 并重写 ``scrollregion``——滚轮每停一次
        就要同步泵一轮几何，表现为“滚一下就重绘一次”。现在：
        - 不调用 ``update_idletasks()``/``update()``（只读 ``winfo_reqheight`` 等属性）；
        - 用 (视口宽, 目标高, 内容请求高) 作为几何签名，签名相同直接返回；
        - 只有签名真的变化时才 itemconfigure/scrollregion。
        """
        canvas = self.page_canvases.get(key)
        inner = self.page_inners.get(key)
        win_id = self.page_window_ids.get(key)
        if canvas is None or inner is None or win_id is None:
            return
        try:
            req_h = int(inner.winfo_reqheight())
            view_w = int(canvas.winfo_width() or 0)
            view_h = int(canvas.winfo_height() or 0)
            target_h = max(view_h, req_h)
            sig = (view_w, target_h, req_h)
            if not force and self._scroll_geometry_sig.get(key) == sig:
                self._scroll_geometry_skipped += 1
                return
            self._scroll_geometry_sig[key] = sig
            canvas.itemconfigure(win_id, height=target_h)
            if view_w > 1:
                canvas.itemconfigure(win_id, width=view_w)
            bbox = canvas.bbox(win_id)
            canvas.configure(scrollregion=bbox or (0, 0, view_w or inner.winfo_reqwidth(), req_h))
        except Exception:  # noqa: BLE001
            pass

    def _schedule_page_scroll_settle(self, key: str, delay_ms: int = 90) -> None:
        """r7.3：所有滚动页共用的高频滚动合并钩子。

        滚轮/滚动条拖动时只取消并重置一个 trailing 定时器，不立即重建控件、不泵帧、
        不发网络请求；滚动暂停后再同步几何并执行页面注册的轻量可见区补齐。
        """
        if key not in self.page_canvases:
            return
        old = self._page_scroll_after.get(key)
        if old is not None:
            try:
                self.root.after_cancel(old)
            except Exception:  # noqa: BLE001
                pass
        try:
            self._page_scroll_after[key] = self.root.after(
                max(16, int(delay_ms)), lambda k=key: self._run_page_scroll_settle(k)
            )
        except Exception:  # noqa: BLE001
            self._page_scroll_after[key] = None

    def _run_page_scroll_settle(self, key: str) -> None:
        self._page_scroll_after[key] = None
        if getattr(self, "current_page", "") != key:
            return
        try:
            self._sync_scroll_page_height(key)
        except Exception:  # noqa: BLE001
            pass
        if key == "versions":
            self._run_version_increment_check()
        hook = self._page_scroll_hooks.get(key)
        if callable(hook):
            try:
                hook()
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def _normalize_render_mode(value: str | None) -> str:
        mode = str(value or RENDER_MODE_DEFAULT)
        return mode if mode in RENDER_MODE_LABELS else RENDER_MODE_DEFAULT

    def _render_mode_flags(self) -> dict[str, bool]:
        return {
            "performance": self.render_mode == "performance",
            "compatibility": self.render_mode == "compatibility",
            "light_list": self.render_mode == "light_list",
        }

    def _version_initial_limit(self) -> int:
        return 20 if self.render_mode in ("performance", "light_list") else 50

    def _version_increment_batch(self) -> int:
        return 20 if self.render_mode in ("performance", "light_list") else 50

    def _log_max_lines(self) -> int:
        return 400 if self.render_mode == "performance" else 1800

    def _iter_widgets(self, widget: tk.Widget):
        yield widget
        try:
            children = widget.winfo_children()
        except Exception:  # noqa: BLE001
            return
        for child in children:
            yield from self._iter_widgets(child)

    def _count_widgets(self, page: tk.Widget | None) -> int:
        if page is None:
            return 0
        try:
            return sum(1 for _ in self._iter_widgets(page))
        except Exception:  # noqa: BLE001
            return 0

    def _record_page_switch(self, key: str, started: float, pumped: bool = False) -> None:
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        try:
            self.render_stats["page_switches"] = int(self.render_stats.get("page_switches", 0)) + 1
            self.render_stats["last_page"] = key
            self.render_stats["last_switch_ms"] = elapsed_ms
            self.render_stats["last_widget_count"] = self._count_widgets(self.pages.get(key))
            self.render_stats["last_repaint_pumped"] = bool(pumped)
            if key == "versions":
                self.render_stats["last_version_rows"] = sum(
                    len(body.winfo_children()) for body in self.version_group_bodies.values()
                    if body.winfo_exists()
                )
            self._update_render_stats_label()
        except Exception:  # noqa: BLE001
            pass
        # Windows 实机排查用：页面键、耗时、是否显式绘制、渲染模式、渲染管线/缓冲统计。
        try:
            pipeline = getattr(self, "render_pipeline", None)
            self.diag.write(
                "info", "切页", page=key, ms=elapsed_ms, pumped=bool(pumped),
                mode=getattr(self, "render_mode", "standard"),
                perf_mode=bool(getattr(self, "_perf_mode", False)),
                pipeline=pipeline.stats() if pipeline is not None else "未启用",
                layer_buffer=getattr(self, "layer_buffer", None).stats()
                if getattr(self, "layer_buffer", None) is not None else {},
                image_cache=self.image_refs.stats() if getattr(self, "image_refs", None) else {},
            )
        except Exception:  # noqa: BLE001
            pass

    def _update_render_stats_label(self) -> None:
        if not hasattr(self, "render_stats_var"):
            return
        stats = self.render_stats
        self.render_stats_var.set(
            f"当前模式：{RENDER_MODE_LABELS.get(stats['mode'], stats['mode'])}；"
            f"最近切页：{stats['last_page'] or '—'}，{stats['last_switch_ms']:.1f} ms；"
            f"控件 {stats['last_widget_count']} 个；版本行 {stats['last_version_rows']} 个；"
            f"帧 {getattr(getattr(self, 'render_pipeline', None), 'frames', 0)} 次"
            f"（合并 {getattr(getattr(self, 'render_pipeline', None), 'coalesced', 0)} 次）。"
        )

    def _force_page_redraw(self, key: str) -> None:
        """切页后轻量同步几何，减少 Windows 下控件文字残留。

        性能模式只立即同步一次；兼容模式增加一次较短延迟的 Canvas/几何重绘；
        普通模式最多补一次 60ms 重绘，避免多次全局 update。
        """
        self._redraw_page_now(key)
        if getattr(self, "_perf_mode", False):
            return
        if not hasattr(self, "_redraw_pending"):
            self._redraw_pending = set()
        if key not in self._redraw_pending:
            self._redraw_pending.add(key)
            delay = 45 if self.render_mode == "compatibility" else 60
            self.root.after(delay, lambda: self._redraw_page_now(key))
            self.root.after(140, lambda: self._redraw_pending.discard(key))

    def _on_page_expose(self, key: str) -> None:
        """系统触发重绘时同步当前页几何；正在主动绘制泵里时不重复进入。"""
        if key != getattr(self, "current_page", ""):
            return
        if getattr(self, "_paint_pump_guard", False):
            return
        self._redraw_page_now(key)

    def _pump_page_repaint(self, key: str, reason: str = "switch") -> bool:
        """切页后主动把绘制事件跑完，不再等鼠标移动。

        根因说明：``update_idletasks()`` 只处理空闲任务（几何/布局），**不会**分发
        ``<Expose>`` 等绘制事件；Windows + Tk 9.0 下页面 ``tkraise()`` 后系统
        只把重绘排进事件队列，必须等到下一次鼠标移动/点击才会被处理，于是表现为
        “鼠标碰一下才刷新”。这里补一次 ``update()``（处理队列内所有事件，含绘制），
        并对页面与画布补发 ``<Expose>``/``<Configure>``，再安排 16ms、60ms 各一次
        延迟重绘，覆盖 DPI 缩放导致的二次布局。

        返回是否真正执行了显式绘制泵（供日志/测试断言）。
        """
        if getattr(self, "_paint_pump_guard", False):
            # 防止 update() 内部再次触发切页/重绘导致递归。
            return False
        self._paint_pump_guard = True
        pumped = False
        try:
            page = getattr(self, "pages", {}).get(key)
            canvas = getattr(self, "page_canvases", {}).get(key)
            if page is not None:
                try:
                    page.update_idletasks()
                    page.event_generate("<Expose>", when="now")
                    page.event_generate("<Configure>", when="now")
                except Exception:  # noqa: BLE001 - 控件已销毁时忽略
                    pass
            if canvas is not None:
                try:
                    canvas.event_generate("<Configure>", when="now")
                except Exception:  # noqa: BLE001
                    pass
            self._redraw_page_now(key)
            try:
                # 关键：update() 会处理绘制/曝光事件；update_idletasks() 不会。
                # 性能模式也必须执行这一次，否则“鼠标碰一下才刷新”会重新出现。
                self.root.update()
                pumped = True
            except Exception:  # noqa: BLE001
                pumped = False
            # after_idle 再补一次可见层重绘（背景→卡片→文字已由 Tk 分层，不重建控件）。
            try:
                self.root.after_idle(lambda k=key: self._redraw_page_now(k))
            except Exception:  # noqa: BLE001
                pass
        finally:
            self._paint_pump_guard = False
        try:
            self.diag.write("info", "切页绘制泵", page=key, reason=reason,
                            mode=getattr(self, "render_mode", "standard"), pumped=pumped)
        except Exception:  # noqa: BLE001
            pass
        return pumped

    def _schedule_page_repaint_chain(self, key: str) -> None:
        """切页后的延迟补帧：16ms（首帧后）+ 60/70ms（DPI 二次布局后）。

        有渲染管线时改为登记脏区域，由管线合并成 1–2 帧；无管线时退回直接泵（兼容旧路径）。
        """
        pipeline = getattr(self, "render_pipeline", None)
        if pipeline is not None:
            self._mark_render("content", f"after16:{key}", delay_ms=16)
            if not getattr(self, "_perf_mode", False):
                delay = 60 if getattr(self, "render_mode", "standard") == "compatibility" else 70
                self._mark_render("content", f"after{delay}:{key}", delay_ms=delay)
            return
        try:
            self.root.after(16, lambda: self._pump_page_repaint(key, "after16"))
        except Exception:  # noqa: BLE001
            pass
        if getattr(self, "_perf_mode", False):
            return
        try:
            self.root.after(60 if getattr(self, "render_mode", "standard") == "compatibility" else 70,
                            lambda: self._pump_page_repaint(key, "after60"))
        except Exception:  # noqa: BLE001
            pass

    # ---------------- 渲染管线：脏标记 / 合并帧调度 / 分层重绘 ----------------
    def _schedule_render_frame(self, delay_ms: int, callback) -> None:
        """把渲染管线的一帧交给 Tk 事件循环；单独成方法便于无头替换与测试。"""
        try:
            self.root.after(max(0, int(delay_ms)), callback)
        except Exception as exc:  # noqa: BLE001
            try:
                self.diag.write("error", "渲染帧调度失败", error=exc)
            except Exception:  # noqa: BLE001
                pass

    def _mark_render(self, region: str = render_pipeline.REGION_CONTENT,
                     reason: str = "", delay_ms: int | None = None) -> None:
        """登记脏区域，由帧调度器合并后统一重绘（不直接画）。"""
        pipeline = getattr(self, "render_pipeline", None)
        if pipeline is None:
            return
        try:
            pipeline.mark_dirty(region, reason=reason or "unspecified", delay_ms=delay_ms)
        except Exception:  # noqa: BLE001
            pass

    def _render_regions(self, regions: set[str], meta: dict) -> None:
        """按层重绘，一帧内只提交一次（Tk 上的双缓冲等价做法）。

        顺序固定为 background → content → overlay：所有层变更先入 ``LayerBuffer``，
        由 ``commit()`` 一次性执行，避免逐控件刷新造成的闪烁与半更新。背景层同尺寸同参数
        命中 ``PageBackBuffer`` 时直接跳过（切页不重绘背景）。内容层内部仍走
        ``_redraw_page_now`` + ``_pump_page_repaint``：后者补发 ``<Expose>``/``<Configure>``
        并 ``update()`` 把绘制事件真正跑完（避免 Windows Tk 9.0 下“等鼠标碰一下”）。
        """
        key = getattr(self, "current_page", "home")
        reason = str(meta.get("reason", "frame"))
        started = time.perf_counter()
        buffer = getattr(self, "layer_buffer", None)
        back = getattr(self, "back_buffer", None)

        def _background_layer() -> None:
            if back is not None:
                cached_key = back.current_key(key)
                if cached_key is not None and getattr(self, "bg_applied_key", {}).get(key) == cached_key:
                    back.hits += 1
                    return
            self._apply_bg_to_page(key)

        def _content_layer() -> None:
            # r6：合并帧只做一次内容层几何/控件重绘；绘制泵（update/事件补发）仅用于
            # 切页首帧/显式 flush，滚动与普通合并帧不泵，避免高频日志和重复 update。
            self._redraw_page_now(key)
            if reason.startswith("page_switch") or reason in (
                "switch", "force", "initial", "flush", "render_mode"
            ):
                self._pump_page_repaint(key, f"frame:{reason}")

        def _overlay_layer() -> None:
            self._render_overlay_layers()

        actions = []
        if render_pipeline.REGION_BACKGROUND in regions:
            actions.append((render_pipeline.REGION_BACKGROUND, _background_layer))
        if render_pipeline.REGION_CONTENT in regions:
            actions.append((render_pipeline.REGION_CONTENT, _content_layer))
        if render_pipeline.REGION_OVERLAY in regions:
            actions.append((render_pipeline.REGION_OVERLAY, _overlay_layer))
        if buffer is None:
            for _region, action in actions:
                try:
                    action()
                except Exception:  # noqa: BLE001
                    pass
            drawn = [region for region, _a in actions]
            batch_ms = round((time.perf_counter() - started) * 1000.0, 2)
        else:
            for region, action in actions:
                buffer.queue(region, action)
            drawn = list(buffer.commit())
            batch_ms = buffer.last_batch_ms
        try:
            stats = self.render_pipeline.stats() if getattr(self, "render_pipeline", None) else {}
            self.diag.write(
                "info", "渲染帧", page=key, reason=reason, layers="+".join(drawn) or "无",
                mode=meta.get("mode", ""), pass_no=meta.get("pass", 1),
                full_redraw=bool(meta.get("full_redraw")),
                ms=batch_ms, frames=stats.get("frames"), coalesced=stats.get("coalesced"),
                batch=buffer.stats() if buffer is not None else {},
                back=back.stats() if back is not None else {},
            )
        except Exception:  # noqa: BLE001
            pass

    def _render_overlay_layers(self) -> None:
        """浮层（下载中心抽屉/详情）单独一层：只在可见时重绘，隐藏时跳过。"""
        try:
            if getattr(self, "download_panel_visible", False) and hasattr(self, "_render_download_panel"):
                task_id = getattr(self, "download_current_id", None)
                self._render_download_panel(task_id)
        except Exception:  # noqa: BLE001
            pass

    def _redraw_page_now(self, key: str) -> None:
        """立即同步页面几何（仅切页/显式重绘使用；滚动与拖动期间一律延后）。"""
        if getattr(self, "_wheel_scrolling", False) or getattr(self, "_window_moving", False):
            self._redraw_skipped_while_scroll += 1
            self._defer_during_move(key)
            return
        canvas = self.page_canvases.get(key)
        inner = self.page_inners.get(key)
        try:
            if canvas is not None:
                canvas.update_idletasks()
                win_id = self.page_window_ids.get(key)
                if win_id is not None:
                    bbox = canvas.bbox(win_id)
                    if bbox:
                        canvas.configure(scrollregion=bbox)
                    # 重新提交嵌入窗口几何，触发 Canvas 与内嵌控件重绘。
                    canvas.itemconfigure(win_id, width=canvas.winfo_width())
            if inner is not None:
                inner.update_idletasks()
            self.root.update_idletasks()
        except Exception:  # noqa: BLE001
            pass

    def _force_all_pages_redraw(self) -> None:
        for key in list(self.page_inners.keys()):
            self._force_page_redraw(key)

    def _sync_launch_buttons(self, running: bool | None = None) -> None:
        """启动/停止按钮只由进程状态这一数据源驱动，避免未启动时停止钮仍呈红色主操作态。"""
        if not hasattr(self, "launch_btn") or not hasattr(self, "stop_btn"):
            return
        if running is None:
            running = self.proc is not None
        try:
            self.launch_btn.configure(state="disabled" if running else "normal")
            self.stop_btn.configure(state="normal" if running else "disabled")
        except Exception as exc:  # noqa: BLE001
            try:
                self.diag.write("error", "启动按钮状态同步失败", error=exc)
            except Exception:  # noqa: BLE001
                pass

    def _log_home_visibility(self, stage: str = "manual") -> None:
        """采集首页控件映射/尺寸/按钮状态；失败只写诊断日志，不阻断界面。"""
        try:
            snapshot = self.diag.home_snapshot(self)
            self.diag.write("info", "首页控件可见性", stage=stage, **snapshot)
            if hasattr(self, "home_diag_var"):
                self.home_diag_var.set(
                    f"首页就绪 · {RENDER_MODE_LABELS.get(self.render_mode, self.render_mode)} · "
                    f"控件 {snapshot.get('mapped_widgets', 0)}/{snapshot.get('total_widgets', 0)}"
                )
        except Exception as exc:  # noqa: BLE001
            try:
                self.diag.write("error", "首页可见性采集失败", stage=stage, error=exc)
            except Exception:  # noqa: BLE001
                pass

    def _on_mousewheel(self, event: tk.Event) -> None:
        # 顶部分类栏内滚轮用于横向滚动分类，不滚动背后页面
        w = event.widget
        while w is not None:
            if w is self.nav_bar:
                if self.nav_canvas is not None:
                    try:
                        self.nav_canvas.xview_scroll(int(-1 * (event.delta / 120)), "units")
                    except Exception:  # noqa: BLE001
                        pass
                return
            w = getattr(w, "master", None)
        # 文本框/列表/表格保留原生滚轮，不滚动外层画布
        if isinstance(event.widget, (tk.Text, tk.Listbox, ttk.Treeview)):
            return
        key = getattr(self, "current_page", "home")
        canvas = self.page_canvases.get(key)
        if canvas is not None:
            try:
                # r6/r7.8：滚轮只滚动已加载内容。这里的允许动作只有两个：
                #   ① canvas.yview_scroll 改滚动位置；② 合并一个 trailing 结算定时器。
                # 禁止：页面重建、_build_*、refresh_*、背景重贴、update()、
                #       update_idletasks()、网络请求、图标重新解码（由 _wheel_scrolling 守卫拦截）。
                self._begin_wheel_scroll()
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
                self._schedule_page_scroll_settle(key, 90)
            except Exception:  # noqa: BLE001
                pass
        # r7.9：滚轮自己处理完就截断事件链，避免继续冒泡到别的 Canvas 触发第二次滚动
        # （同一次滚轮滚两个容器，看着就像"卡一下又跳一下"）。
        return "break"

    def _begin_wheel_scroll(self, delay_ms: int = 180) -> None:
        """登记“正在滚轮滚动”，期间所有重绘/背景贴合都被延后（只计数不执行）。"""
        self._wheel_scrolling = True
        self._wheel_events = int(getattr(self, "_wheel_events", 0)) + 1
        prev = getattr(self, "_wheel_settle_after", None)
        if prev is not None:
            try:
                self.root.after_cancel(prev)
            except Exception:  # noqa: BLE001
                pass
            self._wheel_settle_after = None
        try:
            self._wheel_settle_after = self.root.after(max(60, int(delay_ms)),
                                                       self._end_wheel_scroll)
        except Exception:  # noqa: BLE001
            self._wheel_scrolling = False

    def _end_wheel_scroll(self) -> None:
        """滚动停止：一次性补齐被延后的几何与背景（不重建任何控件）。"""
        self._wheel_settle_after = None
        self._wheel_scrolling = False
        pending = sorted(self._deferred_after_move)
        self._deferred_after_move.clear()
        for key in pending:
            try:
                self._sync_scroll_page_height(key)
            except Exception:  # noqa: BLE001
                pass
            try:
                self._apply_bg_to_page(key)
            except Exception:  # noqa: BLE001
                pass

    def _show_page(self, key: str) -> None:
        if key not in self.pages:
            return
        # r7.3：当前导航项已选中时，重复点击只保持选中态，不做整页切换/刷新/请求/重绘。
        # 首次启动 current_page 虽为 home，但 _page_shown_once 尚未记录，仍需完成首屏布局与背景应用。
        if (key == getattr(self, "current_page", "")
                and key in getattr(self, "_page_shown_once", set())):
            return
        # 点击顶部/主导航切页时，下载中心浮层自动收起；入口自身 toggle 不经过这里。
        self._hide_download_panel_if_visible()
        started = time.perf_counter()
        for attr, default in (("_page_shown_once", set()), ("_page_scroll_state", {}),
                              ("_page_state_last", {}), ("bg_applied_key", {})):
            if not hasattr(self, attr):
                setattr(self, attr, default)
        previous = getattr(self, "current_page", "")
        if previous and previous != key:
            # 离开前记下滚动位置与控件快照，切回时用于“状态一致”校验与恢复。
            self._remember_page_scroll(previous)
            try:
                self._page_state_last[previous] = self._page_state_snapshot(previous)
            except Exception:  # noqa: BLE001
                pass
        self.current_page = key
        shown_before = key in self._page_shown_once

        def refresh_target() -> None:
            # 首次进入仍走完整数据加载；再次进入只做轻量状态同步（不改写用户输入、不重排网格）。
            try:
                self._refresh_page_content(key, light=shown_before)
            except Exception as exc:  # noqa: BLE001 - 页面刷新失败不能阻断切页
                try:
                    self.diag.write("error", "切页内容刷新失败", page=key, error=exc)
                except Exception:  # noqa: BLE001
                    pass

        # r7.4：非首页先在旧页仍可见时准备目标页数据/缓存内容，避免先隐藏旧页、显示空目标页后再刷新。
        # 首页保持 r7.3 时序：先完成显示/几何重绘，再执行首页刷新，避免改变首屏与首页刷新手感。
        if key != "home":
            refresh_target()

        # 页面常驻：所有页面在启动时构建一次，切页只做显隐（grid_remove/grid + tkraise），
        # 不销毁、不重建控件树——这是“切页不空白、切回不变样”的前提。
        for other_key, other_page in getattr(self, "pages", {}).items():
            if other_key == key:
                continue
            try:
                if other_page.winfo_manager():
                    other_page.grid_remove()
            except Exception:  # noqa: BLE001 - mock/已销毁控件忽略
                pass
        try:
            self.pages[key].grid()
        except Exception:  # noqa: BLE001
            pass
        self.pages[key].tkraise()
        try:
            self.pages[key].update_idletasks()
            # 切页后立即处理几何与 Canvas 嵌入窗口，避免 Windows/Tk 9 下要等鼠标移动才绘制。
            self.root.update_idletasks()
            self._sync_scroll_page_height(key)
            self._redraw_page_now(key)
        except Exception:  # noqa: BLE001
            pass
        if key == "home":
            refresh_target()
        self._page_shown_once.add(key)

        # 主动绘制：走渲染管线的合并帧（内容层），管线不可用时退回直接绘制泵。
        pumped = False
        pipeline = getattr(self, "render_pipeline", None)
        try:
            if pipeline is not None:
                pumped = pipeline.flush(render_pipeline.REGION_CONTENT, reason=f"page_switch:{key}")
            else:
                pumped = self._pump_page_repaint(key, "switch")
        except Exception:  # noqa: BLE001
            pumped = False
        self._schedule_page_repaint_chain(key)

        # 切回时恢复滚动位置（重建/重排不再发生，但切页会让画布重新布局）。
        if shown_before:
            try:
                self.root.after_idle(lambda k=key: self._restore_page_scroll(k))
            except Exception:  # noqa: BLE001
                pass

        # 没有顶部入口的页面（资源/账户）高亮它的上级入口，避免“没有任何选中态”。
        highlight = key if key in self.nav_buttons else NAV_HIGHLIGHT_FALLBACK.get(key, "")
        for k, btn in self.nav_buttons.items():
            btn.configure(style="TopNavActive.TButton" if k == highlight else "TopNav.TButton")
        # 背景层：同尺寸同参数时立即复用已解码 PhotoImage；未命中才保留 120ms 延迟兜底。
        try:
            self._schedule_bg_apply(key, immediate=True)
        except Exception:  # noqa: BLE001
            pass
        self._record_page_switch(key, started, pumped)
        if shown_before:
            try:
                self._log_page_consistency(key)
            except Exception:  # noqa: BLE001
                pass

    # ---------------- 切页一致性：滚动位置 / 快照 / 差异日志 ----------------
    def _remember_page_scroll(self, key: str) -> None:
        if not hasattr(self, "_page_scroll_state"):
            self._page_scroll_state = {}
        canvas = getattr(self, "page_canvases", {}).get(key)
        if canvas is None:
            return
        try:
            top, _bottom = canvas.yview()
            self._page_scroll_state[key] = float(top)
        except Exception:  # noqa: BLE001
            pass

    def _restore_page_scroll(self, key: str) -> None:
        state = getattr(self, "_page_scroll_state", {}).get(key)
        canvas = getattr(self, "page_canvases", {}).get(key)
        if state is None or canvas is None or key not in self.page_canvases:
            return
        try:
            canvas.yview_moveto(float(state))
        except Exception:  # noqa: BLE001
            pass

    def _page_state_snapshot(self, key: str) -> dict:
        """采集页面身份与关键尺寸：切回后比对，确认“切走再切回完全一致”。"""
        page = getattr(self, "pages", {}).get(key)
        inner = getattr(self, "page_inners", {}).get(key)
        canvas = getattr(self, "page_canvases", {}).get(key)
        snap: dict[str, object] = {"page_id": id(page), "inner_id": id(inner)}
        try:
            snap["widgets"] = self._count_widgets(page)
        except Exception:  # noqa: BLE001
            snap["widgets"] = -1
        for name, widget in (("page", page), ("inner", inner)):
            try:
                snap[f"{name}_size"] = (int(widget.winfo_width()), int(widget.winfo_height()))
            except Exception:  # noqa: BLE001
                snap[f"{name}_size"] = None
        try:
            snap["scroll"] = round(float(canvas.yview()[0]), 4) if canvas is not None else None
        except Exception:  # noqa: BLE001
            snap["scroll"] = None
        try:
            snap["image_cache"] = self.image_refs.stats()
        except Exception:  # noqa: BLE001
            snap["image_cache"] = {}
        return snap

    def _log_page_consistency(self, key: str) -> None:
        """写“切页一致性”日志：控件数、容器 id、尺寸、滚动位置与上次离开时的差异。"""
        current = self._page_state_snapshot(key)
        previous = getattr(self, "_page_state_last", {}).get(key, {})
        diffs = {}
        for field in ("page_id", "widgets", "page_size", "inner_size"):
            old = previous.get(field)
            new = current.get(field)
            if old is not None and old != new:
                diffs[field] = [old, new]
        try:
            self.diag.write("info", "切页一致性", page=key,
                            widgets=current.get("widgets"),
                            page_size=current.get("page_size"),
                            inner_size=current.get("inner_size"),
                            scroll=current.get("scroll"),
                            image_cache=current.get("image_cache"),
                            same_page_object=bool(previous.get("page_id") == current.get("page_id")),
                            diffs=diffs or "无差异")
        except Exception:  # noqa: BLE001
            pass
        self._page_state_last[key] = current

    def _refresh_page_content(self, key: str, light: bool = False) -> None:
        """按页面键刷新数据源；切页主流程在绘制前调用它。

        ``light=True`` 表示“切回已显示过的页面”：只同步只读状态，不重排、不改写用户输入、
        不重新发起网络刷新，保证切回后与离开时一致。
        """
        if key == "home":
            self._refresh_home_page(light=light)
            return
        if key == "versions":
            if light:
                if getattr(self, "version_all_versions", None):
                    try:
                        signature = self._version_render_signature(self.version_all_versions)
                        if (signature != getattr(self, "_version_last_render_signature", None)
                                or not self.version_cards_frame.winfo_children()):
                            self._render_version_cards(self.version_all_versions)
                    except Exception:  # noqa: BLE001
                        pass
                return
            self.ensure_versions_loaded()
            return
        if key == "instances":
            if light:
                return
            self.refresh_instances()
            if hasattr(self, "refresh_version_sources"):
                self.refresh_version_sources()
            return
        if key == "resources":
            if light:
                return
            current_resource = getattr(self, "_resource_current", "mods")
            if current_resource == "mods":
                self.refresh_local()
                self._maybe_check_mod_updates_on_page()
            else:
                self.refresh_resource_category(current_resource)
            if resource_browser.is_online_category(current_resource):
                self._ensure_online_resource_browser(current_resource)
            return
        if key == "mods":
            if light:
                return
            self.refresh_local()
            self._maybe_check_mod_updates_on_page()
            return
        if key == "accounts":
            if hasattr(self, "refresh_accounts"):
                self.refresh_accounts()
            return

    def _on_close(self) -> None:
        try:
            if (getattr(self, "proc", None) is not None
                    and getattr(self, "kill_on_close_var", None) is not None
                    and self.kill_on_close_var.get()):
                game_launcher.stop_process(self.proc)
        except Exception:  # noqa: BLE001
            pass
        try:
            if hasattr(self, "music_player"):
                self.music_player.shutdown()
        except Exception:  # noqa: BLE001
            pass
        self.root.destroy()

    # ---------------- 通用小组件 ----------------

    def _section(self, parent, title: str) -> ttk.LabelFrame:
        frame = ttk.LabelFrame(parent, text=title, padding=12, style="Card.TLabelframe")
        # 防 pack/grid 混用崩溃：父容器若已有 grid 子控件（如外观页顶部说明行），
        # 本卡片也走 grid 到下一空行；否则保持 pack 纵向排列。
        try:
            if parent.grid_slaves():
                rows = [int(s.grid_info().get("row", 0)) for s in parent.grid_slaves()]
                next_row = (max(rows) + 1) if rows else 0
                parent.columnconfigure(0, weight=1)
                frame.grid(row=next_row, column=0, sticky="ew", padx=12, pady=8)
            else:
                frame.pack(fill="x", padx=12, pady=8)
        except Exception:  # noqa: BLE001 - 布局兜底，绝不让单页构建崩进程
            frame.pack(fill="x", padx=12, pady=8)
        return frame

    def _row(self, parent, label: str, widget, row: int = 0, col: int = 0):
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky="w", padx=4, pady=3)
        widget.grid(row=row, column=col + 1, sticky="ew", padx=4, pady=3)
        # 输入列随卡片宽度拉伸；动作按钮列由各页单独设置 minsize
        try:
            parent.columnconfigure(col + 1, weight=1)
        except Exception:  # noqa: BLE001
            pass
        return widget

    def _card(self, parent, title: str, row: int, col: int, span: int = 1) -> ttk.Frame:
        card = ttk.Frame(parent, style="CardBox.TFrame", padding=14)
        card.grid(row=row, column=col, columnspan=span, sticky="nsew", padx=8, pady=8)
        if title:
            ttk.Label(card, text=title, style="CardTitle.TLabel").pack(anchor="w", pady=(0, 8))
        return card

    # ---------------- 首页：启动台 ----------------

    def _build_home_page(self, parent: ttk.Frame) -> None:
        # 图1 首页：页面浅灰底 #F5F6F7，左右两列；左列账户卡（上）+ 启动卡（落左下），
        # 右列状态卡（单列五行，上）+ 最近日志卡（独立、随窗口拉伸，下）。
        try:
            parent.configure(bg=PALETTE["pale"])
            if getattr(parent, "master", None) is not None:
                parent.master.configure(bg=PALETTE["pale"])
        except Exception:  # noqa: BLE001
            pass
        parent.columnconfigure(0, weight=44, minsize=420)
        parent.columnconfigure(1, weight=56, minsize=420)
        parent.rowconfigure(0, weight=1)

        # ============ 左列：账户卡 + 启动卡 ============
        left = tk.Frame(parent, bg=PALETTE["pale"])
        self.home_left_frame = left
        # r7.1：顶部留白收紧，让品牌块靠近导航栏下方；左右列边距保持 r7 不变。
        left.grid(row=0, column=0, sticky="nsew", padx=(14, 10), pady=(4, 14))
        left.columnconfigure(0, weight=1)
        # r7.9：首页左列顶部的「小 Logo + Qingyao 名称」品牌条整条删除，
        # 账户卡成为第一个可见控件，因此账户卡回到 row=0，行权重整体上移一行。
        left.rowconfigure(0, weight=0)   # 账户卡贴合内容（首行）
        left.rowconfigure(1, weight=1)   # 弹性间隙，把启动卡压到左下
        left.rowconfigure(2, weight=0)   # 启动卡落底

        # ---- 账户卡 ----
        acct = ttk.Frame(left, style="CardBox.TFrame", padding=16)
        acct.grid(row=0, column=0, sticky="ew")
        acct.columnconfigure(0, weight=1)

        # 头部：左上头像 + 右侧角色名 / 账户状态 / 皮肤状态（r5 起不再显示实例名）。
        head = ttk.Frame(acct, style="Card.TFrame")
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(1, weight=1)
        self.home_avatar_canvas = tk.Canvas(
            head, width=76, height=76, bg=PALETTE["card"],
            highlightthickness=0, borderwidth=0, cursor="hand2")
        self.home_avatar_canvas.grid(row=0, column=0, rowspan=3, sticky="nw", padx=(0, 14))
        self.home_avatar_hint_var = tk.StringVar(value="")
        self._avatar_cache: dict[str, tk.PhotoImage] = {}
        self._avatar_load_token = 0
        self._avatar_loading_url = None
        self._draw_home_avatar()
        self.home_avatar_canvas.bind("<Button-1>", lambda _e: self._select_home_account_method(self.home_method_var.get()))
        # 头部大标题：有角色名显示角色名；无账户显示模式感知占位（r5：不再回退品牌名 Qingyao）。
        self.home_hero_name_var = tk.StringVar(value=ui_text.ACCT_EMPTY_OFFLINE)
        ttk.Label(head, textvariable=self.home_hero_name_var, style="HomeBrand.TLabel").grid(
            row=0, column=1, sticky="w")
        # 角色名下方第一行：账户类型 + UUID（r5：彻底不显示实例名/default，也不追加实例后缀）。
        self.home_hero_sub_var = tk.StringVar(value=ui_text.ACCT_HINT_OFFLINE_EMPTY)
        self.home_hero_sub_label = ttk.Label(head, textvariable=self.home_hero_sub_var,
                                              style="CardMuted.TLabel")
        self.home_hero_sub_label.grid(row=1, column=1, sticky="w", pady=(3, 0))
        # 第二行：皮肤状态（皮肤已加载 / 默认皮肤 Steve/Alex）；无账户时为低调引导文案。
        self.home_hero_meta_var = tk.StringVar(value="")
        self.home_hero_meta_label = ttk.Label(head, textvariable=self.home_hero_meta_var,
                                              style="CardMuted.TLabel")
        self.home_hero_meta_label.grid(row=2, column=1, sticky="w", pady=(1, 0))
        try:
            self._attach_tooltip(self.home_hero_sub_label,
                                  lambda: self.home_hero_sub_var.get())
        except Exception:  # noqa: BLE001 - 无 tooltip 能力时静默降级
            pass

        # 三种登录方式按钮（图1：离线登录选中灰底黑字，正版/外置白底灰边）。
        method_box = ttk.Frame(acct, style="Card.TFrame")
        method_box.grid(row=1, column=0, sticky="ew", pady=(14, 10))
        self.home_method_var = tk.StringVar(value=str(self.cfg.get("auth", {}).get("mode", "offline")))
        self.home_account_buttons: dict[str, ttk.Button] = {}
        for mode, text in (("offline", ui_text.MODE_OFFLINE),
                           ("microsoft", ui_text.MODE_MICROSOFT),
                           ("external", ui_text.MODE_EXTERNAL)):
            btn = ttk.Button(method_box, text=text, style="Mode.TButton",
                             command=lambda m=mode: self._select_home_account_method(m))
            btn.pack(side="left", padx=(0, 10))
            self.home_account_buttons[mode] = btn

        # 账户名/状态变量保留给刷新逻辑与其它页面，主卡按图1不单独占行。
        self.home_account_name_var = tk.StringVar(value="")
        self.home_account_status_var = tk.StringVar(value="")

        # 三种方式一致的内联登录/账户面板（离线用户名/UUID/保存，正版与外置表单）。
        self.home_account_detail = ttk.Frame(acct, style="Card.TFrame")
        self.home_account_detail.grid(row=2, column=0, sticky="ew")
        self.home_account_panels: dict[str, ttk.Frame] = {}
        self._build_home_account_panels(self.home_account_detail)

        # ---- 启动卡（落左下）----
        launch = ttk.Frame(left, style="CardBox.TFrame", padding=16)
        launch.grid(row=2, column=0, sticky="ew", pady=(14, 0))
        launch.columnconfigure(0, weight=1)
        ttk.Label(launch, text=ui_text.CARD_LAUNCH, style="CardTitle.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 10))

        launch_row = ttk.Frame(launch, style="Card.TFrame")
        launch_row.grid(row=1, column=0, sticky="ew")
        launch_row.columnconfigure(0, weight=3)
        launch_row.columnconfigure(1, weight=2)
        self.launch_btn = ttk.Button(launch_row, text=ui_text.BTN_LAUNCH, style="Launch.TButton",
                                     command=self.on_launch)
        self.launch_btn.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        self.stop_btn = ttk.Button(launch_row, text=ui_text.BTN_STOP, style="Stop.TButton",
                                   command=self.on_stop, state="disabled")
        self.stop_btn.grid(row=0, column=1, sticky="ew")

        # 脚注：版本 / 加载器 / 内存；长加载器名允许换行，完整值通过 tooltip 展示，避免右侧硬裁切。
        self.home_version_var = tk.StringVar(value=ui_text.STATUS_VERSION_EMPTY)
        self.home_loader_var = tk.StringVar(value=self._loader_foot_label(""))
        self.home_foot_var = tk.StringVar(value=self._home_foot_text())
        self.home_foot_label = ttk.Label(launch, textvariable=self.home_foot_var,
                                          style="CardMuted.TLabel", justify="left",
                                          wraplength=360)
        self.home_foot_label.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        try:
            self._attach_tooltip(self.home_foot_label, lambda: self.home_foot_var.get())
        except Exception:  # noqa: BLE001 - 无 tooltip 能力时静默降级
            pass

        def _fit_foot_wrap(_event=None) -> None:
            try:
                self.home_foot_label.configure(wraplength=max(220, launch.winfo_width() - 32))
            except Exception:  # noqa: BLE001
                pass

        launch.bind("<Configure>", _fit_foot_wrap)
        self.root.after_idle(_fit_foot_wrap)

        # r7.6：首页启动卡保留“版本选择（已下载）”和“版本设置”；
        # 首页“版本设置”复用版本选择页的当前版本详情处理，不再跳通用设置页。
        mini_row = ttk.Frame(launch, style="Card.TFrame")
        mini_row.grid(row=3, column=0, sticky="e", pady=(10, 0))
        self.home_settings_btn = ttk.Button(
            mini_row, text="版本设置", style="FootSmall.TButton",
            command=self._open_home_version_settings)
        self.home_settings_btn.pack(side="right")
        self.home_version_btn = ttk.Button(
            mini_row, text="版本选择（已下载）", style="FootSmall.TButton",
            command=lambda: self._show_page("instances"))
        self.home_version_btn.pack(side="right", padx=(0, 8))

        self._sync_home_account_panel()
        self._sync_launch_buttons()
        self.root.after_idle(lambda: self._log_home_visibility("home_build"))

        # ============ 右列：状态卡（单列五行）+ 日志卡（独立拉伸）============
        # 保留 BgHostLabel 作为背景图宿主（_set_page_bg_image 会 configure(image=...)）。
        right = BgHostLabel(parent, bg=PALETTE["pale"], highlightthickness=0,
                            borderwidth=0, padx=0, pady=0)
        self.home_right_frame = right
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 14), pady=14)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=0)
        right.rowconfigure(1, weight=1)

        # ---- 当前启动状态卡：单列五行键值 ----
        status_card = ttk.Frame(right, style="CardBox.TFrame", padding=16)
        status_card.grid(row=0, column=0, sticky="ew")
        status_card.columnconfigure(1, weight=1)
        ttk.Label(status_card, text=ui_text.CARD_STATUS, style="CardTitle.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.hero_inst_var = tk.StringVar(value=ui_text.status_instance())
        self.hero_java_var = tk.StringVar(value=ui_text.STATUS_JAVA_EMPTY)
        self.hero_acc_var = tk.StringVar(value="")
        self.home_memory_var = tk.StringVar(
            value=ui_text.STATUS_MEMORY_VALUE_FMT.format(mb=2048))
        _status_rows = [
            (ui_text.STATUS_ROWS[0][1], self.hero_inst_var),    # 当前实例
            (ui_text.STATUS_ROWS[1][1], self.home_version_var),  # 游戏版本
            (ui_text.STATUS_ROWS[2][1], self.hero_java_var),     # Java
            (ui_text.STATUS_ROWS[3][1], self.home_memory_var),   # 内存
            (ui_text.STATUS_ROWS[4][1], self.launch_status_var), # 启动状态
        ]
        for _i, (_cap, _var) in enumerate(_status_rows, start=1):
            ttk.Label(status_card, text=_cap, style="CardMuted.TLabel", width=8,
                      anchor="w").grid(row=_i, column=0, sticky="w", pady=5, padx=(0, 14))
            ttk.Label(status_card, textvariable=_var, style="Card.TLabel",
                      anchor="w").grid(row=_i, column=1, sticky="ew", pady=5)

        # ---- 最近日志卡：独立右下卡片，文本区占满剩余高度 ----
        log_card = ttk.Frame(right, style="CardBox.TFrame", padding=16)
        log_card.grid(row=1, column=0, sticky="nsew", pady=(14, 0))
        log_card.columnconfigure(0, weight=1)
        log_card.rowconfigure(1, weight=1)
        log_head = ttk.Frame(log_card, style="Card.TFrame")
        log_head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(log_head, text=ui_text.CARD_LOG, style="CardTitle.TLabel").pack(side="left")
        ttk.Button(log_head, text="保存日志", style="FootSmall.TButton",
                   command=self.on_save_log).pack(side="right")
        self.log_text = ScrolledText(
            log_card, height=10, wrap="word", font=FONT_MONO,
            bg=PALETTE["pale"], fg=PALETTE["text"], insertbackground=PALETTE["bamboo_l"],
            selectbackground=PALETTE["bamboo_d"], selectforeground="#ffffff",
            relief="flat", borderwidth=0, highlightthickness=1,
            highlightbackground=PALETTE["line"])
        self.log_text.grid(row=1, column=0, sticky="nsew")
        # 调试性状态行（首页就绪/控件数等）移到日志卡底部，不占状态卡主布局。
        self.home_diag_var = tk.StringVar(value="")
        ttk.Label(log_card, textvariable=self.home_diag_var, style="CardMuted.TLabel",
                  wraplength=420, justify="left").grid(row=2, column=0, sticky="w", pady=(8, 0))

    def _loader_foot_label(self, loader_id: str) -> str:
        """启动卡脚注加载器文案：未选择时明确占位（不留下半截“加载器”），vanilla 显示原版。"""
        lid = str(loader_id or "").strip()
        if not lid:
            return ui_text.FOOT_LOADER_EMPTY
        if lid.lower() == "vanilla":
            return ui_text.foot_loader(ui_text.LOADER_VANILLA)
        label = LOADER_LABELS.get(lid, lid)
        return ui_text.foot_loader(label)

    def _home_foot_text(self) -> str:
        """启动卡脚注：版本 / 加载器 / 内存；无数据时回退明确占位文案。"""
        try:
            vid = self._selected_version_id()
            ver = ui_text.foot_version(vid or "")
            loader_id = ""
            try:
                loader_id = str(self.loader_var.get() or "")
            except Exception:  # noqa: BLE001
                loader_id = ""
            loader = self._loader_foot_label(loader_id)
            mem = int(self.cfg.get("launch", {}).get("memory_mb", 2048) or 2048)
            return f"{ver}  {loader}  {ui_text.FOOT_MEMORY_FMT.format(mb=mem)}"
        except Exception:  # noqa: BLE001
            return (f"{ui_text.FOOT_VERSION_EMPTY}  {ui_text.FOOT_LOADER_EMPTY}  "
                    f"{ui_text.FOOT_MEMORY_FMT.format(mb=2048)}")

    def _load_png_photo(self, path: str, size: int = 0):
        """加载 PNG 并按整数倍 subsample 到不超过 size；失败返回 None。"""
        try:
            photo = tk.PhotoImage(file=path)
            if size and photo.width() > size:
                # 向上取整：宁可得到略小的居中图，也不能返回比 Canvas 大的图导致边缘被裁。
                factor = max(1, (photo.width() + size - 1) // size)
                photo = photo.subsample(factor, factor)
            return photo
        except Exception:  # noqa: BLE001
            return None

    def _pickaxe_photo(self, size: int = 22):
        """下载中心入口镐子图标：优先官方多尺寸 PNG（pickaxe_{size}.png），其次 pickaxe.png，
        资源缺失时才用纯 Tk 像素兜底（该兜底非官方素材）。

        按尺寸分别缓存并保留引用，避免 PhotoImage 被垃圾回收后按钮图标消失。
        """
        cache = getattr(self, "_pickaxe_photo_cache", None)
        if cache is None:
            cache = {}
            self._pickaxe_photo_cache = cache
        try:
            key = int(size or 22)
        except (TypeError, ValueError):
            key = 22
        if key in cache:
            return cache[key]
        photo = None
        try:
            path = branding.pickaxe_size_path(key) or branding.pickaxe_path()
            if path and os.path.isfile(path):
                photo = self._load_png_photo(path, key)
        except Exception:  # noqa: BLE001
            photo = None
        if photo is None:
            try:
                photo = self._draw_pickaxe_photo(key)
            except Exception:  # noqa: BLE001 - 无默认 root（mock/无显示）时静默降级为纯文字
                photo = None
        cache[key] = photo
        return photo

    def _draw_pickaxe_photo(self, size: int = 22):
        """无 PNG 时的纯 Tk 像素镐子兜底（16x16 网格放大到 size）；无 root 时返回 None。"""
        grid = (
            "................",
            ".....HHHHH......",
            "...HHHHHHHHH....",
            "..HHHhHHHHhHH...",
            ".HHH..HHH..HHH..",
            ".HH...HHH...HH..",
            "......HhH.......",
            ".....HhH........",
            "....HhH.........",
            "...HhH..........",
            "..HhH...........",
            ".HhH............",
            "HhH.............",
            "HH.............",
            "................",
            "................",
        )
        colors = {"H": "#2B2F33", "h": "#6B7280"}
        try:
            photo = tk.PhotoImage(width=size, height=size)
        except Exception:  # noqa: BLE001
            return None
        scale = max(1, size // 16)
        for y, row in enumerate(grid):
            for x, ch in enumerate(row):
                if ch in colors:
                    x0, y0 = x * scale, y * scale
                    x1, y1 = min(size, x0 + scale), min(size, y0 + scale)
                    try:
                        photo.put(colors[ch], to=(x0, y0, x1, y1))
                    except Exception:  # noqa: BLE001
                        pass
        return photo

    def _draw_grass_icon(self, canvas: tk.Canvas, size: int = 36) -> None:
        """自研等距像素方块：浅灰顶面、中灰侧面、垂边和底部暗边，全程灰阶。

        全部由 Canvas 几何图元绘制，不抓取 Mojang/PCL 截图或素材；小尺寸下保持清晰。
        """
        canvas.delete("all")
        s = float(size)
        pad = max(1.0, s * 0.055)
        cx = s / 2.0
        x0, x1 = pad, s - pad
        y0 = pad
        rh = s * 0.165
        vh = s * 0.315
        top = (cx, y0)
        right = (x1, y0 + rh)
        center = (cx, y0 + 2 * rh)
        left = (x0, y0 + rh)
        bottom_left = (x0, y0 + rh + vh)
        bottom_center = (cx, y0 + 2 * rh + vh)
        bottom_right = (x1, y0 + rh + vh)
        outline = max(1.0, s * 0.035)
        px = max(1.0, s * 0.052)

        # 两个泥土侧面：右侧略暗，形成立方体体积。
        canvas.create_polygon(
            left[0], left[1], center[0], center[1], bottom_center[0], bottom_center[1],
            bottom_left[0], bottom_left[1],
            fill="#6D6D6D", outline="#3D3D3D", width=outline,
        )
        canvas.create_polygon(
            center[0], center[1], right[0], right[1], bottom_right[0], bottom_right[1],
            bottom_center[0], bottom_center[1],
            fill="#4A4A4A", outline="#3D3D3D", width=outline,
        )

        # 底部暗边。
        canvas.create_polygon(
            bottom_left[0], bottom_left[1], bottom_center[0], bottom_center[1],
            bottom_right[0], bottom_right[1],
            bottom_right[0], bottom_right[1] + s * 0.045,
            bottom_center[0], bottom_center[1] + s * 0.045,
            bottom_left[0], bottom_left[1] + s * 0.045,
            fill="#3D3D3D", outline="",
        )

        # 侧面泥土像素点。
        for u, v, color in [
            (0.24, 0.34, "#6D6D6D"), (0.52, 0.58, "#4A4A4A"), (0.76, 0.30, "#6D6D6D"),
            (0.30, 0.68, "#4A4A4A"), (0.68, 0.62, "#6D6D6D"),
        ]:
            tx = left[0] + (center[0] - left[0]) * u
            ty = left[1] + (center[1] - left[1]) * u
            bx = bottom_left[0] + (bottom_center[0] - bottom_left[0]) * u
            by = bottom_left[1] + (bottom_center[1] - bottom_left[1]) * u
            x, y = tx, ty + (by - ty) * v
            canvas.create_rectangle(x - px * 0.55, y - px * 0.55, x + px * 0.55, y + px * 0.55,
                                    fill=color, outline="")
        for u, v, color in [
            (0.25, 0.38, "#6D6D6D"), (0.55, 0.60, "#3D3D3D"), (0.78, 0.32, "#6D6D6D"),
        ]:
            tx = center[0] + (right[0] - center[0]) * u
            ty = center[1] + (right[1] - center[1]) * u
            bx = bottom_center[0] + (bottom_right[0] - bottom_center[0]) * u
            by = bottom_center[1] + (bottom_right[1] - bottom_center[1]) * u
            x, y = tx, ty + (by - ty) * v
            canvas.create_rectangle(x - px * 0.55, y - px * 0.55, x + px * 0.55, y + px * 0.55,
                                    fill=color, outline="")

        # 侧面垂边：沿左右上边缘向下的不规则浅灰像素块。
        for u, length in [(0.16, 0.105), (0.36, 0.145), (0.58, 0.095), (0.78, 0.13)]:
            ex = left[0] + (center[0] - left[0]) * u
            ey = left[1] + (center[1] - left[1]) * u
            w = s * 0.052
            l = s * length
            canvas.create_polygon(
                ex - w / 2, ey, ex + w / 2, ey + w * 0.25,
                ex + w * 0.34, ey + l, ex - w * 0.34, ey + l * 0.86,
                fill="#6D6D6D", outline="",
            )
        for u, length in [(0.18, 0.12), (0.40, 0.09), (0.62, 0.14), (0.82, 0.10)]:
            ex = center[0] + (right[0] - center[0]) * u
            ey = center[1] + (right[1] - center[1]) * u
            w = s * 0.052
            l = s * length
            canvas.create_polygon(
                ex - w / 2, ey, ex + w / 2, ey + w * 0.25,
                ex + w * 0.34, ey + l, ex - w * 0.34, ey + l * 0.86,
                fill="#4A4A4A", outline="",
            )

        # 顶面草皮菱形。
        canvas.create_polygon(
            top[0], top[1], right[0], right[1], center[0], center[1], left[0], left[1],
            fill="#6D6D6D", outline="#3D3D3D", width=outline,
        )
        # 顶面内高光。
        canvas.create_polygon(
            cx, y0 + rh * 0.28, x1 - rh * 0.22, y0 + rh,
            cx, y0 + 2 * rh - rh * 0.28, x0 + rh * 0.22, y0 + rh,
            fill="#9E9E9E", outline="",
        )
        # 顶面深浅像素噪点，限制在菱形内。
        rx = (x1 - x0) / 2.0
        ry = rh
        for fx, fy, color in [
            (-0.48, -0.18, "#9E9E9E"), (-0.12, 0.22, "#6D6D6D"), (0.34, -0.16, "#9E9E9E"),
            (0.52, 0.24, "#6D6D6D"), (-0.34, 0.34, "#6D6D6D"), (0.06, -0.42, "#9E9E9E"),
            (0.18, 0.42, "#4A4A4A"), (-0.58, 0.12, "#9E9E9E"),
        ]:
            if abs(fx) + abs(fy) <= 0.92:
                x = cx + fx * rx
                y = y0 + rh + fy * ry
                canvas.create_rectangle(x - px / 2, y - px / 2, x + px / 2, y + px / 2,
                                        fill=color, outline="")

    def _draw_home_avatar(self) -> None:
        """首页头像入口：按当前账户显示皮肤头部；无皮肤时显示中性人物占位。"""
        self._refresh_home_avatar()

    def _current_account_display_name(self, acc: dict | None, mode: str, auth: dict) -> str:
        """头像默认 Steve/Alex 选择与账户卡标题共用的当前角色名（不改变账户卡字号）。"""
        if mode == "microsoft":
            return str((auth.get("microsoft", {}) or {}).get("username") or "")
        if mode == "external":
            return str((auth.get("external", {}) or {}).get("username") or "")
        if (acc or {}).get("mode") == "offline":
            return str((acc or {}).get("name") or "")
        return str(auth.get("offline_username") or (acc or {}).get("name") or "")

    def _set_home_hero_meta_skin_loaded(self) -> None:
        if hasattr(self, "home_hero_meta_var"):
            self.home_hero_meta_var.set(ui_text.SKIN_LOADED)

    def _set_home_hero_meta_default(self, kind_cn: str | None = None) -> None:
        if not hasattr(self, "home_hero_meta_var"):
            return
        if kind_cn:
            self.home_hero_meta_var.set(ui_text.SKIN_DEFAULT_KIND.format(kind=kind_cn))
        else:
            self.home_hero_meta_var.set(ui_text.SKIN_DEFAULT)

    def _set_home_hero_meta_empty(self, mode: str) -> None:
        if not hasattr(self, "home_hero_meta_var"):
            return
        if mode == "external":
            self.home_hero_meta_var.set(ui_text.ACCT_HINT_EXTERNAL_EMPTY)
        elif mode == "microsoft":
            self.home_hero_meta_var.set(ui_text.ACCT_HINT_MICROSOFT_EMPTY)
        else:
            self.home_hero_meta_var.set(ui_text.ACCT_HINT_OFFLINE_EMPTY)

    def _refresh_home_avatar(self, acc: dict | None = None, mode: str | None = None) -> None:
        if not hasattr(self, "home_avatar_canvas"):
            return
        auth = self.cfg.get("auth", {}) or {}
        acc = acc if acc is not None else cfg_mod.get_active_account(self.cfg)
        mode = mode or (acc or {}).get("mode") or auth.get("mode", "offline")
        identity, display_name, _card_uuid = self._home_identity(acc, mode, auth)
        # 无账户时名字置空：头像不得回退到 Steve/Alex 或品牌脸。
        self._avatar_current_identity = identity
        self._avatar_current_name = display_name if identity else ""
        self._avatar_current_uuid = _card_uuid or ""
        # ===== r7.8：头像来源三分支（avatar_policy.decide 决定，界面只按分支画）=====
        # ① 在线 + 服务端返回皮肤 → 原样渲染该皮肤（正版没换皮肤时返回的就是官方初始皮肤，
        #    禁止因名字像女生就换别的人）；
        # ② 在线 + 无皮肤纹理 → 按 metadata.model 回退官方 steve/alex（classic→Steve、slim→Alex）；
        # ③ 离线 → 官方 9 角色，按名字性别倾向 + 稳定种子（唯一允许按名字猜的分支）。
        decision = avatar_policy.decide(acc, auth, mode)
        self._avatar_auth_type = decision["auth_type"]
        self._avatar_decision = decision
        skin_url = "" if decision["auth_type"] == cfg_mod.AUTH_TYPE_OFFLINE else \
            str(decision.get("skin_url") or "")

        self._avatar_load_token += 1
        token = self._avatar_load_token
        if not identity:
            # 未注册 / 未登录：固定空白占位，不加载 Steve/Alex、不显示品牌 Logo 或棕色脸。
            self.home_avatar_hint_var.set("")
            self._set_home_hero_meta_empty(mode)
            self._draw_avatar_empty()
            return
        if decision["branch"] == avatar_policy.BRANCH_TEXTURE and skin_url:
            cached = self._avatar_cache.get(
                pixel_avatar.cache_key(skin_url, pixel_avatar.HOME_AVATAR_PX,
                                       digest=f"{self._avatar_auth_type}:"
                                              f"{_card_uuid or display_name}"))
            if cached is not None:
                self.home_avatar_hint_var.set("当前账户皮肤头像")
                self._set_home_hero_meta_skin_loaded()
                self._draw_avatar_photo(cached)
            else:
                self.home_avatar_hint_var.set("正在后台加载皮肤头像…")
                self._set_home_hero_meta_default(decision["character"] or "")
                self._draw_avatar_placeholder(name=display_name, decision=decision)
                self._load_avatar_async(skin_url, token)
            return

        # 非 texture 分支：官方初始头像（在线按 model 回退，离线按名字倾向）
        character = decision["character"] or "steve"
        if decision["branch"] == avatar_policy.BRANCH_OFFLINE_DEFAULT:
            hint = f"{decision['reason']}：{character.title()}"
        else:
            hint = decision["reason"]
        hints = {
            "offline": f"Offline · 无自定义皮肤 · {hint}",
            "microsoft": f"正版账户 · {hint}",
            "external": f"外置账户 · {hint}",
        }
        self.home_avatar_hint_var.set(hints.get(mode, hint))
        self._set_home_hero_meta_default(character.title())
        self._draw_avatar_placeholder(name=display_name, decision=decision)

    def _draw_avatar_empty(self) -> None:
        """未注册/未登录账户的固定空白头像占位：浅底 + 低对比中性人像轮廓。

        不使用 Steve/Alex、品牌 Logo 或棕色像素脸；仅提示“此处尚无账户头像”。
        """
        canvas = self.home_avatar_canvas
        canvas.delete("all")
        canvas.create_rectangle(2, 2, 74, 74, fill=PALETTE["pale"],
                                outline=PALETTE["line"], width=1)
        # 低对比头肩轮廓（非任何具体角色皮肤）。
        canvas.create_oval(29, 17, 47, 35, outline=PALETTE["line"], width=2)
        canvas.create_arc(21, 39, 55, 71, start=180, extent=180, style="chord",
                          fill="", outline=PALETTE["line"], width=2)
        canvas.create_rectangle(2, 2, 74, 74, outline=PALETTE["line"], width=1)

    def _draw_avatar_placeholder(self, name: str | None = None,
                                 decision: dict | None = None) -> None:
        # 无皮肤时按稳定哈希从官方 9 角色里选头像（在线用 uuid、离线用账户名），
        # 资源缺失时才回退中性兜底图形，最后是空白框。
        canvas = self.home_avatar_canvas
        canvas.delete("all")
        if name is None:
            name = getattr(self, "_avatar_current_name", None)
        # 无账户（空名）不得分配 Steve/Alex：直接走空白占位。
        if not str(name or "").strip():
            self._draw_avatar_empty()
            return
        # 分支优先：真正的角色由 avatar_policy.decide 决定（在线/离线同一套哈希逻辑）
        if decision is None:
            decision = getattr(self, "_avatar_decision", None) or {}
        character = str(decision.get("character") or "").strip()
        body = str(decision.get("body") or "").strip()
        if not character:
            # 没有决策结果时的兜底：与 decide() 同一函数（在线 uuid、离线账户名）
            override = self._default_head_override()
            if override:
                character = override
                body = official_skins.body_for_model("")
            else:
                seed_key = (name or "") if (
                    getattr(self, "_avatar_auth_type", "") == cfg_mod.AUTH_TYPE_OFFLINE
                ) else (getattr(self, "_avatar_current_uuid", "") or (name or ""))
                picked = official_skins.pick_default_skin(seed_key, "")
                character, body = picked["character"], picked["body"]
        photos = getattr(self, "_default_head_photos", None)
        if photos is None:
            photos = {}
            self._default_head_photos = photos
        photo = photos.get((character, body))
        if photo is None:
            photo = self._default_head_photo(character, pixel_avatar.HOME_AVATAR_PX, body=body)
            photos[(character, body)] = photo
        if photo is not None:
            canvas.create_image(38, 38, image=photo, anchor="center")
        else:
            hair = "#C6762C" if body == "slim" else "#3F2A17"
            canvas.create_rectangle(2, 2, 74, 74, fill="#F5F6F7", outline=PALETTE["line"], width=1)
            canvas.create_oval(24, 14, 52, 42, fill="#E9C49B", outline=hair, width=1)
            canvas.create_rectangle(27, 27, 33, 33, fill="#2B2F33")
            canvas.create_rectangle(41, 27, 47, 33, fill="#2B2F33")
            canvas.create_rectangle(32, 46, 42, 49, fill="#78483A")
        canvas.create_rectangle(2, 2, 74, 74, outline=PALETTE["line"], width=1)

    def _default_head_photo(self, character: str,
                            size: int = pixel_avatar.HOME_AVATAR_PX,
                            body: str = ""):
        """默认头像：读包内**官方 64×64 皮肤贴图**，按官方坐标裁头部 + NEAREST 整数倍放大。

        素材：官方客户端 ``assets/minecraft/textures/entity/player/{wide,slim}/*.png``
        （已随包放进 ``assets/skins/official/``），不联网、不猜颜色。
        wide/slim 只影响 3D 身体胳膊粗细，头部正面 ``(8,8)-(16,16)`` 两版相同。
        """
        size = pixel_avatar.snap_size(size)
        cache = getattr(self, "_default_head_pil_cache", None)
        if cache is None:
            cache = {}
            self._default_head_pil_cache = cache
        key = (character, body, size)
        if key in cache:
            return cache[key]
        path = official_skins.texture_path(character, body)
        try:
            from PIL import Image, ImageTk
        except Exception:  # noqa: BLE001 - 无 Pillow：退回 Tk 整数倍 subsample
            photo = self._load_png_photo(official_skins.head_path(character, body), size)
            cache[key] = photo
            return photo
        try:
            img = Image.open(path).convert("RGBA")
            head = pixel_avatar.compose_head(img, size)
            photo = ImageTk.PhotoImage(head)
            cache[key] = photo       # 显式持有，避免 GC 后空白
            return photo
        except Exception:  # noqa: BLE001
            photo = self._load_png_photo(official_skins.head_path(character, body), size)
            cache[key] = photo
            return photo

    def _draw_avatar_photo(self, photo: tk.PhotoImage) -> None:
        canvas = self.home_avatar_canvas
        canvas.delete("all")
        # 头像已按 8 的整数倍档位（默认 72）最近邻放大好，这里绝不做二次缩放，
        # 只用中心锚点贴图，保证像素块硬边。
        canvas.create_image(38, 38, image=photo, anchor="center")
        canvas.create_rectangle(2, 2, 74, 74, outline=PALETTE["line"], width=1)

    def _skin_cache_path(self, url: str, size: int = pixel_avatar.HOME_AVATAR_PX,
                         hd: bool = False, overlay: bool = True,
                         digest: str = "", uuid: str = "") -> str:
        """账户头像缓存路径：``cache/skins/<uuid>/…``（r7.8：按账户隔离）。

        旧实现只有 ``cache/skins/<url hash>_face_v2.png`` 一个平铺目录，多账户会互相
        覆盖、不同尺寸互相复用，是“头像发虚 / 头像不像本人 / 换号不换脸”的根因之一。
        现在 key 含 (账户 uuid, 皮肤内容哈希, 尺寸, resample, 帽子层)。
        """
        uid = uuid or getattr(self, "_avatar_current_uuid", "") or ""
        return skin_cache.face_path(branding.project_root(), uid, url, size,
                                    digest=digest, hd=hd, overlay=overlay)

    def _skin_ttl_hours(self) -> float:
        """皮肤缓存有效期（小时）：默认 12 小时，可在配置里覆盖。"""
        try:
            val = float((self.cfg.get("auth", {}) or {}).get(
                "skin_cache_ttl_hours", skin_cache.DEFAULT_TTL_HOURS))
        except Exception:  # noqa: BLE001
            return skin_cache.DEFAULT_TTL_HOURS
        return max(0.0, val)

    def _fetch_skin_image(self, url: str, size: int = pixel_avatar.HOME_AVATAR_PX,
                          uuid: str = ""):
        """后台线程：取该账户自己的皮肤 → 裁头部 → NEAREST 放大；返回 PIL Image。

        顺序（r7.8，按账户隔离 + 支持换肤更新）：
        1. **本账户**已渲染头像缓存（含尺寸/帽子层 key）且未过期 → 直接用；
        2. 本账户原始皮肤缓存未过期 → 现场裁一次并写头像缓存；
        3. 未过期判断失败 → 带 ``If-None-Match`` / ``If-Modified-Since`` 请求皮肤站，
           304 视为没换皮肤、200 则按新内容哈希重新渲染（换肤后自动更新）；
        4. 网络不可用 → 回退本账户**上次缓存的真实皮肤**（即使过期），
           连缓存都没有才返回 None，由界面回退官方 9 角色默认头像。
        绝不复用其他账户的头像，也不使用手绘近似脸。
        """
        try:
            from PIL import Image
        except Exception:  # noqa: BLE001 - 未装 Pillow：皮肤头像不可用，走占位
            return None
        size = pixel_avatar.snap_size(size)
        uid = uuid or getattr(self, "_avatar_current_uuid", "") or ""
        root = branding.project_root()
        ttl = self._skin_ttl_hours()

        rendered = []
        for hd in (False, True):
            for hat in (True, False):
                rendered.append(self._skin_cache_path(url, size, hd=hd, overlay=hat,
                                                      uuid=uid))
        for path in rendered:
            if skin_cache.usable(path) and skin_cache.is_fresh(path, ttl):
                try:
                    return Image.open(path).convert("RGBA")
                except Exception:  # noqa: BLE001
                    continue

        meta = skin_cache.read_meta(root, uid, url)
        digest = str(meta.get("digest") or "")
        raw_path = skin_cache.skin_path(root, uid, url, digest)

        def render_and_store(skin_img):
            head, info = self._compose_skin_face(skin_img, size, with_meta=True)
            out = self._skin_cache_path(
                url, size, hd=bool(info["format"]["hd"]),
                overlay=bool(info["overlay"]), digest=digest, uuid=uid)
            try:
                skin_cache.ensure_dir(os.path.dirname(out))
                head.save(out)
            except Exception:  # noqa: BLE001 - 缓存写失败不影响本次显示
                pass
            return head

        if skin_cache.usable(raw_path) and skin_cache.is_fresh(raw_path, ttl):
            try:
                return render_and_store(Image.open(raw_path).convert("RGBA"))
            except Exception:  # noqa: BLE001
                pass

        try:
            import requests
            from io import BytesIO

            headers = {}
            if meta.get("etag"):
                headers["If-None-Match"] = str(meta["etag"])
            if meta.get("last_modified"):
                headers["If-Modified-Since"] = str(meta["last_modified"])
            resp = requests.request("GET", url, timeout=12, headers=headers)
            if resp.status_code == 304 and skin_cache.usable(raw_path):
                return render_and_store(Image.open(raw_path).convert("RGBA"))
            resp.raise_for_status()
            content = resp.content
            new_digest = hashlib.sha1(content).hexdigest()[:24]
            skin_img = Image.open(BytesIO(content)).convert("RGBA")
            skin_cache.ensure_dir(os.path.dirname(raw_path))
            new_raw = skin_cache.skin_path(root, uid, url, new_digest)
            try:
                with open(new_raw, "wb") as f:
                    f.write(content)
            except Exception:  # noqa: BLE001
                pass
            skin_cache.write_meta(root, uid, url,
                                  etag=str(resp.headers.get("ETag") or ""),
                                  last_modified=str(resp.headers.get("Last-Modified") or ""),
                                  digest=new_digest)
            digest = new_digest
            return render_and_store(skin_img)
        except Exception:  # noqa: BLE001 - 断网/皮肤站异常：走缓存回退
            pass

        for path in rendered + [raw_path]:
            if skin_cache.usable(path):
                try:
                    return Image.open(path).convert("RGBA")
                except Exception:  # noqa: BLE001
                    continue
        return None

    def _compose_skin_face(self, img, size: int = pixel_avatar.HOME_AVATAR_PX,
                           with_meta: bool = False):
        """按官方皮肤规格裁头部正面并 NEAREST 整数倍放大（委托 pixel_avatar）。

        坐标表（64×64 基准，高清按 k=w/64 换算）：
        - 头部基础层 ``(8, 8)-(16, 16)``；
        - 帽子/叠加层 ``(40, 8)-(48, 16)``，按透明度叠加在基础层之上；
        - 64×32 旧版皮肤没有叠加层（该区域透明），自动判定 overlay=False；
        - 目标边长落到 8 的整数倍档位（默认 72），不使用任何平滑插值。
        """
        return pixel_avatar.compose_head(img, size, with_meta=with_meta)

    def _load_avatar_async(self, url: str, token: int) -> None:
        # 同一 URL 正在加载时不重复排队，避免一次刷新触发多次网络请求。
        if getattr(self, "_avatar_loading_url", None) == url:
            return
        self._avatar_loading_url = url

        uuid_for_fetch = getattr(self, "_avatar_current_uuid", "") or ""

        def work():
            return self._fetch_skin_image(url, pixel_avatar.HOME_AVATAR_PX,
                                          uuid_for_fetch)

        def done(image, error):
            if getattr(self, "_avatar_loading_url", None) == url:
                self._avatar_loading_url = None
            if token != self._avatar_load_token:
                return
            if image is not None:
                try:
                    from PIL import ImageTk
                    photo = ImageTk.PhotoImage(image)
                except Exception:  # noqa: BLE001
                    photo = None
                if photo is not None:
                    key = pixel_avatar.cache_key(
                        url, pixel_avatar.HOME_AVATAR_PX,
                        digest=f"{getattr(self, '_avatar_auth_type', '')}:"
                               f"{uuid_for_fetch}")
                    self._avatar_cache[key] = photo
                    # 显式持有最近一张头像，避免 PhotoImage 被 GC 后变成空白/回退占位图。
                    self._avatar_photo_ref = photo
                    self.home_avatar_hint_var.set("当前账户皮肤头像")
                    self._set_home_hero_meta_skin_loaded()
                    self._draw_avatar_photo(photo)
                    return
            # 皮肤加载完成只更新头像控件，不触发整页重建/整页刷新。
            # 失败回退：已登录账户按名字回退 Steve/Alex；未注册账户仍保持空白占位。
            if getattr(self, "_avatar_current_identity", False):
                self.home_avatar_hint_var.set("皮肤头像加载失败 · 显示默认 Steve/Alex")
                self._set_home_hero_meta_default()
                self._draw_avatar_placeholder(name=getattr(self, "_avatar_current_name", None))
            else:
                self.home_avatar_hint_var.set("")
                self._draw_avatar_empty()

        self._run_bg(work, done)

    def _open_home_resource(self, key: str) -> None:
        """首页资源卡片只做一级/二级分类导航，不声称已支持下载或启用管理。"""
        self._show_page("resources")
        self.root.after(80, lambda: self._show_resource_category(key))

    def _build_home_account_panels(self, parent: ttk.Frame) -> None:
        """首页头像下方的三种账户内联面板；真实登录仍复用账户页同一套回调。"""
        # 离线账户面板（图1：用户名标签 + 通栏输入框、UUID 行、通栏「保存离线账户」；
        # 原「管理离线账户」功能保留，收为右下角次要小按钮，不破坏主卡结构）。
        off = ttk.Frame(parent, style="Card.TFrame")
        off.columnconfigure(1, weight=1)
        self.home_offline_user_var = tk.StringVar()
        self.home_offline_uuid_var = tk.StringVar()
        ttk.Label(off, text=ui_text.LABEL_USERNAME, style="Card.TLabel").grid(
            row=0, column=0, sticky="w", padx=(0, 12), pady=2)
        ttk.Entry(off, textvariable=self.home_offline_user_var).grid(
            row=0, column=1, sticky="ew", pady=2)
        ttk.Label(off, textvariable=self.home_offline_uuid_var, style="CardMuted.TLabel",
                  justify="left").grid(row=1, column=1, sticky="w", pady=(4, 0))
        ttk.Button(off, text=ui_text.BTN_SAVE_OFFLINE, style="TButton",
                   command=self._home_save_offline).grid(
            row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Button(off, text="管理离线账户", style="FootSmall.TButton",
                   command=lambda: self._show_page("accounts")).grid(
            row=3, column=1, sticky="e", pady=(8, 0))
        self.home_account_panels["offline"] = off

        # 微软正版面板：首页只保留简洁登录卡片；Azure 高级配置收进登录弹窗/账户页。
        ms = ttk.Frame(parent, style="Card.TFrame")
        ms.columnconfigure(0, weight=1)
        self.home_ms_client_var = tk.StringVar()
        self.home_ms_redirect_var = tk.StringVar()
        self.home_ms_status_var = tk.StringVar()
        # 状态文案统一显示在头像下方的全局账户状态行；面板内只保留登录/次要操作。
        ms_btn = ttk.Frame(ms, style="Card.TFrame")
        ms_btn.grid(row=0, column=0, sticky="ew")
        self.home_ms_login_btn = ttk.Button(
            ms_btn, text="登录微软账号", style="Accent.TButton", command=self._home_ms_login)
        self.home_ms_login_btn.pack(side="left", fill="x", expand=True)
        self.home_ms_refresh_btn = ttk.Button(
            ms_btn, text="刷新令牌", style="Small.TButton", command=self._home_ms_refresh)
        self.home_ms_logout_btn = ttk.Button(
            ms_btn, text="退出登录", style="DangerGhost.TButton", command=self._home_ms_logout)
        self.home_ms_account_btn = ttk.Button(
            ms_btn, text="账户页", style="Small.TButton",
            command=lambda: self._show_page("accounts"))
        self.home_account_panels["microsoft"] = ms

        # 外置账户面板
        ext = ttk.Frame(parent, style="Card.TFrame")
        ext.columnconfigure(1, weight=1)
        self.home_ext_server_var = tk.StringVar()
        self.home_ext_user_var = tk.StringVar()
        self.home_ext_password_var = tk.StringVar()
        self.home_ext_agent_var = tk.StringVar()
        self.home_ext_status_var = tk.StringVar()
        ttk.Label(ext, text="Yggdrasil 地址：").grid(row=0, column=0, sticky="w", padx=2, pady=2)
        ttk.Entry(ext, textvariable=self.home_ext_server_var, width=24).grid(
            row=0, column=1, sticky="ew", padx=2, pady=2)
        ttk.Label(ext, text="用户名：").grid(row=1, column=0, sticky="w", padx=2, pady=2)
        ttk.Entry(ext, textvariable=self.home_ext_user_var, width=24).grid(
            row=1, column=1, sticky="ew", padx=2, pady=2)
        ttk.Label(ext, text="密码：").grid(row=2, column=0, sticky="w", padx=2, pady=2)
        ttk.Entry(ext, textvariable=self.home_ext_password_var, show="*", width=24).grid(
            row=2, column=1, sticky="ew", padx=2, pady=2)
        ttk.Label(ext, text="agent jar：").grid(row=3, column=0, sticky="w", padx=2, pady=2)
        agent_row = ttk.Frame(ext, style="Card.TFrame")
        agent_row.grid(row=3, column=1, sticky="ew", padx=2, pady=2)
        ttk.Entry(agent_row, textvariable=self.home_ext_agent_var, width=18).pack(side="left", fill="x", expand=True)
        ttk.Button(agent_row, text="选择", style="Small.TButton", command=self._home_pick_agent).pack(side="left", padx=(4, 0))
        ttk.Label(ext, textvariable=self.home_ext_status_var, style="CardMuted.TLabel",
                  wraplength=280, justify="left").grid(row=4, column=0, columnspan=2, sticky="w")
        ext_btn = ttk.Frame(ext, style="Card.TFrame")
        ext_btn.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        ttk.Button(ext_btn, text="登录外置账户", style="Accent.TButton",
                   command=self._home_ext_login).pack(side="left", padx=(0, 4))
        ttk.Button(ext_btn, text="刷新令牌", style="Small.TButton",
                   command=self._home_ext_refresh).pack(side="left", padx=4)
        ttk.Button(ext_btn, text="退出登录", style="DangerGhost.TButton",
                   command=self._home_ext_logout).pack(side="left", padx=4)
        ttk.Button(ext_btn, text="保存配置", style="Small.TButton",
                   command=self._home_save_external).pack(side="left", padx=4)
        self.home_account_panels["external"] = ext

    def _select_home_account_method(self, mode: str) -> None:
        if mode not in self.home_account_panels:
            return
        self.home_method_var.set(mode)
        for key, panel in self.home_account_panels.items():
            if key == mode:
                panel.grid(row=0, column=0, sticky="ew")
            else:
                panel.grid_remove()
        for key, btn in self.home_account_buttons.items():
            btn.configure(style="ModeActive.TButton" if key == mode else "Mode.TButton")
        self._sync_home_account_fields(mode)
        self._update_home_accounts(mode=mode)
        self.root.after_idle(lambda: self._force_page_redraw("home"))

    def _sync_home_account_fields(self, mode: str | None = None) -> None:
        if not hasattr(self, "home_offline_user_var"):
            return
        auth = self.cfg.get("auth", {}) or {}
        active = cfg_mod.get_active_account(self.cfg)
        mode = mode or auth.get("mode") or active.get("mode") or "offline"
        offline_name = auth.get("offline_username") or (active.get("name") if mode == "offline" else "")
        offline_uuid = auth.get("offline_uuid") or (active.get("uuid") if mode == "offline" else "")
        self.home_offline_user_var.set(offline_name or "")
        if offline_uuid:
            self.home_offline_uuid_var.set(f"UUID：{offline_uuid}")
        else:
            self.home_offline_uuid_var.set(ui_text.UUID_EMPTY)

        ms = auth.get("microsoft", {}) or {}
        self.home_ms_client_var.set(ms.get("client_id", ""))
        self.home_ms_redirect_var.set(ms.get("redirect_uri", ""))
        ms_logged_in = bool(ms.get("access_token"))
        self.home_ms_status_var.set(
            f"已登录：{ms.get('username')}（微软正版）" if ms_logged_in
            else "未登录；点击下方按钮打开微软登录窗口。")
        if hasattr(self, "home_ms_login_btn"):
            self.home_ms_login_btn.configure(text="切换微软账号" if ms_logged_in else "登录微软账号")
            self._set_home_ms_secondary_visible(ms_logged_in)

        ext = auth.get("external", {}) or {}
        self.home_ext_server_var.set(ext.get("server_url", ""))
        self.home_ext_user_var.set(ext.get("username", ""))
        self.home_ext_agent_var.set(ext.get("agent_jar", ""))
        self.home_ext_password_var.set("")
        self.home_ext_status_var.set(
            f"已登录：{ext.get('username')}（外置 Yggdrasil）" if ext.get("access_token")
            else "未登录；需服务器地址、用户名、密码和有效 agent jar；密码不写入配置。")

    def _sync_home_account_panel(self) -> None:
        auth = self.cfg.get("auth", {}) or {}
        mode = auth.get("mode", "offline")
        self._sync_home_account_fields(mode)
        self._select_home_account_method(mode)

    def _home_save_offline(self) -> None:
        name = self.home_offline_user_var.get().strip()
        if not name:
            messagebox.showwarning("离线账户", "请输入离线用户名。")
            return
        if not self._valid_offline_username(name):
            messagebox.showwarning("离线账户", OFFLINE_USERNAME_RULE_TEXT)
            return
        uuid = cfg_mod.offline_uuid(name)
        self._upsert_offline_account(name, uuid)
        auth = self.cfg.setdefault("auth", {})
        auth["mode"] = "offline"
        auth["offline_username"] = name
        auth["offline_uuid"] = uuid
        cfg_mod.save_config(self.cfg)
        self._sync_account_fields()
        # _update_top_status() 内部已调用 _update_home_accounts()，不再重复刷新。
        self._update_top_status()
        messagebox.showinfo("离线账户", f"已保存并切换到离线账户：{name}")

    def _set_home_ms_secondary_visible(self, logged_in: bool) -> None:
        """首页微软卡片只在登录后显示刷新/退出/账户页等次要操作。"""
        for btn in (self.home_ms_refresh_btn, self.home_ms_logout_btn, self.home_ms_account_btn):
            if logged_in:
                btn.pack(side="left", padx=(6, 0))
            else:
                btn.pack_forget()

    def _home_ms_login(self) -> None:
        if hasattr(self, "ms_client_var"):
            self.ms_client_var.set(self.home_ms_client_var.get().strip())
            self.ms_redirect_var.set(self.home_ms_redirect_var.get().strip())
        self._open_ms_login_center()

    def _home_ms_refresh(self) -> None:
        if hasattr(self, "ms_client_var"):
            self.ms_client_var.set(self.home_ms_client_var.get().strip())
            self.ms_redirect_var.set(self.home_ms_redirect_var.get().strip())
        self.on_microsoft_refresh()

    def _home_ms_logout(self) -> None:
        self._logout_auth_mode("microsoft")

    def _home_ext_logout(self) -> None:
        self._logout_auth_mode("external")

    def _logout_auth_mode(self, mode: str) -> None:
        auth = self.cfg.setdefault("auth", {})
        if mode == "microsoft":
            ms = auth.setdefault("microsoft", {})
            if not ms.get("access_token") and not any(a.get("mode") == "microsoft" for a in auth.get("accounts", [])):
                messagebox.showinfo("退出登录", "当前没有已保存的微软登录。")
                return
            if not messagebox.askyesno("退出微软登录", "清除本机保存的微软令牌并切换到离线账户？\nclient_id 与重定向 URI 会保留。"):
                return
            for key in ("access_token", "refresh_token", "profile_uuid", "username", "expires_at"):
                ms.pop(key, None)
            auth["accounts"] = [a for a in auth.get("accounts", []) if a.get("mode") != "microsoft"]
        elif mode == "external":
            ext = auth.setdefault("external", {})
            if not ext.get("access_token") and not any(a.get("mode") == "external" for a in auth.get("accounts", [])):
                messagebox.showinfo("退出登录", "当前没有已保存的外置登录。")
                return
            if not messagebox.askyesno("退出外置登录", "清除本机保存的外置令牌并切换到离线账户？\n服务器地址、用户名和 agent jar 路径会保留。"):
                return
            for key in ("access_token", "client_token", "profile_uuid", "username", "user_properties", "expires_at"):
                ext.pop(key, None)
            auth["accounts"] = [a for a in auth.get("accounts", []) if a.get("mode") != "external"]
        else:
            return
        auth["mode"] = "offline"
        offline_id = next((a.get("id") for a in auth.get("accounts", []) if a.get("mode") == "offline"), "offline-default")
        auth["active_account_id"] = offline_id
        cfg_mod.save_config(self.cfg)
        self.refresh_accounts()
        self._sync_account_fields()
        # _update_top_status() 已刷新首页账户/头像；_sync_home_account_panel() 会按新模式再同步一次。
        self._update_top_status()
        self._sync_home_account_panel()
        messagebox.showinfo("已退出", "已清除该登录方式的令牌，并切换到离线账户。")

    def _home_pick_agent(self) -> None:
        path = filedialog.askopenfilename(title="选择 authlib-injector.jar",
                                         filetypes=[("jar", "*.jar"), ("所有文件", "*.*")])
        if path:
            self.home_ext_agent_var.set(path)

    def _home_ext_login(self) -> None:
        if hasattr(self, "ext_server_var"):
            self.ext_server_var.set(self.home_ext_server_var.get().strip())
            self.ext_user_var.set(self.home_ext_user_var.get().strip())
            self.ext_password_var.set(self.home_ext_password_var.get())
            self.ext_agent_var.set(self.home_ext_agent_var.get().strip())
        self.on_external_login()

    def _home_ext_refresh(self) -> None:
        if hasattr(self, "ext_server_var"):
            self.ext_server_var.set(self.home_ext_server_var.get().strip())
            self.ext_user_var.set(self.home_ext_user_var.get().strip())
            self.ext_agent_var.set(self.home_ext_agent_var.get().strip())
        self.on_external_refresh()

    def _home_save_external(self) -> None:
        if hasattr(self, "ext_server_var"):
            self.ext_server_var.set(self.home_ext_server_var.get().strip())
            self.ext_user_var.set(self.home_ext_user_var.get().strip())
            self.ext_agent_var.set(self.home_ext_agent_var.get().strip())
        self.on_save_external()

    def _home_account_entry(self, mode: str) -> None:
        """兼容旧调用：首页账户入口改为切换内联面板；完整管理仍在账户页。"""
        self._select_home_account_method(mode)

    # ---------------- 版本页（下载安装 + 加载器 + 已装维护） ----------------

    # r7.9：首页左列顶部的「小 Logo + Qingyao 名称」品牌条已整条删除（用户要求）。
    # 构建方法与它的 Logo 加载辅助方法一起移除，避免留下没人调用的死代码被后续误接回首页。
    # 应用图标仍由 branding.logo_ico_path 负责窗口/任务栏图标，与页面内品牌条无关。

    def _build_versions_page(self, parent: ttk.Frame, rail: ttk.Frame | None = None) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        if rail is None:
            rail = ttk.Frame(parent, style="Card.TFrame")
            rail.pack(side="left", fill="y", padx=(0, 10))
            host = ttk.Frame(parent, style="Page.TFrame")
            host.pack(side="left", fill="both", expand=True)
        else:
            host = parent

        # 页内二级分类：左侧分类栏 + 右侧面板；现有版本控件全部保留在对应面板中。
        # 游戏面板使用 BgHostLabel，让全局背景图能在卡片外间隙显示；卡片本身仍保持不透明以保证可读性。
        for key, label in [("game", "原版游戏"), ("loader", "模组加载器"), ("maint", "已装版本/崩溃报告")]:
            if key == "game":
                panel = BgHostLabel(host, bg=PALETTE["rice"], padx=0, pady=0)
            else:
                panel = ttk.Frame(host, style="Page.TFrame")
            panel.grid(row=0, column=0, sticky="nsew")
            self.version_panels[key] = panel

        ttk.Label(rail, text="◆ 原版游戏", style="RailGroup.TLabel", font=FONT_BOLD).pack(
            anchor="w", padx=14, pady=(12, 6))
        # UI18.1：资源/版本左侧不再重复放“模组加载器”入口；
        # Fabric/Forge/NeoForge/Quilt 选择保留在版本安装弹窗和 loader 面板数据逻辑中。
        for key, label in [
            ("game", "原版游戏"),
            ("maint", "已装版本/崩溃报告"),
        ]:
            btn = ttk.Button(rail, text=label, style="Rail.TButton",
                             command=lambda k=key: self._show_version_category(k))
            btn.pack(fill="x", padx=8, pady=2)
            self.version_rail_buttons[key] = btn

        ttk.Separator(rail, orient="horizontal").pack(fill="x", padx=12, pady=10)
        ttk.Label(rail, text="社区资源", style="RailGroup.TLabel").pack(anchor="w", padx=14, pady=(0, 6))
        for key, label in [
            ("mods", "◆ 模组"),
            ("modpacks", "▣ 整合包"),
            ("datapacks", "▧ 数据包"),
            ("resourcepacks", "▤ 资源包"),
            ("shaderpacks", "◐ 光影包"),
            ("saves", "▦ 地图"),
            ("skins", "● 皮肤"),
        ]:
            ttk.Button(rail, text=label, style="Rail.TButton",
                       command=lambda k=key: self._open_home_resource(k)).pack(fill="x", padx=8, pady=2)

        ver = self._section(self.version_panels["game"], "游戏版本下载与安装")
        ver.columnconfigure(0, weight=1)
        self.source_var = tk.StringVar(value=self.cfg.get("version", {}).get("source", "official"))
        self.type_var = tk.StringVar(value=self.cfg.get("version", {}).get("type_filter", "release"))
        self.version_var = tk.StringVar()

        # 紧凑中文筛选栏：内部仍保存 official/bmclapi/release 等枚举，界面只显示中文。
        source_labels = {"official": "官方源", "bmclapi": "BMCLAPI 镜像"}
        source_labels_inv = {v: k for k, v in source_labels.items()}
        type_filter_labels = dict(ver_mod.TYPE_FILTER_OPTIONS)
        self.source_display_var = tk.StringVar(
            value=source_labels.get(self.source_var.get(), self.source_var.get()))
        self.type_display_var = tk.StringVar(
            value=type_filter_labels.get(self.type_var.get(), self.type_var.get()))

        filter_bar = ttk.Frame(ver, style="Card.TFrame")
        filter_bar.grid(row=0, column=0, columnspan=3, sticky="ew", padx=4, pady=(4, 2))
        filter_bar.columnconfigure(1, weight=0)
        filter_bar.columnconfigure(2, weight=1)
        ttk.Label(filter_bar, text="下载源：").grid(row=0, column=0, sticky="w", padx=(4, 2), pady=4)
        source_combo = ttk.Combobox(
            filter_bar, textvariable=self.source_display_var, values=list(source_labels.values()),
            state="readonly", width=14)
        source_combo.grid(row=0, column=1, sticky="w", padx=2, pady=4)
        ttk.Label(filter_bar, text="点击下方类型分组条可展开/收起；安装入口在最新版本卡或版本条目内。",
                  style="CardMuted.TLabel").grid(row=0, column=2, sticky="w", padx=(10, 4), pady=4)
        self.version_refresh_btn = ttk.Button(filter_bar, text="刷新列表", command=self.on_refresh_versions)
        self.version_refresh_btn.grid(row=0, column=4, sticky="ew", padx=4, pady=4)
        self.version_retry_btn = ttk.Button(filter_bar, text="重试", command=self.on_refresh_versions, state="disabled")
        self.version_retry_btn.grid(row=0, column=5, sticky="ew", padx=(0, 4), pady=4)

        # 旧顶部“游戏版本下拉框 + 安装所选版本”行已移除：选择/安装统一在下方版本卡片和条目内完成。
        # 保留 version_combo/install_btn 对象作为现有选择状态与安装进度逻辑的隐藏兼容控件，不布局到界面。
        self.version_combo = ttk.Combobox(filter_bar, textvariable=self.version_var, state="readonly", width=34)
        self.version_combo.bind("<<ComboboxSelected>>", lambda e: self._update_home_summary())
        self.install_btn = ttk.Button(filter_bar, text="安装所选版本", style="Accent.TButton",
                                      command=self._install_selected_version_from_bar)
        # 类型下拉也保留为隐藏兼容对象；可见类型入口改为折叠分组条。
        type_combo = ttk.Combobox(
            filter_bar, textvariable=self.type_display_var, values=list(type_filter_labels.values()),
            state="readonly", width=14)
        source_combo.bind("<<ComboboxSelected>>", lambda e: self._on_source_display_changed(source_labels_inv))
        type_combo.bind("<<ComboboxSelected>>", lambda e: self._on_type_display_changed(type_filter_labels))

        load_frame = ttk.Frame(ver, style="Card.TFrame")
        load_frame.grid(row=1, column=0, columnspan=3, sticky="ew", padx=4, pady=(4, 2))
        load_frame.columnconfigure(0, weight=1)
        self.version_load_var = tk.StringVar(value="尚未加载版本清单；进入本页后会优先读取本地缓存，无缓存时后台联网加载。")
        ttk.Label(load_frame, textvariable=self.version_load_var, foreground=PALETTE["bamboo_d"],
                  wraplength=760, justify="left").grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.version_latest_card = ttk.Frame(ver, style="CardBox.TFrame", padding=12)
        self.version_latest_card.grid(row=2, column=0, columnspan=3, sticky="ew", padx=4, pady=(10, 4))
        self.version_cards_frame = ttk.Frame(ver, style="Card.TFrame")
        # r7.1：底部多留 8px，避免最后一个版本条目在滚动区底边被视觉裁切。
        self.version_cards_frame.grid(row=3, column=0, columnspan=3, sticky="ew", padx=4, pady=(0, 16))

        loader = self._section(self.version_panels["loader"], "模组加载器（mclib 已封装，未在 Windows 实测）")
        loader.columnconfigure(2, minsize=124)
        self.loader_var = tk.StringVar(value="fabric")
        self.loader_mc_var = tk.StringVar()
        self._row(loader, "加载器：", ttk.Combobox(loader, textvariable=self.loader_var,
                                                   values=list(LOADER_LABELS), state="readonly", width=12), 0, 0)
        self._row(loader, "MC 版本：", ttk.Entry(loader, textvariable=self.loader_mc_var, width=16), 1, 0)
        ttk.Button(loader, text="安装加载器", style="Accent.TButton", command=self.on_install_loader).grid(
            row=0, column=2, rowspan=2, sticky="ew", padx=4, pady=4)
        ttk.Label(loader, text="Forge/NeoForge/Fabric/Quilt 均由 minecraft-launcher-lib 8.0 的 mod_loader 模块安装；安装后在首页/版本页选择对应版本。",
                  foreground=PALETTE["muted"], wraplength=760, justify="left").grid(
            row=2, column=1, sticky="w", padx=4)

        badge_row = ttk.Frame(loader, style="Card.TFrame")
        badge_row.grid(row=3, column=0, columnspan=3, sticky="ew", padx=4, pady=(8, 0))
        self.loader_badge_buttons = {}
        for loader_id, label in [("fabric", "Fabric"), ("forge", "Forge"), ("neoforge", "NeoForge"), ("quilt", "Quilt")]:
            btn = ttk.Button(badge_row, text=f"⚙ {label}", style="Small.TButton",
                             command=lambda lid=loader_id: self._set_loader(lid))
            btn.pack(side="left", padx=(0, 8))
            self.loader_badge_buttons[loader_id] = btn
        self._update_loader_badges()

        maint = self._section(self.version_panels["maint"], "版本维护与崩溃报告")
        for _c in range(4):
            maint.columnconfigure(_c, weight=1)
        self.installed_listbox = tk.Listbox(maint, height=4, bg="#FFFFFF", fg=PALETTE["text"],
                                            selectbackground=PALETTE["bamboo"], selectforeground="#ffffff",
                                            activestyle="none", relief="flat", borderwidth=1,
                                            highlightthickness=1, highlightbackground=PALETTE["line"], font=FONT_UI)
        self.installed_listbox.grid(row=0, column=0, columnspan=4, sticky="ew", padx=4, pady=3)
        ttk.Button(maint, text="刷新已装版本", command=self.refresh_installed).grid(row=1, column=0, sticky="ew", padx=4, pady=4)
        ttk.Button(maint, text="删除所选版本文件", style="DangerGhost.TButton", command=self.on_delete_version).grid(row=1, column=1, sticky="ew", padx=4, pady=4)
        ttk.Button(maint, text="重新安装所选版本（修复）", command=self.on_reinstall_version).grid(row=1, column=2, sticky="ew", padx=4, pady=4)
        ttk.Button(maint, text="打开崩溃报告目录", command=self.on_open_crash).grid(row=1, column=3, sticky="ew", padx=4, pady=4)

        # 维护列表保持固定 4 行高度并内部滚动；卡片自然高度，避免空数据时出现大片边框空白。

        self._show_version_category("game")

    def _show_version_category(self, key: str) -> None:
        if key not in self.version_panels:
            return
        self._hide_download_panel_if_visible()
        for k, panel in self.version_panels.items():
            if k == key:
                panel.grid(row=0, column=0, sticky="nsew")
            else:
                panel.grid_remove()
        for k, btn in self.version_rail_buttons.items():
            btn.configure(style="RailActive.TButton" if k == key else "Rail.TButton")
        self.root.after_idle(lambda: self._sync_scroll_page_height("versions"))
        self.root.after_idle(lambda: self._force_page_redraw("versions"))
        self.root.after(120, lambda: self._force_page_redraw("versions"))

    def _goto_version_category(self, key: str) -> None:
        """从资源页左侧顶部条目回到「游戏版本下载」页并选中指定分类（game/maint）。"""
        self._show_page("versions")
        try:
            self._show_version_category(key)
        except Exception:  # noqa: BLE001 - 页面尚未构建时静默，不阻断切页
            pass

    def _set_loader(self, loader_id: str) -> None:
        self.loader_var.set(loader_id)
        self._update_loader_badges()
        self._update_home_summary()

    def _update_loader_badges(self) -> None:
        current = self.loader_var.get() if hasattr(self, "loader_var") else ""
        for loader_id, btn in getattr(self, "loader_badge_buttons", {}).items():
            btn.configure(style="Accent.TButton" if loader_id == current else "Small.TButton")

    @staticmethod
    def _format_version_date(raw: str) -> str:
        if not raw:
            return "发布时间未知"
        try:
            dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            return dt.strftime("%Y/%m/%d %H:%M")
        except ValueError:
            return str(raw)[:16].replace("T", " ")

    def _select_version_card(self, version_id: str) -> None:
        for idx, version in enumerate(self.versions or []):
            if version.get("id") == version_id:
                self.version_combo.current(idx)
                break
        else:
            self.version_var.set(version_id)
        self._update_home_summary()

    def _install_version_card(self, version_id: str) -> None:
        self._select_version_card(version_id)
        self._choose_loader_for_version(version_id)

    def _delete_version_card(self, version_id: str) -> None:
        self._select_version_card(version_id)
        self.on_delete_version()

    VERSION_GROUP_DEFS = (
        ("release", "正式版"),
        ("snapshot", "预览版"),
        ("old", "远古版"),
        ("april_fools", "愚人节版"),
        ("other", "其他版本"),
    )

    @staticmethod
    def _version_group_key(version_or_type: dict | str | None) -> str:
        """兼容旧调用：可传版本 dict，也可传清单 type 字符串。"""
        if isinstance(version_or_type, dict):
            return ver_mod.version_group_key(version_or_type)
        return ver_mod.version_group_key({"type": str(version_or_type or ""), "id": ""})

    def _scan_installed_versions(self) -> set[str]:
        try:
            return set(ver_mod.installed_version_ids(self._current_game_dir()))
        except Exception:  # noqa: BLE001
            return set()

    def _version_render_signature(self, versions: list[dict]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """版本卡片轻量签名：ID 列表 + 已安装状态；未变化时切回页面不重建卡片。"""
        try:
            installed = tuple(sorted(self._scan_installed_versions()))
        except Exception:  # noqa: BLE001
            installed = ()
        return (
            tuple(str(v.get("id", "")) for v in (versions or [])),
            installed,
        )

    def _clear_version_status_overlay(self) -> None:
        """销毁版本页居中加载/失败占位；真实卡片渲染前也会调用。"""
        bar = getattr(self, "_version_loading_bar", None)
        if bar is not None:
            try:
                bar.stop()
            except Exception:  # noqa: BLE001
                pass
        self._version_loading_bar = None
        for attr in ("_version_loading_frame", "_version_error_frame"):
            frame = getattr(self, attr, None)
            if frame is not None:
                try:
                    frame.destroy()
                except Exception:  # noqa: BLE001
                    pass
            setattr(self, attr, None)

    def _show_version_loading_state(self, message: str) -> None:
        """无缓存首载时在版本卡片区域显示居中加载态；已有列表时不清空、不遮罩。"""
        if not hasattr(self, "version_cards_frame") or getattr(self, "version_all_versions", None):
            return
        self._clear_version_status_overlay()
        frame = ttk.Frame(self.version_cards_frame, style="CardBox.TFrame", padding=24)
        frame.pack(fill="x", pady=(18, 10))
        ttk.Label(
            frame, text=message, style="CardMuted.TLabel",
            anchor="center", justify="center", wraplength=760,
        ).pack(fill="x", pady=(0, 10))
        bar = ttk.Progressbar(frame, mode="indeterminate", length=240)
        bar.pack(pady=4)
        try:
            bar.start(12)
        except Exception:  # noqa: BLE001
            pass
        self._version_loading_frame = frame
        self._version_loading_bar = bar

    def _show_version_error_state(self, message: str) -> None:
        """无缓存失败时显示可理解错误态和页内重试入口；已有旧列表时保留列表。"""
        if not hasattr(self, "version_cards_frame") or getattr(self, "version_all_versions", None):
            return
        self._clear_version_status_overlay()
        frame = ttk.Frame(self.version_cards_frame, style="CardBox.TFrame", padding=24)
        frame.pack(fill="x", pady=(18, 10))
        ttk.Label(
            frame, text=message, style="CardMuted.TLabel",
            anchor="center", justify="center", wraplength=760,
        ).pack(fill="x", pady=(0, 10))
        retry = getattr(self, "on_refresh_versions", None)
        if callable(retry):
            ttk.Button(frame, text="重试加载", style="Accent.TButton", command=retry).pack(pady=(4, 0))
        self._version_error_frame = frame

    def _render_version_cards(self, versions: list[dict]) -> None:
        if not hasattr(self, "version_cards_frame"):
            return
        self._clear_version_status_overlay()
        for child in self.version_cards_frame.winfo_children():
            child.destroy()
        for child in self.version_latest_card.winfo_children():
            child.destroy()

        self.version_group_bodies.clear()
        self.version_group_headers.clear()
        self.version_group_items.clear()
        self.version_group_visible_limit.clear()
        # 增量追加的进度与签名：一次性清空（裸实例/测试也要安全）
        self.version_group_rendered = getattr(self, "version_group_rendered", {})
        self.version_group_rendered.clear()
        self.version_group_sig = getattr(self, "version_group_sig", {})
        self.version_group_sig.clear()
        self.version_installed_ids = self._scan_installed_versions()

        full = list(versions or [])
        self._version_last_render_signature = self._version_render_signature(full)
        groups: dict[str, list[dict]] = {}
        for v in full:
            groups.setdefault(self._version_group_key(v), []).append(v)
        for items in groups.values():
            items.sort(key=lambda v: str(v.get("releaseTime") or v.get("id") or ""), reverse=True)

        latest = next((v for v in full if v.get("type") == "release"), None)
        self._render_latest_version_card(latest)

        if not full:
            empty = ttk.Frame(self.version_cards_frame, style="CardBox.TFrame", padding=14)
            empty.pack(fill="x", pady=(0, 10))
            ttk.Label(empty, text="尚未载入版本清单；可点击“刷新列表”，或稍后进入本页自动读取本地缓存。",
                      style="CardMuted.TLabel").pack(anchor="w")
            return

        for key, label in self.VERSION_GROUP_DEFS:
            items = groups.get(key, [])
            # 没有真实愚人节版本时不渲染“愚人节版（0）”假分区；状态条仍可如实显示计数。
            if key in ("other", "april_fools") and not items:
                continue
            self.version_group_items[key] = items
            self._build_version_group_bar(key, label, items)

    def _build_version_group_bar(self, key: str, label: str, items: list[dict]) -> None:
        expanded = bool(self.version_group_expanded.get(key, False))
        bar = ttk.Frame(self.version_cards_frame, style="CardBox.TFrame", padding=(12, 9))
        bar.pack(fill="x", pady=(0, 8))
        arrow = ttk.Label(bar, text="▼" if expanded else "▶", style="CardTitle.TLabel", width=3)
        arrow.pack(side="right")
        title = ttk.Label(bar, text=f"{label}（{len(items)}）", style="CardTitle.TLabel")
        title.pack(side="left")

        body = ttk.Frame(self.version_cards_frame, style="Card.TFrame", padding=(10, 2))
        self.version_group_headers[key] = (bar, arrow)
        self.version_group_bodies[key] = body

        for widget in (bar, title, arrow):
            widget.bind("<Button-1>", lambda _e, k=key: self._toggle_version_group(k))
        try:
            bar.configure(cursor="hand2")
        except Exception:  # noqa: BLE001
            pass

        if expanded:
            body.pack(fill="x", pady=(0, 8), after=bar)
            self._render_version_group_body(key, items, body)

    def _toggle_version_group(self, key: str) -> None:
        if key not in self.version_group_bodies:
            return
        expanded = not bool(self.version_group_expanded.get(key, False))
        self.version_group_expanded[key] = expanded
        bar, arrow = self.version_group_headers[key]
        arrow.configure(text="▼" if expanded else "▶")
        body = self.version_group_bodies[key]
        if expanded:
            if not self.version_group_rendered.get(key):
                self._render_version_group_body(key, self.version_group_items.get(key, []), body)
            body.pack(fill="x", pady=(0, 8), after=bar)
        else:
            body.pack_forget()
        self.root.after_idle(lambda: self._sync_scroll_page_height("versions"))
        self.root.after_idle(lambda: self._force_page_redraw("versions"))
        self.root.after(80, lambda: self._sync_scroll_page_height("versions"))
        self.root.after(80, lambda: self._redraw_page_now("versions"))

    def _render_version_group_body(self, key: str, items: list[dict], body: ttk.Frame) -> None:
        """渲染分组行；r7.8 起「显示更多 / 滚动到底」只**追加**新行，不销毁已有行。

        旧实现每次增量都 ``child.destroy()`` 重建整组，滚动到底时整段列表消失再出现，
        就是用户说的“用滚轮滑动它会重新”的直接原因之一。
        """
        if not items:
            for child in body.winfo_children():
                child.destroy()
            self.version_group_rendered.pop(key, None)
            self.version_group_sig.pop(key, None)
            ttk.Label(body, text="暂无该类型版本。", style="CardMuted.TLabel").pack(
                anchor="w", pady=(6, 8))
            return

        limit = int(self.version_group_visible_limit.get(key, self._version_initial_limit()))
        sig = (len(items), tuple(str(v.get("id", "")) for v in items[:3]))
        rendered = int(self.version_group_rendered.get(key, 0))
        sig_map = getattr(self, "version_group_sig", None)
        if sig_map is None:
            sig_map = {}
            self.version_group_sig = sig_map
        rebuild = sig_map.get(key) != sig or rendered > limit
        if rebuild:
            for child in body.winfo_children():
                child.destroy()
            rendered = 0
        else:
            # 只摘掉尾部“显示更多”按钮，追加完再补回（行本身保持不动）。
            children = body.winfo_children()
            if children:
                last = children[-1]
                if isinstance(last, ttk.Button) and getattr(last, "_qingyao_more", False):
                    try:
                        last.destroy()
                    except Exception:  # noqa: BLE001
                        pass
        start = rendered
        for v in items[start:limit]:
            self._build_version_row(body, v)
        if len(items) > limit:
            btn = ttk.Button(
                body, text=f"显示更多（剩余 {len(items) - limit} 条）", style="Small.TButton",
                command=lambda k=key: self._show_more_version_group(k),
            )
            btn._qingyao_more = True
            btn.pack(anchor="w", pady=(6, 2))
        self.version_group_rendered[key] = min(limit, len(items))
        self.version_group_sig[key] = sig

    def _show_more_version_group(self, key: str) -> None:
        """本地增量：只把该组可见条数 +一批并**追加**新行；不整页重绘、不请求网络。"""
        self.version_group_visible_limit[key] = (
            self.version_group_visible_limit.get(key, self._version_initial_limit())
            + self._version_increment_batch()
        )
        body = self.version_group_bodies.get(key)
        if body is not None:
            self._render_version_group_body(key, self.version_group_items.get(key, []), body)
            # 只同步一次滚动区域（几何签名未变会自动跳过），不再 _force_page_redraw。
            self._sync_scroll_page_height("versions")

    def _on_page_scrolled(self, key: str) -> None:
        """r6/r7.3：旧滚动钩子保留为空，避免历史绑定误触发刷新。

        滚轮与滚动条只做原生滚动；r7.3 的轻量列表增量补齐统一走
        ``_schedule_page_scroll_settle`` → ``_run_version_increment_check``，
        且仅在 light_list 模式、真实接近底部、未锁定时执行本地限量渲染。
        """
        return None

    def _schedule_version_increment_check(self) -> None:
        """合并快速滚动中的增量检查；同一时间只保留一个 trailing 回调。"""
        if getattr(self, "current_page", "") != "versions":
            return
        if not getattr(self, "_light_list_mode", False):
            return
        if getattr(self, "_version_increment_loading", False) or self._version_increment_after is not None:
            return
        try:
            self._version_increment_after = self.root.after(90, self._run_version_increment_check)
        except Exception:  # noqa: BLE001
            self._version_increment_after = None

    def _run_version_increment_check(self) -> None:
        self._version_increment_after = None
        if getattr(self, "current_page", "") != "versions":
            return
        if not getattr(self, "_light_list_mode", False):
            return
        if getattr(self, "_version_increment_loading", False):
            return
        self._maybe_load_more_visible_version_group()

    def _finish_version_increment_check(self) -> None:
        self._version_increment_loading = False

    def _maybe_load_more_visible_version_group(self) -> None:
        if getattr(self, "current_page", "") != "versions":
            return
        # r7.3：标准模式仍保留明确“显示更多”按钮；只有轻量列表模式允许滚动到底部本地增量。
        if not getattr(self, "_light_list_mode", False):
            return
        if getattr(self, "_version_increment_loading", False):
            return
        canvas = self.page_canvases.get("versions")
        if canvas is None or not hasattr(self, "version_group_bodies"):
            return
        try:
            _top_frac, bottom_frac = canvas.yview()
            if bottom_frac < 0.94:
                return
            view_h = max(1, canvas.winfo_height())
            canvas_top = canvas.winfo_rooty()
            for key, body in list(self.version_group_bodies.items()):
                if not self.version_group_expanded.get(key) or not body.winfo_ismapped():
                    continue
                items = self.version_group_items.get(key, [])
                limit = self.version_group_visible_limit.get(key)
                if limit is None:
                    limit = self._version_initial_limit()
                if len(items) <= limit:
                    continue
                body_top = body.winfo_rooty() - canvas_top
                body_bottom = body_top + body.winfo_height()
                # 仅在分组底部进入视口下方约 20% 区域时追加，避免一次展开多组全量渲染。
                if body_top <= view_h and body_bottom >= view_h * 0.8:
                    self._version_increment_loading = True
                    try:
                        self._show_more_version_group(key)
                    finally:
                        try:
                            self.root.after_idle(self._finish_version_increment_check)
                        except Exception:  # noqa: BLE001
                            self._version_increment_loading = False
                    break
        except Exception:  # noqa: BLE001
            self._version_increment_loading = False

    def _build_version_row(self, parent: ttk.Frame, v: dict) -> None:
        vid = str(v.get("id", ""))
        group = self._version_group_key(v)
        is_installed = vid in self.version_installed_ids
        row = ttk.Frame(parent, style="Card.TFrame", padding=(6, 5))
        row.pack(fill="x", pady=2)
        row.columnconfigure(1, weight=1)

        # r7.5：条目图标使用 36px 安全画布，36px 素材主体为 34px，四周保留 1px 对称余量；
        # 行内上下各留 1px，避免 Windows DPI/边框或网格行高把底部尖点压到边缘。
        icon = tk.Canvas(row, width=36, height=36, bg=PALETTE["card"], highlightthickness=0, borderwidth=0)
        icon.grid(row=0, column=0, rowspan=2, padx=(2, 10), pady=(1, 1))
        self._draw_version_icon(icon, 36, group)

        ttk.Label(row, text=vid, style="Card.TLabel", font=FONT_BOLD).grid(row=0, column=1, sticky="w")
        status_text = f"{self._format_version_date(v.get('releaseTime', ''))} · {'已安装' if is_installed else '未安装'}"
        ttk.Label(row, text=status_text, style="CardMuted.TLabel").grid(row=1, column=1, sticky="w")

        actions = ttk.Frame(row, style="Card.TFrame")
        actions.grid(row=0, column=2, rowspan=2, sticky="e", padx=(8, 0))
        ttk.Button(actions, text="◉ 选择", style="Small.TButton",
                   command=lambda x=vid: self._select_version_card(x)).pack(side="left", padx=3)
        if is_installed:
            ttk.Button(actions, text="✕ 删除", style="DangerGhost.TButton",
                        command=lambda x=vid: self._delete_version_card(x)).pack(side="left", padx=3)
        else:
            ttk.Button(actions, text="⬇ 安装", style="Accent.TButton",
                        command=lambda x=vid: self._install_version_card(x)).pack(side="left", padx=3)
        row.bind("<Double-Button-1>", lambda _e, x=vid: self._select_version_card(x))

    def _render_latest_version_card(self, latest: dict | None) -> None:
        if not latest:
            self.version_latest_card.grid_remove()
            return
        self.version_latest_card.grid()
        vid = str(latest.get("id", ""))

        icon = tk.Canvas(self.version_latest_card, width=58, height=58, bg=PALETTE["card"], highlightthickness=0, borderwidth=0)
        icon.pack(side="left", padx=(0, 14))
        self._draw_version_icon(icon, 58, "release")

        info = ttk.Frame(self.version_latest_card, style="Card.TFrame")
        info.pack(side="left", fill="x", expand=True)
        ttk.Label(info, text="最新版本", style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(info, text=vid, style="CardTitle.TLabel", font=FONT_TITLE).pack(anchor="w")
        subtitle = f"最新正式版，发布于 {self._format_version_date(latest.get('releaseTime', ''))}"
        ttk.Label(info, text=subtitle, style="CardMuted.TLabel").pack(anchor="w", pady=(2, 0))

        actions = ttk.Frame(self.version_latest_card, style="Card.TFrame")
        actions.pack(side="right")
        ttk.Button(actions, text="◉ 选择", style="Small.TButton",
                   command=lambda x=vid: self._select_version_card(x)).pack(side="left", padx=4)
        ttk.Button(actions, text="⬇ 安装", style="Accent.TButton",
                   command=lambda x=vid: self._install_version_card(x)).pack(side="left", padx=4)

        for widget in (icon, info, *info.winfo_children()):
            widget.bind("<Button-1>", lambda _e, x=vid: self._install_version_card(x))
        try:
            icon.configure(cursor="hand2")
            info.configure(cursor="hand2")
        except Exception:  # noqa: BLE001
            pass

    # 版本分组 -> 包内 Mojang 官方方块材质派生图标（离线可用、统一方形尺寸）。
    # release 正式版=草方块；snapshot 预览/RC=命令方块；old 远古 Beta/Alpha=原石；
    # april_fools 愚人节=黄金块；other 未知类型=官方石头兜底。
    GROUP_BLOCK_ICONS = {
        "release": "grass_block.png",
        "snapshot": "command_block.png",
        "old": "cobblestone.png",
        "april_fools": "gold_block.png",
        "other": "stone_block.png",
    }

    def _load_group_block_photo(self, group: str, size: int):
        """加载包内分组方块 PNG；失败返回 None 交给本机贴图/画布兜底。

        加载顺序（尽量不依赖可选的 Pillow，裸 Python + Tk 也能清晰显示）：
        1) 构建期预缩放的精确尺寸 PNG（``<stem>_<size>.png``），用 Tk 原生 PNG 加载；
        2) 64px 主图经 ``_load_png_photo`` 整数 subsample 兜底；
        3) 若目标机装了 Pillow，再做一次高质量 LANCZOS 缩放。
        """
        size_i = int(size)
        cache_key = ("block", group, size_i)
        cached = self._version_icon_cache.get(cache_key)
        if cached is not None and self._icon_photo_fits(cached, size_i):
            return cached
        if cached is not None:
            self._version_icon_cache.pop(cache_key, None)
        filename = self.GROUP_BLOCK_ICONS.get(group, "stone_block.png")
        stem = filename[:-4] if filename.lower().endswith(".png") else filename
        photo = None
        # 1) 精确尺寸预渲染图（Tk 原生，无需 Pillow）
        try:
            sized_path = branding.block_icon_path(f"{stem}_{size_i}.png")
            if os.path.isfile(sized_path):
                photo = self._load_png_photo(sized_path, size_i)
        except Exception:  # noqa: BLE001
            photo = None
        # 2) 主图原生整数 subsample
        if photo is None:
            try:
                photo = self._load_png_photo(branding.block_icon_path(filename), size_i)
            except Exception:  # noqa: BLE001
                photo = None
        # 3) 可选 Pillow 高质量缩放
        if photo is None:
            try:
                from PIL import Image, ImageTk
                img = Image.open(branding.block_icon_path(filename)).convert("RGBA")
                # 非方形官方动画条/异常资源先居中裁成正方形，避免直接拉伸成压扁图标。
                w, h = img.size
                side = min(w, h)
                if w != h:
                    crop_left = (w - side) // 2
                    crop_top = (h - side) // 2
                    img = img.crop((crop_left, crop_top, crop_left + side, crop_top + side))
                img = img.resize((size_i, size_i), Image.LANCZOS)
                photo = ImageTk.PhotoImage(img)
            except Exception:  # noqa: BLE001 - 资源缺失时交给本机贴图/画布兜底
                photo = None
        if photo is not None and not self._icon_photo_fits(photo, size_i):
            photo = None
        if photo is not None:
            self._version_icon_cache[cache_key] = photo
        return photo

    @staticmethod
    def _icon_photo_fits(photo: object, size: int) -> bool:
        """真实 Tk PhotoImage 必须不大于目标 Canvas；mock/无尺寸对象不阻断旧测试。"""
        try:
            return photo is not None and int(photo.width()) <= int(size) and int(photo.height()) <= int(size)
        except Exception:  # noqa: BLE001
            return True

    def _draw_version_icon(self, canvas: tk.Canvas, size: int = 36, group: str = "release") -> None:
        group = group or "release"
        size_i = int(size)
        cache_key = (group, size_i)
        photo = self._version_icon_cache.get(cache_key)
        if photo is not None and not self._icon_photo_fits(photo, size_i):
            self._version_icon_cache.pop(cache_key, None)
            photo = None
        if photo is None:
            # 1) 包内官方方块材质派生图（草方块/命令方块/原石/黄金块/石头），打包后离线也清晰；
            photo = self._load_group_block_photo(group, size)
            # 2) 本机已安装游戏的真实贴图（若存在）作为补充；
            if photo is None:
                if group == "release":
                    photo = self._load_grass_block_photo(size)
                else:
                    try:
                        photo = mc_icons.version_icon_photo(self._current_game_dir(), group, size)
                    except Exception:  # noqa: BLE001 - 本机资源缺失时使用分组占位
                        photo = None
            if photo is not None and self._icon_photo_fits(photo, size_i):
                self._version_icon_cache[cache_key] = photo
        canvas.delete("all")
        try:
            # 显式固定请求尺寸并去掉默认边框/高亮边，避免 Canvas 可视区域与图片中心产生偏差。
            canvas.configure(width=size_i, height=size_i, borderwidth=0, highlightthickness=0)
        except Exception:  # noqa: BLE001
            pass
        if photo is not None and self._icon_photo_fits(photo, size_i):
            # 以 Canvas 实际请求尺寸为中心；若调用方容器尺寸与 size 不一致，也不会把图片画到偏下/偏右。
            center_x = size_i / 2
            center_y = size_i / 2
            try:
                req_w = int(canvas.cget("width"))
                req_h = int(canvas.cget("height"))
                if req_w > 0:
                    center_x = req_w / 2
                if req_h > 0:
                    center_y = req_h / 2
            except Exception:  # noqa: BLE001
                pass
            canvas.create_image(center_x, center_y, image=photo, anchor="center")
            canvas._version_photo = photo
        elif group == "release":
            self._draw_grass_icon(canvas, size)
        else:
            self._draw_version_group_placeholder(canvas, size, group)

    def _draw_version_group_placeholder(self, canvas: tk.Canvas, size: int, group: str) -> None:
        """本机/缓存没有官方方块贴图时的明确占位；不把所有分组都画成草方块。"""
        bg = {
            "snapshot": "#F5F6F7",
            "old": "#F5F6F7",
            "april_fools": "#F5F6F7",
            "other": "#F5F6F7",
        }.get(group, "#F5F6F7")
        label = {
            "snapshot": "令",
            "old": "石",
            "april_fools": "金",
            "other": "版",
        }.get(group, "?")
        canvas.create_rectangle(1, 1, size - 1, size - 1, fill=bg, outline=PALETTE["line"], width=1)
        canvas.create_text(
            size / 2, size / 2 + 0.5, text=label, fill=PALETTE["muted"],
            font=("Microsoft YaHei UI", max(8, int(size * 0.38)), "bold"),
        )

    def _find_grass_textures(self) -> dict[str, str]:
        current_dir = ""
        try:
            current_dir = self._current_game_dir()
        except Exception:  # noqa: BLE001
            current_dir = ""
        if (self._grass_texture_paths is not None
                and self._grass_texture_scanned_dir == current_dir):
            return self._grass_texture_paths
        result: dict[str, str] = {}
        roots: list[str] = []
        if current_dir:
            roots.append(current_dir)
        roots.append(cfg_mod.project_root())
        roots.append(os.path.expanduser("~/.minecraft"))
        for env_name in ("APPDATA", "LOCALAPPDATA"):
            base = os.environ.get(env_name)
            if base:
                roots.append(os.path.join(base, ".minecraft"))

        rel_candidates = {
            "top": [
                "assets/minecraft/textures/block/grass_block_top.png",
                "assets/minecraft/textures/blocks/grass_top.png",
            ],
            "side": [
                "assets/minecraft/textures/block/grass_block_side.png",
                "assets/minecraft/textures/blocks/grass_side.png",
            ],
        }
        seen_roots: set[str] = set()
        for root in roots:
            if not root or root in seen_roots or not os.path.isdir(root):
                continue
            seen_roots.add(root)
            for kind, rels in rel_candidates.items():
                if kind in result:
                    continue
                for rel in rels:
                    path = os.path.join(root, rel)
                    if os.path.isfile(path):
                        result[kind] = path
                        break
            if "top" in result and "side" in result:
                break

        if not ("top" in result and "side" in result):
            for root in roots:
                if not root or not os.path.isdir(root):
                    continue
                jar_dir = os.path.join(root, "versions")
                if not os.path.isdir(jar_dir):
                    continue
                jar_paths: list[str] = []
                try:
                    entries = os.listdir(jar_dir)
                except OSError:
                    entries = []
                for name in entries:
                    entry_path = os.path.join(jar_dir, name)
                    if os.path.isfile(entry_path) and name.endswith(".jar"):
                        jar_paths.append(entry_path)
                    elif os.path.isdir(entry_path):
                        candidate = os.path.join(entry_path, f"{name}.jar")
                        if os.path.isfile(candidate):
                            jar_paths.append(candidate)
                for jar_path in jar_paths[:80]:
                    try:
                        with zipfile.ZipFile(jar_path) as zf:
                            names = set(zf.namelist())
                    except Exception:  # noqa: BLE001
                        continue
                    for kind, rels in rel_candidates.items():
                        if kind in result:
                            continue
                        for rel in rels:
                            if rel in names:
                                result[kind] = f"{jar_path}::{rel}"
                                break
                    if "top" in result and "side" in result:
                        break
                if "top" in result and "side" in result:
                    break

        self._grass_texture_paths = result
        self._grass_texture_scanned_dir = current_dir
        if result:
            # 实例目录或资源来源变化后，旧尺寸 PhotoImage 不能继续复用。
            self._version_icon_cache.clear()
        return result

    def _open_texture_image(self, ref: str):
        from PIL import Image  # type: ignore
        if "::" in ref:
            jar_path, entry = ref.split("::", 1)
            with zipfile.ZipFile(jar_path) as zf:
                return Image.open(zf.open(entry)).convert("RGBA")
        return Image.open(ref).convert("RGBA")

    def _load_grass_block_photo(self, size: int):
        cache_key = ("release", int(size))
        if cache_key in self._version_icon_cache:
            return self._version_icon_cache[cache_key]
        official_path = getattr(self, "download_entry_icon_path", None)
        if official_path:
            official_photo = mc_icons.load_photo(official_path, size, "grass")
            if official_photo is not None:
                self._version_icon_cache[cache_key] = official_photo
                return official_photo
        try:
            from PIL import Image, ImageDraw, ImageEnhance, ImageTk  # type: ignore
        except Exception:  # noqa: BLE001
            return None

        paths = self._find_grass_textures()
        top_ref = paths.get("top")
        side_ref = paths.get("side")
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        resample = getattr(Image, "Resampling", Image).LANCZOS
        try:
            if top_ref and side_ref:
                top = self._open_texture_image(top_ref)
                side = self._open_texture_image(side_ref)
                pad = size * 0.06
                cx = size / 2.0
                top_y = size * 0.05
                rh = size * 0.20
                vh = size * 0.34
                top_pts = [(cx, top_y), (size - pad, top_y + rh), (cx, top_y + 2 * rh), (pad, top_y + rh)]
                left_pts = [(pad, top_y + rh), (cx, top_y + 2 * rh), (cx, top_y + 2 * rh + vh), (pad, top_y + rh + vh)]
                right_pts = [(cx, top_y + 2 * rh), (size - pad, top_y + rh), (size - pad, top_y + rh + vh), (cx, top_y + 2 * rh + vh)]

                tw = int(size - 2 * pad)
                th = int(2 * rh)
                top_r = top.resize((tw, th), resample)
                mask_top = Image.new("L", (tw, th), 0)
                ImageDraw.Draw(mask_top).polygon([(tw / 2, 0), (tw, th / 2), (tw / 2, th), (0, th / 2)], fill=255)
                img.paste(top_r, (int(pad), int(top_y)), mask_top)

                lw = int(cx - pad)
                lh = int(rh + vh)
                side_l = ImageEnhance.Brightness(side).enhance(0.92).resize((lw, lh), resample)
                mask_l = Image.new("L", (lw, lh), 0)
                ImageDraw.Draw(mask_l).polygon([(0, 0), (lw, rh), (lw, rh + vh), (0, vh)], fill=255)
                img.paste(side_l, (int(pad), int(top_y + rh)), mask_l)

                rw = int(size - pad - cx)
                rhh = int(rh + vh)
                side_r = ImageEnhance.Brightness(side).enhance(0.78).resize((rw, rhh), resample)
                mask_r = Image.new("L", (rw, rhh), 0)
                ImageDraw.Draw(mask_r).polygon([(0, rh), (rw, 0), (rw, vh), (0, rh + vh)], fill=255)
                img.paste(side_r, (int(cx), int(top_y + rh)), mask_r)

                draw = ImageDraw.Draw(img)
                outline = max(1, int(size * 0.035))
                for pts in (top_pts, left_pts, right_pts):
                    draw.line(pts + [pts[0]], fill=(38, 26, 17, 255), width=outline, joint="curve")
            elif top_ref:
                top = self._open_texture_image(top_ref)
                box = int(size * 0.86)
                top_r = top.resize((box, box), resample)
                x = (size - box) // 2
                y = (size - box) // 2
                img.paste(top_r, (x, y), top_r)
                ImageDraw.Draw(img).rectangle([x, y, x + box - 1, y + box - 1], outline=(38, 26, 17, 255), width=max(1, int(size * 0.03)))
            elif side_ref:
                side = self._open_texture_image(side_ref)
                box = int(size * 0.84)
                side_r = side.resize((box, box), resample)
                x = (size - box) // 2
                y = (size - box) // 2
                img.paste(side_r, (x, y), side_r)
                ImageDraw.Draw(img).rectangle([x, y, x + box - 1, y + box - 1], outline=(38, 26, 17, 255), width=max(1, int(size * 0.03)))
            else:
                return None
        except Exception:  # noqa: BLE001
            return None

        photo = ImageTk.PhotoImage(img)
        self._version_icon_cache[cache_key] = photo
        return photo

    # ---------------- 资源页（一级分类下的二级分类框架） ----------------

    def _build_resources_page(self, parent: ttk.Frame, rail: ttk.Frame | None = None) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        if rail is None:
            rail = ttk.Frame(parent, style="Card.TFrame")
            rail.pack(side="left", fill="y", padx=(0, 10))
            host = ttk.Frame(parent, style="Page.TFrame")
            host.pack(side="left", fill="both", expand=True)
        else:
            host = parent
        host.columnconfigure(0, weight=1)
        host.rowconfigure(0, weight=0)
        host.rowconfigure(1, weight=1)

        cats = [
            ("mods", "◆ 模组"),
            ("modpacks", "▣ 整合包"),
            ("datapacks", "▧ 数据包"),
            ("resourcepacks", "▤ 资源包"),
            ("shaderpacks", "◐ 光影包"),
            ("saves", "▦ 地图"),
            ("skins", "● 皮肤"),
        ]
        self._resource_dir_keys: dict[str, str | None] = {
            "mods": "mods",
            "modpacks": None,
            "datapacks": "datapacks",
            "resourcepacks": "resourcepacks",
            "shaderpacks": "shaderpacks",
            "saves": "saves",
            "skins": "skins",
        }
        self._resource_list_widgets: dict[str, tk.Listbox] = {}
        self._resource_items: dict[str, list[dict]] = {}
        self.resource_instance_var = tk.StringVar(value="当前实例：—")
        self.resource_online_hosts: dict[str, ttk.Frame] = {}
        self.resource_content_hosts: dict[str, ttk.Frame] = {}
        self.resource_online_built: set[str] = set()
        self._online_browser_state: dict[str, dict] = {}
        self._online_hits: dict[str, list[dict]] = {}
        self._online_icon_photos: dict[str, tk.PhotoImage] = {}
        # 本地列表（地图/皮肤等）客户端分页状态。
        self._resource_pagers: dict[str, dict] = {}
        self._resource_page: dict[str, int] = {}
        self._resource_page_size = 12

        if rail is not None:
            # 与「游戏版本下载」页左侧保持同一套顶部条目：跳到资源页后，原版游戏/已装版本仍可见，
            # 点击可回到版本页对应分类；只切换右侧内容与选中态，不删除任何入口。
            ttk.Label(rail, text="◆ 原版游戏", style="RailGroup.TLabel", font=FONT_BOLD).pack(
                anchor="w", padx=14, pady=(12, 6))
            for key, label in (("game", "原版游戏"), ("maint", "已装版本/崩溃报告")):
                btn = ttk.Button(rail, text=label, style="Rail.TButton",
                                 command=lambda k=key: self._goto_version_category(k))
                btn.pack(fill="x", padx=8, pady=2)
            ttk.Separator(rail, orient="horizontal").pack(fill="x", padx=12, pady=10)
            ttk.Label(rail, text="社区资源", style="RailGroup.TLabel").pack(anchor="w", padx=14, pady=(0, 6))
            for key, label in cats:
                btn = ttk.Button(rail, text=label, style="Rail.TButton",
                                 command=lambda k=key: self._show_resource_category(k))
                btn.pack(fill="x", padx=8, pady=2)
                self.resource_rail_buttons[key] = btn

        import_card = self._card(host, "旧启动器资源迁移（通用本地目录）", 0, 0)
        import_card.grid_configure(sticky="ew")
        ttk.Label(
            import_card,
            text="选择任意旧启动器根目录、实例目录或 .minecraft 目录；自动识别 mods、resourcepacks、shaderpacks、datapacks、saves、skins 等通用结构。默认复制，不删除源文件，不内置他人资源。",
            style="CardMuted.TLabel", wraplength=820, justify="left",
        ).pack(anchor="w", pady=(0, 8))
        import_row = ttk.Frame(import_card, style="Card.TFrame")
        import_row.pack(fill="x")
        ttk.Button(import_row, text="选择旧启动器/实例目录并扫描…", style="Accent.TButton",
                   command=self.on_open_resource_import).pack(side="left")
        ttk.Label(import_row, text="支持多实例目录、分类勾选、冲突跳过/覆盖/重命名和导入报告",
                  style="CardMuted.TLabel").pack(side="left", padx=10)

        for key, _label in cats:
            panel = ttk.Frame(host, style="Page.TFrame")
            panel.grid(row=1, column=0, sticky="nsew")
            panel.rowconfigure(0, weight=0)
            panel.rowconfigure(1, weight=1)
            panel.columnconfigure(0, weight=1)
            self.resource_panels[key] = panel
            online_host = ttk.Frame(panel, style="Page.TFrame")
            online_host.grid(row=0, column=0, sticky="ew")
            content_host = ttk.Frame(panel, style="Page.TFrame")
            content_host.grid(row=1, column=0, sticky="nsew")
            self.resource_online_hosts[key] = online_host
            self.resource_content_hosts[key] = content_host

        # 模组面板完整复用现有在线搜索 + 本地文件管理控件，回调与变量不迁移、不重写
        self._build_mods_page(self.resource_content_hosts["mods"])

        self._build_resource_info_panel(
            "modpacks", "整合包",
            "导入/导出 .mrpack、通用 zip 或本地文件夹；启动器会自动识别 modrinth.index.json、manifest.json 等清单。"
            "主入口保留在「实例」页，避免在资源页重复摆放文件按钮。",
            dir_key=None,
            actions=[("前往实例页导入/导出", lambda: self._show_page("instances"), "Accent.TButton")],
            note="说明：MultiMC/Prism 的 mmc-pack.json 与 CurseForge 自动下载仍属于已知边界；识别失败时会给出中文原因。",
            drop_kind="modpack",
            drop_text="拖放 .mrpack / .zip / 整合包文件夹到此处导入；也可点击选择文件",
        )
        self._build_local_resource_panel(
            "datapacks", "数据包",
            "本地数据包目录管理：查看数量、名称、大小和修改时间；支持刷新、打开目录、复制文件/文件夹。",
            dir_key="datapacks", kind="files",
            online_note="在线列表来自 Modrinth 公开搜索；下载安装仍以当前实例目录为准。",
            drop_kind="datapacks",
            drop_text="拖入数据包 zip / 文件夹；导入时选择目标世界存档，写入 saves/<世界>/datapacks",
        )
        self._build_local_resource_panel(
            "resourcepacks", "资源包",
            "本地资源包目录管理：查看数量、名称、大小和修改时间；支持刷新、打开目录、复制文件/文件夹。",
            dir_key="resourcepacks", kind="files",
            online_note="在线列表来自 Modrinth 公开搜索；下载后放入当前实例 resourcepacks 目录。",
            drop_kind="resourcepacks",
            drop_text="拖入资源包 zip / 文件夹，自动复制到当前实例 resourcepacks",
        )
        self._build_local_resource_panel(
            "shaderpacks", "光影包",
            "本地光影包目录管理：查看数量、名称、大小和修改时间；支持刷新、打开目录、复制文件/文件夹。",
            dir_key="shaderpacks", kind="files",
            online_note="在线列表来自 Modrinth 公开搜索；光影启用仍需在游戏内或实例设置中选择。",
            drop_kind="shaderpacks",
            drop_text="拖入光影包 zip / 文件夹，自动复制到当前实例 shaderpacks",
        )
        self._build_local_resource_panel(
            "saves", "本地世界 / 存档",
            "世界即存档：读取 saves 下含 level.dat 的世界文件夹；支持刷新、打开目录、复制世界文件夹，"
            "以及从世界 zip 安全导入。在线精选/公开地图见上方卡片列表（浏览器打开来源页）。",
            dir_key="saves", kind="saves",
            online_note="本轮地图在线列表仅提供公开来源/精选索引与浏览器打开链接，不做云端上传；"
                        "地图上传/导入入口按用户要求暂缓，仅保留 r3 已有的本地世界 zip 导入。",
            extra_buttons=[("导入世界 zip", self.on_import_world_zip, "Accent.TButton")],
            drop_kind="saves",
            drop_text="拖入世界 zip 或世界文件夹；zip 自动解压并定位 level.dat 后导入 saves",
        )
        self._build_local_resource_panel(
            "skins", "皮肤",
            "本地皮肤文件目录管理：查看 .png 皮肤、刷新、打开目录和复制文件；皮肤预览、换肤和在线拉取后续开放。",
            dir_key="skins", kind="files",
            online_note="皮肤预览、账户皮肤拉取和自动换肤后续开放；当前只做本地文件管理。",
            drop_kind="skins",
            drop_text="拖入皮肤 .png / 文件夹，自动复制到当前实例 skins",
        )

        for key in resource_browser.CATEGORY_ORDER:
            if resource_browser.is_online_category(key):
                self._build_online_resource_browser(key, self.resource_online_hosts[key])

        self._resource_current = "mods"
        self._show_resource_category("mods")

    def _build_resource_info_panel(self, key: str, title: str, desc: str, dir_key: str | None,
                                    actions: list[tuple[str, callable, str]], note: str = "",
                                    drop_kind: str | None = None, drop_text: str = "") -> None:
        panel = self.resource_content_hosts.get(key, self.resource_panels[key])
        card = self._card(panel, title, 0, 0)
        card.grid_configure(sticky="ew")
        card.columnconfigure(0, weight=1)
        ttk.Label(card, text=desc, style="CardMuted.TLabel", wraplength=780, justify="left").pack(
            anchor="w", pady=(0, 8))
        path_var = tk.StringVar(value="")
        status_var = tk.StringVar(value="入口已预留；具体操作请使用下方按钮。" if not dir_key else "尚未刷新")
        self.resource_path_vars[key] = path_var
        self.resource_status_vars[key] = status_var
        if dir_key:
            ttk.Label(card, textvariable=path_var, style="CardMuted.TLabel").pack(anchor="w")
            ttk.Label(card, textvariable=status_var, style="Card.TLabel").pack(anchor="w", pady=(4, 10))
        else:
            ttk.Label(card, textvariable=status_var, style="Card.TLabel").pack(anchor="w", pady=(0, 10))
        # 短分类内容较少时，操作按钮紧跟状态信息，不使用弹性空白把按钮推到卡片底部。
        row = ttk.Frame(card, style="Card.TFrame")
        row.pack(fill="x", pady=(2, 0))
        for label, cmd, style in actions:
            ttk.Button(row, text=label, style=style, command=cmd).pack(side="left", padx=(0, 8), pady=2)
        if drop_kind:
            drop_zone = tk.Label(
                card, text=drop_text, bg="#F5F6F7", fg=PALETTE["bamboo_d"],
                relief="solid", borderwidth=1, padx=10, pady=8, font=FONT_SUB, cursor="hand2",
            )
            drop_zone.pack(fill="x", pady=(10, 0))
            drop_zone.bind("<Button-1>", lambda _e: self.on_import_modpack())
            self._enable_drop_zone(
                drop_zone,
                kind=drop_kind,
                enabled_text="已启用拖拽：将 .mrpack / .zip / 整合包文件夹拖到此处（也可点击选择）",
                fallback_text="拖拽不可用：未安装 tkinterdnd2；可点上方按钮或前往实例页导入",
            )
        if note:
            ttk.Label(card, text=note, style="CardMuted.TLabel", wraplength=780, justify="left").pack(
                anchor="w", pady=(10, 0))

    def _build_local_resource_panel(self, key: str, title: str, desc: str, dir_key: str,
                                    kind: str = "files", online_note: str = "",
                                    extra_buttons: list[tuple[str, callable, str]] | None = None,
                                    drop_kind: str | None = None, drop_text: str = "") -> None:
        panel = self.resource_content_hosts.get(key, self.resource_panels[key])
        card = self._card(panel, title, 0, 0)
        card.grid_configure(sticky="nsew")
        card.columnconfigure(0, weight=1)

        ttk.Label(card, text=desc, style="CardMuted.TLabel", wraplength=820, justify="left").pack(anchor="w")
        ttk.Label(card, textvariable=self.resource_instance_var, style="CardMuted.TLabel").pack(anchor="w", pady=(4, 0))
        path_var = tk.StringVar(value="")
        status_var = tk.StringVar(value="尚未刷新")
        self.resource_path_vars[key] = path_var
        self.resource_status_vars[key] = status_var
        ttk.Label(card, textvariable=path_var, style="CardMuted.TLabel").pack(anchor="w")
        ttk.Label(card, textvariable=status_var, style="Card.TLabel").pack(anchor="w", pady=(2, 8))

        btn_row = ttk.Frame(card, style="Card.TFrame")
        btn_row.pack(fill="x")
        ttk.Button(btn_row, text="刷新", style="Small.TButton", command=self.refresh_resources).pack(side="left", padx=(0, 8), pady=2)
        ttk.Button(btn_row, text="打开目录", style="Small.TButton", command=lambda: self._open_resource_dir(key)).pack(side="left", padx=(0, 8), pady=2)
        ttk.Button(btn_row, text="复制文件", style="Small.TButton", command=lambda: self._copy_resource_files(key)).pack(side="left", padx=(0, 8), pady=2)
        ttk.Button(btn_row, text="复制文件夹", style="Small.TButton", command=lambda: self._copy_resource_folder(key)).pack(side="left", padx=(0, 8), pady=2)
        for label, command, style in extra_buttons or []:
            ttk.Button(btn_row, text=label, style=style, command=command).pack(side="left", padx=(0, 8), pady=2)

        list_frame = ttk.Frame(card, style="Card.TFrame")
        list_frame.pack(fill="both", expand=True, pady=(8, 0))
        listbox = tk.Listbox(
            list_frame, height=8, bg="#FFFFFF", fg=PALETTE["text"],
            selectbackground=PALETTE["bamboo"], selectforeground="#ffffff",
            activestyle="none", relief="flat", borderwidth=1,
            highlightthickness=1, highlightbackground=PALETTE["line"], font=FONT_MONO,
        )
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
        listbox.configure(yscrollcommand=scrollbar.set)
        listbox.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self._resource_list_widgets[key] = listbox

        # 本地列表客户端分页（地图/皮肤等本地条目较多时统一翻页；条目少则按钮禁用）。
        pager = ttk.Frame(card, style="Card.TFrame")
        pager.pack(fill="x", pady=(8, 0))
        prev_btn = ttk.Button(pager, text="« 上一页", style="Small.TButton",
                              command=lambda k=key: self._goto_resource_local_page(k, -1))
        prev_btn.pack(side="left")
        page_label = ttk.Label(pager, text="第 1 / 1 页", style="CardMuted.TLabel")
        page_label.pack(side="left", padx=10)
        next_btn = ttk.Button(pager, text="下一页 »", style="Small.TButton",
                              command=lambda k=key: self._goto_resource_local_page(k, 1))
        next_btn.pack(side="left")
        self._resource_pagers[key] = {"prev": prev_btn, "next": next_btn, "label": page_label}

        if drop_kind:
            drop_zone = tk.Label(
                card, text=drop_text or "也可以把文件 / 文件夹拖到这里导入",
                bg="#F5F6F7", fg=PALETTE["bamboo_d"], relief="solid", borderwidth=1,
                padx=10, pady=8, font=FONT_SUB, cursor="hand2",
            )
            drop_zone.pack(fill="x", pady=(8, 0))
            click_command = self.on_import_world_zip if drop_kind == "saves" else lambda: self._copy_resource_files(key)
            drop_zone.bind("<Button-1>", lambda _event: click_command())
            self._enable_drop_zone(
                drop_zone,
                kind=drop_kind,
                enabled_text=f"已启用拖拽：{drop_text or '拖入文件 / 文件夹即可导入'}（点击也可选择）",
                fallback_text="拖拽不可用：未安装 tkinterdnd2；可使用上方“复制文件 / 复制文件夹”按钮兜底",
            )

        if online_note:
            ttk.Label(card, text=online_note, style="CardMuted.TLabel", wraplength=820, justify="left").pack(anchor="w", pady=(8, 0))

    def _build_world_online_skeleton(self, parent: ttk.Frame) -> None:
        """地图页在线世界骨架：只展示已核实来源状态，不伪造搜索结果。"""
        card = self._card(parent, "在线世界 · 数据源状态（不伪造结果）", 0, 0)
        card.grid_configure(sticky="ew")
        card.columnconfigure(0, weight=1)
        ttk.Label(
            card,
            text=world_sources.build_empty_state_text(),
            style="CardMuted.TLabel",
            wraplength=820,
            justify="left",
        ).pack(anchor="w", pady=(0, 8))
        source_frame = ttk.Frame(card, style="Card.TFrame")
        source_frame.pack(fill="x")
        for source in world_sources.available_sources():
            row = ttk.Frame(source_frame, style="Card.TFrame")
            row.pack(fill="x", pady=2)
            status = "未启用" if not source.get("enabled") else "可用"
            ttk.Label(row, text=f"● {source['name']}：{status}｜{source['status']}",
                      style="Card.TLabel").pack(anchor="w")
            ttk.Label(row, text=source["detail"], style="CardMuted.TLabel",
                      wraplength=780, justify="left").pack(anchor="w", padx=(14, 0))
        btn_row = ttk.Frame(card, style="Card.TFrame")
        btn_row.pack(fill="x", pady=(8, 0))
        ttk.Button(btn_row, text="刷新本地世界", style="Small.TButton",
                   command=lambda: self.refresh_resource_category("saves")).pack(side="left")
        ttk.Label(btn_row, text="世界 zip 导入按钮在下方“本地世界 / 存档”卡片中。",
                  style="CardMuted.TLabel").pack(side="left", padx=(8, 0))

    def on_import_world_zip(self) -> None:
        """选择世界 zip，安全定位 level.dat 并复制到当前游戏目录 saves。"""
        game_dir = self._current_game_dir()
        if not game_dir or not os.path.isabs(game_dir):
            messagebox.showwarning("无法确定游戏目录", "请先在版本/实例页选择或安装一个游戏目录，再导入世界 zip。")
            return
        saves_dir = localfiles.subdir(game_dir, "saves")
        path = filedialog.askopenfilename(
            title="选择世界存档 zip（压缩包内需包含 level.dat）",
            filetypes=[("世界存档 zip", "*.zip"), ("所有文件", "*.*")],
        )
        if not path:
            return
        try:
            result = localfiles.import_world_zip(path, saves_dir)
        except Exception as exc:  # noqa: BLE001
            self.diag.stage("world_zip_import_failed", ok=False, error=exc)
            messagebox.showerror("世界导入失败", f"{type(exc).__name__}: {exc}")
            self._log(f"世界 zip 导入失败：{type(exc).__name__}: {exc}")
            return
        self.diag.stage(
            "world_zip_imported",
            ok=True,
            world_name=result.get("world_name", ""),
            target_dir=result.get("target_dir", ""),
        )
        self.refresh_resource_category("saves")
        self.refresh_local()
        if result.get("skipped"):
            messagebox.showinfo("世界已存在", f"目标存档已存在，已跳过：\n{result.get('target_dir', '')}")
        else:
            messagebox.showinfo(
                "世界导入完成",
                f"世界名称：{result.get('world_name', '')}\n"
                f"目标目录：{result.get('target_dir', '')}\n"
                f"level.dat：{result.get('level_dat', '')}",
            )

    def _build_online_resource_browser(self, key: str, parent: ttk.Frame) -> None:
        """UI18 在线资源卡片浏览器：真实 Modrinth 搜索、分页、图标缓存与安装入口。"""
        meta = resource_browser.category_meta(key)
        card = self._card(parent, meta.get("online_title") or f"在线{meta.get('label', key)} · Modrinth 公开数据", 0, 0)
        card.grid_configure(sticky="ew")
        card.columnconfigure(0, weight=1)

        state: dict = {
            "query": "", "game_version": "", "loader": "all", "type": "all",
            "offset": 0, "limit": 12, "page_size": 12, "page": 1, "total_pages": 1,
            "total": 0, "loading": False, "has_more": False, "gen": 0,
        }
        self._online_browser_state[key] = state

        search = ttk.Frame(card, style="Card.TFrame")
        search.pack(fill="x", pady=(0, 8))
        search.columnconfigure(1, weight=1)
        search.columnconfigure(3, weight=1)

        query_var = tk.StringVar()
        mc_var = tk.StringVar()
        loader_var = tk.StringVar(value="all")
        type_var = tk.StringVar(value="all")
        state.update({"query_var": query_var, "mc_var": mc_var,
                      "loader_var": loader_var, "type_var": type_var})

        ttk.Label(search, text="关键词：").grid(row=0, column=0, sticky="w", padx=2, pady=3)
        ttk.Entry(search, textvariable=query_var, width=24).grid(row=0, column=1, sticky="ew", padx=2, pady=3)
        ttk.Label(search, text="MC 版本：").grid(row=0, column=2, sticky="w", padx=2, pady=3)
        ttk.Entry(search, textvariable=mc_var, width=12).grid(row=0, column=3, sticky="ew", padx=2, pady=3)
        ttk.Button(search, text="搜索", style="Accent.TButton",
                   command=lambda: self._load_online_resources(key, reset=True)).grid(
            row=0, column=4, padx=4, pady=3)
        ttk.Button(search, text="重置", style="Small.TButton",
                   command=lambda: self._reset_online_resource_filters(key)).grid(
            row=0, column=5, padx=2, pady=3)

        filter_row = 1
        if meta.get("loaders"):
            ttk.Label(search, text="加载器：").grid(row=filter_row, column=0, sticky="w", padx=2, pady=3)
            loader_values = [("all", "全部")] + [
                (k, resource_browser.LOADER_LABELS.get(k, k)) for k in meta.get("loaders", [])
            ]
            loader_combo = ttk.Combobox(
                search, textvariable=loader_var, state="readonly", width=14,
                values=[label for _value, label in loader_values])
            loader_combo.grid(row=filter_row, column=1, sticky="w", padx=2, pady=3)
            loader_combo.bind("<<ComboboxSelected>>", lambda _e: self._sync_online_loader_value(key, loader_values))

        type_values = resource_browser.type_options(key)
        if len(type_values) > 1:
            ttk.Label(search, text=meta.get("type_label", "类型标签：")).grid(
                row=filter_row, column=2, sticky="w", padx=2, pady=3)
            type_combo = ttk.Combobox(
                search, textvariable=type_var, state="readonly", width=16,
                values=[label for _value, label in type_values])
            type_combo.grid(row=filter_row, column=3, sticky="w", padx=2, pady=3)
            type_combo.bind("<<ComboboxSelected>>", lambda _e: self._sync_online_type_value(key, type_values))

        status_var = tk.StringVar(value="切换到本分类后自动加载公开列表；网络失败会显示中文原因。")
        # r7.9：顶部只留一句人话，不显示任何路径/内部术语（路径在版本选择面板里按需出现）
        target_var = tk.StringVar(
            value="安装方式：点任意资源条目 → 在版本列表里选一个目标版本 → 点【下载】。")
        state["status_var"] = status_var
        state["target_var"] = target_var
        ttk.Label(card, textvariable=status_var, style="CardMuted.TLabel",
                  wraplength=820, justify="left").pack(anchor="w", pady=(0, 4))
        ttk.Label(card, textvariable=target_var, style="CardMuted.TLabel",
                  wraplength=820, justify="left").pack(anchor="w", pady=(0, 4))
        if meta.get("source") == "worlds":
            ttk.Label(card, text=world_sources.source_summary(), style="CardMuted.TLabel",
                      wraplength=820, justify="left").pack(anchor="w", pady=(0, 6))

        # 统一分页条：上一页 / 第 x/y 页 / 下一页 / 总项数；筛选变化回到第 1 页，末页禁用下一页。
        pager = ttk.Frame(card, style="Card.TFrame")
        pager.pack(fill="x", pady=(0, 6))
        prev_btn = ttk.Button(pager, text="« 上一页", style="Small.TButton",
                              command=lambda: self._goto_online_page(key, -1))
        prev_btn.pack(side="left")
        page_label = ttk.Label(pager, text="第 1 / 1 页", style="CardMuted.TLabel")
        page_label.pack(side="left", padx=10)
        next_btn = ttk.Button(pager, text="下一页 »", style="Small.TButton",
                              command=lambda: self._goto_online_page(key, 1))
        next_btn.pack(side="left")
        # r6：失败后提供显式重试入口；加载期间也不置灰任何按钮，防重入只在请求状态层处理。
        retry_btn = ttk.Button(pager, text="重试本页", style="Small.TButton",
                               command=lambda: self._retry_online_page(key))
        retry_btn.pack(side="left", padx=(8, 0))
        count_label = ttk.Label(pager, text="", style="CardMuted.TLabel")
        count_label.pack(side="right")
        prev_btn.configure(state="disabled")
        next_btn.configure(state="disabled")
        state.update({"prev_btn": prev_btn, "next_btn": next_btn, "retry_btn": retry_btn,
                      "page_label": page_label, "count_label": count_label})

        list_frame = ttk.Frame(card, style="Card.TFrame")
        list_frame.pack(fill="both", expand=True)
        canvas = tk.Canvas(list_frame, height=330, bg=PALETTE["card"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas, style="Card.TFrame")
        canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        state["canvas"] = canvas
        state["inner"] = inner

        # 在线卡片列表自身消费滚轮：只滚动视口，不冒泡到外层页面画布，更不触发搜索/翻页/重载。
        def _on_inner_wheel(event, c=canvas):
            try:
                c.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except Exception:  # noqa: BLE001
                pass
            return "break"

        canvas.bind("<MouseWheel>", _on_inner_wheel)

    def _sync_online_loader_value(self, key: str, values: list[tuple[str, str]]) -> None:
        state = self._online_browser_state.get(key)
        if not state:
            return
        label = state["loader_var"].get()
        for value, text in values:
            if text == label:
                state["loader"] = value
                break
        # 筛选条件变化：回到第 1 页并只发一次请求（combobox 选中事件，不与按钮 command 叠加）。
        self._load_online_resources(key, reset=True)

    def _sync_online_type_value(self, key: str, values: list[tuple[str, str]]) -> None:
        state = self._online_browser_state.get(key)
        if not state:
            return
        label = state["type_var"].get()
        for value, text in values:
            if text == label:
                state["type"] = value
                break
        self._load_online_resources(key, reset=True)

    def _reset_online_resource_filters(self, key: str) -> None:
        state = self._online_browser_state.get(key)
        if not state:
            return
        state["query_var"].set("")
        state["mc_var"].set("")
        state["loader_var"].set("全部")
        state["type_var"].set("全部类型")
        state["loader"] = "all"
        state["type"] = "all"
        self._load_online_resources(key, reset=True)

    def _ensure_online_resource_browser(self, key: str) -> None:
        if key in self.resource_online_built:
            return
        self.resource_online_built.add(key)
        self._load_online_resources(key, reset=True)

    def _load_online_resources(self, key: str, reset: bool = False, page: int | None = None) -> None:
        state = self._online_browser_state.get(key)
        if not state:
            return
        target_var = state.get("target_var")
        if target_var is not None:
            try:
                active_inst = cfg_mod.get_active_instance(self.cfg) if hasattr(self, "cfg") else {}
                inst_name = str(active_inst.get("name") or "—") if active_inst else "—"
                filter_version, filter_loader = self._online_filter_values(key)
                # r7.9：这句话只描述「怎么装」，不铺路径；每个版本装到哪儿由选中行自己说。
                target_var.set(
                    f"点条目 → 选目标版本 → 下载｜当前实例：{inst_name}"
                    f"｜筛选 MC：{filter_version or '全部'}｜筛选加载器：{filter_loader or '全部'}"
                )
            except Exception:  # noqa: BLE001 - 目标提示失败不阻断搜索
                pass
        page_size = int(state.get("page_size") or state.get("limit") or 12)
        if page is not None:
            target_page = max(1, int(page))
        elif reset:
            target_page = 1
        else:
            target_page = int(state.get("page", 1))
        if state.get("loading"):
            # r6：加载中不重复发请求、不清空/重绘、不反复切换加载态。
            # 同一请求（页码/筛选相同）直接忽略；不同选择只记录最新一次，当前请求结束后补一次。
            desired = {
                "page": target_page,
                "query": state["query_var"].get().strip(),
                "mc": state["mc_var"].get().strip(),
                "loader": state.get("loader") or "all",
                "type": state.get("type") or "all",
            }
            current_req = state.get("request") or {}
            same_request = (
                current_req.get("page") == desired["page"]
                and current_req.get("query") == desired["query"]
                and current_req.get("mc") == desired["mc"]
                and current_req.get("loader") == desired["loader"]
                and current_req.get("type") == desired["type"]
            )
            if not same_request:
                state["pending"] = {"reset": bool(reset), "page": page}
            return
        state["page"] = target_page
        state["limit"] = page_size
        state["offset"] = (target_page - 1) * page_size
        state["loading"] = True
        state["gen"] = int(state.get("gen") or 0) + 1
        gen = state["gen"]
        self._set_online_pager_busy(key, True)
        state["status_var"].set(f"正在加载第 {target_page} 页…")
        query = state["query_var"].get().strip()
        game_version = state["mc_var"].get().strip() or None
        loader = state.get("loader") or "all"
        type_key = state.get("type") or "all"
        offset = int(state["offset"])
        limit = page_size
        state["request"] = {
            "page": target_page, "query": query, "mc": game_version or "",
            "loader": loader, "type": type_key,
        }
        if reset and state.get("inner") is not None and not state["inner"].winfo_children():
            self._show_online_loading_placeholder(key, target_page)

        def work():
            return resource_browser.search_resources(
                key, query=query, game_version=game_version,
                loader=None if loader == "all" else loader,
                type_key=None if type_key == "all" else type_key,
                limit=limit, offset=offset, timeout=15,
            )

        def done(result, error):
            self._on_online_resources_loaded(key, result, error, gen, target_page)

        self._run_bg(work, done)

    def _set_online_pager_busy(self, key: str, busy: bool) -> None:
        """r6：加载期间不禁用任何按钮、不改按钮外观。

        防重入由 ``state["loading"]``、``gen`` 代际令牌和 pending 合并负责；
        本方法只记录忙态，保留旧调用点，避免误把分页/搜索/重试按钮置灰。
        """
        state = self._online_browser_state.get(key)
        if state is not None:
            state["busy"] = bool(busy)

    def _show_online_loading_placeholder(self, key: str, page: int) -> None:
        state = self._online_browser_state.get(key)
        if not state or state.get("inner") is None:
            return
        inner = state["inner"]
        for child in list(inner.winfo_children()):
            child.destroy()
        placeholder = ttk.Label(
            inner, text=f"正在加载第 {page} 页…", style="CardMuted.TLabel", padding=14
        )
        placeholder.pack(anchor="w", pady=18)
        state["loading_placeholder"] = placeholder

    def _clear_online_loading_placeholder(self, key: str) -> None:
        state = self._online_browser_state.get(key)
        if not state:
            return
        placeholder = state.pop("loading_placeholder", None)
        if placeholder is not None:
            try:
                placeholder.destroy()
            except Exception:  # noqa: BLE001
                pass

    def _retry_online_page(self, key: str) -> None:
        state = self._online_browser_state.get(key)
        if not state or state.get("loading"):
            return
        self._load_online_resources(key, page=int(state.get("page", 1)))

    def _consume_online_pending(self, key: str, pending: dict | None) -> None:
        if not pending:
            return
        try:
            self.root.after_idle(lambda: self._load_online_resources(
                key, reset=bool(pending.get("reset", False)), page=pending.get("page")
            ))
        except Exception:  # noqa: BLE001
            pass

    def _update_online_pager(self, key: str) -> None:
        state = self._online_browser_state.get(key)
        if not state:
            return
        page = int(state.get("page", 1))
        total_pages = int(state.get("total_pages", 1))
        total = int(state.get("total", 0))
        prev_btn = state.get("prev_btn")
        next_btn = state.get("next_btn")
        page_label = state.get("page_label")
        count_label = state.get("count_label")
        if page_label is not None:
            page_label.configure(text=f"第 {page} / {total_pages} 页")
        if count_label is not None:
            count_label.configure(text=f"共 {total} 项")
        if prev_btn is not None:
            prev_btn.configure(state="normal" if page > 1 else "disabled")
        if next_btn is not None:
            next_btn.configure(state="normal" if page < total_pages else "disabled")

    def _goto_online_page(self, key: str, delta: int) -> None:
        state = self._online_browser_state.get(key)
        if not state:
            return
        # r6：加载中也允许点击；_load_online_resources 会忽略同请求或记录最新页码，不置灰按钮。
        current = int(state.get("page", 1))
        target = current + int(delta)
        total_pages = int(state.get("total_pages", 1))
        if target < 1 or target > total_pages or target == current:
            return
        self._load_online_resources(key, page=target)

    def _on_online_resources_loaded(self, key: str, result, error, gen: int, page: int) -> None:
        state = self._online_browser_state.get(key)
        if not state:
            return
        if gen != int(state.get("gen") or 0):
            # 旧请求返回时条件/页码已变化：丢弃，避免旧数据覆盖新列表。
            return
        state["loading"] = False
        self._set_online_pager_busy(key, False)
        pending = state.pop("pending", None)
        if error:
            self._clear_online_loading_placeholder(key)
            state["status_var"].set(
                f"在线列表加载失败：{type(error).__name__}: {error}；可点“重试本页”。"
            )
            self._update_online_pager(key)
            self._consume_online_pending(key, pending)
            return
        hits, total = result or ([], 0)
        total = int(total or 0)
        page_size = int(state.get("page_size") or 12)
        total_pages = max(1, (total + page_size - 1) // page_size)
        if page > total_pages:
            page = total_pages
        state["page"] = page
        state["total"] = total
        state["total_pages"] = total_pages
        state["offset"] = (page - 1) * page_size + len(hits)
        state["has_more"] = page < total_pages
        self._online_hits[key] = hits
        source_label = resource_browser.category_meta(key).get("online_title") or "Modrinth"
        state["status_var"].set(
            f"第 {page}/{total_pages} 页 · 本页 {len(hits)} 项 / 共 {total} 项；数据来源：{source_label}。"
        )
        self._update_online_pager(key)
        self._render_online_resource_cards(key)
        state.pop("loading_placeholder", None)
        canvas = state.get("canvas")
        if canvas is not None:
            try:
                self.root.after_idle(lambda: canvas.yview_moveto(0.0))
            except Exception:  # noqa: BLE001
                pass
        self._consume_online_pending(key, pending)

    def _render_online_resource_cards(self, key: str) -> None:
        state = self._online_browser_state.get(key)
        if not state:
            return
        inner = state["inner"]
        for child in list(inner.winfo_children()):
            child.destroy()
        hits = self._online_hits.get(key, [])
        if not hits:
            ttk.Label(inner, text="暂无符合条件的在线资源；可更换关键词、版本或加载器后重试。",
                      style="CardMuted.TLabel", wraplength=760, justify="left").pack(
                anchor="w", padx=10, pady=18)
            self._bind_online_inner_wheel(inner, state["canvas"])
            return
        def _sync_card_wrap(_event=None) -> None:
            """正文折行宽度跟随容器实时宽度：窗口变窄换行，而不是被父容器裁掉。"""
            try:
                width = max(240, inner.winfo_width() - 190)
            except Exception:  # noqa: BLE001
                width = 640
            for card_child in inner.winfo_children():
                for sub in card_child.winfo_children():
                    if isinstance(sub, ttk.Label):
                        try:
                            sub.configure(wraplength=width)
                        except Exception:  # noqa: BLE001
                            pass

        try:
            inner.bind("<Configure>", _sync_card_wrap)
        except Exception:  # noqa: BLE001
            pass

        for hit in hits:
            # r7.9 布局返工：卡片改「上下两段 + 底部按钮行」，不再用 side 挤压。
            # r7.8 截图里「选择」压在「详情」上、提示被裁到「点击条目 显示落…」，
            # 根因是右侧 action 列 pack(side="right") 与中间列 expand 抢宽度、
            # 且 wraplength 写死 650/150 超出实际可用宽度。现在：
            #  · 网格：row0 = 图标 + 标题（标题可随宽度伸缩），row1..=正文（宽度绑定容器），
            #  · 按钮单独占最后一行的左对齐按钮排，永不与文字互相覆盖。
            card = ttk.Frame(inner, style="CardBox.TFrame", padding=10)
            card.pack(fill="x", padx=4, pady=5)
            card.columnconfigure(1, weight=1)
            icon_label = tk.Label(card, text="▣", width=3, height=1, bg=PALETTE["card"],
                                  fg=PALETTE["bamboo_d"], font=FONT_TITLE)
            icon_label.grid(row=0, column=0, rowspan=2, sticky="n", padx=(0, 10), pady=(4, 0))
            title_label = ttk.Label(card, text=hit.get("title", "未命名资源"),
                                    style="CardTitle.TLabel")
            title_label.grid(row=0, column=1, sticky="we")
            desc = str(hit.get("description") or "暂无简介")
            desc_label = ttk.Label(card, text=desc, style="CardMuted.TLabel",
                                   justify="left", wraplength=640)
            desc_label.grid(row=1, column=1, sticky="we", pady=(2, 4))
            meta = (
                f"{hit.get('downloads_text', '下载量未知')} · 更新 {hit.get('updated_text', '时间未知')} · "
                f"{resource_browser.compatibility_text(hit)} · 来源：{hit.get('source', 'Modrinth')}"
            )
            meta_label = ttk.Label(card, text=meta, style="CardMuted.TLabel",
                                   justify="left", wraplength=640)
            meta_label.grid(row=2, column=1, sticky="we")
            tags = hit.get("tags") or []
            tag_label = None
            if tags:
                tag_label = ttk.Label(card, text="标签：" + " / ".join(tags[:6]),
                                      style="CardMuted.TLabel", justify="left", wraplength=640)
                tag_label.grid(row=3, column=1, sticky="we", pady=(2, 0))
            is_worlds = resource_browser.category_meta(key).get("source") == "worlds"
            actions = ttk.Frame(card, style="Card.TFrame")
            actions.grid(row=4, column=0, columnspan=2, sticky="we", pady=(8, 0))
            if is_worlds:
                ttk.Button(actions, text="打开详情 / 来源", style="Accent.TButton",
                           command=lambda h=hit: self._open_resource_link(h)).pack(side="left")
                ttk.Label(actions, text="浏览器打开；部分地图需手动下载",
                          style="CardMuted.TLabel").pack(side="left", padx=(10, 0))
            else:
                # r7.9：点条目或在按钮那行点都能进版本列表；不再有「静默装到当前实例」的入口。
                ttk.Button(actions, text="选择版本并下载", style="Accent.TButton",
                           command=lambda h=hit: self._open_install_wizard(key, h)).pack(side="left")
                ttk.Button(actions, text="详情 / 来源", style="Small.TButton",
                           command=lambda h=hit: self._open_resource_link(h)).pack(side="left", padx=(8, 0))
                ttk.Label(actions, text="也可以直接点这一整块卡片", style="CardMuted.TLabel"
                          ).pack(side="left", padx=(10, 0))
            if hit.get("icon_url"):
                self._load_online_resource_icon(key, hit, icon_label)
            if not is_worlds:
                # 点条目本身（卡片空白/图标/标题/简介/元信息）同样直接进版本列表。
                for widget in (card, icon_label, title_label, desc_label, meta_label, tag_label):
                    if widget is not None:
                        self._bind_online_card_click(widget, key, hit)
        try:
            _sync_card_wrap()
        except Exception:  # noqa: BLE001
            pass
        self._bind_online_inner_wheel(inner, state["canvas"])

    def _bind_online_card_click(self, widget: tk.Widget, key: str, hit: dict) -> None:
        """r7.8：卡片整行可点，进入「选择目标版本 → 显示落盘目录 → 安装」向导。"""
        def handler(_event=None, h=hit, k=key):
            try:
                self._open_install_wizard(k, h)
            except Exception as exc:  # noqa: BLE001 - 向导异常不破坏列表
                self._safe_log(f"打开安装向导失败：{type(exc).__name__}: {exc}")
                messagebox.showerror("无法打开安装向导", f"{type(exc).__name__}: {exc}")
            return "break"

        try:
            widget.bind("<Button-1>", handler)
            widget.configure(cursor="hand2")
        except Exception:  # noqa: BLE001
            pass

    def _bind_online_inner_wheel(self, inner: ttk.Frame, canvas: tk.Canvas) -> None:
        """把内层卡片列表的滚轮事件绑定到所有子控件，避免悬停卡片时冒泡到外层页面。"""
        def handler(event):
            try:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except Exception:  # noqa: BLE001
                pass
            return "break"

        def walk(widget: tk.Widget) -> None:
            try:
                widget.bind("<MouseWheel>", handler)
            except Exception:  # noqa: BLE001
                pass
            for child in widget.winfo_children():
                walk(child)

        walk(inner)

    def _load_online_resource_icon(self, key: str, hit: dict, icon_label: tk.Label) -> None:
        url = str(hit.get("icon_url") or "")
        if not url:
            return

        def work():
            return resource_browser.download_icon(url)

        def done(path, error):
            if error or not path:
                return
            try:
                photo = mc_icons.load_photo(path, 52)
                if photo is None:
                    return
                if icon_label.winfo_exists():
                    icon_label.configure(image=photo, text="", width=52, height=52)
                    icon_label.image = photo
                    self._online_icon_photos[f"{key}:{hit.get('id')}:{url}"] = photo
            except Exception:  # noqa: BLE001 - 图标失败不影响列表
                pass

        self._run_bg(work, done)

    def _open_resource_link(self, hit: dict) -> None:
        """资源卡片：在浏览器打开公开详情/来源页；不自动下载、不内置侵权文件。"""
        self._open_world_link(hit)

    def _open_world_link(self, hit: dict) -> None:
        """地图/资源卡片：在浏览器打开公开详情/来源页；不自动下载、不内置侵权文件。"""
        url = str(hit.get("url") or hit.get("source_url") or hit.get("project_url") or "")
        if not url:
            messagebox.showinfo("暂无链接", "该资源条目没有可用的详情/来源链接。")
            return
        try:
            webbrowser.open(url)
            self._log(f"已在浏览器打开资源来源：{url}")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("无法打开链接", f"{type(exc).__name__}: {exc}\n{url}")

    def _online_filter_values(self, key: str) -> tuple[str, str]:
        """仅返回筛选区的 MC 版本/加载器（明确区别于安装目标，避免两个概念混用）。"""
        state = self._online_browser_state.get(key) or {}
        mc_var = state.get("mc_var")
        loader = str(state.get("loader") or "").strip()
        version = ""
        if mc_var is not None:
            try:
                version = str(mc_var.get() or "").strip()
            except Exception:  # noqa: BLE001
                version = ""
        return version, ("" if loader == "all" else loader)

    def _online_install_context(self, key: str) -> tuple[str, str, str]:
        """在线安装目标：当前实例 + 页面筛选的 MC 版本/加载器，筛选为空时回退当前上下文。"""
        game_dir, game_version, loader = self._mod_update_context()
        state = self._online_browser_state.get(key) or {}
        mc_var = state.get("mc_var")
        if mc_var is not None:
            filter_version = str(mc_var.get() or "").strip()
            if filter_version:
                game_version = filter_version
        filter_loader = str(state.get("loader") or "").strip()
        if filter_loader and filter_loader != "all":
            loader = filter_loader
        return game_dir, game_version, loader

    def _install_target_candidates(self) -> list[tuple[str, str, dict]]:
        """安装向导的目标候选：所有实例 + 所有已安装版本（版本会映射到独立实例目录）。

        返回 [(显示文本, 类型, 条目)]；类型为 "instance" 或 "version"。
        """
        cands: list[tuple[str, str, dict]] = []
        active = cfg_mod.get_active_instance(self.cfg)
        for inst in self.cfg.get("instances", []) or []:
            if not isinstance(inst, dict):
                continue
            run_dir = cfg_mod.instance_game_dir(self.cfg, inst)
            versions = install_targets.instance_versions(inst)
            version_text = "、".join(versions) if versions else "未绑定版本"
            mark = "（当前）" if inst.get("id") == active.get("id") else ""
            cands.append((
                f"实例 · {inst.get('name') or inst.get('id')}{mark}｜版本：{version_text}｜目录：{run_dir}",
                "instance", inst))
        rows = getattr(self, "_version_select_rows", None)
        if not rows:
            rows = []
            for src in local_versions.scan_sources(self.cfg):
                rows.extend(local_versions.scan_folder(src.get("path") or ""))
        seen: set[str] = set()
        for item in rows:
            if not isinstance(item, dict) or item.get("kind") != "version":
                continue
            vid = str(item.get("name") or "")
            key_id = f"{item.get('source_path')}|{vid}"
            if not vid or key_id in seen:
                continue
            seen.add(key_id)
            preview = install_targets.target_for_version(self.cfg, item, create=False)
            cands.append((
                f"版本 · {item.get('title') or vid}｜MC {item.get('game_version') or vid}"
                f"｜{item.get('loader') or '原版'}｜落点：{preview.get('game_dir')}",
                "version", item))
        return cands

    # ---------------- r7.9：点模组 → 版本列表 → 下载（PCL 式） ----------------
    def _open_install_wizard(self, key: str, hit: dict) -> None:
        """r7.9 版本选择面板：点模组直接出**版本列表**，选中某行后底部【下载】才可用。

        与 r7.8 的返工点（依据用户实机截图反馈）：
        - 版本列表就是主体：一屏至少 5 行、正常能看 7~8 行；不再用下拉框把版本藏起来。
        - 路径不占列表空间：安装根路径一行都不显示，只有**被选中那一行**下面出现一行
          「安装到：…」小字；未选中时列表里没有任何路径文本。
        - 下载按钮固定在列表下方常驻，不随滚动跑掉；列表独立滚动，滚动条独占一列留白。
        - 不出现「版本定义根」这类内部术语，界面上只说「目标版本」「安装到」。
        """
        meta = resource_browser.category_meta(key)
        label = meta.get("label", key)
        title = str(hit.get("title") or "未命名资源")

        # 版本清单只用**本地已知**数据（扫描源 + 已建实例），点一下就出列表，不发网络请求。
        entries: list[dict] = []
        try:
            for src in local_versions.scan_sources(self.cfg):
                entries.extend(local_versions.scan_folder(src.get("path") or ""))
        except Exception as exc:  # noqa: BLE001 - 扫描失败也给空列表，不阻塞面板
            self._safe_log(f"读取本地版本清单失败：{type(exc).__name__}: {exc}")
        rows = vp.pick_rows(self.cfg, entries, install_targets=install_targets,
                            config_mod=cfg_mod)

        win = self._theme_toplevel()
        win.title(f"选择目标版本 · {label}")
        # 尺寸按屏幕自适应：默认 8 行高度，小屏退到可用高度但绝不低于「5 行完整可见」。
        try:
            screen_w = int(win.winfo_screenwidth() or 1920)
            screen_h = int(win.winfo_screenheight() or 1080)
        except Exception:  # noqa: BLE001
            screen_w, screen_h = 1920, 1080
        win_w = max(vp.MIN_WIN_W, min(vp.DEFAULT_WIN_W, screen_w - 120))
        win_h = max(vp.min_window_height(vp.MIN_VISIBLE_ROWS),
                    min(vp.DEFAULT_WIN_H, screen_h - 140))
        win.geometry(f"{win_w}x{win_h}")
        win.minsize(vp.MIN_WIN_W, vp.min_window_height(vp.MIN_VISIBLE_ROWS))
        try:
            win.resizable(True, True)
            win.transient(self.root)
            win.configure(bg=PALETTE["rice"])
        except Exception:  # noqa: BLE001
            pass

        # ---- 头部：标题 + 一句人话说明（不含任何路径 / 内部术语） ----
        header = tk.Frame(win, bg=PALETTE["rice"], height=vp.HEADER_H)
        header.pack(side="top", fill="x")
        header.pack_propagate(False)
        ttk.Label(header, text=f"选择目标版本：{vp.elide(title, 60)}",
                  style="CardTitle.TLabel").pack(anchor="w", padx=vp.PAD, pady=(12, 2))
        ttk.Label(header,
                  text=f"下面每个版本就是一块独立的游戏目录。点一行选中它，再点右下角【下载】。"
                       f"（共 {len(rows)} 个版本）",
                  style="CardMuted.TLabel", wraplength=900, justify="left").pack(
            anchor="w", padx=vp.PAD)

        # ---- 底部：状态 + 同名处理 + 【下载】【取消】（常驻，不进滚动区） ----
        footer = tk.Frame(win, bg=PALETTE["rice"], height=vp.FOOTER_H)
        footer.pack(side="bottom", fill="x")
        footer.pack_propagate(False)
        status_var = tk.StringVar(value=vp.describe_target_text(None, key))
        ttk.Label(footer, textvariable=status_var, style="CardMuted.TLabel",
                  wraplength=640, justify="left").pack(anchor="w", padx=vp.PAD, pady=(6, 2))
        btn_row = tk.Frame(footer, bg=PALETTE["rice"])
        btn_row.pack(fill="x", padx=vp.PAD, pady=(0, 10))
        conflict_var = tk.StringVar(value=install_targets.CONFLICT_RENAME)
        ttk.Label(btn_row, text="同名文件：", style="CardMuted.TLabel").pack(side="left")
        conflict_combo = ttk.Combobox(
            btn_row, state="readonly", width=16,
            values=["自动改名（不覆盖）", "覆盖同名文件"],
            textvariable=tk.StringVar(value="自动改名（不覆盖）"))
        conflict_combo.pack(side="left", padx=(2, 12))
        conflict_map = {"自动改名（不覆盖）": install_targets.CONFLICT_RENAME,
                        "覆盖同名文件": install_targets.CONFLICT_OVERWRITE}
        cancel_btn = ttk.Button(btn_row, text="取消", style="Small.TButton",
                                command=win.destroy)
        cancel_btn.pack(side="right", padx=(8, 0))
        download_btn = ttk.Button(btn_row, text="下载（先选版本）", style="Accent.TButton",
                                  state="disabled")
        download_btn.pack(side="right")

        # ---- 主体：版本列表（canvas + 独立滚动条列） ----
        body = tk.Frame(win, bg=PALETTE["rice"])
        body.pack(side="top", fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=0, minsize=vp.SCROLLBAR_W + vp.LIST_RIGHT_GUTTER)
        canvas = tk.Canvas(body, bg=PALETTE["rice"], highlightthickness=0, borderwidth=0,
                           yscrollincrement=24)
        canvas.grid(row=0, column=0, sticky="nsew", padx=(vp.PAD, 0), pady=(2, 0))
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        scrollbar.grid(row=0, column=1, sticky="ns", padx=(vp.LIST_RIGHT_GUTTER, 4), pady=(2, 0))
        canvas.configure(yscrollcommand=scrollbar.set)
        inner = tk.Frame(canvas, bg=PALETTE["rice"])
        inner_id = canvas.create_window((0, 0), window=inner, anchor="nw")

        def _resize_inner(_event=None) -> None:
            canvas.configure(scrollregion=canvas.bbox("all"))
            try:
                canvas.itemconfigure(inner_id, width=max(1, canvas.winfo_width()))
            except Exception:  # noqa: BLE001
                pass

        inner.bind("<Configure>", _resize_inner)
        canvas.bind("<Configure>", _resize_inner)
        win.bind("<Configure>", _resize_inner)

        def _wheel(event) -> str:
            try:
                delta = int(getattr(event, "delta", 0) or 0)
                if delta:
                    canvas.yview_scroll(int(-1 * (delta / 120)), "units")
                else:
                    num = int(getattr(event, "num", 0) or 0)
                    canvas.yview_scroll(-1 if num == 4 else 1, "units")
            except Exception:  # noqa: BLE001
                pass
            return "break"

        selection = vp.Selection(len(rows))
        row_widgets: list[dict] = []
        state: dict = {"target": None, "save_name": "", "busy": False, "done": False}

        def current_row() -> vp.PickRow | None:
            return rows[selection.index] if selection.has_selection else None

        def refresh_saves() -> None:
            """数据包要选存档：只有选中行之后才在状态条给出提示，不占列表空间。"""
            if key not in install_targets.KINDS_NEED_SAVE:
                return
            if state["busy"] or state["done"]:
                return
            target = state.get("target")
            saves = install_targets.list_save_names(target) if target else []
            row = current_row()
            if not saves:
                status_var.set(f"{vp.describe_target_text(row, key)}｜该版本还没有存档："
                               f"数据包要先有世界，请先创建或导入存档。")
                state["save_name"] = ""
                download_btn.configure(state="disabled", text="下载（无存档）")
                return
            state["save_name"] = saves[0]
            status_var.set(f"{vp.describe_target_text(row, key)}｜存档：{saves[0]}")
            download_btn.configure(state="normal", text="下载")

        def refresh_selection(visible_only: bool = False) -> None:
            """重画所有行的选中态（高亮 + 「安装到：…」小字只在选中行出现）。"""
            for i, item in enumerate(row_widgets):
                holder = item["holder"]
                sel = selection.is_selected(i)
                bg = PALETTE["pale"] if sel else PALETTE["card"]
                try:
                    holder.configure(bg=bg, highlightbackground=PALETTE["bamboo"] if sel else bg)
                except Exception:  # noqa: BLE001
                    pass
                for widget in item["tinted"]:
                    try:
                        widget.configure(bg=bg)
                    except Exception:  # noqa: BLE001
                        pass
                dir_label = item.get("dir_label")
                if dir_label is not None:
                    if sel:
                        dir_label.grid()
                        try:
                            dir_label.configure(text=vp.install_dir_text(rows[i], key,
                                                                        state["save_name"]))
                        except Exception:  # noqa: BLE001
                            pass
                    else:
                        dir_label.grid_remove()
            row = current_row()
            status_var.set(vp.describe_target_text(row, key))
            if row is None:
                download_btn.configure(state="disabled", text="下载（先选版本）")
                state["target"] = None
            else:
                state["target"] = self._version_target(row.entry, create=False)
                if not state["busy"] and not state["done"]:
                    download_btn.configure(state="normal", text="下载")
            refresh_saves()
            if visible_only:
                _scroll_selected_into_view()

        def _scroll_selected_into_view() -> None:
            """键盘上下移动时把选中行滚进可视区，避免选中了却看不到。"""
            if not selection.has_selection:
                return
            holder = row_widgets[selection.index]["holder"]
            try:
                total = max(1, inner.winfo_height())
                top = holder.winfo_y()
                height = holder.winfo_height() or vp.ROW_H
                y0, y1 = canvas.yview()
                view_top = y0 * total
                view_h = (y1 - y0) * total
                if top < view_top:
                    canvas.yview_moveto(max(0.0, (top - 6) / total))
                elif top + height > view_top + view_h:
                    canvas.yview_moveto(max(0.0, (top + height - view_h + 6) / total))
            except Exception:  # noqa: BLE001
                pass

        def bind_row_click(widget, idx: int) -> None:
            def handler(_event=None, i=idx):
                selection.select(i)
                refresh_selection()
                return "break"

            try:
                widget.bind("<Button-1>", handler)
                widget.configure(cursor="hand2")
            except Exception:  # noqa: BLE001
                pass

        def build_row(idx: int, row: vp.PickRow) -> None:
            holder = tk.Frame(inner, bg=PALETTE["card"], highlightthickness=2,
                              highlightbackground=PALETTE["card"], bd=0)
            holder.pack(fill="x", padx=2, pady=3)
            holder.columnconfigure(1, weight=1)

            icon = tk.Canvas(holder, width=36, height=36, bg=PALETTE["card"],
                             highlightthickness=0, borderwidth=0)
            icon.grid(row=0, column=0, rowspan=3, padx=(10, 10), pady=(8, 8))
            try:
                self._draw_version_icon(icon, 36, self._version_group_key(row.entry))
            except Exception:  # noqa: BLE001
                pass

            name_label = tk.Label(holder, text=row.label, bg=PALETTE["card"],
                                  fg=PALETTE["text"], font=FONT_BOLD, anchor="w")
            name_label.grid(row=0, column=1, sticky="w", pady=(8, 0))
            status_label = tk.Label(holder, text=row.subtitle, bg=PALETTE["card"],
                                    fg=PALETTE["muted"], anchor="w")
            status_label.grid(row=1, column=1, sticky="w")
            dir_label = tk.Label(holder, text="", bg=PALETTE["card"], fg=PALETTE["muted"],
                                 anchor="w")
            dir_label.grid(row=2, column=1, sticky="w", pady=(0, 8))
            dir_label.grid_remove()

            side = tk.Frame(holder, bg=PALETTE["card"])
            side.grid(row=0, column=2, rowspan=3, sticky="e", padx=(10, 12), pady=(8, 8))
            if not row.installed:
                ttk.Button(side, text="安装该版本", style="Small.TButton",
                           command=lambda r=row: (win.destroy(),
                                                  self._install_version_card(r.version_id))
                           ).pack()

            item = {"holder": holder, "icon": icon, "name": name_label,
                    "status": status_label, "dir_label": dir_label,
                    "tinted": [name_label, status_label, dir_label],
                    "side": side}
            row_widgets.append(item)
            for widget in (holder, icon, name_label, status_label, dir_label, side):
                bind_row_click(widget, idx)
            try:
                status_label.bind("<Double-Button-1>", lambda _e, i=idx: (selection.select(i),
                                                                          refresh_selection()))
            except Exception:  # noqa: BLE001
                pass

        if rows:
            for idx, row in enumerate(rows):
                build_row(idx, row)
        else:
            tk.Label(inner, text="这台电脑还没有可安装的游戏版本。\n"
                                 "先到「版本」页下载一个版本，再回来选它。",
                     bg=PALETTE["rice"], fg=PALETTE["muted"], justify="left",
                     anchor="w").pack(fill="x", padx=vp.PAD, pady=24)

        def on_state_change(phase: str, message: str = "") -> None:
            if phase == "running":
                state["busy"] = True
                download_btn.configure(state="disabled", text="下载中…")
                status_var.set(f"正在下载：{message or '请稍候'}（按钮已锁定，防重复点击）")
            elif phase == "done":
                state["busy"] = False
                state["done"] = True
                download_btn.configure(state="disabled", text="已安装")
                row = current_row()
                if row is not None:
                    row.installed = True
                    try:
                        idx = selection.index
                        row_widgets[idx]["status"].configure(text=row.subtitle)
                    except Exception:  # noqa: BLE001
                        pass
                status_var.set(f"已安装：{message or '完成'}；可以关闭本窗口。")
            else:  # failed
                state["busy"] = False
                download_btn.configure(state="normal", text="重试下载")
                status_var.set(f"下载失败：{message or '未知原因'}；可点「重试下载」。")

        def do_download() -> None:
            row = current_row()
            if row is None:
                messagebox.showinfo("先选版本", "请先在列表里点一个目标版本，再点下载。", parent=win)
                return
            if state["busy"]:
                return
            # 版本隔离：该版本第一次装资源时自动建它自己的独立实例目录，之后复用。
            try:
                info = install_targets.ensure_version_instance(
                    self.cfg, row.version_id,
                    install_root=row.install_root or self._current_install_root(),
                    loader=row.loader, name=row.title, create=True, make_active=True)
                inst = info["instance"]
                cfg_mod.ensure_instance_structure(self.cfg, inst, version=row.version_id,
                                                  loader=row.loader)
                try:
                    cfg_mod.save_config(self.cfg)
                except Exception:  # noqa: BLE001
                    pass
                target = self._instance_target(inst)
                self.refresh_instances()
                self._sync_game_dir()
                self._refresh_isolation_labels()
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("无法准备版本目录", f"{type(exc).__name__}: {exc}",
                                     parent=win)
                return
            save_name = state.get("save_name") or ""
            ok, reason = install_targets.validate_target(target, key, save_name,
                                                        check_writable=True)
            if not ok:
                messagebox.showwarning("无法下载", reason, parent=win)
                return
            on_state_change("running", vp.install_dir_text(row, key, save_name, limit=120))
            self._install_online_resource(
                key, hit, target=target, save_name=save_name,
                on_conflict=conflict_map.get(conflict_combo.get(), install_targets.CONFLICT_RENAME),
                on_state=on_state_change)

        download_btn.configure(command=do_download)

        # ---- 键盘：↑/↓ 换选中行，Enter 下载，Esc 关闭 ----
        def key_move(delta: int):
            def handler(_event=None):
                if not rows:
                    return "break"
                selection.move(delta)
                refresh_selection(visible_only=True)
                return "break"

            return handler

        win.bind("<Up>", key_move(-1))
        win.bind("<Down>", key_move(1))
        win.bind("<Return>", lambda _e: (do_download(), "break")[1])
        win.bind("<Escape>", lambda _e: (win.destroy(), "break")[1])
        for widget in (inner, canvas, header):
            try:
                widget.bind("<MouseWheel>", _wheel)
                widget.bind("<Button-4>", _wheel)
                widget.bind("<Button-5>", _wheel)
            except Exception:  # noqa: BLE001
                pass

        # 打开即渲染完成：本地清单同步建完，不做异步骨架、不转圈。
        refresh_selection()
        try:
            self._picker_state = {
                "win": win, "rows": rows, "selection": selection,
                "row_widgets": row_widgets, "download_btn": download_btn,
                "status_var": status_var, "key": key, "hit": hit,
                "min_visible_rows": vp.MIN_VISIBLE_ROWS,
            }
        except Exception:  # noqa: BLE001
            pass
        try:
            win.focus_set()
            if rows:
                selection.select(0)
                refresh_selection(visible_only=True)
        except Exception:  # noqa: BLE001
            pass

    def _install_online_resource(self, key: str, hit: dict, target: dict | None = None,
                                 save_name: str = "",
                                 on_conflict: str = install_targets.CONFLICT_RENAME,
                                 on_state=None) -> None:
        """安装在线资源到**显式指定的目标**；没有目标就明确拒绝，绝不静默写默认目录。

        ``on_state(phase, message)``：r7.9 版本列表面板的下载按钮状态回调
        （running / done / failed），异常一律吞掉，接错回调不能影响真实安装。
        """
        def _notify(phase: str, message: str = "") -> None:
            if on_state is None:
                return
            try:
                on_state(phase, message)
            except Exception:  # noqa: BLE001
                pass

        meta = resource_browser.category_meta(key)
        ok, reason = install_targets.validate_target(target, key, save_name)
        if not ok:
            messagebox.showwarning("请选择安装目标", reason)
            self._safe_log(f"在线资源安装被拒绝：{reason}")
            return
        target = target or {}
        game_dir = str(target.get("game_dir") or "")
        install_root = str(target.get("install_root") or "") or self._current_install_root()
        if not game_dir or not os.path.isdir(game_dir):
            messagebox.showwarning("无法安装", f"目标运行目录不可用：{game_dir}")
            return
        game_version = str(target.get("version") or target.get("game_version") or "").strip()
        loader = str(target.get("loader") or "").strip()
        # 资源包/光影包文件本身不按模组加载器过滤；模组、数据包和整合包才传加载器。
        install_loader = loader if key in ("mods", "datapacks", "modpacks") else None
        project_id = str(hit.get("id") or "")
        if not project_id:
            messagebox.showwarning("无法安装", "该资源缺少项目 ID，无法下载。")
            return
        target_dir = install_targets.resolve_dir(target, key, save_name)
        if not target_dir:
            messagebox.showwarning("无法安装", "目标目录为空，请重新选择目标版本。")
            return
        try:
            os.makedirs(target_dir, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("无法创建目录", f"{target_dir}\n{exc}")
            return
        self._log(f"开始安装在线{meta.get('label', key)}：{hit.get('title')} → {target_dir}")
        self._safe_log(f"安装目标：{install_targets.describe_target(target, key, save_name)}")

        if meta.get("install_kind") == "modpack":
            # 整合包：版本/库/资源进安装根，mods/config/saves 进目标实例目录（真隔离）。
            cache_dir = os.path.join(install_root, ".mc_launcher_cache", "modpacks")
            os.makedirs(cache_dir, exist_ok=True)

            def work():
                filename, version_number = modrinth.install_mod(
                    project_id, cache_dir, game_version=game_version or None,
                    loader=install_loader or None)
                mrpack_path = os.path.join(cache_dir, filename)
                installer.install_mrpack(mrpack_path, game_dir, install_root=install_root)
                return filename, version_number

            def done(result, error):
                if error:
                    _notify("failed", f"{type(error).__name__}: {error}")
                    messagebox.showerror("整合包安装失败", f"{type(error).__name__}: {error}")
                    self._log(f"整合包安装失败：{error}")
                    return
                filename, version_number = result
                self._log(f"整合包已安装：{filename}（{version_number}）"
                          f" → 实例 {game_dir}（本体写入 {install_root}）")
                _notify("done", game_dir)
                self.refresh_resources()
                try:
                    self.refresh_version_sources()
                    self.refresh_installed()
                    self._update_home_summary()
                except Exception:  # noqa: BLE001
                    pass
                messagebox.showinfo(
                    "安装完成",
                    f"整合包已安装到实例目录：\n{game_dir}\n\n"
                    f"游戏本体/加载器写入安装根：\n{install_root}")

        else:
            def work():
                return modrinth.install_mod(
                    project_id, target_dir, game_version=game_version or None,
                    loader=install_loader or None)

            def done(result, error):
                if error:
                    _notify("failed", f"{type(error).__name__}: {error}")
                    messagebox.showerror("资源安装失败", f"{type(error).__name__}: {error}")
                    self._log(f"在线资源安装失败：{error}")
                    return
                filename, version_number = result
                plan = install_targets.plan_file_write(target_dir, filename, on_conflict)
                self._log(f"已安装{meta.get('label', key)}：{filename}（{version_number}）"
                          f" → {target_dir}（同名处理：{plan.get('action')}）")
                _notify("done", os.path.join(target_dir, filename))
                self.refresh_resources()
                try:
                    self.refresh_version_sources()
                    self._update_home_summary()
                except Exception:  # noqa: BLE001
                    pass
                messagebox.showinfo(
                    "安装完成",
                    f"已安装到：\n{os.path.join(target_dir, filename)}\n\n"
                    f"目标：{target.get('label') or target.get('name')}\n"
                    f"同名处理：{plan.get('action')}")

        self._run_bg(work, done)

    def _show_resource_category(self, key: str) -> None:
        if key not in self.resource_panels:
            return
        self._hide_download_panel_if_visible()
        self._resource_current = key
        for k, panel in self.resource_panels.items():
            if k == key:
                panel.grid(row=1, column=0, sticky="nsew")
            else:
                panel.grid_remove()
        for k, btn in self.resource_rail_buttons.items():
            btn.configure(style="RailActive.TButton" if k == key else "Rail.TButton")
        if key == "mods":
            self.refresh_local()
            self._maybe_check_mod_updates_on_page()
        else:
            self.refresh_resource_category(key)
        if resource_browser.is_online_category(key) and getattr(self, "current_page", "") == "resources":
            self._ensure_online_resource_browser(key)
        self.root.after_idle(lambda: self._sync_scroll_page_height("resources"))
        self.root.after_idle(lambda: self._force_page_redraw("resources"))
        self.root.after(120, lambda: self._force_page_redraw("resources"))

    def refresh_resources(self) -> None:
        """全量刷新七个资源分类；用于导入/复制后的一致性更新。

        普通切页/切分类优先调用 refresh_resource_category()，避免一次性扫描全部目录。
        """
        game_dir = self._current_game_dir()
        inst = cfg_mod.get_active_instance(self.cfg)
        if hasattr(self, "resource_instance_var"):
            self.resource_instance_var.set(f"当前实例：{inst.get('name', '—')}（{inst.get('id', 'default')}）")
        for key in getattr(self, "_resource_dir_keys", {}):
            self.refresh_resource_category(key, game_dir=game_dir)
        if getattr(self, "_resource_current", "mods") == "mods" and hasattr(self, "local_listbox"):
            self.refresh_local()

    def refresh_resource_category(self, key: str, game_dir: str | None = None) -> None:
        """只扫描并刷新当前资源分类，保持切页/切分类即时响应。"""
        dir_key = getattr(self, "_resource_dir_keys", {}).get(key)
        if not dir_key or key not in self.resource_status_vars:
            return
        if game_dir is None:
            game_dir = self._current_game_dir()
        folder = localfiles.subdir(game_dir, dir_key)
        self.resource_path_vars[key].set(f"目录：{folder}")
        try:
            if key == "saves":
                items = localfiles.list_saves(game_dir)
                lines = [f"{it.get('name', '')}  [地图文件夹]" for it in items]
                status = f"识别到 {len(items)} 个地图文件夹。" if os.path.isdir(folder) else "地图目录尚未创建；打开目录时会自动创建。"
            else:
                items = localfiles.list_files(game_dir, dir_key)
                lines = [
                    f"{it.get('name', '')}  {int(it.get('size', 0) // 1024)} KB  {it.get('mtime', '')}"
                    for it in items
                ]
                status = f"识别到 {len(items)} 个文件；子文件夹可在资源管理器中查看。" if os.path.isdir(folder) else "目录尚未创建；打开目录时会自动创建。"
            self._resource_items[key] = items
            # 重新扫描后回到第 1 页，再由分页渲染器切片填充，避免一次性插入全部条目。
            self._resource_page[key] = 1
            self._render_resource_local_page(key)
        except Exception as exc:  # noqa: BLE001
            status = f"读取目录失败：{exc}"
        self.resource_status_vars[key].set(status)

    def _render_resource_local_page(self, key: str) -> None:
        """本地资源列表客户端分页：按 _resource_page 切片渲染当前页并更新分页条。"""
        listbox = self._resource_list_widgets.get(key)
        if listbox is None:
            return
        items = getattr(self, "_resource_items", {}).get(key, []) or []
        page_size = int(getattr(self, "_resource_page_size", 12) or 12)
        total_pages = max(1, (len(items) + page_size - 1) // page_size)
        page = int(getattr(self, "_resource_page", {}).get(key, 1) or 1)
        if page > total_pages:
            page = total_pages
            self._resource_page[key] = page
        start = (page - 1) * page_size
        page_items = items[start:start + page_size]
        listbox.delete(0, tk.END)
        if key == "saves":
            for it in page_items:
                listbox.insert(tk.END, f"{it.get('name', '')}  [地图文件夹]")
        else:
            for it in page_items:
                listbox.insert(
                    tk.END,
                    f"{it.get('name', '')}  {int(it.get('size', 0) // 1024)} KB  {it.get('mtime', '')}",
                )
        pager = getattr(self, "_resource_pagers", {}).get(key)
        if pager:
            pager["label"].configure(text=f"第 {page} / {total_pages} 页（共 {len(items)} 项）")
            pager["prev"].configure(state="normal" if page > 1 else "disabled")
            pager["next"].configure(state="normal" if page < total_pages else "disabled")

    def _goto_resource_local_page(self, key: str, delta: int) -> None:
        items = getattr(self, "_resource_items", {}).get(key, []) or []
        page_size = int(getattr(self, "_resource_page_size", 12) or 12)
        total_pages = max(1, (len(items) + page_size - 1) // page_size)
        current = int(getattr(self, "_resource_page", {}).get(key, 1) or 1)
        page = current + int(delta)
        if page < 1 or page > total_pages or page == current:
            return
        self._resource_page[key] = page
        self._render_resource_local_page(key)

    def _open_resource_dir(self, key: str) -> None:
        dir_key = getattr(self, "_resource_dir_keys", {}).get(key)
        if not dir_key:
            return
        self.local_type_var.set(dir_key)
        self.local_type_label_var.set(localfiles.MANAGED_LABELS.get(dir_key, dir_key))
        localfiles.open_folder(localfiles.subdir(self._current_game_dir(), dir_key))

    def _copy_resource_files(self, key: str) -> None:
        dir_key = getattr(self, "_resource_dir_keys", {}).get(key)
        if not dir_key:
            return
        files = filedialog.askopenfilenames(title="选择要复制到资源目录的文件")
        if not files:
            return
        game_dir = self._current_game_dir()
        target = localfiles.subdir(game_dir, dir_key)
        os.makedirs(target, exist_ok=True)
        copied = 0
        if key == "saves":
            for src in files:
                try:
                    if src.lower().endswith(".zip"):
                        result = localfiles.import_world_zip(src, target)
                        copied += 1
                        self._log(f"世界 zip 已导入：{result.get('world_name')} -> {result.get('target_dir')}")
                    else:
                        shutil.copy2(src, os.path.join(target, os.path.basename(src)))
                        copied += 1
                except OSError as exc:
                    messagebox.showerror("世界导入失败", f"{os.path.basename(src)}：{exc}")
        elif key == "datapacks":
            saves_dir = localfiles.subdir(game_dir, "saves")
            save_dir = filedialog.askdirectory(
                title="选择目标世界存档（文件夹内须有 level.dat）",
                initialdir=saves_dir if os.path.isdir(saves_dir) else game_dir,
                mustexist=True,
            )
            if not save_dir:
                return
            if not os.path.isfile(os.path.join(save_dir, "level.dat")):
                messagebox.showerror("不是有效世界存档", "数据包必须放入包含 level.dat 的世界文件夹下的 datapacks 目录。")
                return
            target = os.path.join(save_dir, "datapacks")
            os.makedirs(target, exist_ok=True)
            for src in files:
                try:
                    shutil.copy2(src, os.path.join(target, os.path.basename(src)))
                    copied += 1
                except OSError as exc:
                    messagebox.showerror("复制失败", f"{os.path.basename(src)}：{exc}")
        else:
            for src in files:
                try:
                    shutil.copy2(src, os.path.join(target, os.path.basename(src)))
                    copied += 1
                except OSError as exc:
                    messagebox.showerror("复制失败", f"{os.path.basename(src)}：{exc}")
        self.refresh_resources()
        self._log(f"已复制 {copied} 个文件到 {target}")

    def _copy_resource_folder(self, key: str) -> None:
        dir_key = getattr(self, "_resource_dir_keys", {}).get(key)
        if not dir_key:
            return
        src = filedialog.askdirectory(title="选择要复制的文件夹")
        if not src:
            return
        target = localfiles.subdir(self._current_game_dir(), dir_key)
        os.makedirs(target, exist_ok=True)
        dest = os.path.join(target, os.path.basename(src.rstrip("/\\")))
        try:
            shutil.copytree(src, dest, dirs_exist_ok=True)
            self.refresh_resources()
            self._log(f"已复制文件夹到 {dest}")
        except OSError as exc:
            messagebox.showerror("复制文件夹失败", str(exc))

    def _show_resource_local_list(self, key: str) -> None:
        dir_key = getattr(self, "_resource_dir_keys", {}).get(key)
        if not dir_key:
            return
        self.local_type_var.set(dir_key)
        self.local_type_label_var.set(localfiles.MANAGED_LABELS.get(dir_key, dir_key))
        self.refresh_local()
        self._show_resource_category("mods")

    # ---------------- 旧启动器资源迁移向导 ----------------

    def on_open_resource_import(self) -> None:
        source = filedialog.askdirectory(title="选择旧启动器根目录、实例目录或 .minecraft 目录")
        if not source:
            return
        roots = resource_import.discover_resource_roots(source)
        if not roots:
            roots = [{"path": source, "label": os.path.basename(source.rstrip("/\\")), "kind": "root"}]
        self.status_var.set("正在扫描旧启动器资源目录…")

        def work():
            items = resource_import.scan_roots(roots)
            resource_import.mark_duplicates(items, compute_hashes=True)
            return roots, items

        def done(result, error):
            if error:
                messagebox.showerror("资源扫描失败", f"{type(error).__name__}: {error}")
                self.status_var.set("资源扫描失败")
                return
            self._show_resource_import_dialog(result[0], result[1])

        self._run_bg(work, done)

    def _show_resource_import_dialog(self, roots: list[dict], items: list[dict]) -> None:
        win = self._theme_toplevel()
        win.title("旧启动器资源导入")
        win.geometry("1040x720")
        win.transient(self.root)
        win.grab_set()
        state = {
            "roots": roots,
            "items": items,
            "selected": {it.get("path") for it in items},
            "category": "all",
            "conflict": "rename",
            "mode": "copy",
            "dedupe": True,
            "busy": False,
        }
        self._import_dialog_state = state

        top = ttk.Frame(win, padding=12)
        top.pack(fill="x")
        game_dir = self._current_game_dir()
        inst = cfg_mod.get_active_instance(self.cfg)
        ttk.Label(top, text=f"目标实例：{inst.get('name', '—')}（{inst.get('id', 'default')}）", style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(top, text=f"目标目录：{game_dir}", style="CardMuted.TLabel").pack(anchor="w")
        root_text = "；".join(f"{r.get('label')}={r.get('path')}" for r in roots[:4])
        ttk.Label(top, text=f"来源目录：{root_text}", style="CardMuted.TLabel", wraplength=980, justify="left").pack(anchor="w", pady=(2, 0))
        dup_count = sum(1 for it in items if it.get("duplicate_of"))
        ttk.Label(top, text=f"扫描到 {len(items)} 个资源条目；重复文件 {dup_count} 个（默认只导入每组第一个，不删除源文件）。",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(2, 0))

        filter_row = ttk.Frame(win, padding=(12, 0))
        filter_row.pack(fill="x")
        ttk.Label(filter_row, text="分类：").pack(side="left")
        cat_var = tk.StringVar(value="全部")
        cat_combo = ttk.Combobox(filter_row, textvariable=cat_var, state="readonly", width=14,
                                 values=["全部"] + [resource_import.CATEGORY_LABELS[k] for k in resource_import.IMPORTABLE_CATEGORIES])
        cat_combo.pack(side="left", padx=(0, 12))
        ttk.Label(filter_row, text="冲突：").pack(side="left")
        conflict_var = tk.StringVar(value="重命名（推荐）")
        ttk.Combobox(filter_row, textvariable=conflict_var, state="readonly", width=16,
                     values=["重命名（推荐）", "跳过", "覆盖"]).pack(side="left", padx=(0, 12))
        ttk.Label(filter_row, text="方式：").pack(side="left")
        mode_var = tk.StringVar(value="复制（推荐）")
        ttk.Combobox(filter_row, textvariable=mode_var, state="readonly", width=12,
                     values=["复制（推荐）", "移动"]).pack(side="left", padx=(0, 12))
        dedupe_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(filter_row, text="哈希去重提示", variable=dedupe_var).pack(side="left")

        tree_frame = ttk.Frame(win, padding=12)
        tree_frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(tree_frame, columns=("select", "category", "name", "kind", "size", "info", "source"),
                            show="headings", height=16)
        for col, text, width in [("select", "导入", 52), ("category", "分类", 80), ("name", "名称", 220),
                                  ("kind", "类型", 70), ("size", "大小", 90), ("info", "识别信息", 260), ("source", "来源路径", 260)]:
            tree.heading(col, text=text)
            tree.column(col, width=width, stretch=(col in ("info", "source")))
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        def visible_items() -> list[dict]:
            label_to_key = {v: k for k, v in resource_import.CATEGORY_LABELS.items()}
            wanted = None if cat_var.get() == "全部" else label_to_key.get(cat_var.get())
            return [it for it in state["items"] if wanted is None or it.get("category") == wanted]

        def repopulate() -> None:
            tree.delete(*tree.get_children())
            for it in visible_items():
                selected = it.get("path") in state["selected"]
                info = it.get("info", "")
                if it.get("duplicate_of"):
                    info += f"；重复组 {it.get('duplicate_group_size', 2)} 个"
                tree.insert("", tk.END, iid=it.get("path"), values=(
                    "✓" if selected else "", it.get("category_label", ""), it.get("name", ""),
                    it.get("kind", ""), it.get("size_text", ""), info, it.get("path", "")))

        def toggle_row(event) -> None:
            row_id = tree.identify_row(event.y)
            if not row_id:
                return
            if row_id in state["selected"]:
                state["selected"].remove(row_id)
            else:
                state["selected"].add(row_id)
            repopulate()

        tree.bind("<Button-1>", toggle_row)
        cat_combo.bind("<<ComboboxSelected>>", lambda _e: repopulate())
        repopulate()

        btn_row = ttk.Frame(win, padding=(12, 0, 12, 8))
        btn_row.pack(fill="x")
        report_text = tk.Text(win, height=8, wrap="word", font=FONT_MONO)
        report_text.pack(fill="x", padx=12, pady=(0, 12))

        def set_busy(busy: bool) -> None:
            state["busy"] = busy
            import_btn.configure(state="disabled" if busy else "normal")

        def do_import() -> None:
            if state["busy"]:
                return
            selected = [it for it in visible_items() if it.get("path") in state["selected"]]
            if not selected:
                messagebox.showwarning("没有选择资源", "请先勾选要导入的资源条目。", parent=win)
                return
            if dedupe_var.get():
                selected = resource_import.unique_import_items(selected)
            conflict = {"重命名（推荐）": "rename", "跳过": "skip", "覆盖": "overwrite"}.get(conflict_var.get(), "rename")
            mode = "move" if mode_var.get() == "移动" else "copy"
            set_busy(True)
            report_text.delete("1.0", tk.END)
            report_text.insert(tk.END, f"正在导入 {len(selected)} 项到 {game_dir} …\n")

            def work():
                return resource_import.import_items(selected, game_dir, mode=mode, conflict=conflict)

            def done(report, error):
                set_busy(False)
                if error:
                    report_text.insert(tk.END, f"导入失败：{type(error).__name__}: {error}\n")
                    messagebox.showerror("导入失败", str(error), parent=win)
                    return
                text = resource_import.report_text(report)
                report_text.delete("1.0", tk.END)
                report_text.insert(tk.END, text)
                self.refresh_resources()
                self._log(f"资源导入完成：成功 {len(report.get('imported', []))}，跳过 {len(report.get('skipped', []))}，失败 {len(report.get('failed', []))}")
                messagebox.showinfo("导入完成", text, parent=win)

            self._run_bg(work, done)

        import_btn = ttk.Button(btn_row, text="导入所选资源", style="Accent.TButton", command=do_import)
        import_btn.pack(side="left")
        ttk.Button(btn_row, text="全选当前分类", command=lambda: (state["selected"].update(it.get("path") for it in visible_items()), repopulate())).pack(side="left", padx=8)
        ttk.Button(btn_row, text="清空选择", command=lambda: (state["selected"].clear(), repopulate())).pack(side="left")
        ttk.Button(btn_row, text="关闭", command=win.destroy).pack(side="right")

    # ---------------- 模组面板（资源页二级分类） ----------------

    def _build_mods_page(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(1, weight=1)

        search = self._section(parent, "在线搜索 Modrinth（公开 API，无需密钥；未在 Windows 实测）")
        search.columnconfigure(2, minsize=96)
        self.mod_query_var = tk.StringVar()
        self.mod_type_var = tk.StringVar(value="mod")
        self.mod_mc_var = tk.StringVar()
        self.mod_loader_var = tk.StringVar(value="")
        self._row(search, "关键词：", ttk.Entry(search, textvariable=self.mod_query_var, width=28), 0, 0)
        self._row(search, "类型：", ttk.Combobox(search, textvariable=self.mod_type_var,
                                                 values=["mod", "resourcepack", "datapack", "shader"],
                                                 state="readonly", width=14), 1, 0)
        self._row(search, "MC 版本：", ttk.Entry(search, textvariable=self.mod_mc_var, width=14), 2, 0)
        self._row(search, "加载器：", ttk.Combobox(search, textvariable=self.mod_loader_var,
                                                   values=["", "fabric", "forge", "quilt", "neoforge"],
                                                   state="readonly", width=12), 3, 0)
        ttk.Button(search, text="搜索", style="Accent.TButton", command=self.on_mod_search).grid(
            row=0, column=2, rowspan=4, sticky="ew", padx=4, pady=4)
        self.mod_tree = ttk.Treeview(search, columns=("name", "type", "desc"), show="headings", height=5)
        self.mod_tree.heading("name", text="名称")
        self.mod_tree.heading("type", text="类型")
        self.mod_tree.heading("desc", text="简介")
        self.mod_tree.column("name", width=200, stretch=False)
        self.mod_tree.column("type", width=90, stretch=False)
        self.mod_tree.column("desc", width=420, stretch=True)
        self.mod_tree.grid(row=4, column=0, columnspan=3, sticky="ew", padx=4, pady=4)
        self.mod_install_btn = ttk.Button(search, text="安装选中项到当前实例", style="Accent.TButton",
                                          command=self.on_mod_install)
        self.mod_install_btn.grid(row=5, column=0, columnspan=3, sticky="ew", padx=4, pady=4)
        self.mod_status_var = tk.StringVar(value="输入关键词后点搜索")
        ttk.Label(search, textvariable=self.mod_status_var, foreground=PALETTE["warn"],
                  wraplength=760, justify="left").grid(
            row=6, column=0, columnspan=3, sticky="w", padx=4, pady=(0, 4))

        update_box = self._section(parent, "模组更新检查（按当前实例 MC 版本/加载器过滤；默认只检查，不自动替换）")
        update_box.columnconfigure(0, weight=1)
        update_box.columnconfigure(1, weight=1)
        update_box.columnconfigure(2, weight=1)
        self.auto_mod_update_var = tk.BooleanVar(value=False)
        self.auto_mod_update_mode_var = tk.StringVar(value="check_only")
        self.mod_check_on_open_var = tk.BooleanVar(value=True)
        self.mod_backup_before_update_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(update_box, text="启用模组自动更新（默认关闭；开启后自动下载替换，仍先备份）",
                        variable=self.auto_mod_update_var, command=self._save_mod_update_settings).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=4, pady=2)
        ttk.Combobox(update_box, textvariable=self.auto_mod_update_mode_var, state="readonly", width=18,
                     values=["check_only", "auto_download"]).grid(row=0, column=2, sticky="e", padx=4, pady=2)
        ttk.Checkbutton(update_box, text="进入模组页自动检查", variable=self.mod_check_on_open_var,
                        command=self._save_mod_update_settings).grid(row=1, column=0, sticky="w", padx=4, pady=2)
        ttk.Checkbutton(update_box, text="更新前备份旧 jar", variable=self.mod_backup_before_update_var,
                        command=self._save_mod_update_settings).grid(row=1, column=1, sticky="w", padx=4, pady=2)
        self.mod_check_btn = ttk.Button(update_box, text="立即检查更新", style="Accent.TButton",
                                        command=lambda: self.on_check_mod_updates(manual=True))
        self.mod_check_btn.grid(row=1, column=2, sticky="ew", padx=4, pady=2)
        self.mod_update_btn = ttk.Button(update_box, text="更新选中模组", style="Small.TButton",
                                        command=self.on_update_selected_mods)
        self.mod_update_btn.grid(row=2, column=0, sticky="ew", padx=4, pady=2)
        ttk.Button(update_box, text="刷新本地列表", style="Small.TButton", command=self.refresh_local).grid(
            row=2, column=1, sticky="ew", padx=4, pady=2)
        self.mod_update_status_var = tk.StringVar(value="尚未检查；无法识别来源的模组会标记为“无法自动更新”。")
        ttk.Label(update_box, textvariable=self.mod_update_status_var, style="CardMuted.TLabel",
                  wraplength=760, justify="left").grid(row=2, column=2, sticky="w", padx=4, pady=2)
        self.mod_update_tree = ttk.Treeview(
            update_box, columns=("name", "current", "latest", "status", "detail"),
            show="headings", height=7)
        for col, text, width in [
            ("name", "模组", 180), ("current", "当前版本", 110), ("latest", "最新兼容", 110),
            ("status", "状态", 110), ("detail", "说明", 360),
        ]:
            self.mod_update_tree.heading(col, text=text)
            self.mod_update_tree.column(col, width=width, stretch=(col == "detail"))
        self.mod_update_tree.grid(row=3, column=0, columnspan=3, sticky="ew", padx=4, pady=4)
        self.mod_update_items: list[dict] = []
        self.mod_update_busy = False
        self.mod_update_report: dict | None = None
        self._load_mod_update_settings()

        local = self._section(parent, "本地文件管理（模组 / 整合包 / 数据包 / 资源包 / 光影包 / 地图 / 皮肤）")
        local.columnconfigure(0, weight=1)
        local.columnconfigure(1, weight=1)
        local.columnconfigure(2, minsize=110, weight=1)
        local.columnconfigure(3, minsize=120, weight=1)
        # 内部仍用英文目录键 local_type_var；下拉显示中文分类，选择时映射回键
        self.local_type_var = tk.StringVar(value="mods")
        self.local_type_label_var = tk.StringVar(value=localfiles.MANAGED_LABELS["mods"])
        local_labels = [localfiles.MANAGED_LABELS[k] for k in localfiles.MANAGED_DIRS]
        local_combo = ttk.Combobox(local, textvariable=self.local_type_label_var,
                                   values=local_labels, state="readonly", width=26)

        def _on_local_type(_event=None) -> None:
            label = self.local_type_label_var.get()
            for key, lab in localfiles.MANAGED_LABELS.items():
                if lab == label:
                    self.local_type_var.set(key)
                    break
            self.refresh_local()

        local_combo.bind("<<ComboboxSelected>>", _on_local_type)
        self._row(local, "目录类型：", local_combo, 0, 0)
        ttk.Button(local, text="刷新", style="Small.TButton", command=self.refresh_local).grid(
            row=0, column=2, sticky="ew", padx=4, pady=3)
        self.local_listbox = tk.Listbox(local, height=4, bg="#FFFFFF", fg=PALETTE["text"],
                                         selectbackground=PALETTE["bamboo"], selectforeground="#ffffff",
                                         activestyle="none", relief="flat", borderwidth=1,
                                         highlightthickness=1, highlightbackground=PALETTE["line"], font=FONT_UI)
        self.local_listbox.grid(row=1, column=0, columnspan=3, sticky="ew", padx=4, pady=3)
        ttk.Button(local, text="删除所选文件", style="DangerGhost.TButton", command=self.on_local_delete).grid(row=2, column=0, sticky="ew", padx=4, pady=4)
        ttk.Button(local, text="打开目录", style="Small.TButton", command=self.on_local_open).grid(row=2, column=1, sticky="ew", padx=4, pady=4)
        ttk.Button(local, text="选择文件导入", style="Small.TButton", command=self.on_local_add).grid(row=2, column=2, sticky="ew", padx=4, pady=4)
        ttk.Button(local, text="选择文件夹导入", style="Small.TButton", command=self.on_local_import_folder).grid(row=2, column=3, sticky="ew", padx=4, pady=4)
        self.mod_drop_zone = tk.Label(
            local,
            text="也可以直接把 jar / zip / 模组文件夹拖到这里；点击可选择文件",
            bg="#F5F6F7", fg=PALETTE["bamboo_d"], relief="solid", borderwidth=1,
            padx=10, pady=8, font=FONT_SUB, cursor="hand2",
        )
        self.mod_drop_zone.grid(row=3, column=0, columnspan=4, sticky="ew", padx=4, pady=(6, 2))
        self.mod_drop_zone.bind(
            "<Button-1>",
            lambda _e: (self.local_type_var.set("mods"), self.on_local_add()),
        )
        self._enable_drop_zone(
            self.mod_drop_zone,
            kind="mods",
            enabled_text="已启用拖拽：也可以直接把 jar / zip / 模组文件夹拖到这里（点击也可选择文件）",
            fallback_text="拖拽不可用：未安装 tkinterdnd2；可点上方“选择文件导入 / 选择文件夹导入”兜底",
        )
        ttk.Label(
            local,
            text="当前可用：分类查看 / 删除 / 打开目录 / 复制本地文件 / 拖拽导入模组；资源页另有通用旧启动器目录导入。模组更新请使用上方更新检查区。",
            style="CardMuted.TLabel", wraplength=760, justify="left",
        ).grid(row=4, column=0, columnspan=4, sticky="w", padx=4, pady=(2, 4))

    # ---------------- 实例页 ----------------

    def _build_version_select_panel(self, parent: ttk.Frame) -> None:
        """版本选择页：左侧本地文件夹/来源，右侧只列已下载版本、加载器实例、整合包和存档。"""
        panel = ttk.Frame(parent, style="CardBox.TFrame", padding=12)
        panel.pack(fill="x", padx=12, pady=(12, 6))

        top = ttk.Frame(panel, style="Card.TFrame")
        top.pack(fill="x")
        ttk.Button(top, text="← 返回首页", style="Small.TButton",
                   command=lambda: self._show_page("home")).pack(side="left")
        ttk.Label(top, text="版本选择", style="CardTitle.TLabel", font=FONT_TITLE).pack(side="left", padx=10)
        ttk.Label(top, text="只显示本机已下载 / 已安装内容；新游戏版本请到「游戏版本下载」",
                  style="CardMuted.TLabel").pack(side="left", padx=10)

        body = ttk.Frame(panel, style="Card.TFrame")
        body.pack(fill="x", pady=(10, 0))
        body.columnconfigure(0, minsize=270, weight=0)
        body.columnconfigure(1, weight=1)

        left = ttk.Frame(body, style="Card.TFrame")
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 10))
        ttk.Label(left, text="文件夹列表", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 6))
        source_wrap = ttk.Frame(left, style="Card.TFrame")
        source_wrap.pack(fill="x")
        self.version_source_listbox = tk.Listbox(
            source_wrap, height=11, bg="#FFFFFF", fg=PALETTE["text"],
            selectbackground=PALETTE["bamboo"], selectforeground="#ffffff",
            activestyle="none", relief="flat", borderwidth=1,
            highlightthickness=1, highlightbackground=PALETTE["line"], font=FONT_UI,
        )
        source_sb = ttk.Scrollbar(source_wrap, orient="vertical", command=self.version_source_listbox.yview)
        self.version_source_listbox.configure(yscrollcommand=source_sb.set)
        source_sb.pack(side="right", fill="y")
        self.version_source_listbox.pack(side="left", fill="both", expand=True)
        self.version_source_listbox.bind("<<ListboxSelect>>", lambda _e: self._on_version_source_select())

        self.version_source_path_var = tk.StringVar(value="")
        ttk.Label(left, textvariable=self.version_source_path_var, style="CardMuted.TLabel",
                  wraplength=245, justify="left").pack(anchor="w", pady=(5, 4))

        ttk.Button(left, text="＋ 添加已有文件夹", style="Accent.TButton",
                   command=self._add_version_folder).pack(fill="x", pady=(8, 4))
        ttk.Button(left, text="⬇ 导入整合包 / 实例", style="Small.TButton",
                   command=self.on_import_modpack).pack(fill="x")

        right = ttk.Frame(body, style="Card.TFrame")
        right.grid(row=0, column=1, sticky="nsew")
        header = ttk.Frame(right, style="Card.TFrame")
        header.pack(fill="x", pady=(0, 6))
        self.version_select_title_var = tk.StringVar(value="已下载版本 / 实例 (0)")
        ttk.Label(header, textvariable=self.version_select_title_var,
                  style="CardTitle.TLabel").pack(side="left")
        header_actions = ttk.Frame(header, style="Card.TFrame")
        header_actions.pack(side="right")
        ttk.Button(header_actions, text="刷新", style="Small.TButton",
                   command=self.refresh_version_select_list).pack(side="right")
        ttk.Button(header_actions, text="删除所选", style="DangerGhost.TButton",
                   command=self._delete_selected_version_select_item).pack(side="right", padx=(0, 6))
        ttk.Button(header_actions, text="选中条目设置", style="Small.TButton",
                   command=self._open_version_settings_for_selected).pack(side="right", padx=(0, 6))

        self.version_select_status_var = tk.StringVar(
            value="点击任意条目选中；双击条目或点「选择并回到首页」用于启动。")
        # r7.7：实例列表改为可点击卡片行（类型图标 + 游戏版本 + 加载器 + 整合包/实例名称 +
        # 行内「设置」「删除」）。Treeview 无法在行内放按钮，因此改用 Canvas + inner Frame。
        list_wrap = ttk.Frame(right, style="Card.TFrame")
        list_wrap.pack(fill="both", expand=True)
        self.version_select_canvas = tk.Canvas(
            list_wrap, bg=PALETTE["card"], highlightthickness=0, bd=0, height=330)
        list_sb = ttk.Scrollbar(list_wrap, orient="vertical", command=self.version_select_canvas.yview)
        self.version_select_canvas.configure(yscrollcommand=list_sb.set)
        list_sb.pack(side="right", fill="y")
        self.version_select_canvas.pack(side="left", fill="both", expand=True)
        self.version_select_inner = ttk.Frame(self.version_select_canvas, style="Card.TFrame")
        self.version_select_window = self.version_select_canvas.create_window(
            (0, 0), window=self.version_select_inner, anchor="nw")
        self.version_select_inner.bind("<Configure>", self._on_version_select_inner_configure)
        self.version_select_canvas.bind("<Configure>", self._on_version_select_canvas_configure)
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.version_select_canvas.bind(seq, self._on_version_select_wheel)
        # 兼容旧代码/旧测试：Treeview 不再创建，但保留属性位；新逻辑优先使用卡片行选中索引。
        self.version_select_tree = None
        self.version_select_row_widgets: list[dict] = []
        self.version_select_selected_index: int | None = None
        ttk.Label(right, textvariable=self.version_select_status_var, style="CardMuted.TLabel",
                  wraplength=760, justify="left").pack(anchor="w", pady=(6, 0))

        actions = ttk.Frame(right, style="Card.TFrame")
        actions.pack(fill="x", pady=(8, 0))
        ttk.Button(actions, text="选择并回到首页", style="Accent.TButton",
                   command=self._apply_version_select_selection).pack(side="left")
        # r7.6：版本设置入口迁移到首页启动卡；本页只保留选择回首页和前往下载，避免重复入口。
        ttk.Button(actions, text="前往游戏版本下载", style="Small.TButton",
                   command=lambda: self._show_page("versions")).pack(side="right")

        self.version_source_items: list[dict] = []
        self.version_select_items: list[dict] = []
        self.version_select_display_rows: list[dict] = []
        self._version_select_row_icons: dict[str, tk.PhotoImage] = {}
        self.version_select_source_path = ""

    def refresh_version_sources(self, select_path: str | None = None) -> None:
        if not hasattr(self, "version_source_listbox"):
            return
        sources = local_versions.scan_sources(self.cfg)
        self.version_source_items = sources
        self.version_source_listbox.delete(0, tk.END)
        active_path = os.path.abspath(self._current_game_dir())
        preferred_path = os.path.abspath(select_path) if select_path else active_path
        selected_idx = 0
        for idx, source in enumerate(sources):
            self.version_source_listbox.insert(tk.END, source["label"])
            if os.path.abspath(source["path"]) == preferred_path:
                selected_idx = idx
        if sources:
            self.version_source_listbox.selection_set(selected_idx)
            self.version_source_listbox.activate(selected_idx)
            self.version_select_source_path = sources[selected_idx]["path"]
            selected_source = sources[selected_idx]
            status_suffix = "" if selected_source.get("exists", True) else "（目录不存在）"
            self.version_source_path_var.set(selected_source["path"] + status_suffix)
        else:
            self.version_source_path_var.set("")
        self.refresh_version_select_list()

    def _on_version_source_select(self) -> None:
        sel = self.version_source_listbox.curselection()
        if not sel or not self.version_source_items:
            return
        source = self.version_source_items[sel[0]]
        self.version_select_source_path = source["path"]
        status_suffix = "" if source.get("exists", True) else "（目录不存在）"
        self.version_source_path_var.set(source["path"] + status_suffix)
        self.refresh_version_select_list()

    def refresh_version_select_list(self) -> None:
        if not hasattr(self, "version_select_inner"):
            return
        path = self.version_select_source_path or self._current_game_dir()
        entries = local_versions.scan_folder(path)
        self.version_select_items = entries
        rows = self._build_version_select_display_rows(entries)
        self.version_select_display_rows = rows
        self._render_version_select_rows(rows)
        merged_count = len(entries) - len(rows)
        title = f"已下载版本 / 实例 ({len(rows)})"
        if merged_count > 0:
            title += f" · 已合并 {merged_count} 个同组合本地项"
        self.version_select_title_var.set(title)

    # ---------------- r7.7 实例列表：卡片行渲染 / 选中 / 行内按钮 ----------------

    def _on_version_select_inner_configure(self, _event=None) -> None:
        canvas = getattr(self, "version_select_canvas", None)
        if canvas is None:
            return
        try:
            canvas.configure(scrollregion=canvas.bbox("all"))
        except Exception:  # noqa: BLE001 - 布局阶段异常不应打断列表刷新
            pass

    def _on_version_select_canvas_configure(self, event) -> None:
        # r7.8：尺寸未变（拖动窗口）直接返回，避免重复 itemconfigure 引起列表重绘。
        if not self._configure_size_changed("version_select:canvas", event):
            return
        window = getattr(self, "version_select_window", None)
        if window is None:
            return
        try:
            self.version_select_canvas.itemconfigure(window, width=max(1, int(event.width)))
        except Exception:  # noqa: BLE001
            pass

    def _on_version_select_wheel(self, event) -> str:
        """列表内滚轮滚动列表本身，不冒泡到整页滚动。"""
        delta = 0
        num = getattr(event, "num", None)
        if num == 4:
            delta = 1
        elif num == 5:
            delta = -1
        else:
            try:
                delta = int(-1 * (float(getattr(event, "delta", 0) or 0) / 120))
            except Exception:  # noqa: BLE001
                delta = 0
        if delta:
            try:
                self.version_select_canvas.yview_scroll(delta, "units")
            except Exception:  # noqa: BLE001
                pass
        return "break"

    def _render_version_select_rows(self, rows: list[dict]) -> None:
        """按聚合行重建卡片列表；不改动 versions/ 目录与版本 JSON。"""
        inner = getattr(self, "version_select_inner", None)
        if inner is None:
            return
        for child in list(inner.winfo_children()):
            try:
                child.destroy()
            except Exception:  # noqa: BLE001
                pass
        self.version_select_row_widgets = []
        if not rows:
            self.version_select_selected_index = None
            self._version_select_empty_label = ttk.Label(
                inner,
                text="未发现已下载版本 / 实例。\n可点击左侧「＋ 添加已有文件夹」或「⬇ 导入整合包 / 实例」，"
                     "也可前往「游戏版本下载」安装新版本。",
                style="CardMuted.TLabel", wraplength=700, justify="left")
            self._version_select_empty_label.pack(anchor="w", padx=12, pady=16)
            if hasattr(self, "version_select_status_var"):
                self.version_select_status_var.set("当前列表为空。")
            self._on_version_select_inner_configure()
            return
        for row_idx, row in enumerate(rows):
            self.version_select_row_widgets.append(self._build_version_select_row(row_idx, row))
        idx_sel = getattr(self, "version_select_selected_index", None)
        if idx_sel is not None and not (0 <= idx_sel < len(rows)):
            self.version_select_selected_index = None
            idx_sel = None
        if idx_sel is not None:
            self._apply_version_select_row_style(idx_sel, True)
            self._update_version_select_status()
        elif hasattr(self, "version_select_status_var"):
            self.version_select_status_var.set(
                f"共 {len(rows)} 条；点击条目选中，双击条目直接回到首页启动。")
        self._on_version_select_inner_configure()

    def _version_select_row_meta_text(self, row: dict) -> str:
        """第二行：游戏版本 · 加载器（含版本） · 类型，供用户直接辨认。"""
        kind = str(row.get("kind") or "")
        parts: list[str] = []
        game_version = str(row.get("game_version") or "").strip()
        if game_version:
            parts.append(f"游戏版本 {game_version}")
        loader_key = loader_icons.normalize_loader_id(row.get("loader") or "vanilla")
        if kind == "version":
            loader_version = str(row.get("loader_version") or "").strip()
            if loader_key == "vanilla":
                parts.append("原版（无加载器）")
            else:
                label = LOADER_LABELS.get(loader_key, loader_icons.icon_spec(loader_key)["label"])
                parts.append(f"{label}" + (f" {loader_version}" if loader_version else ""))
            parts.append("已安装版本")
        else:
            parts.append(str(row.get("type_label") or ""))
            if loader_key != "vanilla" and kind in ("instance", "modpack"):
                label = LOADER_LABELS.get(loader_key, loader_icons.icon_spec(loader_key)["label"])
                loader_version = str(row.get("loader_version") or "").strip()
                parts.append(f"{label}" + (f" {loader_version}" if loader_version else ""))
            parts.append("本地实例")
        return " · ".join([p for p in parts if p])

    def _version_select_row_detail_text(self, row: dict) -> str:
        """第三行：底层内部 ID / 目录，说明 UI 合并后仍指向真实目录。"""
        primary = row.get("primary") or {}
        items = row.get("items") or []
        path = str(primary.get("path") or "")
        internal = str(primary.get("name") or "")
        detail = f"内部 ID：{internal}｜目录：{path}" if internal else f"目录：{path}"
        if len(items) > 1:
            detail += f"｜同一组合另有 {len(items) - 1} 个本地目录（合并显示，未删除）"
        return detail

    def _build_version_select_row(self, row_idx: int, row: dict) -> dict:
        active = row_idx == getattr(self, "version_select_selected_index", None)
        bg = PALETTE["pale"] if active else PALETTE["card"]
        border = PALETTE["bamboo"] if active else PALETTE["line"]
        frame = tk.Frame(getattr(self, "version_select_inner"),
                         bg=bg, highlightthickness=1, highlightbackground=border,
                         cursor="hand2")
        frame.pack(fill="x", pady=3, padx=2)
        frame.columnconfigure(1, weight=1)

        icon_holder = tk.Frame(frame, bg=bg, width=44, height=44, cursor="hand2")
        icon_holder.grid(row=0, column=0, rowspan=3, padx=(10, 10), pady=8, sticky="n")
        icon_holder.grid_propagate(False)
        photo = self._version_select_row_image(row)
        if photo is not None:
            # 注意：带 image 的 Label，width/height 单位是像素；无图时是字符数，不能复用同一组值，
            # 否则图标缺失时行会被撑成 36 个字符宽。
            icon_label = tk.Label(icon_holder, bg=bg, image=photo,
                                  width=36, height=36, cursor="hand2")
        else:
            icon_label = tk.Label(icon_holder, bg=bg, text=str(row.get("type_label") or "?")[:2],
                                  fg=PALETTE["text"], font=FONT_SUB, width=3, height=2,
                                  cursor="hand2")
        icon_label.pack(expand=True)

        title = str(row.get("title") or "")
        name_label = tk.Label(frame, text=title, bg=bg, fg=PALETTE["text"], font=FONT_TITLE,
                              anchor="w", justify="left", cursor="hand2")
        name_label.grid(row=0, column=1, sticky="ew", pady=(8, 0))
        meta_label = tk.Label(frame, text=self._version_select_row_meta_text(row), bg=bg,
                              fg=PALETTE["text"], font=FONT_UI, anchor="w", justify="left",
                              cursor="hand2")
        meta_label.grid(row=1, column=1, sticky="ew")
        detail_label = tk.Label(frame, text=self._version_select_row_detail_text(row), bg=bg,
                               fg="#6D6D6D", font=FONT_SUB, anchor="w", justify="left",
                               cursor="hand2", wraplength=560)
        detail_label.grid(row=2, column=1, sticky="ew", pady=(0, 8))

        btn_col = tk.Frame(frame, bg=bg)
        btn_col.grid(row=0, column=2, rowspan=3, padx=(8, 10), pady=8, sticky="e")
        settings_btn = ttk.Button(btn_col, text="设置", style="Small.TButton", width=6,
                                  command=lambda i=row_idx: self._open_version_settings_for_row(i))
        settings_btn.pack(side="left", padx=(0, 6))
        delete_btn = ttk.Button(btn_col, text="删除", style="DangerGhost.TButton", width=6,
                                command=lambda i=row_idx: self._delete_version_select_row(i))
        delete_btn.pack(side="left")

        click_widgets = (frame, icon_holder, icon_label, name_label, meta_label, detail_label)
        for widget in click_widgets:
            widget.bind("<Button-1>", lambda _e, i=row_idx: self._select_version_select_row(i))
            widget.bind("<Double-Button-1>", lambda _e, i=row_idx: self._apply_version_select_row(i))
            widget.bind("<Button-3>", lambda e, i=row_idx: self._show_version_select_context_menu(e, i))
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                widget.bind(seq, self._on_version_select_wheel)
        return {
            "frame": frame,
            "bg_widgets": [frame, icon_holder, btn_col],
            "labels": [icon_label, name_label, meta_label, detail_label],
            "settings": settings_btn,
            "delete": delete_btn,
        }

    def _apply_version_select_row_style(self, row_idx: int | None, active: bool) -> None:
        widgets = getattr(self, "version_select_row_widgets", []) or []
        if row_idx is None or not (0 <= row_idx < len(widgets)):
            return
        entry = widgets[row_idx]
        bg = PALETTE["pale"] if active else PALETTE["card"]
        border = PALETTE["bamboo"] if active else PALETTE["line"]
        try:
            entry["frame"].configure(bg=bg, highlightbackground=border)
            for widget in entry.get("bg_widgets", []):
                widget.configure(bg=bg)
            for widget in entry.get("labels", []):
                widget.configure(bg=bg)
        except Exception:  # noqa: BLE001 - 样式刷新失败不影响功能
            pass

    def _version_select_row_id(self, row_idx: int) -> str:
        """卡片行对应的稳定 iid（兼容旧 Treeview 路径与旧测试）。"""
        return f"row-{row_idx}"

    def _select_version_select_row(self, row_idx: int, see: bool = True) -> dict | None:
        """选中指定卡片行：更新高亮、状态文案，并同步旧 Treeview（若存在）。"""
        rows = getattr(self, "version_select_display_rows", []) or []
        if not isinstance(row_idx, int) or not (0 <= row_idx < len(rows)):
            return None
        prev = getattr(self, "version_select_selected_index", None)
        if isinstance(prev, int) and prev != row_idx:
            self._apply_version_select_row_style(prev, False)
        self.version_select_selected_index = row_idx
        self._apply_version_select_row_style(row_idx, True)
        tree = getattr(self, "version_select_tree", None)
        if tree is not None:
            try:
                row_iid = self._version_select_row_id(row_idx)
                tree.selection_set(row_iid)
                tree.activate(row_iid)
                if see:
                    tree.see(row_iid)
            except Exception:  # noqa: BLE001 - 旧 Treeview 仅为兼容层
                pass
        self._update_version_select_status()
        return rows[row_idx]

    def _update_version_select_status(self) -> None:
        idx = getattr(self, "version_select_selected_index", None)
        rows = getattr(self, "version_select_display_rows", []) or []
        if not isinstance(idx, int) or not (0 <= idx < len(rows)):
            return
        row = rows[idx]
        extra = "；同组合已合并，底层目录保留" if len(row.get("items") or []) > 1 else ""
        if hasattr(self, "version_select_status_var"):
            self.version_select_status_var.set(
                f"已选中：{row.get('title')}（{row.get('type_label')}）{extra}；"
                "双击条目或点「选择并回到首页」启动。")

    def _apply_version_select_row(self, row_idx: int) -> None:
        if self._select_version_select_row(row_idx) is None:
            return
        self._apply_version_select_selection()

    def _open_version_settings_for_row(self, row_idx: int) -> None:
        """行内「设置」：只打开该条目自己的版本设置/详情。"""
        row = self._select_version_select_row(row_idx)
        if not row:
            messagebox.showinfo("版本设置", "该条目已不存在，请点「刷新」重新扫描本地目录。")
            return
        item = row.get("primary")
        if not item:
            messagebox.showinfo("版本设置", "该条目缺少底层目录信息，请刷新列表后重试。")
            return
        self._open_version_settings_dialog(item)

    def _version_row_type_label(self, kind: str, loader: str = "") -> str:
        if kind == "version":
            key = loader_icons.normalize_loader_id(loader)
            return {
                "vanilla": "原版", "fabric": "Fabric", "forge": "Forge",
                "neoforge": "NeoForge", "quilt": "Quilt",
            }.get(key, "版本")
        return {
            "instance": "实例", "modpack": "整合包", "save": "存档",
        }.get(kind, kind)

    def _version_select_group_key(self, item: dict) -> tuple:
        """版本选择页聚合键：同游戏版本 + 加载器 + 加载器版本合并；原版独立。

        注意：不要与版本下载页的静态 ``_version_group_key(version)`` 同名，
        否则后定义的实例方法会覆盖下载页分组键，导致下载页分组条取不到数据。
        """
        if item.get("kind") != "version":
            return (
                "single", item.get("kind"),
                os.path.abspath(str(item.get("path") or "")),
                str(item.get("instance_id") or ""),
            )
        loader = loader_icons.normalize_loader_id(item.get("loader") or item.get("icon") or "vanilla")
        game_version = str(item.get("game_version") or "").strip()
        if not game_version:
            name = str(item.get("name") or item.get("title") or "")
            match = re.search(r"(\d+(?:\.\d+)+)", name)
            game_version = match.group(1) if match else name
        loader_version = str(item.get("loader_version") or "").strip()
        if loader == "vanilla":
            loader_version = ""
        return ("version", game_version, loader, loader_version)

    def _build_version_select_display_rows(self, entries: list[dict]) -> list[dict]:
        """把底层扫描条目聚合为 Treeview 显示行；不删除、不修改任何版本目录/JSON。"""
        groups: dict[tuple, list[dict]] = {}
        order: list[tuple] = []
        for item in entries or []:
            key = self._version_select_group_key(item)
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(item)

        rows: list[dict] = []
        for key in order:
            items = groups[key]
            primary = items[0]
            kind = str(primary.get("kind") or "version")
            loader = str(primary.get("loader") or primary.get("icon") or "vanilla")
            type_label = self._version_row_type_label(kind, loader)
            title = str(primary.get("title") or primary.get("name") or "")
            subtitle = str(primary.get("subtitle") or "")
            if kind == "version":
                loader_key = loader_icons.normalize_loader_id(loader)
                game_version = str(primary.get("game_version") or "").strip()
                if not game_version:
                    match = re.search(r"(\d+(?:\.\d+)+)", str(primary.get("name") or ""))
                    game_version = match.group(1) if match else ""
                if loader_key == "vanilla":
                    title = str(primary.get("title") or primary.get("name") or game_version or "原版版本")
                else:
                    loader_label = LOADER_LABELS.get(loader_key, loader_icons.icon_spec(loader_key)["label"])
                    loader_version = str(primary.get("loader_version") or "").strip()
                    title = f"{game_version} · {loader_label}" + (f" {loader_version}" if loader_version else "")
                    if not game_version:
                        title = str(primary.get("title") or primary.get("name") or title)
                internal_name = str(primary.get("name") or "")
                if internal_name and internal_name != title:
                    subtitle = (subtitle + "；" if subtitle else "") + f"内部 ID：{internal_name}"
            elif kind in ("instance", "modpack", "save"):
                title = str(
                    primary.get("title")
                    or primary.get("name")
                    or os.path.basename(str(primary.get("path") or "").rstrip("/\\"))
                    or type_label
                )
            # r7.7：显示名优先用导入整合包的原始中文名称；用户在该实例设置里改过显示名时以用户为准。
            custom_name = self._version_select_custom_name(primary)
            if custom_name and custom_name != title:
                subtitle = (f"{title}；" if title else "") + subtitle
                title = custom_name
            if len(items) > 1:
                subtitle = (subtitle + "；" if subtitle else "") + f"UI 已合并 {len(items)} 个同组合本地条目，底层目录保留"
            rows.append({
                "kind": kind,
                "type_label": type_label,
                "title": title,
                "subtitle": subtitle,
                "loader": loader,
                "loader_version": str(primary.get("loader_version") or ""),
                "game_version": str(primary.get("game_version") or ""),
                "internal_name": str(primary.get("name") or ""),
                "image_key": f"{kind}:{loader}:{title}",
                "items": items,
                "primary": primary,
            })
        return rows

    def _version_select_custom_name(self, item: dict) -> str:
        """读取该条目在「版本设置」里保存的显示名；只读 UI 层配置，不需要弹窗。"""
        try:
            profiles = self.cfg.get("version_profiles") or {}
        except Exception:  # noqa: BLE001
            return ""
        if not isinstance(profiles, dict):
            return ""
        for key in self._version_profile_keys(item):
            profile = profiles.get(key)
            if isinstance(profile, dict):
                name = str(profile.get("display_name") or "").strip()
                if name:
                    return name
        return ""

    def _make_type_badge_photo(self, row: dict, size: int = 18):
        """无远程/本机图标时的本地彩色首字母占位；不冒充官方素材。"""
        kind = row.get("kind")
        loader = loader_icons.normalize_loader_id(row.get("loader") or "vanilla")
        colors = {
            "vanilla": "#6D6D6D", "fabric": "#315A7A", "forge": "#6B3A12",
            "neoforge": "#174A73", "quilt": "#432A86",
            "instance": "#4A5568", "modpack": "#2F855A", "save": "#6D6D6D",
        }
        bg = colors.get(loader if kind == "version" else kind, "#4A5568")
        initial = str(row.get("type_label") or "?")[:1]
        try:
            from PIL import Image, ImageDraw, ImageFont, ImageTk
            img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=4, fill=bg)
            try:
                font = ImageFont.truetype("DejaVuSans-Bold.ttf", max(9, int(size * 0.62)))
            except Exception:
                font = ImageFont.load_default()
            draw.text((size / 2, size / 2), initial, fill="#FFFFFF", font=font, anchor="mm")
            return ImageTk.PhotoImage(img)
        except Exception:
            try:
                photo = tk.PhotoImage(width=size, height=size)
                photo.put(bg, to=(0, 0, size, size))
                return photo
            except Exception:
                return None

    def _version_select_row_image(self, row: dict, size: int = 36):
        """行首类型图标；统一 36px（沿用 r7.5 的安全尺寸，避免被裁切/拉伸）。"""
        cache = getattr(self, "_version_select_row_icons", None)
        if cache is None:
            cache = {}
            self._version_select_row_icons = cache
        size = max(16, int(size or 36))
        cache_key = f"{size}:{row.get('image_key') or (str(row.get('kind')) + ':' + str(row.get('title')))}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        photo = None
        try:
            loader = str(row.get("loader") or "vanilla")
            loader_key = loader_icons.normalize_loader_id(loader)
            if row.get("kind") == "version" or loader_key != "vanilla":
                game_dir = self._current_game_dir() if loader_key == "vanilla" else ""
                photo = loader_icons.loader_icon_photo(loader, size, game_dir)
        except Exception:  # noqa: BLE001 - 缺图时回退本地徽章，不影响列表
            photo = None
        if photo is None:
            photo = self._make_type_badge_photo(row, size)
        if photo is not None:
            cache[cache_key] = photo
        return photo

    def _selected_version_select_row(self) -> dict | None:
        """返回当前选中的卡片行；未选中时回退旧 Treeview 选择（仅兼容旧调用/旧测试）。"""
        rows = getattr(self, "version_select_display_rows", []) or []
        idx = getattr(self, "version_select_selected_index", None)
        if isinstance(idx, int) and 0 <= idx < len(rows):
            return rows[idx]
        tree = getattr(self, "version_select_tree", None)
        if tree is None:
            return None
        sel = tree.selection()
        if not sel or sel[0] == "empty":
            return None
        iid = str(sel[0])
        rows = getattr(self, "version_select_display_rows", []) or []
        idx: int | None = None
        if iid.startswith("row-"):
            try:
                idx = int(iid.split("-", 1)[1])
            except ValueError:
                idx = None
        else:
            try:
                idx = int(iid)
            except ValueError:
                idx = None
        if idx is not None and 0 <= idx < len(rows):
            return rows[idx]
        items = getattr(self, "version_select_items", []) or []
        if idx is not None and 0 <= idx < len(items):
            item = items[idx]
            return {"kind": item.get("kind"), "items": [item], "primary": item}
        return None

    def _selected_version_select_item(self) -> dict | None:
        row = self._selected_version_select_row()
        if row:
            return row.get("primary")
        return None

    def _show_version_select_context_menu(self, event, row_idx: int | None = None) -> None:
        """右键菜单：卡片行右键先选中该行；旧 Treeview 注入时仍按坐标识别行。"""
        if row_idx is not None:
            self._select_version_select_row(row_idx)
        else:
            tree = getattr(self, "version_select_tree", None)
            if tree is not None:
                try:
                    row_id = tree.identify_row(getattr(event, "y", 0))
                except Exception:  # noqa: BLE001
                    row_id = ""
                if row_id:
                    tree.selection_set(row_id)
                    tree.activate(row_id)
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="选择并回到首页", command=self._apply_version_select_selection)
        menu.add_command(label="设置 / 详情", command=self._open_version_settings_for_selected)
        menu.add_separator()
        menu.add_command(label="删除所选", command=self._delete_selected_version_select_item)
        menu.tk_popup(event.x_root, event.y_root)

    def _delete_selected_version_select_item(self) -> None:
        """顶部「删除所选」：与行内「删除」走同一条确认 + 删除目录链路。"""
        idx = getattr(self, "version_select_selected_index", None)
        rows = getattr(self, "version_select_display_rows", []) or []
        if isinstance(idx, int) and 0 <= idx < len(rows):
            self._delete_version_select_row(idx)
            return
        row = self._selected_version_select_row()
        if not row:
            messagebox.showinfo("删除", "请先点击选中一个已下载版本、实例或整合包。")
            return
        item = row.get("primary")
        if not item:
            messagebox.showinfo("删除", "该条目缺少底层目录信息，请刷新列表后重试。")
            return
        self._delete_version_select_item(item)

    def _delete_version_select_row(self, row_idx: int) -> bool:
        """行内「删除」：先确认（明确提示删除实例及其目录内容），再删除目录并刷新列表。"""
        rows = getattr(self, "version_select_display_rows", []) or []
        if not isinstance(row_idx, int) or not (0 <= row_idx < len(rows)):
            messagebox.showinfo("删除", "该条目已不存在，请点「刷新」重新扫描本地目录。")
            return False
        row = rows[row_idx]
        if len(rows) <= 1:
            messagebox.showwarning(
                "无法删除",
                "至少保留一个可用实例 / 版本，不能删除列表中的最后一条。\n"
                "如需替换，请先「＋ 添加已有文件夹」或「⬇ 导入整合包 / 实例」，再删除当前条目。",
            )
            return False
        self._select_version_select_row(row_idx)
        items = [item for item in (row.get("items") or [row.get("primary")]) if item]
        if not items:
            messagebox.showinfo("删除", "该条目缺少底层目录信息，请刷新列表后重试。")
            return False
        mode = self._confirm_version_delete(row, items[0])
        if mode is None:
            return False
        failed = 0
        for item in items:
            if not self._delete_version_select_item(item, confirm=False, mode=mode):
                failed += 1
        if failed:
            messagebox.showwarning("删除未完全完成", f"{failed} 个目录删除失败，请查看日志或手动处理后刷新列表。")
            return False
        return True

    def _confirm_version_delete(self, row: dict, item: dict) -> str | None:
        """返回 'delete' / 'backup' / None（取消）。

        - 版本行：三选一（永久删除目录 / 移动到 backup 备份 / 取消），避免误删真实游戏文件；
        - 实例 / 整合包行：二选一，弹窗明确写明会删除该实例及其目录内容。
        """
        kind = str(row.get("kind") or item.get("kind") or "")
        name = str(row.get("title") or item.get("title") or item.get("name") or "")
        path = os.path.abspath(str(item.get("path") or ""))
        if kind == "version":
            answer = messagebox.askyesnocancel(
                "删除版本 / 实例",
                f"将从列表移除「{name}」并处理其版本目录：\n{path}\n\n"
                "【是】永久删除该版本目录（不可恢复）\n"
                "【否】移动到 backup 备份目录（可恢复）\n"
                "【取消】不做任何改动",
            )
            if answer is None:
                return None
            return "delete" if answer else "backup"
        answer = messagebox.askyesno(
            "删除实例",
            f"将删除该实例及其目录内容（版本、模组、存档、配置一并删除）：\n{name}\n{path}\n\n"
            "此操作不可恢复，是否继续？",
        )
        return "delete" if answer else None

    def _version_delete_blocked_reason(self, path: str) -> str:
        """删除前的安全护栏：不允许删除启动器工程目录、用户数据目录或其上级。"""
        abs_path = os.path.abspath(path or "")
        if not abs_path:
            return "条目缺少目录信息，无法删除。"
        guarded = [cfg_mod.project_root(), cfg_mod.user_data_root()]
        try:
            guarded.append(cfg_mod.data_dir(False))
        except Exception:  # noqa: BLE001
            pass
        for root in guarded:
            if not root:
                continue
            abs_root = os.path.abspath(str(root))
            try:
                common = os.path.commonpath([abs_root, abs_path])
            except ValueError:
                continue
            if common:
                common = os.path.abspath(common)
                if common == abs_path:
                    return f"该目录是启动器的关键目录（{abs_root}），禁止删除。"
        return ""

    def _delete_version_select_item(self, item: dict, close_window=None, confirm: bool = True,
                                   mode: str | None = None) -> bool:
        """删除单个条目：确认 → 删除目录（版本可按 mode 备份）→ 清理实例记录 → 刷新列表选中态。

        ``mode``：None 表示自行弹确认框；'delete' 永久删除目录；'backup' 版本目录移动到 backup。
        """
        if not item:
            return False
        kind = str(item.get("kind") or "")
        path = os.path.abspath(str(item.get("path") or ""))
        source_path = os.path.abspath(str(item.get("source_path") or os.path.dirname(path)))
        name = str(item.get("name") or item.get("title") or os.path.basename(path))
        blocked = self._version_delete_blocked_reason(path)
        if blocked:
            messagebox.showwarning("无法删除", blocked)
            return False
        if mode is None and confirm:
            mode = self._confirm_version_delete(item, item)
            if mode is None:
                return False
        mode = mode or "delete"
        if kind == "version" and mode == "backup":
            if not os.path.isdir(path):
                messagebox.showerror("删除版本", f"版本目录不存在：{path}")
                return False
            try:
                backup_dir = os.path.join(
                    source_path, "backup",
                    f"version_delete_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                )
                os.makedirs(backup_dir, exist_ok=True)
                dest = os.path.join(backup_dir, os.path.basename(path))
                if os.path.exists(dest):
                    dest = os.path.join(
                        backup_dir,
                        f"{os.path.basename(path)}_{datetime.now().strftime('%H%M%S%f')}",
                    )
                shutil.move(path, dest)
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("删除失败", f"无法移动版本目录：{type(exc).__name__}: {exc}")
                return False
            self._safe_log(f"版本目录已移动到备份：{dest}")
        elif os.path.isdir(path):
            try:
                # allowed_root 用父目录：条目目录本身可能等于来源目录，删它属于用户明确确认的行为。
                localfiles.delete_path(path, os.path.dirname(path) or path)
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("删除失败", f"无法删除目录：{type(exc).__name__}: {exc}")
                return False
            self._safe_log(f"已删除目录：{path}")
        elif kind != "version":
            # 目录已不存在时继续清理实例记录，避免残留死条目。
            self._safe_log(f"目录不存在，仅清理记录：{path}")

        record_removed = self._remove_version_select_record(item, path)
        if close_window is not None:
            try:
                close_window.destroy()
            except Exception:  # noqa: BLE001
                pass
        self._after_version_select_delete(
            deleted_path=path,
            deleted_name=str(item.get("name") or ""),
            record_removed=record_removed,
        )
        return True

    def _remove_version_select_record(self, item: dict, path: str) -> bool:
        """删除条目对应的实例记录；只剩一个实例时给出明确提示，不静默失败。"""
        instances = list(self.cfg.get("instances") or [])
        inst_id = str(item.get("instance_id") or "")
        matched = None
        for inst in instances:
            if inst_id and str(inst.get("id")) == inst_id:
                matched = inst
                break
            if not inst_id and path and os.path.abspath(str(inst.get("game_directory") or "")) == path:
                matched = inst
                break
        if matched is None:
            return False
        if len(instances) <= 1:
            messagebox.showwarning(
                "实例记录保留提示",
                "该条目是启动器中最后一个实例记录，已保留记录以免启动器无实例可用。\n"
                "如需彻底移除，请先添加或导入另一个实例。",
            )
            return False
        try:
            inst_mod.delete_instance(self.cfg, str(matched.get("id")), delete_files=False)
            cfg_mod.save_config(self.cfg)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("清理实例记录失败", f"{type(exc).__name__}: {exc}")
            return False
        return True

    def _after_version_select_delete(self, deleted_path: str = "", deleted_name: str = "",
                                     record_removed: bool = False) -> None:
        """删除后统一刷新：列表、来源、实例下拉、已安装版本，并修正当前选中态。"""
        self.version_select_selected_index = None
        for step in ("refresh_instances", "refresh_installed", "refresh_local"):
            fn = getattr(self, step, None)
            if callable(fn):
                try:
                    fn()
                except Exception:  # noqa: BLE001 - 刷新失败不能吞掉已完成的删除
                    pass
        try:
            self.refresh_version_sources()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.refresh_version_select_list()
        except Exception:  # noqa: BLE001
            pass
        try:
            self._render_version_cards(self.versions or [])
        except Exception:  # noqa: BLE001
            pass
        current_id = ""
        try:
            current_id = str(self._selected_version_id() or "")
        except Exception:  # noqa: BLE001
            current_id = ""
        if deleted_name and current_id and current_id == deleted_name:
            if hasattr(self, "version_var"):
                self.version_var.set("")
            if hasattr(self, "version_combo"):
                try:
                    self.version_combo.current(-1)
                except Exception:  # noqa: BLE001
                    pass
            self._sync_game_dir()
        try:
            self._update_home_summary()
        except Exception:  # noqa: BLE001
            pass
        rows = getattr(self, "version_select_display_rows", []) or []
        if rows:
            self._select_version_select_row(0, see=True)


    def _apply_version_select_selection(self) -> None:
        item = self._selected_version_select_item()
        if not item:
            messagebox.showinfo("版本选择", "请先选择一个已下载版本、实例或整合包。")
            return
        if item["kind"] in ("instance", "modpack"):
            if item.get("instance_id"):
                inst_mod.set_active(self.cfg, item["instance_id"])
            else:
                # 扫描文件夹可能已登记为实例；按 game_directory 复用，避免重复创建记录。
                inst = self._ensure_instance_for_folder(item["path"], item.get("title") or "")
                item["instance_id"] = inst.get("id", "")
            cfg_mod.save_config(self.cfg)
            self.refresh_instances()
            self._sync_game_dir()
            self.refresh_installed()
            self.refresh_local()
        elif item["kind"] == "version":
            self.version_var.set(item["name"])
            if hasattr(self, "version_combo"):
                values = list(self.version_combo["values"])
                label = f"{item['name']}（{item.get('game_version') or '本地'}）"
                if label not in values:
                    self.version_combo["values"] = values + [label]
                # 本地版本可能不在远程 version_ids 中；清除隐藏兼容下拉的旧索引，
                # 让 _selected_version_id() 回退到 version_var，避免选中错误远程版本。
                try:
                    self.version_combo.current(-1)
                except Exception:  # noqa: BLE001
                    pass
            self._sync_game_dir()
            self._update_home_summary()
        elif item["kind"] == "save":
            localfiles.open_folder(item["path"])
            return
        self._update_top_status()
        self._show_page("home")

    def _add_version_folder(self) -> None:
        path = filedialog.askdirectory(title="选择已有旧实例、整合包或本地游戏文件夹（不会自动合并）")
        if not path:
            return
        warnings = disk_utils.detect_other_launcher_dir(path)
        if warnings:
            proceed = messagebox.askyesno(
                "确认导入其他启动器目录？",
                "检测到该目录可能属于官方或其他启动器：\n- "
                + "\n- ".join(warnings)
                + "\n\n本启动器只会把它作为“本地旧实例/旧目录”单独显示，不会合并、删除或迁移文件。\n"
                "是否继续导入？",
            )
            if not proceed:
                return
        name = os.path.basename(os.path.normpath(path)) or "已有文件夹"
        inst = inst_mod.create_instance(self.cfg, name, game_directory=path)
        cfg_mod.save_config(self.cfg)
        self.refresh_instances()
        self.refresh_version_sources()
        self._log(f"已添加本地旧文件夹作为实例：{path}（实例 ID：{inst.get('id')}）")

    def _open_version_settings_for_selected(self) -> None:
        item = self._selected_version_select_item()
        if not item:
            messagebox.showinfo("版本设置", "请先选择一个已下载版本、实例或整合包。")
            return
        self._open_version_settings_dialog(item)

    def _find_current_version_select_index(self) -> int | None:
        """在版本选择页聚合显示行中匹配首页当前选中的版本/实例。

        只做 UI 层匹配，不修改版本目录、配置或启动状态；匹配顺序为内部版本名、
        实例/整合包目录或实例 ID，避免打开空选择或错误版本详情。
        """
        rows = getattr(self, "version_select_display_rows", []) or []
        if not rows and hasattr(self, "version_select_items"):
            rows = self._build_version_select_display_rows(self.version_select_items)
            # 回填聚合结果，后续行选中（卡片高亮 / 旧 Treeview 兼容）才能定位到同一行。
            self.version_select_display_rows = rows
        if not rows:
            return None
        current_vid = str(self._selected_version_id() or "").strip()
        current_dir = os.path.abspath(self._current_game_dir() or "")
        current_instance_id = str(self._selected_instance_id() or "").strip()

        for idx, row in enumerate(rows):
            for item in row.get("items", []) or [row.get("primary")]:
                if item.get("kind") != "version" or not current_vid:
                    continue
                item_name = str(item.get("name") or "")
                item_title = str(item.get("title") or "")
                item_path = os.path.abspath(str(item.get("path") or ""))
                if (item_name == current_vid or item_title == current_vid
                        or os.path.basename(item_path) == current_vid):
                    return idx

        for idx, row in enumerate(rows):
            for item in row.get("items", []) or [row.get("primary")]:
                if item.get("kind") not in ("instance", "modpack"):
                    continue
                item_path = os.path.abspath(str(item.get("path") or ""))
                if current_dir and item_path == current_dir:
                    return idx
                if current_instance_id and item.get("instance_id") == current_instance_id:
                    return idx
        return None

    def _home_version_settings_item(self) -> dict | None:
        """首页「版本设置」要打开的条目。

        r7.9 根因修复：r7.8 及更早的实现只会去「版本选择页的聚合行」里找当前版本，
        而首页启动时那张列表可能**还没渲染过**（``version_select_display_rows`` 为空、
        ``version_select_items`` 未生成），于是 ``_find_current_version_select_index()``
        恒返回 None，入口变成「点了只弹一句提示 / 跳到空列表」——用户看到的就是
        「只有按键没内容」。现在改成三级兜底，保证只要有当前版本就一定拿到条目：

        1. 已下载列表里能匹配到 → 直接用那一行（与行内【设置】完全相同的数据）；
        2. 匹配不到但有活动实例 → 用活动实例现场构造一行（kind=instance）；
        3. 再不行但有当前选中版本 + 版本目录 → 用那个版本目录构造一行（kind=version）。
        """
        # ① 已下载列表能定位就用它（最准，且与行内【设置】同一份数据）
        try:
            rows = getattr(self, "version_select_display_rows", None)
            if rows is None:
                items = getattr(self, "version_select_items", None)
                if items is None:
                    try:
                        self.refresh_version_sources()
                    except Exception:  # noqa: BLE001
                        pass
                    items = getattr(self, "version_select_items", [])
                rows = self._build_version_select_display_rows(items or [])
                self.version_select_display_rows = rows
            idx = self._find_current_version_select_index()
            if idx is not None and 0 <= idx < len(rows):
                row = rows[idx]
                if row:
                    self._safe_log(f"首页版本设置：命中已下载列表第 {idx + 1} 行"
                                   f"（共 {len(rows)} 条）")
                    return row
        except Exception as exc:  # noqa: BLE001 - 匹配失败继续走兜底
            self._safe_log(f"首页版本设置：匹配已下载列表失败，改用当前实例兜底：{exc}")

        # ② 活动实例兜底：不依赖任何列表渲染
        inst = None
        try:
            inst = cfg_mod.get_active_instance(self.cfg) or None
        except Exception:  # noqa: BLE001
            inst = None
        if inst:
            run_dir = ""
            try:
                run_dir = cfg_mod.instance_game_dir(self.cfg, inst)
            except Exception:  # noqa: BLE001
                run_dir = str(inst.get("game_directory") or "")
            versions = []
            try:
                versions = install_targets.instance_versions(inst)
            except Exception:  # noqa: BLE001
                versions = []
            # r7.9：自动生成的「默认实例」在还没装过任何版本时是空壳，
            # 这种情况下不能拿它去开面板——否则又变回「点了打开一个空设置」。
            has_content = bool(versions) or bool(
                str(inst.get("game_directory") or "").strip())
            if not has_content:
                self._safe_log("首页版本设置：当前实例还没有绑定任何版本，视为未选择版本")
                inst = None
        if inst:
            primary = {
                "kind": "instance",
                "name": str(inst.get("name") or inst.get("id") or ""),
                "title": str(inst.get("name") or inst.get("id") or "当前实例"),
                "path": run_dir or str(inst.get("game_directory") or ""),
                "game_directory": run_dir,
                "instance_id": str(inst.get("id") or ""),
                "loader": str(inst.get("loader") or "vanilla"),
                "game_version": str((versions or [""])[0] or ""),
                "subtitle": f"当前实例 · 本启动器独立目录：{run_dir}",
            }
            self._safe_log("首页版本设置：已下载列表未命中，使用当前活动实例构造设置条目")
            return {
                "kind": "instance",
                "type_label": self._version_row_type_label("instance", primary["loader"]),
                "title": primary["title"],
                "subtitle": primary["subtitle"],
                "loader": primary["loader"],
                "loader_version": "",
                "game_version": primary["game_version"],
                "internal_name": primary["name"],
                "image_key": f"instance:{primary['loader']}:{primary['title']}",
                "items": [primary],
                "primary": primary,
            }

        # ③ 选中版本兜底：用 versions/<id> 目录构造
        vid = ""
        try:
            vid = str(self._selected_version_id() or "").strip()
        except Exception:  # noqa: BLE001
            vid = ""
        root = ""
        try:
            root = self._current_install_root()
        except Exception:  # noqa: BLE001
            root = ""
        if vid and root:
            vdir = os.path.join(root, "versions", vid)
            primary = {
                "kind": "version",
                "name": vid,
                "title": vid,
                "path": vdir,
                "source_path": vdir,
                "loader": "vanilla",
                "game_version": vid,
                "subtitle": f"当前选中版本 · {vdir}",
            }
            self._safe_log(f"首页版本设置：没有活动实例，用选中版本 {vid} 构造设置条目")
            return {
                "kind": "version",
                "type_label": self._version_row_type_label("version", "vanilla"),
                "title": vid,
                "subtitle": primary["subtitle"],
                "loader": "vanilla",
                "loader_version": "",
                "game_version": vid,
                "internal_name": vid,
                "image_key": f"version:vanilla:{vid}",
                "items": [primary],
                "primary": primary,
            }
        return None

    def _open_home_version_settings(self) -> None:
        """首页启动卡「版本设置」：打开**当前版本**的设置面板（与行内【设置】同一个构造函数）。

        r7.9：不再要求「版本选择页必须已经渲染过」，也不再出现「点了没内容」——
        拿不到条目时明确提示「先选择一个版本」并引导去版本选择页，绝不弹空窗口。
        """
        try:
            item = self._home_version_settings_item()
            if not item:
                messagebox.showinfo(
                    "版本设置",
                    "还没有选中任何版本。请先在「版本选择（已下载）」里选一个版本，再打开版本设置。",
                )
                self._show_page("instances")
                return
            self._open_version_settings_dialog(item)
        except Exception as exc:  # noqa: BLE001 - 首页入口不能因详情弹窗异常拖垮主窗口
            messagebox.showerror(
                "版本设置",
                f"打开版本设置失败：{type(exc).__name__}: {exc}",
            )

    def _ensure_instance_for_folder(self, path: str, name: str = "") -> dict:
        """把扫描到的本地文件夹复用/登记为当前实例，避免版本选择只改下拉框而不切游戏目录。"""
        abs_path = os.path.abspath(path)
        for inst in self.cfg.get("instances", []) or []:
            if os.path.abspath(inst.get("game_directory") or "") == abs_path:
                inst_mod.set_active(self.cfg, inst["id"])
                return inst
        inst = inst_mod.create_instance(
            self.cfg,
            name or os.path.basename(abs_path.rstrip("/\\")) or "本地文件夹",
            game_directory=abs_path,
        )
        inst_mod.set_active(self.cfg, str(inst.get("id") or ""))
        return inst

    def _version_profile_keys(self, item: dict) -> list[str]:
        """该条目自己的配置键候选（顺序即优先级）。

        r7.7 要求「设置只对当前实例生效」：实例用 ``instance:<id>``，版本用版本目录绝对路径，
        最后才回退旧版 r7.6 的「游戏目录」键，保证老配置仍能读到但不互相覆盖。
        """
        keys: list[str] = []
        kind = str(item.get("kind") or "")
        path = os.path.abspath(str(item.get("path") or "")) if item.get("path") else ""
        inst_id = str(item.get("instance_id") or "").strip()
        if kind in ("instance", "modpack") and inst_id:
            keys.append(f"instance:{inst_id}")
        if path:
            keys.append(path)
        if kind == "version":
            name = str(item.get("name") or "").strip()
            if name:
                keys.append(f"version:{name}")
        legacy = str(item.get("source_path") or "").strip()
        if legacy:
            legacy_abs = os.path.abspath(legacy)
            if legacy_abs not in keys:
                keys.append(legacy_abs)
        return keys

    def _launch_profile_for(self, game_dir: str, version: str) -> tuple[str, dict]:
        """启动时解析当前实例 / 版本的独立配置（内存、JVM、Java、中文化）。

        匹配顺序：``instance:<活动实例 id>`` → 版本目录绝对路径 → ``version:<版本 id>`` → 游戏目录（旧版键）。
        找不到时返回空配置，启动行为与 r7.6 完全一致。
        """
        profiles = self.cfg.get("version_profiles") or {}
        if not isinstance(profiles, dict) or not profiles:
            return "", {}
        candidates: list[str] = []
        try:
            inst = cfg_mod.get_active_instance(self.cfg) or {}
        except Exception:  # noqa: BLE001
            inst = {}
        if inst.get("id"):
            candidates.append(f"instance:{inst['id']}")
        if game_dir and version:
            candidates.append(os.path.abspath(os.path.join(game_dir, "versions", version)))
        if version:
            candidates.append(f"version:{version}")
        if game_dir:
            candidates.append(os.path.abspath(game_dir))
        for key in candidates:
            found = profiles.get(key)
            if isinstance(found, dict) and found:
                return key, found
        return "", {}

    def _open_version_settings_dialog(self, item: dict) -> None:
        """已下载版本/实例详情设置：只保存本地配置和打开真实目录，不伪装未实现能力。"""
        # r8.1：入口先过 launch_profile 归一化 —— 首页传进来的条目来自实例列表，
        # 字段是 game_dir/id/name，没有 path；旧写法直接 item["path"] 就弹 KeyError: 'path'。
        try:
            from . import launch_profile as _lp

            item, _warns = _lp.normalize_version_item(item)
        except Exception as exc:  # noqa: BLE001 - 归一化失败也不能崩界面
            messagebox.showinfo("版本设置", f"这个版本的信息读不出来：{type(exc).__name__}: {exc}")
            return
        raw_path = str(item.get("source_path") or item.get("path") or "").strip()
        if not raw_path:
            messagebox.showinfo(
                "版本设置",
                "这个条目没有可用的路径（实例还没绑定游戏目录）。\n"
                "先在设置页选好游戏目录，或在版本列表里选一个已下载的版本再点【版本设置】。",
            )
            return
        source_path = os.path.abspath(raw_path)
        profile_keys = self._version_profile_keys(item) or [source_path]
        own_key = profile_keys[0]
        profiles = self.cfg.setdefault("version_profiles", {})
        profile_key = own_key
        profile: dict = {}
        for key in profile_keys:
            found = profiles.get(key)
            if isinstance(found, dict) and found:
                profile_key = key
                profile = dict(found)
                break

        win = self._theme_toplevel()
        win.title(f"版本设置 - {item.get('title', '')}")
        win.transient(self.root)
        win.grab_set()
        win.geometry("920x640")
        win.minsize(820, 560)

        nav = ttk.Frame(win, style="Card.TFrame")
        nav.pack(side="left", fill="y", padx=10, pady=10)
        right = ttk.Frame(win, style="Page.TFrame")
        right.pack(side="left", fill="both", expand=True, padx=(0, 12), pady=10)
        pages: dict[str, ttk.Frame] = {}

        def show_tab(name: str) -> None:
            for page in pages.values():
                page.pack_forget()
            pages[name].pack(fill="both", expand=True)

        for tab_name, tab_label in [("overview", "概览"), ("settings", "设置"),
                                    ("mods", "Mod 管理"), ("export", "导出")]:
            ttk.Button(nav, text=tab_label, style="Small.TButton",
                        command=lambda n=tab_name: show_tab(n)).pack(fill="x", pady=4)
            pages[tab_name] = ttk.Frame(right, style="Card.TFrame", padding=14)

        # ---------------- 概览 ----------------
        ov = pages["overview"]
        header = ttk.Frame(ov, style="Card.TFrame")
        header.pack(fill="x", pady=(0, 10))
        icon = tk.Canvas(header, width=58, height=58, bg=PALETTE["card"], highlightthickness=0)
        icon.pack(side="left", padx=(0, 12))
        self._draw_loader_icon(icon, item.get("loader") or item.get("icon") or "grass", 58)
        info = ttk.Frame(header, style="Card.TFrame")
        info.pack(side="left", fill="x", expand=True)
        ttk.Label(info, text=item.get("title", ""), style="CardTitle.TLabel", font=FONT_TITLE).pack(anchor="w")
        subtitle = item.get("subtitle", "")
        ttk.Label(info, text=subtitle, style="CardMuted.TLabel", wraplength=650, justify="left").pack(anchor="w")

        # r7.9：版本没装完整时给出可见说明——面板永远有内容，不会「打开是空白」。
        not_installed_reason = ""
        try:
            _p = item.get("primary") or item
            _vid = str(_p.get("name") or item.get("internal_name") or "").strip()
            _root = str(_p.get("source_path") or "").strip()
            if _vid and _root and not os.path.isfile(
                    os.path.join(_root, "versions", _vid, f"{_vid}.json")):
                not_installed_reason = (
                    f"该版本（{_vid}）还没安装完整：缺少 versions/{_vid}/{_vid}.json，"
                    f"部分设置不可用；可先下载安装该版本。")
        except Exception:  # noqa: BLE001
            not_installed_reason = ""
        if not_installed_reason:
            ttk.Label(ov, text=not_installed_reason, style="CardMuted.TLabel",
                      wraplength=650, justify="left").pack(anchor="w", pady=(0, 8))

        # r7.9：版本信息卡（沿用本启动器卡片语言：Card 圆角底 + 同款按钮，不做表格版式）
        info_card = ttk.Frame(ov, style="CardBox.TFrame", padding=12)
        info_card.pack(fill="x", pady=(0, 10))
        info_card.columnconfigure(1, weight=1)
        _p0 = item.get("primary") or item
        _vid = str(item.get("internal_name") or _p0.get("name") or "").strip()
        _gver = str(item.get("game_version") or _vid).strip()
        _loader_key = loader_icons.normalize_loader_id(item.get("loader") or "vanilla")
        _loader_text = ("原版（无加载器）" if _loader_key == "vanilla"
                        else LOADER_LABELS.get(_loader_key,
                                               loader_icons.icon_spec(_loader_key)["label"]))
        _lv = str(item.get("loader_version") or "").strip()
        if _lv:
            _loader_text = f"{_loader_text} {_lv}"
        ttk.Label(info_card, text="版本信息", style="CardTitle.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self._version_settings_fields = {
            "version_name": str(item.get("title") or _vid),
            "version_id": _gver or _vid,
            "loader": _loader_text,
            "game_dir": source_path,
            "installed": not bool(not_installed_reason),
        }
        for _i, (_label, _value) in enumerate((
                ("版本名", self._version_settings_fields["version_name"]),
                ("版本号", self._version_settings_fields["version_id"]),
                ("加载器", self._version_settings_fields["loader"]))):
            ttk.Label(info_card, text=f"{_label}：", style="CardMuted.TLabel").grid(
                row=1 + _i, column=0, sticky="w", padx=(0, 6), pady=2)
            ttk.Label(info_card, text=_value, style="Card.TLabel", font=FONT_BOLD).grid(
                row=1 + _i, column=1, columnspan=2, sticky="w", pady=2)
        _dir_row = 4
        ttk.Label(info_card, text="游戏目录：", style="CardMuted.TLabel").grid(
            row=_dir_row, column=0, sticky="w", padx=(0, 6), pady=(6, 2))
        _dir_var = tk.StringVar(value=source_path)
        _dir_entry = ttk.Entry(info_card, textvariable=_dir_var, state="readonly")
        _dir_entry.grid(row=_dir_row, column=1, sticky="ew", pady=(6, 2))
        _dir_btn_row = ttk.Frame(info_card, style="Card.TFrame")
        _dir_btn_row.grid(row=_dir_row, column=2, sticky="e", padx=(8, 0), pady=(6, 2))

        def _open_game_dir() -> None:
            path = _dir_var.get()
            if os.path.isdir(path):
                localfiles.open_folder(path)
            else:
                messagebox.showwarning("目录不存在", path, parent=win)

        def _copy_game_dir() -> None:
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(_dir_var.get())
                messagebox.showinfo("已复制", "游戏目录已复制到剪贴板。", parent=win)
            except Exception as exc:  # noqa: BLE001
                messagebox.showwarning("复制失败", str(exc), parent=win)

        ttk.Button(_dir_btn_row, text="打开目录", style="Small.TButton",
                   command=_open_game_dir).pack(side="left")
        ttk.Button(_dir_btn_row, text="复制", style="FootSmall.TButton",
                   command=_copy_game_dir).pack(side="left", padx=(6, 0))

        personal = self._section(ov, "外观")
        personal.pack(fill="x", pady=(0, 10))
        ttk.Label(
            personal,
            text=f"配置作用域：本条目独立（{own_key}）；保存后只影响这个实例 / 版本，不改动其他条目。",
            style="CardMuted.TLabel", wraplength=760, justify="left",
        ).grid(row=3, column=0, columnspan=4, sticky="w", padx=4, pady=(2, 4))
        display_var = tk.StringVar(value=str(profile.get("display_name") or item.get("title", "")))
        desc_var = tk.StringVar(value=str(profile.get("description") or ""))
        icon_var = tk.StringVar(value=str(profile.get("icon") or "自动"))
        category_var = tk.StringVar(value=str(profile.get("category") or "自动"))
        favorite_var = tk.BooleanVar(value=bool(profile.get("favorite", False)))
        ttk.Label(personal, text="显示名称：").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(personal, textvariable=display_var, width=34).grid(row=0, column=1, sticky="ew", padx=4, pady=4)
        ttk.Label(personal, text="分类：").grid(row=0, column=2, sticky="w", padx=4)
        ttk.Combobox(personal, textvariable=category_var, width=12, state="readonly",
                     values=["自动", "原版", "加载器", "整合包", "收藏"]).grid(row=0, column=3, padx=4)
        ttk.Label(personal, text="描述：").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(personal, textvariable=desc_var, width=58).grid(row=1, column=1, columnspan=3, sticky="ew", padx=4)
        ttk.Label(personal, text="图标：").grid(row=2, column=0, sticky="w", padx=4, pady=4)
        ttk.Combobox(personal, textvariable=icon_var, width=14, state="readonly",
                     values=["自动", "grass", "fabric", "forge", "neoforge", "quilt", "box", "pin"]).grid(row=2, column=1, sticky="w", padx=4)
        ttk.Checkbutton(personal, text="加入收藏夹", variable=favorite_var).grid(row=2, column=2, columnspan=2, sticky="w", padx=4)
        personal.columnconfigure(1, weight=1)

        shortcuts = self._section(ov, "快捷方式")
        shortcuts.pack(fill="x", pady=(0, 10))

        def open_folder(path: str, create: bool = False) -> None:
            if os.path.isdir(path):
                localfiles.open_folder(path)
                return
            if create and messagebox.askyesno("目录不存在", f"是否创建目录？\n{path}"):
                os.makedirs(path, exist_ok=True)
                localfiles.open_folder(path)
            else:
                messagebox.showwarning("目录不存在", path)

        shortcut_rows = [
            ("版本文件夹", item.get("path", ""), False),
            ("存档文件夹", os.path.join(source_path, "saves"), True),
            ("Mod 文件夹", os.path.join(source_path, "mods"), True),
            ("截图文件夹", os.path.join(source_path, "screenshots"), True),
        ]
        for row, (label, path, create) in enumerate(shortcut_rows):
            ttk.Button(shortcuts, text=label, style="Small.TButton",
                       command=lambda p=path, c=create: open_folder(p, c)).grid(
                row=row, column=0, sticky="w", padx=4, pady=3)
            ttk.Label(shortcuts, text=path, style="CardMuted.TLabel", wraplength=650).grid(
                row=row, column=1, sticky="w", padx=4)
        shortcuts.columnconfigure(1, weight=1)

        advanced = self._section(ov, "高级管理")
        advanced.pack(fill="x")

        def save_profile(show: bool = True) -> None:
            profile.update({
                "display_name": display_var.get().strip(),
                "description": desc_var.get().strip(),
                "icon": icon_var.get(),
                "category": category_var.get(),
                "favorite": bool(favorite_var.get()),
            })
            profiles[own_key] = profile
            cfg_mod.save_config(self.cfg)
            if show:
                messagebox.showinfo("已保存", "该实例 / 版本的外观设置已写入 config.json（仅对本条目生效）。")

        def repair_files() -> None:
            if item.get("kind") != "version":
                messagebox.showinfo("补全文件", "请选择具体已安装版本；实例/整合包可在 Mod 管理中维护，或到「游戏版本下载」安装对应版本。")
                return
            self._ensure_instance_for_folder(source_path)
            self.version_var.set(item.get("name", ""))
            cfg_mod.save_config(self.cfg)
            self._sync_game_dir()
            win.destroy()
            self._start_version_install(item.get("name", ""), item.get("loader") or "vanilla")

        def delete_item() -> None:
            self._delete_version_select_item(item, win)

        ttk.Button(advanced, text="保存外观设置", style="Accent.TButton",
                   command=lambda: save_profile(True)).grid(row=0, column=0, padx=4, pady=4)
        ttk.Button(advanced, text="补全 / 校验文件", style="Small.TButton",
                   command=repair_files).grid(row=0, column=1, padx=4, pady=4)
        ttk.Button(advanced, text="删除版本/实例记录", style="DangerGhost.TButton",
                   command=delete_item).grid(row=0, column=2, padx=4, pady=4)
        ttk.Button(advanced, text="导出启动脚本（暂未实现）", style="Small.TButton",
                   state="disabled").grid(row=0, column=3, padx=4, pady=4)

        # ---------------- 设置 ----------------
        st = pages["settings"]
        launch_box = self._section(st, "该实例 / 版本启动参数（只对当前条目生效；启动时优先于全局设置）")
        launch_box.pack(fill="x", pady=(0, 10))
        java_var = tk.StringVar(value=str(profile.get("java_path") or self.cfg.get("java", {}).get("executable_path", "")))
        mem_var = tk.IntVar(value=int(profile.get("memory_mb") or self.cfg.get("launch", {}).get("memory_mb", 2048)))
        jvm_var = tk.StringVar(value=str(profile.get("jvm_arguments") or self.cfg.get("launch", {}).get("jvm_arguments", "")))
        chinese_var = tk.BooleanVar(value=bool(profile.get("auto_chinese_language", self.cfg.get("launch", {}).get("auto_chinese_language", True))))
        ttk.Label(launch_box, text="Java 可执行文件：").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(launch_box, textvariable=java_var, width=58).grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Button(launch_box, text="选择", style="Small.TButton",
                   command=lambda: java_var.set(filedialog.askopenfilename(
                       title="选择 java.exe / java", filetypes=[("Java", "java.exe"), ("可执行文件", "*.*")]) or java_var.get())
                   ).grid(row=0, column=2, padx=4)
        ttk.Label(launch_box, text="最大内存 MB：").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        mem_row = ttk.Frame(launch_box, style="Card.TFrame")
        mem_row.grid(row=1, column=1, columnspan=2, sticky="we", padx=4)
        ttk.Spinbox(mem_row, from_=512, to=65536, increment=256, textvariable=mem_var,
                    width=8).pack(side="left")
        mem_hint = ttk.Label(mem_row, text=f"当前 {int(mem_var.get())} MB → 启动参数 -Xmx{int(mem_var.get())}m",
                             style="CardMuted.TLabel")
        mem_hint.pack(side="left", padx=(10, 0))
        # 拖动滑块 = 改最大内存。滑块自身用 DoubleVar（Tk 的 Scale 会写浮点，
        # 直接绑 IntVar 会在拖动时抛 expected integer），回调里取整写回 mem_var，
        # 保证输入框与滑块永远同一个整数值。
        mem_scale_var = tk.DoubleVar(value=float(mem_var.get()))
        _mem_sync = {"busy": False}

        def _apply_mem(val: float) -> None:
            try:
                mb = int(round(float(val)))
            except Exception:  # noqa: BLE001
                return
            mb = max(512, min(65536, mb))
            if mb != int(mem_var.get()):
                mem_var.set(mb)
            mem_hint.configure(text=f"当前 {mb} MB → 启动参数 -Xmx{mb}m")

        def _on_scale(val: str) -> None:
            if _mem_sync["busy"]:
                return
            _mem_sync["busy"] = True
            try:
                _apply_mem(val)
            finally:
                _mem_sync["busy"] = False

        def _on_spin(*_a) -> None:
            if _mem_sync["busy"]:
                return
            _mem_sync["busy"] = True
            try:
                mb = int(mem_var.get())
                mem_scale_var.set(float(mb))
                mem_hint.configure(text=f"当前 {mb} MB → 启动参数 -Xmx{mb}m")
            except Exception:  # noqa: BLE001
                pass
            finally:
                _mem_sync["busy"] = False

        mem_scale = ttk.Scale(launch_box, from_=512, to=16384, orient="horizontal",
                              variable=mem_scale_var, style="Horizontal.TScale",
                              command=_on_scale)
        mem_scale.grid(row=2, column=0, columnspan=3, sticky="we", padx=4, pady=(2, 6))
        for _seq in ("<ButtonRelease-1>", "<KeyRelease>"):
            try:
                mem_scale.bind(_seq, lambda _e: _apply_mem(mem_scale_var.get()), add="+")
            except Exception:  # noqa: BLE001
                pass
        try:
            mem_var.trace_add("write", _on_spin)
        except Exception:  # noqa: BLE001
            pass
        ttk.Label(launch_box, text="JVM 参数：").grid(row=3, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(launch_box, textvariable=jvm_var, width=58).grid(row=3, column=1, columnspan=2, sticky="ew", padx=4)
        ttk.Checkbutton(launch_box, text="启动前尝试设置游戏内简体中文", variable=chinese_var).grid(row=4, column=1, sticky="w", padx=4, pady=4)
        launch_box.columnconfigure(1, weight=1)

        def save_launch_profile() -> None:
            profile.update({
                "java_path": java_var.get().strip(),
                "memory_mb": int(mem_var.get()),
                "jvm_arguments": jvm_var.get().strip(),
                "auto_chinese_language": bool(chinese_var.get()),
            })
            profiles[own_key] = profile
            cfg_mod.save_config(self.cfg)
            messagebox.showinfo("已保存", "该实例 / 版本的启动参数已保存；启动该条目时会优先使用。")

        _st_btns = ttk.Frame(st, style="Card.TFrame")
        _st_btns.pack(anchor="w", pady=(6, 0))
        ttk.Button(_st_btns, text="保存启动参数", style="Accent.TButton",
                   command=save_launch_profile).pack(side="left")
        ttk.Button(_st_btns, text="关闭", style="Small.TButton",
                   command=win.destroy).pack(side="left", padx=(8, 0))

        # ---------------- Mod 管理 ----------------
        md = pages["mods"]
        mods_dir = os.path.join(source_path, "mods")
        ttk.Label(md, text=f"Mod 文件夹：{mods_dir}", style="CardTitle.TLabel").pack(anchor="w")
        jar_count = 0
        if os.path.isdir(mods_dir):
            jar_count = len([n for n in os.listdir(mods_dir) if n.lower().endswith(".jar")])
        ttk.Label(md, text=f"当前目录发现 {jar_count} 个 .jar 文件；完整模组搜索、更新和备份请使用资源页。",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(4, 8))
        mod_list = tk.Listbox(md, height=12, bg="#FFFFFF", fg=PALETTE["text"], relief="flat", borderwidth=1)
        mod_list.pack(fill="both", expand=True)
        if os.path.isdir(mods_dir):
            for name in sorted(os.listdir(mods_dir)):
                if name.lower().endswith(".jar"):
                    mod_list.insert(tk.END, name)
        mod_btn = ttk.Frame(md, style="Card.TFrame")
        mod_btn.pack(fill="x", pady=(8, 0))
        ttk.Button(mod_btn, text="打开 Mod 文件夹", style="Small.TButton",
                   command=lambda: open_folder(mods_dir, True)).pack(side="left")

        def go_resource_mods() -> None:
            self._ensure_instance_for_folder(source_path)
            if item.get("kind") == "version":
                self.version_var.set(item.get("name", ""))
            cfg_mod.save_config(self.cfg)
            self._sync_game_dir()
            win.destroy()
            self._show_page("resources")
            self.root.after(80, lambda: self._show_resource_category("mods"))

        ttk.Button(mod_btn, text="前往资源页模组管理", style="Accent.TButton", command=go_resource_mods).pack(side="left", padx=6)

        # ---------------- 导出 ----------------
        ex = pages["export"]
        ttk.Label(ex, text="导出当前本地文件夹中的模组、资源包、配置和存档；不含官方游戏本体。",
                  style="CardMuted.TLabel", wraplength=760, justify="left").pack(anchor="w", pady=(0, 10))

        def export_zip() -> None:
            path = filedialog.asksaveasfilename(defaultextension=".zip", filetypes=[("zip", "*.zip")],
                                                initialfile=f"{item.get('title', 'instance')}-export.zip")
            if not path:
                return
            try:
                localfiles.export_instance_zip(source_path, path,
                                                include_saves=messagebox.askyesno("包含存档？", "是否把 saves 目录一并打包？"))
                messagebox.showinfo("导出完成", f"已导出：{path}")
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("导出失败", self._safe_auth_error(exc))

        def export_mrpack() -> None:
            path = filedialog.asksaveasfilename(defaultextension=".mrpack", filetypes=[("mrpack", "*.mrpack")],
                                                initialfile=f"{item.get('title', 'instance')}.mrpack")
            if not path:
                return
            try:
                loader = item.get("loader") if item.get("loader") not in (None, "vanilla") else None
                localfiles.export_mrpack(
                    source_path, path, name=item.get("title", "本地实例"),
                    mc_version=item.get("game_version") or "", loader=loader,
                    include_saves=messagebox.askyesno("包含存档？", "是否把 saves 目录放入 overrides？"),
                )
                messagebox.showinfo("导出完成", f"已生成：{path}")
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("导出失败", self._safe_auth_error(exc))

        def backup() -> None:
            path = filedialog.asksaveasfilename(defaultextension=".zip", filetypes=[("zip", "*.zip")],
                                                initialfile=f"{item.get('title', 'instance')}-backup.zip")
            if not path:
                return
            try:
                localfiles.backup_instance(source_path, path, include_saves=True)
                messagebox.showinfo("备份完成", f"已备份：{path}")
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("备份失败", self._safe_auth_error(exc))

        ttk.Button(ex, text="导出通用 ZIP", style="Accent.TButton", command=export_zip).pack(anchor="w", pady=4)
        ttk.Button(ex, text="导出 .mrpack", style="Small.TButton", command=export_mrpack).pack(anchor="w", pady=4)
        ttk.Button(ex, text="完整备份（含存档）", style="Small.TButton", command=backup).pack(anchor="w", pady=4)

        show_tab("overview")

    def _build_instances_page(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(1, weight=1)
        self._build_version_select_panel(parent)

        inst = self._section(parent, "高级实例管理（每个实例独立游戏目录，实现版本隔离）")
        for _c in range(4):
            inst.columnconfigure(_c, weight=1)
        # 当前实例选择（原首页实例卡迁入；属性名保留，兼容刷新/启动逻辑）
        ttk.Label(inst, text="当前实例：").grid(row=0, column=0, sticky="w", padx=4, pady=3)
        self.instance_var = tk.StringVar()
        self.instance_combo = ttk.Combobox(inst, textvariable=self.instance_var, state="readonly", width=40)
        self.instance_combo.bind("<<ComboboxSelected>>", self.on_instance_select)
        self.instance_combo.grid(row=0, column=1, columnspan=3, sticky="ew", padx=4, pady=3)
        # 游戏目录（原首页目录行迁入）
        ttk.Label(inst, text="游戏目录：").grid(row=1, column=0, sticky="w", padx=4, pady=3)
        self.gamedir_var = tk.StringVar()
        ttk.Entry(inst, textvariable=self.gamedir_var, state="readonly").grid(
            row=1, column=1, columnspan=2, sticky="ew", padx=4, pady=3)
        ttk.Button(inst, text="浏览…", style="Small.TButton", command=self.on_browse_game_dir).grid(
            row=1, column=3, sticky="ew", padx=4, pady=3)
        self.instance_listbox = tk.Listbox(inst, height=4, bg="#FFFFFF", fg=PALETTE["text"],
                                            selectbackground=PALETTE["bamboo"], selectforeground="#ffffff",
                                            activestyle="none", relief="flat", borderwidth=1,
                                            highlightthickness=1, highlightbackground=PALETTE["line"], font=FONT_UI)
        self.instance_listbox.grid(row=2, column=0, columnspan=4, sticky="ew", padx=4, pady=3)
        ttk.Button(inst, text="＋ 新建实例", style="Accent.TButton", command=self.on_new_instance).grid(row=3, column=0, sticky="ew", padx=4, pady=4)
        ttk.Button(inst, text="复制（仅用户文件）", style="Small.TButton", command=self.on_copy_instance).grid(row=3, column=1, sticky="ew", padx=4, pady=4)
        ttk.Button(inst, text="重命名", style="Small.TButton", command=self.on_rename_instance).grid(row=3, column=2, sticky="ew", padx=4, pady=4)
        ttk.Button(inst, text="删除", style="DangerGhost.TButton", command=self.on_delete_instance).grid(row=3, column=3, sticky="ew", padx=4, pady=4)
        ttk.Button(inst, text="切换为当前实例", style="Accent.TButton", command=self.on_instance_list_select).grid(
            row=4, column=0, sticky="ew", padx=4, pady=4)
        ttk.Button(inst, text="打开实例目录", style="Small.TButton", command=self.on_open_instance_dir).grid(
            row=4, column=1, sticky="ew", padx=4, pady=4)
        # r7.8 版本隔离状态行（可见）：实例 | 版本 | 加载器 | 运行目录 | 游戏本体目录
        self.isolation_var = tk.StringVar(value="版本隔离：正在解析实例目录…")
        ttk.Label(inst, textvariable=self.isolation_var, style="CardMuted.TLabel",
                  wraplength=860, justify="left").grid(
            row=5, column=0, columnspan=4, sticky="w", padx=4, pady=(2, 0))
        ttk.Label(inst,
                  text="实例 = 运行目录（mods / resourcepacks / shaderpacks / saves / config 都在里面，"
                       "启动时 --gameDir 指向它）；版本 = 定义层（<安装根>/versions/<版本>/<版本>.json）。"
                       "同一版本首次装资源会自动拥有独立实例目录，不同版本不会共用同一个 mods。",
                  style="CardMuted.TLabel", wraplength=860, justify="left").grid(
            row=6, column=0, columnspan=4, sticky="w", padx=4, pady=(2, 0))
        ttk.Button(inst, text="检查 / 迁移旧共享目录资源…", style="Small.TButton",
                   command=lambda: self._offer_legacy_resource_migration(force=True)).grid(
            row=7, column=0, columnspan=2, sticky="ew", padx=4, pady=(4, 4))
        self.legacy_hint_var = tk.StringVar(value="")
        ttk.Label(inst, textvariable=self.legacy_hint_var, style="CardMuted.TLabel",
                  wraplength=860, justify="left").grid(
            row=7, column=2, columnspan=2, sticky="w", padx=4, pady=(4, 4))

        pack = self._section(parent, "整合包管理（导入 / 导出）")
        pack.columnconfigure(0, weight=1)
        pack.columnconfigure(1, weight=1)

        # 导入主区：只保留一个主入口；格式由程序自动识别，用户无需先判断。
        imp = ttk.Frame(pack)
        imp.grid(row=0, column=0, columnspan=2, sticky="ew", padx=4, pady=(4, 2))
        ttk.Button(imp, text="⬇  导入整合包…", style="Accent.TButton",
                   command=self.on_import_modpack).pack(fill="x")

        # 拖拽区：点击等价于主入口；若安装了可选 tkinterdnd2 则支持系统文件拖放。
        self.drop_zone = tk.Label(
            pack,
            text="将 .mrpack / .zip 拖到此处，或点击「导入整合包」自动识别（Modrinth / CurseForge / 通用实例包 / 文件夹）",
            bg=PALETTE.get("rice", "#F5F6F7"), fg=PALETTE["muted"],
            relief="groove", borderwidth=1, height=2, cursor="hand2",
        )
        self.drop_zone.grid(row=1, column=0, columnspan=2, sticky="ew", padx=4, pady=4)
        self.drop_zone.bind("<Button-1>", lambda _e: self.on_import_modpack())
        self._enable_drop_zone(self.drop_zone)

        # 高级/特定格式入口紧跟导入主区，收在导入分组内；主界面不铺一排格式按钮。
        adv = ttk.Frame(pack)
        adv.grid(row=2, column=0, columnspan=2, sticky="w", padx=4, pady=(2, 2))

        # 导出主区：只保留一个主入口；导出类型在弹窗内选择。
        exp = ttk.Frame(pack)
        exp.grid(row=3, column=0, columnspan=2, sticky="ew", padx=4, pady=(2, 2))
        ttk.Button(exp, text="⬆  导出整合包 / 备份…", style="Accent.TButton",
                   command=self.on_export_modpack).pack(fill="x")
        # 加载器选择保留在导出弹窗内；变量名不变，导出回调仍读取它。
        self.export_loader_var = tk.StringVar(value="")
        ttk.Button(adv, text="选择本地文件夹导入", style="Small.TButton",
                   command=self.on_import_folder).pack(side="left", padx=(0, 8))
        ttk.Button(adv, text="高级导入：CurseForge 清单 / 旧版指定入口", style="Small.TButton",
                   command=self.on_import_advanced).pack(side="left")

        ttk.Label(pack,
                  text="自动识别：.mrpack（Modrinth）、含 modrinth.index.json 的 zip、CurseForge manifest.json、"
                       "通用实例 zip/文件夹；导出只含 mods/资源包/光影/config/saves 等用户文件，不含官方 jar/库/资源。",
                  foreground=PALETTE["muted"], wraplength=780, justify="left").grid(
            row=4, column=0, columnspan=2, sticky="w", padx=4, pady=(2, 4))

    # ---------------- 账户页 ----------------

    def _build_accounts_page(self, parent: ttk.Frame) -> None:
        """账号页：三种登录方式做成 tab（不再三种表单同时堆着）+ 账号列表带「验证会话」。"""
        parent.columnconfigure(0, weight=1)

        add = self._section(parent, "添加账号")
        add.columnconfigure(0, weight=1)
        self.accounts_tabs = ttk.Notebook(add)
        self.accounts_tabs.grid(row=0, column=0, sticky="ew", padx=4, pady=(2, 6))
        ms_tab = ttk.Frame(self.accounts_tabs, padding=12)
        off_tab = ttk.Frame(self.accounts_tabs, padding=12)
        ext_tab = ttk.Frame(self.accounts_tabs, padding=12)
        self.accounts_tabs.add(ms_tab, text="Microsoft 正版登录")
        self.accounts_tabs.add(off_tab, text="离线登录")
        self.accounts_tabs.add(ext_tab, text="外置 Yggdrasil 登录")

        # ---- Microsoft 正版登录 ----
        ms_tab.columnconfigure(0, weight=1)
        ttk.Label(ms_tab, text="通过微软设备代码完成正版授权，启动器不会接触你的微软密码。",
                  style="CardMuted.TLabel", wraplength=660, justify="left").grid(
            row=0, column=0, sticky="w", pady=(0, 4))
        ttk.Button(ms_tab, text="开始微软登录", style="Accent.TButton",
                   command=self._open_ms_login_center).grid(row=1, column=0, sticky="w", pady=(2, 6), ipady=4)
        self.ms_login_status_var = tk.StringVar(value="未登录。点上面的按钮会打开浏览器，登录完成后回到这里即可。")
        ttk.Label(ms_tab, textvariable=self.ms_login_status_var, style="CardMuted.TLabel",
                  wraplength=660, justify="left").grid(row=2, column=0, sticky="w")

        ms_adv_row = ttk.Frame(ms_tab, style="Card.TFrame")
        ms_adv_row.grid(row=3, column=0, sticky="w", pady=(8, 0))
        self.ms_adv_visible = tk.BooleanVar(value=False)
        ms_adv_frame = ttk.Frame(ms_tab, style="Card.TFrame")

        def toggle_ms_adv() -> None:
            if self.ms_adv_visible.get():
                ms_adv_frame.grid_remove()
                self.ms_adv_visible.set(False)
            else:
                ms_adv_frame.grid(row=4, column=0, sticky="ew", pady=(4, 0))
                self.ms_adv_visible.set(True)

        ttk.Button(ms_adv_row, text="高级选项（应用 ID / 注册指引）", style="Small.TButton",
                   command=toggle_ms_adv).pack(side="left")
        self.ms_client_var = tk.StringVar(
            value=self.cfg.get("auth", {}).get("microsoft", {}).get("client_id", ""))
        self.ms_redirect_var = tk.StringVar(
            value=self.cfg.get("auth", {}).get("microsoft", {}).get("redirect_uri", "http://localhost:8080/callback"))
        self.ms_client_entry = self._row(ms_adv_frame, "应用 ID（client_id）：",
                                         ttk.Entry(ms_adv_frame, textvariable=self.ms_client_var, width=46), 0, 0)
        self.ms_redirect_entry = self._row(ms_adv_frame, "重定向 URI（备用授权码流程）：",
                                           ttk.Entry(ms_adv_frame, textvariable=self.ms_redirect_var, width=46), 1, 0)
        ms_adv_btns = ttk.Frame(ms_adv_frame, style="Card.TFrame")
        ms_adv_btns.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Button(ms_adv_btns, text="保存应用 ID", style="Small.TButton",
                   command=self.on_save_microsoft).pack(side="left", padx=(0, 6))
        ttk.Button(ms_adv_btns, text="打开微软注册指引", style="Small.TButton",
                   command=lambda: self._open_help_url(
                       "https://learn.microsoft.com/entra/identity-platform/quickstart-register-app")
                   ).pack(side="left", padx=6)
        ttk.Button(ms_adv_btns, text="申请 Minecraft API 权限", style="Small.TButton",
                   command=lambda: self._open_help_url("https://aka.ms/mce-reviewappid")).pack(side="left", padx=6)
        ttk.Label(ms_adv_frame, text="应用 ID 填一次就会保存，以后不再问。新注册的应用还需要通过微软的 Minecraft API 权限审核，"
                                    "否则登录会在最后一步失败（免费申请，等审核）。",
                  style="CardMuted.TLabel", wraplength=640, justify="left").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))

        # ---- 离线登录 ----
        off_tab.columnconfigure(1, weight=1)
        self.username_var = tk.StringVar()
        self.username_entry = self._row(off_tab, "离线用户名：",
                                        ttk.Entry(off_tab, textvariable=self.username_var, width=26), 0, 0)
        self.uuid_var = tk.StringVar()
        self._row(off_tab, "离线 UUID：",
                  ttk.Entry(off_tab, textvariable=self.uuid_var, state="readonly", width=40), 1, 0)
        off_btns = ttk.Frame(off_tab, style="Card.TFrame")
        off_btns.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Button(off_btns, text="创建并登录", style="Accent.TButton",
                   command=self._create_offline_and_use).pack(side="left", padx=(0, 6))
        ttk.Button(off_btns, text="生成/刷新 UUID", style="Small.TButton",
                   command=self.on_refresh_uuid).pack(side="left", padx=6)
        ttk.Label(off_tab, text="UUID 由用户名按固定算法生成，同一用户名每次相同；仅用于本地离线游戏。"
                               "用户名只允许英文字母、数字、下划线或连字符（3–16 位）；旧中文账户可保留并切换。",
                  style="CardMuted.TLabel", wraplength=660, justify="left").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

        # ---- 外置 Yggdrasil 登录 ----
        ext_tab.columnconfigure(1, weight=1)
        ext_tab.columnconfigure(2, minsize=118)
        self.ext_server_var = tk.StringVar(
            value=self.cfg.get("auth", {}).get("external", {}).get("server_url", ""))
        self.ext_user_var = tk.StringVar(
            value=self.cfg.get("auth", {}).get("external", {}).get("username", ""))
        self.ext_agent_var = tk.StringVar(
            value=self.cfg.get("auth", {}).get("external", {}).get("agent_jar", ""))
        self.ext_password_var = tk.StringVar(value="")
        self.ext_login_status_var = tk.StringVar(value="未登录；密码只用于本次登录请求，不会写入 config.json。")
        server_entry = ttk.Entry(ext_tab, textvariable=self.ext_server_var, width=44)
        self._row(ext_tab, "服务器地址：", server_entry, 0, 0)
        # 只是示例提示，不写死：用户清空也没关系
        self._placeholder_hint(server_entry, "例如 https://littleskin.cn/api/yggdrasil")
        self._row(ext_tab, "用户名：", ttk.Entry(ext_tab, textvariable=self.ext_user_var, width=24), 1, 0)
        self._row(ext_tab, "密码：", ttk.Entry(ext_tab, textvariable=self.ext_password_var, show="*", width=24), 2, 0)
        agent_entry = ttk.Entry(ext_tab, textvariable=self.ext_agent_var, width=40)
        self._row(ext_tab, "authlib-injector.jar（选填）：", agent_entry, 3, 0)
        ttk.Button(ext_tab, text="选择 jar", style="Small.TButton",
                   command=self.on_pick_agent).grid(row=3, column=2, sticky="ew", padx=4, pady=3)
        ext_btns = ttk.Frame(ext_tab, style="Card.TFrame")
        ext_btns.grid(row=4, column=1, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Button(ext_btns, text="登录外置账户", style="Accent.TButton",
                   command=self.on_external_login).pack(side="left", padx=(0, 6))
        ttk.Button(ext_btns, text="保存地址/用户名", style="Small.TButton",
                   command=self.on_save_external).pack(side="left", padx=6)
        ttk.Label(ext_tab, textvariable=self.ext_login_status_var, style="CardMuted.TLabel",
                  wraplength=660, justify="left").grid(row=5, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(ext_tab, text="外置登录不需要任何 Azure 配置，注册好皮肤站账号就能用；"
                               "服务器地址填到 /api/yggdrasil 这一级。需要皮肤与联机时，启动前要准备有效的 authlib-injector.jar。",
                  style="CardMuted.TLabel", wraplength=660, justify="left").grid(
            row=6, column=0, columnspan=3, sticky="w", pady=(2, 0))

        # ---- 我的账号 ----
        mine = self._section(parent, "我的账号")
        mine.columnconfigure(0, weight=1)
        self.account_list_title_var = tk.StringVar(value="我的账号 (0)")
        ttk.Label(mine, textvariable=self.account_list_title_var, style="CardTitle.TLabel").grid(
            row=0, column=0, sticky="w", padx=4)
        self.account_rows = ttk.Frame(mine, style="Card.TFrame")
        self.account_rows.grid(row=1, column=0, sticky="ew", padx=4, pady=(4, 4))
        ttk.Label(mine, text="「使用中」是当前启动游戏用的账号；「验证会话」只检查令牌是否还有效，不会改动账号资料。",
                  style="CardMuted.TLabel", wraplength=700, justify="left").grid(
            row=2, column=0, sticky="w", padx=4, pady=(0, 4))
        self.account_verify_var = tk.StringVar(value="")
        ttk.Label(mine, textvariable=self.account_verify_var, style="CardMuted.TLabel",
                  wraplength=700, justify="left").grid(row=3, column=0, sticky="w", padx=4)

        # 兼容旧逻辑：保留一个不显示的 Listbox，只作为 account_items 的镜像
        self.account_listbox = tk.Listbox(mine, height=1)

        skin = self._section(parent, "皮肤 / 披风（数据结构已预留）")
        skin.columnconfigure(0, weight=1)
        self.skin_info_var = tk.StringVar(
            value="当前账户：未选择。外置账户优先拉取皮肤站皮肤；微软正版走 Mojang API；离线 PNG 注入降级为可选、本版不做。")
        ttk.Label(skin, textvariable=self.skin_info_var, wraplength=660, foreground=PALETTE["text"],
                  justify="left").grid(row=0, column=0, sticky="ew", padx=4, pady=4)

        # r7.8：无皮肤账户的默认官方头像（9 个官方角色），可手动指定；默认跟随账户名判定。
        head_row = ttk.Frame(skin, style="Card.TFrame")
        head_row.grid(row=1, column=0, sticky="ew", padx=4, pady=(0, 4))
        ttk.Label(head_row, text="无皮肤时的默认头像：", style="Card.TLabel").pack(side="left")
        self.default_head_choice_var = tk.StringVar(
            value=self._default_head_choice_label(self._default_head_override()))
        self.default_head_combo = ttk.Combobox(
            head_row, textvariable=self.default_head_choice_var, state="readonly", width=28,
            values=["跟随账户名（自动）"] + [c.title() for c in official_skins.CHARACTERS])
        self.default_head_combo.pack(side="left", padx=(6, 6))
        ttk.Button(head_row, text="应用", style="Small.TButton",
                   command=self.on_default_head_choice).pack(side="left")
        self.default_head_hint_var = tk.StringVar(value="")
        ttk.Label(skin, textvariable=self.default_head_hint_var, style="CardMuted.TLabel",
                  wraplength=660, justify="left").grid(row=2, column=0, sticky="w", padx=4, pady=(0, 4))
        self._refresh_default_head_hint()

    # ===== r7.8：无皮肤账户的默认官方头像（跟随名字 / 手动指定） =====

    def _default_head_override(self) -> str:
        """账户设置里手动指定的官方头像角色（空字符串表示跟随账户名判定）。"""
        try:
            val = str((self.cfg.get("auth", {}) or {}).get("default_skin_character") or "")
        except Exception:  # noqa: BLE001
            return ""
        val = val.strip().lower()
        return val if val in official_skins.CHARACTERS else ""

    @staticmethod
    def _default_head_choice_label(override: str) -> str:
        """下拉框显示文案：``跟随账户名（自动）`` 或 ``Alex``。"""
        return override.title() if override else "跟随账户名（自动）"

    def _refresh_default_head_hint(self) -> None:
        """账号页里那行说明：当前账户会被分到哪个官方头像。"""
        var = getattr(self, "default_head_hint_var", None)
        if var is None:
            return
        name = getattr(self, "_avatar_current_name", "") or ""
        uuid = getattr(self, "_avatar_current_uuid", "") or ""
        if not name:
            var.set("还没有账户：登录后按账户名从 9 个官方角色里稳定分配，同一账户每次都是同一张脸。")
            return
        override = self._default_head_override()
        if override:
            var.set(f"{name} → {override.title()}（手动指定）；"
                    f"有自定义皮肤时优先用真实皮肤。")
            return
        is_offline = getattr(self, "_avatar_auth_type", "") == cfg_mod.AUTH_TYPE_OFFLINE
        seed_key = name if is_offline else (uuid or name)
        info = official_skins.pick_default_skin(seed_key, "")
        seed_cn = "离线账户名" if is_offline else "账户 UUID"
        var.set(f"{name} → {info['character'].title()}"
                f"（按{seed_cn}哈希稳定分配）；有自定义皮肤时优先用真实皮肤。")

    def on_default_head_choice(self) -> None:
        """保存「无皮肤时的默认头像」选择，并立即刷新首页头像（不重建整页）。"""
        label = str(self.default_head_choice_var.get() or "")
        if label.startswith("跟随"):
            value = ""
        else:
            value = label.strip().lower()
            if value not in official_skins.CHARACTERS:
                value = ""
        auth = self.cfg.setdefault("auth", {})
        if value:
            auth["default_skin_character"] = value
        else:
            auth.pop("default_skin_character", None)
        try:
            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001 - 保存失败不影响本次显示
            pass
        self._refresh_default_head_hint()
        try:
            self._refresh_home_avatar()
        except Exception:  # noqa: BLE001
            pass

    def _placeholder_hint(self, entry: ttk.Entry, hint: str) -> None:
        """输入框为空时显示灰色示例提示（真正的 placeholder 效果，不改用户值）。"""
        state = {"showing": False}

        def show() -> None:
            if state["showing"] or entry.get().strip():
                return
            state["showing"] = True
            entry.insert(0, hint)
            entry.configure(foreground=PALETTE["muted"])

        def hide(_event=None) -> None:
            if state["showing"]:
                entry.delete(0, tk.END)
                entry.configure(foreground=PALETTE["text"])
                state["showing"] = False

        entry.bind("<FocusIn>", hide)
        entry.bind("<FocusOut>", lambda _e: show())
        entry.after(50, show)

    @staticmethod
    def _open_help_url(url: str) -> None:
        """用系统默认浏览器打开说明页（失败则复制链接到剪贴板）。"""
        try:
            import webbrowser

            if webbrowser.open(url):
                return
        except Exception:  # noqa: BLE001
            pass
        try:
            import tkinter as _tk

            root = _tk._default_root  # noqa: SLF001
            if root is not None:
                root.clipboard_clear()
                root.clipboard_append(url)
                root.update_idletasks()
        except Exception:  # noqa: BLE001
            pass

    def _create_offline_and_use(self) -> None:
        """离线 tab 的「创建并登录」：校验用户名 → 生成 UUID → 写入账户 → 切为当前。"""
        name = self.username_var.get().strip()
        if not self._valid_offline_username(name):
            messagebox.showwarning("离线账户", OFFLINE_USERNAME_RULE_TEXT)
            return
        uuid_value = cfg_mod.offline_uuid(name)
        self.uuid_var.set(uuid_value)
        self._upsert_offline_account(name, uuid_value)
        self._sync_account_fields()
        self._update_home_accounts()
        self._render_account_rows()

    def _account_type_text(self, acc: dict) -> str:
        mode = acc.get("mode", "offline")
        if mode == "microsoft":
            return "正版"
        if mode == "external":
            site = str(acc.get("site_name") or "").strip()
            if not site:
                server = str(acc.get("server_url") or "")
                site = "外置"
                for key, label in (("littleskin", "LittleSkin"), ("littleskin.cn", "LittleSkin"),
                                   ("ely.by", "Ely.by"), ("microsoft", "Microsoft")):
                    if key in server:
                        site = label
                        break
            return f"外置 · {site}"
        return "离线"

    def _render_account_rows(self) -> None:
        """把 account_items 画成行：头像 + 名字 + 类型标签 + 使用中 + 操作按钮。"""
        if not hasattr(self, "account_rows"):
            return
        for child in self.account_rows.winfo_children():
            child.destroy()
        active_id = str(self.cfg.get("auth", {}).get("active_account_id") or "")
        total = len(self.account_items)
        try:
            self.account_list_title_var.set(f"我的账号 ({total})")
        except Exception:  # noqa: BLE001
            pass
        if total == 0:
            ttk.Label(self.account_rows, text="还没有账号。上面三个 tab 任选一种创建一个。",
                      style="CardMuted.TLabel").pack(anchor="w", padx=6, pady=8)
            return
        for acc in self.account_items:
            row = ttk.Frame(self.account_rows, style="Card.TFrame")
            row.pack(fill="x", padx=2, pady=2)
            name = str(acc.get("name") or "（未命名）")
            canvas = tk.Canvas(row, width=26, height=26, highlightthickness=0, bg=PALETTE["card"])
            canvas.pack(side="left", padx=(6, 6), pady=4)
            try:
                canvas.create_oval(1, 1, 25, 25, fill=PALETTE["bamboo"], outline="")
                canvas.create_text(13, 13, text=name[:1].upper(), fill="#ffffff", font=(FONT_UI[0], 10, "bold"))
            except Exception:  # noqa: BLE001
                pass
            ttk.Label(row, text=name, style="CardTitle.TLabel").pack(side="left", padx=(0, 8))
            ttk.Label(row, text=self._account_type_text(acc), style="CardMuted.TLabel").pack(side="left", padx=(0, 8))
            is_active = str(acc.get("id") or "") == active_id
            ttk.Label(row, text="使用中" if is_active else "", style="CardMuted.TLabel").pack(side="left", padx=(0, 8))
            acc_id = str(acc.get("id") or "")
            ttk.Button(row, text="删除", style="DangerGhost.TButton",
                       command=lambda i=acc_id: self._delete_account_by_id(i)).pack(side="right", padx=4)
            ttk.Button(row, text="验证会话", style="Small.TButton",
                       command=lambda i=acc_id: self._verify_account_by_id(i)).pack(side="right", padx=4)
            if is_active:
                ttk.Button(row, text="使用中", style="Small.TButton", state="disabled").pack(side="right", padx=4)
            else:
                ttk.Button(row, text="切换使用", style="Small.TButton",
                           command=lambda i=acc_id: self._use_account_by_id(i)).pack(side="right", padx=4)

    def _account_by_id(self, acc_id: str) -> dict | None:
        return next((a for a in self.account_items if str(a.get("id")) == acc_id), None)

    def _use_account_by_id(self, acc_id: str) -> None:
        acc = self._account_by_id(acc_id)
        if not acc:
            return
        try:
            self.account_listbox.selection_clear(0, tk.END)
            idx = self.account_items.index(acc)
            self.account_listbox.selection_set(idx)
        except Exception:  # noqa: BLE001
            pass
        self.on_account_switch()

    def _delete_account_by_id(self, acc_id: str) -> None:
        acc = self._account_by_id(acc_id)
        if not acc:
            return
        try:
            self.account_listbox.selection_clear(0, tk.END)
            self.account_listbox.selection_set(self.account_items.index(acc))
        except Exception:  # noqa: BLE001
            pass
        self.on_account_delete()

    def _verify_account_by_id(self, acc_id: str) -> None:
        acc = self._account_by_id(acc_id)
        if not acc:
            return
        name = str(acc.get("name") or "")
        self.account_verify_var.set(f"正在验证 {name} 的会话…")

        def work() -> None:
            try:
                from . import account_check

                kind, text = account_check.validate_account(self.cfg, acc)
            except Exception as exc:  # noqa: BLE001
                kind, text = "unknown", f"验证会话失败（{type(exc).__name__}）。"
            self.q.put(("account_verify", (name, kind, text)))

        threading.Thread(target=work, daemon=True).start()

    # ---------------- 设置页 ----------------

    def _build_settings_page(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(1, weight=1)
        s = self._section(parent, "下载源与主题")
        self.set_source_var = tk.StringVar(value=self.cfg.get("version", {}).get("source", "official"))
        saved_theme = self.cfg.get("ui", {}).get("theme", THEME_DEFAULT)
        self.set_theme_var = tk.StringVar(value=saved_theme if saved_theme in THEME_CHOICES else THEME_DEFAULT)
        self._row(s, "默认版本下载源：", ttk.Combobox(s, textvariable=self.set_source_var,
                                                      values=["official", "bmclapi"], state="readonly", width=12), 0, 0)
        self._row(s, "界面主题：", ttk.Combobox(s, textvariable=self.set_theme_var,
                                               values=THEME_CHOICES, state="readonly", width=18), 1, 0)
        ttk.Label(s, text="主题外观（自定义背景图）请在顶部「外观」页调整。",
                  style="CardMuted.TLabel", wraplength=620, justify="left").grid(
            row=2, column=1, sticky="w", padx=4, pady=(0, 2))

        # Java 运行时（原首页 Java 卡迁入；java_combo/java_hint_var 属性名保留）
        j = self._section(parent, "Java 运行时")
        j.columnconfigure(1, weight=1)
        ttk.Label(j, text="Java 运行时：").grid(row=0, column=0, sticky="w", padx=4, pady=3)
        self.java_var = tk.StringVar()
        self.java_combo = ttk.Combobox(j, textvariable=self.java_var, state="readonly", width=46)
        self.java_combo.grid(row=0, column=1, sticky="ew", padx=4, pady=3)
        jbtn = ttk.Frame(j, style="Card.TFrame")
        jbtn.grid(row=1, column=1, sticky="w", padx=4, pady=2)
        ttk.Button(jbtn, text="重新探测", style="Small.TButton", command=self.on_refresh_java).pack(side="left", padx=4)
        ttk.Button(jbtn, text="手动选择 java.exe", style="Small.TButton", command=self.on_pick_java).pack(side="left", padx=4)
        self.java_hint_var = tk.StringVar(value="尚未探测")
        ttk.Label(j, textvariable=self.java_hint_var, foreground=PALETTE["warn"],
                  style="Card.TLabel", wraplength=720, justify="left").grid(
            row=2, column=0, columnspan=2, sticky="w", padx=4, pady=(2, 0))

        # 启动参数与内存（原首页启动参数卡迁入；变量名保持不变，启动链路直接读取）
        lp = self._section(parent, "启动参数与内存")
        lp.columnconfigure(1, weight=1)
        self.memory_var = tk.IntVar(value=int(self.cfg.get("launch", {}).get("memory_mb", 2048)))
        self._row(lp, "默认最大内存(MB)：", ttk.Spinbox(lp, from_=512, to=65536, increment=256,
                                                        textvariable=self.memory_var, width=10), 0, 0)
        _jvm_default = self.cfg.get("launch", {}).get("jvm_arguments", "")
        if isinstance(_jvm_default, list):
            _jvm_default = " ".join(str(x) for x in _jvm_default)
        self.jvm_var = tk.StringVar(value=_jvm_default)
        self._row(lp, "额外 JVM 参数：", ttk.Entry(lp, textvariable=self.jvm_var), 1, 0)
        self.auto_close_var = tk.BooleanVar(value=bool(self.cfg.get("launch", {}).get("auto_close_after_launch", False)))
        self._row(lp, "启动游戏后自动关闭启动器：", ttk.Checkbutton(lp, variable=self.auto_close_var), 2, 0)
        self.kill_on_close_var = tk.BooleanVar(value=bool(self.cfg.get("launch", {}).get("kill_on_close", True)))
        self._row(lp, "关闭启动器时结束游戏进程：", ttk.Checkbutton(lp, variable=self.kill_on_close_var), 3, 0)
        ttk.Label(lp, text="不勾选时，关闭启动器窗口后游戏仍在后台运行；勾选后退出窗口会同时终止游戏进程。",
                  style="CardMuted.TLabel", wraplength=720, justify="left").grid(
            row=4, column=1, sticky="w", padx=4, pady=(2, 0))
        self.auto_chinese_var = tk.BooleanVar(value=bool(self.cfg.get("launch", {}).get("auto_chinese_language", True)))
        self._row(lp, "启动前自动使用简体中文（游戏内语言）：", ttk.Checkbutton(lp, variable=self.auto_chinese_var), 5, 0)
        ttk.Label(lp, text="该选项只修改实例游戏目录 options.txt 的 lang=zh_cn，不改变启动器界面语言；若中文语言资源未下载完整，游戏内仍可能显示英文。",
                  style="CardMuted.TLabel", wraplength=720, justify="left").grid(
            row=6, column=1, sticky="w", padx=4, pady=(0, 2))
        ttk.Button(lp, text="保存设置", style="Accent.TButton", command=self.on_save_settings).grid(
            row=7, column=1, sticky="w", padx=4, pady=4)

        tools = self._section(parent, "工具与维护")
        tools.columnconfigure(0, weight=1)
        tools.columnconfigure(1, weight=1)
        ttk.Button(tools, text="环境自检（Python/依赖/Java/网络）", command=self.on_self_check).grid(row=0, column=0, sticky="ew", padx=4, pady=4)
        ttk.Button(tools, text="打开配置文件所在目录", command=self.on_open_config_dir).grid(row=0, column=1, sticky="ew", padx=4, pady=4)
        ttk.Button(tools, text="备份当前实例（zip）", command=self.on_backup).grid(row=1, column=0, sticky="ew", padx=4, pady=4)
        ttk.Button(tools, text="从备份恢复", command=self.on_restore).grid(row=1, column=1, sticky="ew", padx=4, pady=4)
        ttk.Button(tools, text="打开工程目录", command=lambda: localfiles.open_folder(cfg_mod.project_root())).grid(row=2, column=0, sticky="ew", padx=4, pady=4)

        about = self._section(parent, "合规与说明")
        about.columnconfigure(0, weight=1)
        ttk.Label(
            about,
            text="本启动器不打包 Mojang 官方游戏 jar/库/资源，游戏文件在首次安装时由官方或镜像运行时下载。\n"
                 "离线模式仅用于个人学习；正版账号可在 V4 接入；不得分发官方游戏资源或他人版权模组。\n"
                 "本版为 PC 宽屏界面框架（首页/版本/模组/实例/账户/设置）；GUI 未在 Windows 实机运行，"
                 "下载/启动/整合包/外置皮肤均需在 Windows 按 README 实测；报错请把日志与截图发回。",
            wraplength=780, foreground=PALETTE["muted"], justify="left",
        ).grid(row=0, column=0, sticky="ew", padx=4, pady=4)

    # ---------------- 外观页（原「个性化」：背景图 / 主题） ----------------

    def _build_personalize_page(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(1, weight=1)

        # 外观页标题 + 说明行（与下方 _section 卡片统一用 grid，避免 pack/grid 混用）。
        ttk.Label(parent, text=ui_text.APPEARANCE_TITLE, style="HomeDarkTitle.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(12, 2))
        ttk.Label(parent, text=ui_text.APPEARANCE_INTRO, style="CardMuted.TLabel",
                  wraplength=780, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", padx=12, pady=(0, 4))

        # 四套视觉方案 2×2 网格（明亮黑白 / 晴空蓝 / 青草绿 / 薰衣紫），点击即切换并写回 config。
        self._build_theme_scheme_card(parent)

        # 界面已固定为不透明（100%），不再提供整窗透明度设置。
        ttk.Label(parent, text="界面已固定为不透明（100%），不再提供透明度设置。",
                  style="CardMuted.TLabel", wraplength=780, justify="left").grid(
            row=3, column=0, columnspan=2, sticky="w", padx=4, pady=(2, 0))

        # 界面渲染模式：标准 / 性能 / 兼容强制刷新 / 轻量列表
        perf = self._section(parent, "界面渲染模式")
        perf.columnconfigure(0, weight=0)
        perf.columnconfigure(1, weight=1)
        self.render_mode_var = tk.StringVar(value=self.render_mode)
        self.perf_mode_var = tk.BooleanVar(value=self._perf_mode)  # 兼容旧测试/旧字段
        for idx, (mode_key, mode_label, mode_desc) in enumerate(RENDER_MODES):
            ttk.Radiobutton(
                perf, text=mode_label, variable=self.render_mode_var, value=mode_key,
                command=self._on_render_mode_change,
            ).grid(row=idx, column=0, sticky="w", padx=4, pady=3)
            ttk.Label(
                perf, text=mode_desc, style="CardMuted.TLabel",
                wraplength=620, justify="left",
            ).grid(row=idx, column=1, sticky="w", padx=4, pady=3)
        self.render_stats_var = tk.StringVar(value="渲染统计将在切页后更新。")
        ttk.Label(
            perf, textvariable=self.render_stats_var, style="CardMuted.TLabel",
            wraplength=780, justify="left",
        ).grid(row=len(RENDER_MODES), column=0, columnspan=2, sticky="w", padx=4, pady=(6, 0))
        ttk.Label(
            perf,
            text="说明：这里切换的是当前 Tkinter 界面的渲染/刷新策略，不是替换成浏览器、PyQt 或 WebView2 等完整渲染引擎；核心启动、版本、资源、账户功能均保留。",
            style="CardMuted.TLabel", wraplength=780, justify="left",
        ).grid(row=len(RENDER_MODES) + 1, column=0, columnspan=2, sticky="w", padx=4, pady=(2, 0))

        # 自定义背景图：只作用于内容区 Canvas 图层；文字/按钮保持不透明。
        bg = self._section(parent, "自定义背景图（内容区背景）")
        bg.columnconfigure(1, weight=1)
        bg.columnconfigure(4, weight=1)
        ui_cfg = self.cfg.get("ui", {}) or {}
        self.bg_path_var = tk.StringVar(value=str(ui_cfg.get("background_image", "") or ""))
        self.bg_preset_var = tk.StringVar(
            value=self._bg_preset_label(ui_cfg.get("background_preset", "none")))
        self.bg_mode_var = tk.StringVar(
            value=self._bg_mode_label(ui_cfg.get("background_mode", "cover")))

        def _ui_int(key: str, default: int, lo: int, hi: int) -> int:
            try:
                return max(lo, min(hi, int(float(ui_cfg.get(key, default) or default))))
            except Exception:  # noqa: BLE001
                return default

        self.bg_scale_var = tk.DoubleVar(value=float(_ui_int("background_scale", 100, 50, 200)))
        self.bg_scale_value_var = tk.StringVar(value=f"{_ui_int('background_scale', 100, 50, 200)}%")
        self.bg_offset_x_var = tk.DoubleVar(value=float(_ui_int("background_offset_x", 0, -100, 100)))
        self.bg_offset_x_value_var = tk.StringVar(value=f"{_ui_int('background_offset_x', 0, -100, 100)}px")
        self.bg_offset_y_var = tk.DoubleVar(value=float(_ui_int("background_offset_y", 0, -100, 100)))
        self.bg_offset_y_value_var = tk.StringVar(value=f"{_ui_int('background_offset_y', 0, -100, 100)}px")
        self.bg_blur_var = tk.DoubleVar(value=float(_ui_int("background_blur", 0, 0, 12)))
        self.bg_blur_value_var = tk.StringVar(value=f"{_ui_int('background_blur', 0, 0, 12)}")
        self.bg_saturation_var = tk.DoubleVar(value=float(_ui_int("background_saturation", 100, 0, 200)))
        self.bg_saturation_value_var = tk.StringVar(value=f"{_ui_int('background_saturation', 100, 0, 200)}%")
        self.bg_status_var = tk.StringVar(value="未选择背景图；可选择本地图片作为内容区背景。")

        ttk.Label(bg, text="背景预设：").grid(row=0, column=0, sticky="w", padx=4, pady=3)
        self.bg_preset_combo = ttk.Combobox(
            bg, textvariable=self.bg_preset_var, values=[label for _, label in BG_PRESETS],
            state="readonly", width=20)
        self.bg_preset_combo.grid(row=0, column=1, sticky="ew", padx=4, pady=3)
        self.bg_preset_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_bg_preset_changed())
        ttk.Label(bg, text="自定义图片：").grid(row=0, column=2, sticky="w", padx=4, pady=3)
        ttk.Entry(bg, textvariable=self.bg_path_var, state="readonly").grid(
            row=0, column=3, sticky="ew", padx=4, pady=3)
        ttk.Button(bg, text="选择图片…", style="Accent.TButton", command=self.on_pick_background).grid(
            row=0, column=4, sticky="ew", padx=4, pady=3)

        ttk.Label(bg, text="显示模式：").grid(row=1, column=0, sticky="w", padx=4, pady=3)
        ttk.Combobox(bg, textvariable=self.bg_mode_var, values=[lbl for _, lbl in BG_MODES],
                     state="readonly", width=24).grid(row=1, column=1, sticky="w", padx=4, pady=3)
        ttk.Button(bg, text="应用模式", style="Small.TButton", command=self._on_bg_mode).grid(
            row=1, column=2, sticky="ew", padx=4, pady=3)

        def slider(row: int, key: str, label: str, var: tk.DoubleVar, value_var: tk.StringVar,
                   lo: float, hi: float, suffix: str, col: int = 1) -> None:
            ttk.Label(bg, text=label).grid(row=row, column=col - 1, sticky="w", padx=4, pady=3)
            scale_widget = ttk.Scale(bg, from_=lo, to=hi, orient="horizontal", variable=var,
                                     command=lambda v, k=key, vv=value_var, sf=suffix: self._on_bg_setting_change(k, v, vv, sf))
            scale_widget.grid(row=row, column=col, sticky="ew", padx=4, pady=3)
            ttk.Label(bg, textvariable=value_var, width=8, style="Card.TLabel").grid(
                row=row, column=col + 1, sticky="w", padx=4)

        slider(2, "background_scale", "背景缩放", self.bg_scale_var, self.bg_scale_value_var, 50, 200, "%")
        slider(3, "background_offset_x", "水平偏移", self.bg_offset_x_var, self.bg_offset_x_value_var, -100, 100, "px", col=1)
        slider(3, "background_offset_y", "垂直偏移", self.bg_offset_y_var, self.bg_offset_y_value_var, -100, 100, "px", col=4)
        slider(4, "background_blur", "模糊", self.bg_blur_var, self.bg_blur_value_var, 0, 12, "", col=1)
        slider(4, "background_saturation", "饱和度", self.bg_saturation_var, self.bg_saturation_value_var, 0, 200, "%", col=4)

        bg_btn_row = ttk.Frame(bg, style="Card.TFrame")
        bg_btn_row.grid(row=5, column=1, columnspan=4, sticky="w", padx=4, pady=4)
        ttk.Button(bg_btn_row, text="恢复系统默认背景", style="Accent.TButton",
                   command=self._apply_system_default_background).pack(side="left", padx=4)
        ttk.Button(bg_btn_row, text="清除自定义图片（基础纯色）", style="DangerGhost.TButton",
                   command=self.on_clear_background).pack(side="left", padx=4)
        ttk.Button(bg_btn_row, text="重置背景参数", style="Small.TButton",
                   command=self._reset_bg_settings).pack(side="left", padx=4)
        ttk.Label(bg, text="背景图只作用于背景层；标题、正文、状态、日志和输入框文字保持不透明。卡片/面板使用固定底色与描边保证对比度；Tk 单控件不支持真透明，因此不通过整窗透明让文字变淡。",
                  style="CardMuted.TLabel", wraplength=780, justify="left").grid(
            row=6, column=0, columnspan=5, sticky="w", padx=4, pady=(2, 0))
        ttk.Label(bg, textvariable=self.bg_status_var, foreground=PALETTE["warn"],
                  style="Card.TLabel", wraplength=720, justify="left").grid(
            row=7, column=0, columnspan=5, sticky="w", padx=4, pady=(2, 0))
        ttk.Label(bg,
                  text="仅保存图片绝对路径；图片移动/删除后自动回退默认背景。背景图直接以不透明像素绘制，背景层不遮挡控件。"
                       "装 Pillow 支持 JPG/PNG/WEBP/BMP；未装时仅显示 PNG/GIF 原图。",
                  style="CardMuted.TLabel", wraplength=780, justify="left").grid(
            row=8, column=0, columnspan=5, sticky="w", padx=4, pady=(4, 0))

        # 背景音乐：只读取本地文件，默认关闭，不自动播放、不上传、不打包音频。
        music = self._section(parent, "背景音乐（本地文件 · 默认关闭）")
        music.columnconfigure(1, weight=1)
        mcfg = self.cfg.setdefault("music", {})
        self.music_enabled_var = tk.BooleanVar(value=bool(mcfg.get("enabled", False)))
        self.music_files_var = tk.StringVar(value="；".join(str(p) for p in (mcfg.get("files") or [])))
        self.music_volume_var = tk.DoubleVar(value=float(mcfg.get("volume", 40) or 40))
        self.music_volume_value_var = tk.StringVar(value=f"{int(self.music_volume_var.get())}%")
        self.music_mode_var = tk.StringVar(
            value=music_mod.MODE_LABELS.get(mcfg.get("mode", "list_loop"), music_mod.MODE_LABELS["list_loop"]))
        self.music_status_var = tk.StringVar(value="默认关闭；选择本地音频并点击播放后才会出声。")

        ttk.Checkbutton(music, text="启用背景音乐功能（仅记住设置，不会自动播放）",
                        variable=self.music_enabled_var, command=self._on_music_enabled).grid(
            row=0, column=0, columnspan=5, sticky="w", padx=4, pady=3)
        ttk.Label(music, text="音频文件：").grid(row=1, column=0, sticky="w", padx=4, pady=3)
        ttk.Entry(music, textvariable=self.music_files_var, state="readonly").grid(
            row=1, column=1, columnspan=3, sticky="ew", padx=4, pady=3)
        ttk.Button(music, text="选择音频…", style="Accent.TButton", command=self._on_pick_music).grid(
            row=1, column=4, sticky="ew", padx=4, pady=3)
        ttk.Label(music, text="音量：").grid(row=2, column=0, sticky="w", padx=4, pady=3)
        ttk.Scale(music, from_=0, to=100, orient="horizontal", variable=self.music_volume_var,
                  command=self._on_music_volume).grid(row=2, column=1, columnspan=3, sticky="ew", padx=4, pady=3)
        ttk.Label(music, textvariable=self.music_volume_value_var, width=8, style="Card.TLabel").grid(
            row=2, column=4, sticky="w", padx=4)
        ttk.Label(music, text="播放模式：").grid(row=3, column=0, sticky="w", padx=4, pady=3)
        ttk.Combobox(music, textvariable=self.music_mode_var,
                     values=list(music_mod.MODE_LABELS.values()), state="readonly", width=14).grid(
            row=3, column=1, sticky="w", padx=4, pady=3)
        ttk.Button(music, text="播放/暂停", style="Accent.TButton", command=self._toggle_music_play).grid(
            row=3, column=2, sticky="ew", padx=4, pady=3)
        ttk.Button(music, text="下一首", style="Small.TButton", command=self._next_music).grid(
            row=3, column=3, sticky="ew", padx=4, pady=3)
        ttk.Button(music, text="停止", style="DangerGhost.TButton", command=self._stop_music).grid(
            row=3, column=4, sticky="ew", padx=4, pady=3)
        ttk.Label(music, textvariable=self.music_status_var, style="CardMuted.TLabel",
                  wraplength=780, justify="left").grid(row=4, column=0, columnspan=5, sticky="w", padx=4, pady=(2, 0))
        ttk.Label(music, text="优先支持 MP3/OGG/WAV（需可选 pygame 后端）；Windows 无 pygame 时仅 WAV 兜底。"
                              "文件移动/删除会自动停止并提示；关闭启动器时停止播放。",
                  style="CardMuted.TLabel", wraplength=780, justify="left").grid(
            row=5, column=0, columnspan=5, sticky="w", padx=4, pady=(2, 0))

        # 主题（与设置页同源；不破坏设置页原有保存逻辑）
        theme = self._section(parent, "主题配色（与「设置」页同源）")
        theme.columnconfigure(1, weight=1)
        saved_theme = self.cfg.get("ui", {}).get("theme", THEME_DEFAULT)
        self.pers_theme_var = tk.StringVar(value=saved_theme if saved_theme in THEME_CHOICES else THEME_DEFAULT)
        self._row(theme, "界面主题：", ttk.Combobox(theme, textvariable=self.pers_theme_var,
                                                    values=THEME_CHOICES, state="readonly", width=18), 0, 0)
        ttk.Button(theme, text="应用并保存主题", style="Accent.TButton",
                   command=self._on_apply_personal_theme).grid(row=1, column=1, sticky="w", padx=4, pady=4)
        ttk.Label(theme, text="主题保存在 ui.theme，与「设置」页同源同步。",
                  style="CardMuted.TLabel", wraplength=720, justify="left").grid(
            row=2, column=1, sticky="w", padx=4)

        # 截图原文说明卡：背景图/遮罩/音乐仍在旧 Tk 界面（现有控件保留，不新增功能）。
        note_card = self._section(parent, ui_text.APPEARANCE_BG_MUSIC_TITLE)
        ttk.Label(note_card, text=ui_text.APPEARANCE_BG_MUSIC_NOTE, style="CardMuted.TLabel",
                  wraplength=780, justify="left").grid(row=0, column=0, sticky="w", padx=4, pady=4)

    def _on_apply_personal_theme(self) -> None:
        name = self.pers_theme_var.get()
        if name not in THEME_CHOICES:
            name = THEME_DEFAULT
        self.cfg.setdefault("ui", {})["theme"] = name
        cfg_mod.save_config(self.cfg)
        self._apply_theme(name)
        if hasattr(self, "set_theme_var"):
            self.set_theme_var.set(name)
        self.root.after_idle(self._force_all_pages_redraw)
        self._log(f"已应用主题：{name}")
        messagebox.showinfo("主题已应用", f"已切换到「{name}」并保存到 config.json。")

    # ---- 自定义背景图 ----

    @staticmethod
    def _bg_mode_key(label_or_key: str) -> str:
        for key, lbl in BG_MODES:
            if label_or_key == key or label_or_key == lbl:
                return key
        return "cover"

    @staticmethod
    def _bg_mode_label(key: str) -> str:
        for k, lbl in BG_MODES:
            if k == key:
                return lbl
        return BG_MODES[0][1]

    def _on_render_mode_change(self) -> None:
        mode = self._normalize_render_mode(self.render_mode_var.get())
        if mode == self.render_mode:
            return
        self.render_mode = mode
        self._perf_mode = mode == "performance"
        self._compatibility_mode = mode == "compatibility"
        self._light_list_mode = mode == "light_list"
        # 三档模式真正落到渲染管线：标准=分层增量，兼容=切页整屏重绘一次，低配=关背景/降动效。
        pipeline = getattr(self, "render_pipeline", None)
        if pipeline is not None:
            pipeline.set_mode(mode)
            self.layer_buffer = getattr(self, "layer_buffer", None) or render_pipeline.LayerBuffer()
        if hasattr(self, "perf_mode_var"):
            self.perf_mode_var.set(self._perf_mode)
        ui_cfg = self.cfg.setdefault("ui", {})
        ui_cfg["render_mode"] = mode
        ui_cfg["performance_mode"] = self._perf_mode
        cfg_mod.save_config(self.cfg)

        if mode == "performance":
            self._apply_background_all()
            self._log("已切换性能/低配模式：关闭背景图与高成本特效，降低日志和列表渲染量。")
        else:
            self._restore_background()
            self._log(f"已切换界面渲染模式：{RENDER_MODE_LABELS[mode]}。")

        # 版本分组首屏限量随模式变化；清空旧 limit 后按新策略重建当前数据。
        self.version_group_visible_limit.clear()
        if self.version_all_versions:
            try:
                self._render_version_cards(self.version_all_versions)
            except Exception:  # noqa: BLE001
                pass
        self._trim_log()
        # 首页是固定 Canvas + 多层容器，切换模式后显式重建一次，避免旧 Canvas 窗口项/背景层残留。
        try:
            self._rebuild_home_page(reason=f"render_mode:{mode}")
        except Exception as exc:  # noqa: BLE001
            self.diag.stage("home_rebuild", ok=False, error=exc)
        self._force_all_pages_redraw()
        pipeline = getattr(self, "render_pipeline", None)
        if pipeline is not None:
            pipeline.mark_all(f"render_mode:{mode}")
            pipeline.flush(reason=f"render_mode:{mode}")
        self._update_render_stats_label()
        messagebox.showinfo("渲染模式", "已切换并保存；首页已按新模式重建。若仍异常，可复制 logs 最新诊断日志。")

    def _on_perf_mode_toggle(self) -> None:
        """旧版低配复选框兼容入口；新 UI 使用 render_mode_var。"""
        if not hasattr(self, "render_mode_var"):
            return
        enabled = bool(getattr(self, "perf_mode_var", None) and self.perf_mode_var.get())
        self.render_mode_var.set("performance" if enabled else "standard")
        self._on_render_mode_change()

    def _bg_pil_available(self) -> bool:
        try:
            import PIL.Image  # noqa: F401
            import PIL.ImageTk  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _bg_preset_label(key: str) -> str:
        for k, label in BG_PRESETS:
            if k == key:
                return label
        return BG_PRESETS[0][1]

    @staticmethod
    def _bg_preset_key(label: str) -> str:
        for key, text in BG_PRESETS:
            if key == label or text == label:
                return key
        return "none"

    def _background_preset_path(self, key: str) -> str:
        if key in ("none", "custom", "") or not self._bg_pil_available():
            return ""
        cache_dir = os.path.join(cfg_mod.project_root(), "cache", "background_presets")
        try:
            os.makedirs(cache_dir, exist_ok=True)
            # 版本化文件名：r7.2 清理了旧预设中的硬竖条/短横段；旧 {key}.png 保留但不再读取。
            path = os.path.join(cache_dir, f"{key}_{BG_PRESET_CACHE_VERSION}.png")
            if not os.path.isfile(path):
                self._generate_background_preset(key, path)
            return path if os.path.isfile(path) else ""
        except Exception:  # noqa: BLE001
            return ""

    @staticmethod
    def _generate_background_preset(key: str, path: str) -> None:
        from PIL import Image, ImageDraw
        w, h = 1600, 1000

        def gradient(top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
            img = Image.new("RGB", (w, h), top)
            draw = ImageDraw.Draw(img)
            for y in range(h):
                t = y / max(1, h - 1)
                color = tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3))
                draw.line([(0, y), (w, y)], fill=color)
            return img

        if key == "bamboo_mist":
            img = gradient((245, 246, 247), (237, 237, 237))
            draw = ImageDraw.Draw(img)
            # 低对比、大尺度柔和色块：只做氛围，不抢卡片和文字；不画全高竖线。
            for cx, cy, r, color in [
                (1280, 120, 300, (237, 237, 237)),
                (180, 880, 360, (240, 240, 240)),
                (880, 520, 240, (232, 232, 232)),
            ]:
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
        elif key == "ink_blue":
            img = gradient((35, 40, 46), (55, 61, 68))
            draw = ImageDraw.Draw(img)
            # 深色预设只保留大尺度柔光，避免网格线在空白滚动区被看成异常竖条。
            for cx, cy, r, color in [
                (1280, 120, 300, (43, 49, 56)),
                (180, 880, 360, (48, 54, 61)),
                (880, 520, 240, (40, 46, 53)),
            ]:
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
        elif key == "charcoal":
            img = gradient((230, 230, 230), (210, 210, 210))
            draw = ImageDraw.Draw(img)
            for cx, cy, r, color in [
                (1260, 180, 280, (222, 222, 222)),
                (240, 840, 330, (216, 216, 216)),
                (900, 520, 210, (226, 226, 226)),
            ]:
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
        elif key == "warm_white":
            img = gradient((250, 250, 250), (235, 235, 235))
            draw = ImageDraw.Draw(img)
            for cx, cy, r in [(1250, 180, 260), (260, 850, 320), (900, 520, 180)]:
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(238, 238, 238))
        elif key == "bamboo_geometric":
            img = gradient((242, 242, 242), (220, 220, 220))
            draw = ImageDraw.Draw(img)
            # 保留“几何”氛围，但改用大尺度柔和圆/多边形；旧版全高竖矩形和短横段会被误判为残影。
            for cx, cy, r, color in [
                (260, 220, 180, (232, 232, 232)),
                (1320, 760, 220, (228, 228, 228)),
                (900, 520, 160, (235, 235, 235)),
            ]:
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
            for x, y, s, color in [
                (1180, 180, 150, (226, 226, 226)),
                (260, 620, 190, (224, 224, 224)),
                (820, 760, 120, (232, 232, 232)),
            ]:
                draw.polygon([(x, y), (x + s, y + s * 0.35), (x + s * 0.25, y + s)], fill=color)
        else:  # system_default：浅灰阶，低对比、适合文字卡片
            img = gradient((245, 246, 247), (230, 230, 230))
            draw = ImageDraw.Draw(img)
            # 仅保留低对比大色块；不再画等距竖矩形和短横段。
            for cx, cy, r, color in [
                (1260, 160, 260, (238, 238, 238)),
                (210, 720, 300, (236, 236, 236)),
                (880, 500, 220, (233, 233, 233)),
            ]:
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)
        img.save(path, "PNG")

    def _resolve_background_path(self) -> str:
        ui = self.cfg.get("ui", {}) or {}
        image = str(ui.get("background_image", "") or "")
        if image and os.path.isfile(image):
            return image
        preset = str(ui.get("background_preset", "none") or "none")
        if preset in ("none", "custom"):
            return ""
        return self._background_preset_path(preset)

    def _render_bg_photo(self, path: str, w: int, h: int, mode: str, overlay: int,
                         opts: dict | None = None):
        """返回 tk.PhotoImage 或 None；任何失败都不抛异常。

        背景图直接以不透明像素绘制在内容区 Canvas 图层；文字/按钮仍使用不透明 ttk 样式，不再叠加半透明遮罩。
        """
        if not path or not os.path.isfile(path):
            return None
        w = max(64, int(w))
        h = max(64, int(h))
        opts = opts or {}
        try:
            if self._bg_pil_available():
                from PIL import Image, ImageEnhance, ImageFilter, ImageTk
                img = Image.open(path)
                try:
                    img.seek(0)  # GIF 取首帧
                except Exception:  # noqa: BLE001
                    pass
                img = img.convert("RGB")
                iw, ih = img.size
                blur = max(0, min(12, int(opts.get("blur", 0) or 0)))
                saturation = max(0, min(200, int(opts.get("saturation", 100) or 100)))
                if blur > 0:
                    img = img.filter(ImageFilter.GaussianBlur(radius=blur))
                if saturation != 100:
                    img = ImageEnhance.Color(img).enhance(saturation / 100.0)
                user_scale = max(50, min(200, int(opts.get("scale", 100) or 100))) / 100.0
                ox = int(opts.get("offset_x", 0) or 0)
                oy = int(opts.get("offset_y", 0) or 0)
                base_color = (245, 246, 247)
                canvas = Image.new("RGB", (w, h), base_color)

                if mode == "stretch":
                    nw, nh = max(1, int(w * user_scale)), max(1, int(h * user_scale))
                    tile = img.resize((nw, nh), Image.LANCZOS)
                    canvas.paste(tile, ((w - nw) // 2 + ox, (h - nh) // 2 + oy))
                elif mode == "contain":
                    scale = min(w / iw, h / ih) * user_scale
                    nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
                    tile = img.resize((nw, nh), Image.LANCZOS)
                    canvas.paste(tile, ((w - nw) // 2 + ox, (h - nh) // 2 + oy))
                elif mode == "tile":
                    nw, nh = max(1, int(iw * user_scale)), max(1, int(ih * user_scale))
                    tile = img.resize((nw, nh), Image.LANCZOS)
                    x0 = (-ox) % nw - nw
                    y0 = (-oy) % nh - nh
                    for y in range(y0, h, nh):
                        for x in range(x0, w, nw):
                            canvas.paste(tile, (x, y))
                elif mode == "center":
                    nw, nh = max(1, int(iw * user_scale)), max(1, int(ih * user_scale))
                    tile = img.resize((nw, nh), Image.LANCZOS)
                    canvas.paste(tile, ((w - nw) // 2 + ox, (h - nh) // 2 + oy))
                else:  # cover 填充裁剪
                    scale = max(w / iw, h / ih) * user_scale
                    nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
                    tile = img.resize((nw, nh), Image.LANCZOS)
                    if nw >= w and nh >= h:
                        slack_x, slack_y = nw - w, nh - h
                        left = max(0, min(slack_x, (nw - w) // 2 + ox))
                        top = max(0, min(slack_y, (nh - h) // 2 + oy))
                        canvas.paste(tile.crop((left, top, left + w, top + h)), (0, 0))
                    else:
                        canvas.paste(tile, ((w - nw) // 2 + ox, (h - nh) // 2 + oy))

                # 图片直接作为最终不透明像素输出：不做半透明叠加，也不叠深色遮罩。
                return ImageTk.PhotoImage(canvas)
            # 无 Pillow：仅 tkinter 原生 PNG/GIF 原图（不缩放、不遮罩）
            low = path.lower()
            if low.endswith((".png", ".gif")):
                return tk.PhotoImage(file=path)
            return None
        except Exception:  # noqa: BLE001
            return None

    def _set_page_bg_image(self, key: str, photo) -> None:
        """把背景画在页面内容 Label 上；卡片/面板自身仍使用不透明底色。"""
        canvas = self.page_canvases.get(key)
        bg_item = self.page_bg_items.get(key)
        inner = self.page_inners.get(key)
        try:
            if isinstance(inner, BgHostLabel):
                inner.configure(image=photo or "")
            elif canvas is not None and bg_item is not None:
                canvas.itemconfigure(bg_item, image=photo or "")
            # 版本页游戏面板本身也是背景宿主，需要同步同一张图；内部卡片仍保持不透明底色。
            if key == "versions" and hasattr(self, "version_panels"):
                game_panel = self.version_panels.get("game")
                if isinstance(game_panel, BgHostLabel):
                    game_panel.configure(image=photo or "")
            # 首页右侧状态区也共用同一背景图层；其内部卡片仍保持实色卡底。
            if key == "home" and hasattr(self, "home_right_frame"):
                self.home_right_frame.configure(image=photo or "")
        except Exception:  # noqa: BLE001
            pass

    def _apply_bg_to_page(self, key: str) -> bool:
        inner = self.page_inners.get(key)
        if inner is None or key in self._bg_rendering:
            return False
        # r7.8：滚轮/拖动期间绝不重贴背景（白闪来源之一），登记到停止后统一补一次。
        if getattr(self, "_wheel_scrolling", False) or getattr(self, "_window_moving", False):
            self._bg_skipped_while_scroll += 1
            self._deferred_after_move.add(key)
            return True
        if getattr(self, "_perf_mode", False):
            self._set_page_bg_image(key, None)
            self.bg_photos.pop(key, None)
            getattr(self, "bg_applied_key", {}).pop(key, None)
            return False
        path = self._resolve_background_path()
        if not path:
            self._set_page_bg_image(key, None)
            self.bg_photos.pop(key, None)
            getattr(self, "bg_applied_key", {}).pop(key, None)
            return False
        # 以画布视口尺寸为基准（稳定），并取 inner 实际尺寸的较大值，避免读到
        # 图片刚设置后的瞬态高度；封顶 6000px 防止异常尺寸导致 PIL 长时间缩放。
        canvas = self.page_canvases.get(key)
        w = inner.winfo_width()
        h = inner.winfo_height()
        if canvas is not None:
            w = max(w, canvas.winfo_width())
            h = max(h, canvas.winfo_height())
        if w <= 1:
            w = 1000
        if h <= 1:
            h = 700
        w = min(max(1, int(w)), 6000)
        h = min(max(1, int(h)), 6000)
        # 尺寸量化到 64px 桶：切页前后 inner 高度常差几个像素，量化后命中同一缓存键，
        # 不会因为差几像素就重新解码/缩放背景（否则用户会觉得“切回来背景变了”）。
        w, h = render_pipeline.quantize_size(w, h)
        ui_cfg = self.cfg.get("ui", {}) or {}
        mode = self._bg_mode_key(ui_cfg.get("background_mode", "cover"))

        def _int(key: str, default: int, lo: int, hi: int) -> int:
            try:
                return max(lo, min(hi, int(float(ui_cfg.get(key, default) or default))))
            except Exception:  # noqa: BLE001
                return default

        bg_opts = {
            "scale": _int("background_scale", 100, 50, 200),
            "offset_x": _int("background_offset_x", 0, -100, 100),
            "offset_y": _int("background_offset_y", 0, -100, 100),
            "blur": _int("background_blur", 0, 0, 12),
            "saturation": _int("background_saturation", 100, 0, 200),
        }
        cache_key = (path, w, h, mode, tuple(sorted(bg_opts.items())))
        if getattr(self, "bg_applied_key", {}).get(key) == cache_key and self.bg_photos.get(key) is not None:
            # 同尺寸同参数已经画在页面上：切页直接复用，不重设图元、不触发背景层重绘。
            return True
        cached = self._bg_photo_cache.get(cache_key)
        if cached is not None:
            self.bg_photos[key] = cached
            self._set_page_bg_image(key, cached)
            self.bg_applied_key[key] = cache_key
            self.root.after_idle(lambda k=key: self._redraw_page_now(k))
            return True
        self._bg_rendering.add(key)
        try:
            photo = self._render_bg_photo(path, w, h, mode, 0, bg_opts)
            if photo is None:
                self._set_page_bg_image(key, None)
                self.bg_photos.pop(key, None)
                getattr(self, "bg_applied_key", {}).pop(key, None)
                return False
            self._bg_photo_cache[cache_key] = photo
            if len(self._bg_photo_cache) > 8:
                oldest = next(iter(self._bg_photo_cache))
                self._bg_photo_cache.pop(oldest, None)
            self.bg_photos[key] = photo
            self._set_page_bg_image(key, photo)
            self.bg_applied_key[key] = cache_key
            self.root.after_idle(lambda k=key: self._redraw_page_now(k))
            return True
        finally:
            self._bg_rendering.discard(key)

    def _apply_background_all(self) -> None:
        for key in self.page_inners.keys():
            self._apply_bg_to_page(key)
        # r5：自定义背景图同时联动卡片/面板底色；清除背景或切回白底时恢复默认实色。
        self._apply_card_tint()
        # r6：在 r5 联动底色上进一步弱化整卡实底，只保留文字/控件局部衬底与描边。
        self._apply_home_glass()

    # r5 背景联动：Tk 原生控件不支持逐控件 alpha，采用“背景图平均色与白色混合”的浅色蒙版，
    # 让卡片/面板底色随背景图变化；清除背景或切回白底主题时恢复 PALETTE 实色。
    CARD_TINT_STYLES = (
        "Card.TFrame", "CardBox.TFrame", "CardTitle.TLabel", "CardMuted.TLabel",
        "Card.TLabel", "HomeBrand.TLabel",
    )

    def _bg_card_tint_color(self, path: str) -> str:
        """从背景图取平均色并与白色按比例混合返回浅色 hex；无 Pillow 时用固定浅灰蓝。"""
        fallback = "#EEF2F6"
        try:
            from PIL import Image
            with Image.open(path) as im:
                im = im.convert("RGB").resize((1, 1))
                r, g, b = im.getpixel((0, 0))

            def mix(c: int) -> int:
                # 约 74% 白 + 26% 背景平均色：可见色调联动，同时保证深色背景上文字可读。
                return int(round(255 * 0.74 + c * 0.26))

            return "#%02X%02X%02X" % (mix(r), mix(g), mix(b))
        except Exception:  # noqa: BLE001
            return fallback

    def _apply_card_tint(self) -> None:
        """按当前自定义背景图刷新卡片/面板底色；无自定义图时恢复主题实色。"""
        try:
            style = ttk.Style()
            ui = self.cfg.get("ui", {}) or {}
            custom = str(ui.get("background_image", "") or "")
            active = bool(custom) and os.path.isfile(custom)
            if active:
                # r7.3：优先复用首页自适应蓝调面板色；采样失败时再回退旧的浅灰蓝混色。
                palette = self._home_glass_palette(custom)
                tint = palette["panel"] if palette else self._bg_card_tint_color(custom)
                for name in self.CARD_TINT_STYLES:
                    try:
                        style.configure(name, background=tint)
                    except Exception:  # noqa: BLE001
                        pass
                if hasattr(self, "home_left_frame"):
                    self.home_left_frame.configure(bg=tint)
                if hasattr(self, "home_avatar_canvas"):
                    self.home_avatar_canvas.configure(bg=tint)
            else:
                for name in self.CARD_TINT_STYLES:
                    try:
                        style.configure(name, background=PALETTE["card"])
                    except Exception:  # noqa: BLE001
                        pass
                if hasattr(self, "home_left_frame"):
                    self.home_left_frame.configure(bg=PALETTE["pale"])
                if hasattr(self, "home_avatar_canvas"):
                    self.home_avatar_canvas.configure(bg=PALETTE["card"])
        except Exception:  # noqa: BLE001 - 样式刷新失败不阻断背景应用
            pass

    # r6 背景可读性：Tk 原生控件没有逐控件真透明能力，以下方案用“背景平均色采样 +
    # 弱混色面板 + 局部实色衬底/描边”模拟玻璃感；背景图可在卡片间隙、右列宿主层和窗口边距露出。
    @staticmethod
    def _hex_to_rgb(value: str) -> tuple[int, int, int]:
        text = str(value or "#EEF2F6").strip().lstrip("#")
        if len(text) == 3:
            text = "".join(ch * 2 for ch in text)
        try:
            return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
        except Exception:  # noqa: BLE001
            return (238, 242, 246)

    @staticmethod
    def _rgb_to_hex(r: int, g: int, b: int) -> str:
        return "#%02X%02X%02X" % (
            max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b)))
        )

    @classmethod
    def _mix_rgb(cls, a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
        t = max(0.0, min(1.0, float(t)))
        return tuple(int(round(a[i] * (1.0 - t) + b[i] * t)) for i in range(3))  # type: ignore[return-value]

    @classmethod
    def _mix_hex(cls, a: str, b: str, t: float) -> str:
        return cls._rgb_to_hex(*cls._mix_rgb(cls._hex_to_rgb(a), cls._hex_to_rgb(b), t))

    @staticmethod
    def _luminance_rgb(rgb: tuple[int, int, int]) -> float:
        r, g, b = rgb
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    def _bg_average_rgb(self, path: str) -> tuple[int, int, int] | None:
        try:
            from PIL import Image
            with Image.open(path) as im:
                im = im.convert("RGB").resize((1, 1))
                return im.getpixel((0, 0))
        except Exception:  # noqa: BLE001
            return None

    def _home_glass_palette(self, path: str) -> dict | None:
        rgb = self._bg_average_rgb(path)
        if rgb is None:
            return None
        dark = self._luminance_rgb(rgb) < 128.0
        if dark:
            # r7.3：用深蓝灰基色替代中性灰，并降低基色占比，让自定义蓝白背景的
            # 平均色/色相更多进入卡片实色底板；Tk 无控件真 alpha，这里仍是实色混色模拟。
            base = (12, 25, 44)
            panel = self._mix_rgb(rgb, base, 0.42)
            chip = self._mix_rgb(rgb, base, 0.60)
            border = self._mix_rgb(panel, (255, 255, 255), 0.18)
            return {
                "dark": True,
                "panel": self._rgb_to_hex(*panel),
                "chip": self._rgb_to_hex(*chip),
                "text": "#F4F6F8",
                "muted": "#C8CFD7",
                "border": self._rgb_to_hex(*border),
                "bar": self._rgb_to_hex(*panel),
                "bar_text": "#F4F6F8",
                "bar_muted": "#C8CFD7",
                "log_bg": self._rgb_to_hex(*chip),
                "log_fg": "#F4F6F8",
            }
        # 浅色背景：用冷白蓝基色替代纯白，降低白色覆盖比例，避免蓝白动漫图被压成灰白。
        base = (238, 244, 252)
        panel = self._mix_rgb(rgb, base, 0.34)
        chip = self._mix_rgb(rgb, base, 0.56)
        border = self._mix_rgb(panel, (31, 45, 64), 0.16)
        return {
            "dark": False,
            "panel": self._rgb_to_hex(*panel),
            "chip": self._rgb_to_hex(*chip),
            "text": "#1B1B1B",
            "muted": "#5B6470",
            "border": self._rgb_to_hex(*border),
            "bar": self._rgb_to_hex(*panel),
            "bar_text": "#1B1B1B",
            "bar_muted": "#5B6470",
            "log_bg": self._rgb_to_hex(*chip),
            "log_fg": "#1B1B1B",
        }

    def _apply_home_glass(self) -> None:
        try:
            style = ttk.Style()
            path = self._resolve_background_path()
            if not path:
                self._reset_home_glass(style)
                return
            pal = self._home_glass_palette(path)
            if pal is None:
                self._reset_home_glass(style)
                return
            # 卡片/标题/正文/品牌字：弱面板 + 自适应前景；CardMuted 用次级文字色。
            for name in self.CARD_TINT_STYLES:
                try:
                    if name in ("CardTitle.TLabel", "Card.TLabel", "HomeBrand.TLabel"):
                        style.configure(name, background=pal["panel"], foreground=pal["text"])
                    elif name == "CardMuted.TLabel":
                        style.configure(name, background=pal["panel"], foreground=pal["muted"])
                    else:
                        style.configure(name, background=pal["panel"])
                except Exception:  # noqa: BLE001
                    pass
            # 卡片外框同步使用与面板同色系的细描边，避免深色面板上残留默认浅灰边框。
            try:
                style.configure("CardBox.TFrame", background=pal["panel"], bordercolor=pal["border"])
            except Exception:  # noqa: BLE001
                pass
            if hasattr(self, "home_left_frame"):
                self.home_left_frame.configure(bg=pal["panel"])
            if hasattr(self, "home_avatar_canvas"):
                self.home_avatar_canvas.configure(bg=pal["panel"])
            # 日志文本：局部强衬底，保证等宽日志不与背景混在一起。
            if hasattr(self, "log_text"):
                self.log_text.configure(
                    bg=pal["log_bg"], fg=pal["log_fg"], insertbackground=pal["log_fg"],
                    selectbackground=pal["panel"], selectforeground=pal["text"],
                )
            # 底栏：条带弱面板；状态文字用局部 chip 衬底，脚注用次级色。
            try:
                style.configure("BottomBar.TFrame", background=pal["bar"])
            except Exception:  # noqa: BLE001
                pass
            try:
                style.configure("StatusBar.TLabel", background=pal["chip"], foreground=pal["bar_text"])
            except Exception:  # noqa: BLE001
                pass
            try:
                style.configure("BottomHint.TLabel", background=pal["bar"], foreground=pal["bar_muted"])
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001 - 样式刷新失败不阻断背景应用
            pass

    def _reset_home_glass(self, style: ttk.Style) -> None:
        rice = PALETTE.get("rice") or PALETTE["pale"]
        try:
            for name in self.CARD_TINT_STYLES:
                if name in ("CardTitle.TLabel", "Card.TLabel", "HomeBrand.TLabel"):
                    style.configure(name, background=PALETTE["card"], foreground=PALETTE["text"])
                elif name == "CardMuted.TLabel":
                    style.configure(name, background=PALETTE["card"], foreground=PALETTE["muted"])
                else:
                    style.configure(name, background=PALETTE["card"])
            style.configure("BottomBar.TFrame", background=rice)
            style.configure("StatusBar.TLabel", background=rice, foreground=PALETTE["text"])
            style.configure("BottomHint.TLabel", background=rice, foreground=PALETTE["muted"])
        except Exception:  # noqa: BLE001
            pass
        if hasattr(self, "log_text"):
            try:
                self.log_text.configure(
                    bg=PALETTE["pale"], fg=PALETTE["text"], insertbackground=PALETTE["text"]
                )
            except Exception:  # noqa: BLE001
                pass
        if hasattr(self, "home_left_frame"):
            try:
                self.home_left_frame.configure(bg=PALETTE["pale"])
            except Exception:  # noqa: BLE001
                pass
        if hasattr(self, "home_avatar_canvas"):
            try:
                self.home_avatar_canvas.configure(bg=PALETTE["card"])
            except Exception:  # noqa: BLE001
                pass

    def _schedule_bg_apply(self, key: str, *, immediate: bool = False) -> None:
        if getattr(self, "_perf_mode", False):
            return
        old = self._bg_after.get(key)
        if old is not None:
            try:
                self.root.after_cancel(old)
            except Exception:  # noqa: BLE001
                pass
        if immediate:
            try:
                # 缓存命中时同步复用，避免切页后等 120ms 才出现背景；未命中再走延迟兜底。
                if self._apply_bg_to_page(key):
                    return
            except Exception:  # noqa: BLE001
                pass
        self._bg_after[key] = self.root.after(120, lambda k=key: self._apply_bg_to_page(k))

    def _schedule_bg_apply_all(self) -> None:
        if self._bg_all_after is not None:
            try:
                self.root.after_cancel(self._bg_all_after)
            except Exception:  # noqa: BLE001
                pass
        self._bg_all_after = self.root.after(150, self._apply_background_all)

    def _restore_background(self) -> None:
        path = str(self.cfg.get("ui", {}).get("background_image", "") or "")
        if path and not os.path.isfile(path):
            # 图片被移动/删除：优雅回退默认背景，清除失效路径并提示，不崩溃
            self.cfg.setdefault("ui", {})["background_image"] = ""
            try:
                cfg_mod.save_config(self.cfg)
            except Exception:  # noqa: BLE001
                pass
            self.root.after(300, lambda: self._log(f"背景图不存在，已回退默认背景：{path}"))
            if hasattr(self, "bg_path_var"):
                self.bg_path_var.set("")
            return
        if path:
            self.root.after(300, self._apply_background_all)

    def on_pick_background(self) -> None:
        pil_available = self._bg_pil_available()
        if pil_available:
            filetypes = [
                ("图片文件", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"),
                ("所有文件", "*.*"),
            ]
        else:
            filetypes = [
                ("PNG/GIF（当前未安装 Pillow）", "*.png *.gif"),
                ("所有文件", "*.*"),
            ]
        path = filedialog.askopenfilename(
            title="选择背景图片（仅保存本地绝对路径，不会复制进启动器包）",
            filetypes=filetypes)
        if not path:
            return
        if not os.path.isfile(path):
            messagebox.showerror("背景图无效", "所选文件不存在，请重新选择。")
            return
        if not pil_available and os.path.splitext(path)[1].lower() not in (".png", ".gif"):
            messagebox.showwarning(
                "背景格式暂不支持",
                "当前未安装 Pillow，JPG/JPEG/WebP/BMP 等格式无法作为背景加载。"
                "请选择 PNG/GIF，或先执行 pip install Pillow 后再使用完整格式。",
            )
            return
        if pil_available:
            try:
                from PIL import Image

                with Image.open(path) as img:
                    img.verify()
            except Exception:  # noqa: BLE001
                messagebox.showerror("背景图无效", "无法读取所选图片，请选择有效的 JPG/PNG/WebP/BMP/GIF 文件。")
                return
        self.cfg.setdefault("ui", {})["background_image"] = path
        self.cfg["ui"]["background_preset"] = "custom"
        cfg_mod.save_config(self.cfg)
        self.bg_path_var.set(path)
        if hasattr(self, "bg_preset_var"):
            self.bg_preset_var.set(self._bg_preset_label("custom"))
        self._apply_background_all()
        _mode = self._bg_mode_label(self.cfg["ui"].get("background_mode", "cover"))
        self.bg_status_var.set(f"已应用背景图：{os.path.basename(path)}（模式：{_mode}）。")
        self._log(f"已设置背景图：{path}")

    def on_clear_background(self) -> None:
        self.cfg.setdefault("ui", {})["background_image"] = ""
        self.cfg["ui"]["background_preset"] = "none"
        cfg_mod.save_config(self.cfg)
        self.bg_path_var.set("")
        if hasattr(self, "bg_preset_var"):
            self.bg_preset_var.set(self._bg_preset_label("none"))
        self._apply_background_all()
        self.bg_status_var.set("已清除自定义图片，回到基础纯色背景。")
        self._log("已清除自定义背景图。")

    def _on_bg_preset_changed(self) -> None:
        key = self._bg_preset_key(self.bg_preset_var.get())
        if key == "custom":
            # 自定义项本身不产生图片；立即打开文件选择，取消则回退到当前预设。
            previous = str(self.cfg.get("ui", {}).get("background_preset", "none") or "none")
            self.bg_preset_var.set(self._bg_preset_label(previous))
            self.on_pick_background()
            return
        self.cfg.setdefault("ui", {})["background_preset"] = key
        self.cfg["ui"]["background_image"] = ""
        cfg_mod.save_config(self.cfg)
        if hasattr(self, "bg_path_var"):
            self.bg_path_var.set("")
        self._apply_background_all()
        self.bg_status_var.set(f"已应用内置背景预设：{self._bg_preset_label(key)}。")

    def _apply_system_default_background(self) -> None:
        self.cfg.setdefault("ui", {})["background_preset"] = "system_default"
        self.cfg["ui"]["background_image"] = ""
        defaults = {
            "background_mode": "cover",
            "background_scale": 100,
            "background_offset_x": 0,
            "background_offset_y": 0,
            "background_blur": 0,
            "background_saturation": 100,
        }
        self.cfg["ui"].update(defaults)
        cfg_mod.save_config(self.cfg)
        if hasattr(self, "bg_preset_var"):
            self.bg_preset_var.set(self._bg_preset_label("system_default"))
        if hasattr(self, "bg_path_var"):
            self.bg_path_var.set("")
        for var_name, value in [
            ("bg_mode_var", self._bg_mode_label("cover")),
            ("bg_scale_var", 100),
            ("bg_offset_x_var", 0), ("bg_offset_y_var", 0), ("bg_blur_var", 0),
            ("bg_saturation_var", 100),
        ]:
            if hasattr(self, var_name):
                getattr(self, var_name).set(value)
        for var_name, text in [
            ("bg_scale_value_var", "100%"), ("bg_offset_x_value_var", "0px"),
            ("bg_offset_y_value_var", "0px"), ("bg_blur_value_var", "0"),
            ("bg_saturation_value_var", "100%"),
        ]:
            if hasattr(self, var_name):
                getattr(self, var_name).set(text)
        self._apply_background_all()
        self.bg_status_var.set("已恢复系统默认浅灰阶背景与默认背景参数。")

    def _on_bg_mode(self) -> None:
        key = self._bg_mode_key(self.bg_mode_var.get())
        self.cfg.setdefault("ui", {})["background_mode"] = key
        cfg_mod.save_config(self.cfg)
        self._apply_background_all()
        self.bg_status_var.set(f"背景显示模式已切换为：{self._bg_mode_label(key)}。")

    def _schedule_bg_save(self) -> None:
        if self._bg_save_after is not None:
            try:
                self.root.after_cancel(self._bg_save_after)
            except Exception:  # noqa: BLE001
                pass
        self._bg_save_after = self.root.after(400, lambda: cfg_mod.save_config(self.cfg))

    def _on_bg_setting_change(self, key: str, value: str, value_var: tk.StringVar | None = None,
                              suffix: str = "") -> None:
        try:
            num = int(round(float(value)))
        except Exception:  # noqa: BLE001
            return
        limits = {
            "background_scale": (50, 200),
            "background_offset_x": (-100, 100),
            "background_offset_y": (-100, 100),
            "background_blur": (0, 12),
            "background_saturation": (0, 200),
        }
        lo, hi = limits.get(key, (0, 100))
        num = max(lo, min(hi, num))
        self.cfg.setdefault("ui", {})[key] = num
        var_map = {
            "background_scale": getattr(self, "bg_scale_var", None),
            "background_offset_x": getattr(self, "bg_offset_x_var", None),
            "background_offset_y": getattr(self, "bg_offset_y_var", None),
            "background_blur": getattr(self, "bg_blur_var", None),
            "background_saturation": getattr(self, "bg_saturation_var", None),
        }
        if var_map.get(key) is not None:
            var_map[key].set(float(num))
        if value_var is not None:
            value_var.set(f"{num}{suffix}")
        self._schedule_bg_save()
        self._schedule_bg_apply_all()

    def _reset_bg_settings(self) -> None:
        defaults = {
            "background_mode": "cover",
            "background_scale": 100,
            "background_offset_x": 0,
            "background_offset_y": 0,
            "background_blur": 0,
            "background_saturation": 100,
        }
        self.cfg.setdefault("ui", {}).update(defaults)
        if hasattr(self, "bg_mode_var"):
            self.bg_mode_var.set(self._bg_mode_label(defaults["background_mode"]))
        for var_name, value in [
            ("bg_scale_var", 100),
            ("bg_offset_x_var", 0), ("bg_offset_y_var", 0), ("bg_blur_var", 0),
            ("bg_saturation_var", 100),
        ]:
            if hasattr(self, var_name):
                getattr(self, var_name).set(float(value))
        for var_name, text in [
            ("bg_scale_value_var", "100%"), ("bg_offset_x_value_var", "0px"),
            ("bg_offset_y_value_var", "0px"), ("bg_blur_value_var", "0"),
            ("bg_saturation_value_var", "100%"),
        ]:
            if hasattr(self, var_name):
                getattr(self, var_name).set(text)
        cfg_mod.save_config(self.cfg)
        self._apply_background_all()
        self.bg_status_var.set("背景参数已重置；图片路径保留，可点“清除背景图”移除图片。")

    # ---------------- 本地背景音乐 ----------------

    def _music_cfg(self) -> dict:
        return self.cfg.setdefault("music", {})

    def _save_music_cfg(self) -> None:
        try:
            cfg_mod.save_config(self.cfg)
        except Exception as exc:  # noqa: BLE001
            self._log(f"音乐设置保存失败：{type(exc).__name__}: {exc}")

    def _restore_music_settings(self) -> None:
        if not hasattr(self, "music_player") or not hasattr(self, "music_enabled_var"):
            return
        mcfg = self._music_cfg()
        files = [str(p) for p in (mcfg.get("files") or []) if p and os.path.isfile(str(p))]
        self.music_player.set_playlist(files)
        self.music_player.set_mode(str(mcfg.get("mode", "list_loop")))
        self.music_player.set_volume(int(mcfg.get("volume", 40) or 40))
        self.music_enabled_var.set(bool(mcfg.get("enabled", False)))
        self.music_files_var.set("；".join(files))
        self.music_volume_var.set(float(mcfg.get("volume", 40) or 40))
        self.music_volume_value_var.set(f"{int(mcfg.get('volume', 40) or 40)}%")
        mode = str(mcfg.get("mode", "list_loop"))
        self.music_mode_var.set(music_mod.MODE_LABELS.get(mode, music_mod.MODE_LABELS["list_loop"]))
        self._refresh_music_status()

    def _refresh_music_status(self) -> None:
        if hasattr(self, "music_status_var") and hasattr(self, "music_player"):
            self.music_status_var.set(self.music_player.status_text())

    def _on_music_enabled(self) -> None:
        enabled = bool(self.music_enabled_var.get())
        self._music_cfg()["enabled"] = enabled
        self._save_music_cfg()
        if not enabled and hasattr(self, "music_player"):
            self.music_player.stop()
        self._refresh_music_status()

    def _on_pick_music(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择本地音频文件（不会上传或打包）",
            filetypes=[("音频文件", "*.mp3 *.wav *.ogg *.flac *.m4a *.aac"),
                       ("MP3/WAV/OGG", "*.mp3 *.wav *.ogg"),
                       ("所有文件", "*.*")])
        if not paths:
            return
        files = [os.path.abspath(p) for p in paths if os.path.isfile(p)]
        if not files:
            messagebox.showwarning("音频文件无效", "没有选择到存在的音频文件。")
            return
        mcfg = self._music_cfg()
        mcfg["files"] = files
        mcfg["enabled"] = True
        self.music_enabled_var.set(True)
        self.music_files_var.set("；".join(files))
        self._save_music_cfg()
        if hasattr(self, "music_player"):
            self.music_player.set_playlist(files)
        self._refresh_music_status()
        self._log(f"已选择 {len(files)} 个本地音频文件；默认不自动播放。")

    def _on_music_volume(self, value: str) -> None:
        try:
            pct = max(0, min(100, int(round(float(value)))))
        except Exception:  # noqa: BLE001
            return
        self.music_volume_value_var.set(f"{pct}%")
        self._music_cfg()["volume"] = pct
        if hasattr(self, "music_player"):
            self.music_player.set_volume(pct)
        self._save_music_cfg()

    def _on_music_mode(self) -> None:
        label = self.music_mode_var.get()
        key = next((k for k, text in music_mod.MODE_LABELS.items() if text == label), "list_loop")
        self._music_cfg()["mode"] = key
        if hasattr(self, "music_player"):
            self.music_player.set_mode(key)
        self._save_music_cfg()
        self._refresh_music_status()

    def _toggle_music_play(self) -> None:
        if not bool(self.music_enabled_var.get()):
            messagebox.showinfo("背景音乐未启用", "请先勾选“启用背景音乐功能”，再选择音频并播放。")
            return
        if not hasattr(self, "music_player"):
            return
        ok = self.music_player.toggle_play_pause()
        if not ok and not self.music_player.available():
            messagebox.showinfo("音频后端不可用", self.music_player.backend_label())
        self._refresh_music_status()

    def _next_music(self) -> None:
        if not hasattr(self, "music_player"):
            return
        self.music_player.next()
        self._refresh_music_status()

    def _stop_music(self) -> None:
        if hasattr(self, "music_player"):
            self.music_player.stop()
        self._refresh_music_status()

    # ---------------- 顶栏/首页摘要 ----------------

    @staticmethod
    def _auth_mode_label(mode: str) -> str:
        # 离线模式状态标识使用英文；界面说明文字仍保持中文。
        return {"offline": "Offline", "microsoft": "正版", "external": "外置"}.get(mode, mode or "未知")

    @staticmethod
    def _valid_offline_username(name: str) -> bool:
        return bool(name) and bool(OFFLINE_USERNAME_RE.fullmatch(name))

    @staticmethod
    def _source_label(source: str) -> str:
        return {"official": "官方源", "bmclapi": "BMCLAPI 镜像"}.get(source, source or "未知源")

    def _update_top_status(self) -> None:
        try:
            inst = cfg_mod.get_active_instance(self.cfg)
            acc = cfg_mod.get_active_account(self.cfg)
            auth = self.cfg.get("auth", {}) or {}
            mode = acc.get("mode") or auth.get("mode", "offline")
            mode_label = self._auth_mode_label(mode)
            if hasattr(self, "hero_inst_var"):
                self.hero_inst_var.set(f"{inst.get('name', '—')}（{inst.get('id', 'default')}）")
            if hasattr(self, "hero_acc_var"):
                if acc and acc.get("name"):
                    self.hero_acc_var.set(f"{acc.get('name')} [{mode_label}]")
                else:
                    self.hero_acc_var.set("未设置账户")
            self._update_home_accounts(acc, mode, auth)
            # 状态文案变化属于内容层变更：登记脏标记（管线合并后的那一帧就是真值）。
            self._mark_render("content", "top_status")
        except Exception:  # noqa: BLE001
            pass

    def _home_identity(self, acc: dict | None, mode: str, auth: dict) -> tuple[bool, str, str]:
        """返回首页账户卡的真实身份 ``(是否已创建/登录, 角色名, UUID)``。

        离线账户必须在 ``accounts`` 中存在且 mode=offline，避免删除账户后
        ``auth.offline_username`` 残留导致首页仍显示旧角色；外置/微软以令牌+用户名为准。
        """
        auth = auth or {}
        ext = auth.get("external", {}) or {}
        ms = auth.get("microsoft", {}) or {}
        acc = acc or {}
        if mode == "microsoft":
            if ms.get("access_token") and ms.get("username"):
                return True, str(ms.get("username") or ""), str(
                    ms.get("profile_uuid") or ms.get("uuid") or acc.get("uuid") or "")
            return False, "", ""
        if mode == "external":
            if ext.get("access_token") and ext.get("username"):
                return True, str(ext.get("username") or ""), str(
                    ext.get("profile_uuid") or ext.get("uuid") or acc.get("uuid") or "")
            return False, "", ""
        # offline
        if acc.get("mode") == "offline" and acc.get("name"):
            return True, str(acc.get("name") or ""), str(
                acc.get("uuid") or auth.get("offline_uuid") or "")
        return False, "", ""

    def _home_account_info_line(self, mode: str, identity: bool, card_name: str,
                                 card_uuid: str) -> str:
        """角色名下方第一行：账户类型 + UUID；绝不包含实例名/default。"""
        if not identity:
            if mode == "external":
                return "尚未登录外置账户"
            if mode == "microsoft":
                return "尚未登录微软账户"
            return "尚未创建账户"
        if mode == "external":
            base = ui_text.ACCT_INFO_EXTERNAL
        elif mode == "microsoft":
            base = ui_text.ACCT_INFO_MICROSOFT
        else:
            base = ui_text.ACCT_INFO_OFFLINE
        short = ui_text.short_uuid(card_uuid)
        if short:
            return f"{base} · {ui_text.ACCT_UUID_SHORT_FMT.format(short=short)}"
        return f"{base} · {ui_text.ACCT_UUID_NONE}"

    def _update_home_accounts(self, acc: dict | None = None, mode: str | None = None,
                              auth: dict | None = None) -> None:
        if not hasattr(self, "home_account_buttons"):
            return
        auth = auth if auth is not None else (self.cfg.get("auth", {}) or {})
        acc = acc if acc is not None else cfg_mod.get_active_account(self.cfg)
        mode = mode or acc.get("mode") or auth.get("mode", "offline")
        ext = auth.get("external", {}) or {}
        ms = auth.get("microsoft", {}) or {}
        active_name = (acc or {}).get("name") or ""
        # 首页头像下展示“当前选中的登录方式”的账户信息；实际启动账户仍以 active account 为准。
        if mode == "microsoft":
            display_name = ms.get("username") if ms.get("access_token") else ""
            empty_name = "未登录/未设置微软正版账户"
        elif mode == "external":
            display_name = ext.get("username") if ext.get("access_token") else ""
            empty_name = "未登录/未设置外置账户"
        else:
            display_name = active_name if (acc or {}).get("mode") == "offline" else (auth.get("offline_username") or "")
            empty_name = "未登录/未设置离线用户名"
        # 图1：三个登录按钮保持短标签（离线登录 / 正版登录 / 外置登录），只切换选中样式；
        # 长状态文案仍写入 home_account_status_var（主卡不单独占行，保留给刷新逻辑/其它入口）。
        for key, btn in self.home_account_buttons.items():
            if btn is not None:
                btn.configure(style="ModeActive.TButton" if key == mode else "Mode.TButton")
        if hasattr(self, "home_account_name_var"):
            self.home_account_name_var.set(display_name or empty_name)
        # r5：账户卡头部大标题只显示真实角色名；无账户时显示模式感知占位，绝不回退品牌名 Qingyao。
        identity, card_name, card_uuid = self._home_identity(acc, mode, auth)
        if hasattr(self, "home_hero_name_var"):
            if identity:
                self.home_hero_name_var.set(card_name)
            elif mode == "external":
                self.home_hero_name_var.set(ui_text.ACCT_EMPTY_EXTERNAL)
            elif mode == "microsoft":
                self.home_hero_name_var.set(ui_text.ACCT_EMPTY_MICROSOFT)
            else:
                self.home_hero_name_var.set(ui_text.ACCT_EMPTY_OFFLINE)
        # r5：角色名下方第一行只放账户类型 + UUID；彻底不出现实例名或 default 字样。
        if hasattr(self, "home_hero_sub_var"):
            self.home_hero_sub_var.set(
                self._home_account_info_line(mode, identity, card_name, card_uuid))
        if hasattr(self, "home_account_status_var"):
            if mode == "offline":
                status = "离线账户可直接用于启动；UUID 由用户名按固定算法生成。" if display_name else "尚未设置离线用户名，可在账户页添加。"
            elif mode == "external":
                status = "外置 Yggdrasil 已登录；启动时注入 authlib-injector。" if ext.get("access_token") else "外置登录未完成；需服务器地址、账号密码和 agent jar。"
            elif mode == "microsoft":
                status = "微软正版已登录；启动时使用 MSA 令牌。" if ms.get("access_token") else "未登录；点击下方按钮打开微软登录窗口。"
            else:
                status = "当前账户状态未知，请在账户页检查。"
            self.home_account_status_var.set(status)
        if hasattr(self, "home_offline_user_var"):
            self._sync_home_account_fields(mode)
        self._refresh_home_avatar(acc, mode)

    def _home_light_signature(self) -> tuple:
        """首页 light 同步所依赖的本地状态签名；仅用于避免无变化时重复写诊断阶段。

        注意：它不替代 ``_update_home_summary/_update_top_status/_sync_launch_buttons``，
        即使签名未变，切回首页时仍保留这些必要字段同步，避免漏刷真实状态。
        """
        try:
            inst = cfg_mod.get_active_instance(self.cfg) or {}
            acc = cfg_mod.get_active_account(self.cfg) or {}
            auth = self.cfg.get("auth", {}) or {}
            ext = auth.get("external", {}) or {}
            ms = auth.get("microsoft", {}) or {}
            launch = self.cfg.get("launch", {}) or {}
            java_cfg = self.cfg.get("java", {}) or {}
            loader_var = getattr(self, "loader_var", None)
            launch_status_var = getattr(self, "launch_status_var", None)
            home_method_var = getattr(self, "home_method_var", None)
            return (
                str(inst.get("id", "")), str(inst.get("name", "")),
                str(acc.get("id", "")), str(acc.get("name", "")),
                str(acc.get("mode", "")), str(acc.get("uuid", "")),
                str(auth.get("mode", "")),
                str(ext.get("username", "")),
                str(ext.get("profile_uuid") or ext.get("uuid") or ""),
                bool(ext.get("access_token")),
                str(ms.get("username", "")),
                str(ms.get("profile_uuid") or ms.get("uuid") or ""),
                bool(ms.get("access_token")),
                str(self._selected_version_id() if hasattr(self, "_selected_version_id") else ""),
                int(launch.get("memory_mb", 2048) or 2048),
                str(loader_var.get() if loader_var is not None else ""),
                str(java_cfg.get("path", "") or ""),
                tuple(str(x) for x in (getattr(self, "java_candidates", []) or [])),
                bool(getattr(self, "proc", None)),
                str(launch_status_var.get() if launch_status_var is not None else ""),
                str(home_method_var.get() if home_method_var is not None else ""),
                str((self.cfg.get("ui", {}) or {}).get("theme", "")),
            )
        except Exception:  # noqa: BLE001 - 签名失败时按“有变化”处理，不抑制刷新日志
            return ("__home_light_signature_unavailable__", object())

    def _refresh_home_page(self, light: bool = False) -> None:
        """切回首页时立即用本地缓存恢复账户面板、摘要和几何，不等待网络/鼠标事件。

        ``light=True``（切回已显示过的首页）只刷新只读状态：不改写外置账户/微软登录表单、
        不重新 grid 账户面板、不重复应用缩放与背景引用。旧实现每次切回都跑完整刷新，
        会清空密码框、重排面板、重渲染背景——用户看到的就是“点回去以后全都变了”。
        """
        started = time.perf_counter()
        try:
            if light:
                # _update_top_status() 内部已调用 _update_home_accounts()，这里不再重复刷新账户/头像。
                # r7.4：字段同步仍保留；仅当本地状态签名未变时不重复写 home_refresh_light 诊断阶段。
                light_sig = self._home_light_signature()
                light_unchanged = light_sig == getattr(self, "_home_light_signature_last", None)
                self._update_home_summary()
                self._update_top_status()
                self._sync_launch_buttons()
                if getattr(self, "java_candidates", None):
                    self._update_java_hint()
                if not light_unchanged:
                    self.diag.stage("home_refresh_light", (time.perf_counter() - started) * 1000)
                    self._home_light_signature_last = light_sig
                return
            if hasattr(self, "home_method_var") and hasattr(self, "home_account_panels"):
                mode = self.home_method_var.get() or self.cfg.get("auth", {}).get("mode", "offline")
                panel = self.home_account_panels.get(mode)
                if panel is not None and not panel.winfo_manager():
                    # 仅在面板未布局时重新 grid；已显示时不重复遍历/强制重绘。
                    self._select_home_account_method(mode)
                else:
                    self._sync_home_account_fields(mode)
            # _update_top_status() 内部已调用 _update_home_accounts()，避免同一事件刷新两遍。
            self._update_home_summary()
            self._update_top_status()
            self._sync_launch_buttons()
            if getattr(self, "java_candidates", None):
                self._update_java_hint()
            if not getattr(self, "_perf_mode", False):
                self.root.update_idletasks()
            self._force_page_redraw("home")
            self.diag.stage("home_refresh", (time.perf_counter() - started) * 1000)
            self._home_light_signature_last = self._home_light_signature()
            self.root.after_idle(lambda: self._log_home_visibility("home_refresh"))
        except Exception as exc:  # noqa: BLE001 - 首页刷新失败不能阻断切页
            self.diag.stage("home_refresh", (time.perf_counter() - started) * 1000, ok=False, error=exc)
            self._log(f"首页刷新异常：{type(exc).__name__}: {exc}")
            try:
                if hasattr(self, "home_diag_var"):
                    self.home_diag_var.set(f"首页刷新失败：{type(exc).__name__}；请查看 logs 最新诊断日志")
            except Exception:  # noqa: BLE001
                pass

    def _update_home_summary(self) -> None:
        if not hasattr(self, "home_version_var"):
            return
        try:
            vid = self._selected_version_id()
            # 状态卡「游戏版本」只放值；无版本时为图1的 —。
            self.home_version_var.set(vid or ui_text.STATUS_VERSION_EMPTY)
            mem = int(self.cfg.get("launch", {}).get("memory_mb", 2048) or 2048)
            if hasattr(self, "home_memory_var"):
                # 状态卡标签列已有「内存」，值只放数字+单位，避免重复前缀。
                self.home_memory_var.set(ui_text.STATUS_MEMORY_VALUE_FMT.format(mb=mem))
            if hasattr(self, "home_loader_var"):
                loader_id = getattr(self, "loader_var", None).get() if hasattr(self, "loader_var") else ""
                self.home_loader_var.set(self._loader_foot_label(loader_id))
            if hasattr(self, "home_foot_var"):
                self.home_foot_var.set(self._home_foot_text())
        except Exception:  # noqa: BLE001
            pass

    def _rebuild_home_page(self, reason: str = "manual") -> None:
        """渲染模式切换或首页布局异常后的最小重建：只重建首页，不触碰其他页面。"""
        if "home" not in self.page_inners:
            return
        inner = self.page_inners["home"]
        old_log = ""
        if hasattr(self, "log_text"):
            try:
                old_log = self.log_text.get("1.0", tk.END)
            except Exception:  # noqa: BLE001
                old_log = ""
        for child in list(inner.winfo_children()):
            child.destroy()
        self._build_home_page(inner)
        if old_log and hasattr(self, "log_text"):
            try:
                self.log_text.insert(tk.END, old_log)
                self.log_text.see(tk.END)
            except Exception:  # noqa: BLE001
                pass
        self._refresh_home_page()
        self._force_page_redraw("home")
        try:
            self.diag.stage("home_rebuild", reason=reason)
            self.root.after_idle(lambda: self._log_home_visibility(f"home_rebuild:{reason}"))
        except Exception:  # noqa: BLE001
            pass

    # ---------------- 队列与后台（逻辑保持不变） ----------------

    def _run_bg(self, fn, on_done=None) -> None:
        def worker() -> None:
            try:
                result = fn()
                self.q.put(("bg_done", on_done, result, None))
            except Exception as exc:  # noqa: BLE001
                self.q.put(("bg_done", on_done, None, exc))

        threading.Thread(target=worker, daemon=True).start()

    # ---------------- 下载中心 / 版本安装任务 ----------------

    def _attach_tooltip(self, widget: tk.Widget, text_or_callable) -> None:
        state = {"win": None}

        def _show(_event=None) -> None:
            if state["win"] is not None:
                return
            try:
                text = text_or_callable() if callable(text_or_callable) else text_or_callable
                if not text:
                    return
                tip = self._theme_toplevel(widget)
                tip.wm_overrideredirect(True)
                tip.attributes("-topmost", True)
                x = widget.winfo_rootx() + 10
                y = widget.winfo_rooty() + widget.winfo_height() + 5
                tip.geometry(f"+{x}+{y}")
                tk.Label(tip, text=str(text), bg="#EDEDED", fg="#1B1B1B",
                         padx=8, pady=5, font=FONT_SUB, justify="left").pack()
                state["win"] = tip
            except Exception:  # noqa: BLE001
                state["win"] = None

        def _hide(_event=None) -> None:
            if state["win"] is not None:
                try:
                    state["win"].destroy()
                except Exception:  # noqa: BLE001
                    pass
                state["win"] = None

        widget.bind("<Enter>", _show, add="+")
        widget.bind("<Leave>", _hide, add="+")

    def _latest_download_task_id(self) -> str | None:
        running = [tid for tid, task in self.download_tasks.items()
                   if task.get("status") in ("queued", "running")]
        if running:
            return running[-1]
        if self.download_current_id in self.download_tasks:
            return self.download_current_id
        return next(reversed(self.download_tasks), None)

    def _open_download_center(self) -> None:
        self._download_panel_show()
        self.download_panel_expanded = True
        self.download_detail_frame.pack(fill="x", padx=12, pady=(0, 10))
        self.download_detail_btn.configure(text="收起详情 ▴")
        task_id = self._latest_download_task_id()
        if task_id:
            self.download_current_id = task_id
        self._render_download_panel(task_id)
        self.root.after_idle(lambda: self._force_page_redraw(self.current_page))

    def _toggle_download_center(self) -> None:
        """左下角入口：首次点击展开下载中心，再次点击隐藏整个任务面板。

        隐藏只执行 pack_forget，不取消下载任务；任务状态仍保留在 download_tasks 中。
        """
        if getattr(self, "download_panel_visible", False):
            self._download_panel_hide()
        else:
            self._open_download_center()

    def _go_download_versions_from_center(self) -> None:
        """空状态“去下载游戏版本”：收起下载中心面板并进入版本页，不关闭启动器。"""
        self._download_panel_hide()
        self._show_page("versions")

    def _download_entry_tooltip_text(self) -> str:
        task_id = self._latest_download_task_id()
        task = self.download_tasks.get(task_id) if task_id else None
        if not task:
            return "下载中心：暂无任务；点击可查看空状态并前往版本下载"
        status = self._download_status_text(str(task.get("status") or "queued"))
        loader = "原版" if task.get("loader") == "vanilla" else LOADER_LABELS.get(
            task.get("loader"), task.get("loader", ""))
        parts = [f"{loader} {task.get('version', '')}", status]
        progress = int(task.get("progress") or 0)
        maximum = int(task.get("max") or 0)
        if maximum > 0 and 0 <= progress <= maximum:
            parts.append(f"已处理 {progress}/{maximum}")
        elif progress:
            parts.append(f"已处理 {progress} 个文件/步骤")
        if task.get("current_file"):
            parts.append(str(task["current_file"]))
        return " · ".join(parts)

    def _prefetch_download_entry_icon(self) -> None:
        """下载中心入口图标使用本地镐子（assets/logo/pickaxe.png），无需联网；失败保留文字入口。"""
        try:
            self._pickaxe_photo(22)
            self._update_download_entry(self._latest_download_task_id())
        except Exception:  # noqa: BLE001 - 图标失败不阻塞启动
            pass
        # r5 修复：此处曾残留 self._run_bg(work, done)，但 work/done 未定义，
        # 会在 Tk 回调里抛 NameError: name 'work' is not defined（界面回调异常）。
        # 图标预取是同步本地资源加载，无需后台线程，直接移除该调用。

    def _update_download_entry(self, task: dict | None) -> None:
        # 底栏「下载中心」前的草方块已按用户要求替换为像素风镐子（深墨灰，适配浅底栏）。
        photo = self._pickaxe_photo(22)
        if photo is not None:
            self.download_entry_btn.configure(image=photo, text="下载中心", compound="left")
            self._download_entry_photo = photo
        else:
            self.download_entry_btn.configure(image="", text="↩ 下载中心")

        running = [t for t in self.download_tasks.values()
                   if t.get("status") in ("queued", "running")]
        active_task = task if task and task.get("status") in ("queued", "running") else (running[-1] if running else None)
        if active_task is not None:
            self.download_entry_btn.configure(style="DownloadEntryActive.TButton")
            progress = int(active_task.get("progress") or 0)
            maximum = int(active_task.get("max") or 0)
            if maximum > 0 and 0 <= progress <= maximum:
                badge = f"{min(99, int(progress / maximum * 100))}%"
            elif active_task.get("status") == "queued":
                badge = "待"
            else:
                badge = "…"
            if len(running) > 1:
                badge = f"{len(running)}"
            self.download_entry_badge.configure(text=badge)
            self.download_entry_badge.place(relx=0.70, rely=-0.22, anchor="center")
        else:
            self.download_entry_btn.configure(style="DownloadEntry.TButton")
            self.download_entry_badge.configure(text="")
            self.download_entry_badge.place_forget()

    def _download_panel_show(self) -> None:
        if not getattr(self, "download_panel_visible", False):
            # 先让底部状态栏占据最底边，任务卡再 pack 在它上方。
            self.download_panel.pack(side="bottom", fill="x", after=self.bottom_bar)
            self.download_panel_visible = True
        # 下载详情展开时，让内容区先让出底部空间，避免 Tk 按旧打包顺序把任务面板压缩成 1px。
        if getattr(self, "body_frame", None) is not None:
            self.body_frame.pack_forget()
            self.body_frame.pack(side="top", fill="both", expand=True)
        try:
            self.download_entry_btn.configure(style="DownloadEntryActive.TButton")
        except Exception:  # noqa: BLE001 - 控件尚未构建时不影响面板显示
            pass
        self.root.after_idle(lambda: self._force_page_redraw(self.current_page))

    def _download_panel_hide(self) -> None:
        self.download_panel.pack_forget()
        self.download_panel_visible = False
        self.download_panel_expanded = False
        # 恢复按真实任务状态决定入口样式；隐藏面板不会取消后台任务。
        try:
            self._update_download_entry(self._latest_download_task_id())
        except Exception:  # noqa: BLE001 - 入口图标/任务状态刷新失败不影响隐藏
            try:
                self.download_entry_btn.configure(style="DownloadEntry.TButton")
            except Exception:  # noqa: BLE001
                pass
        self.root.after_idle(lambda: self._force_page_redraw(self.current_page))

    def _hide_download_panel_if_visible(self) -> None:
        """切页/切分类时自动收起下载中心浮层；不取消后台任务。"""
        if getattr(self, "download_panel_visible", False) and hasattr(self, "download_panel"):
            self._download_panel_hide()

    def _toggle_download_panel(self) -> None:
        self.download_panel_expanded = not self.download_panel_expanded
        if self.download_panel_expanded:
            self.download_detail_frame.pack(fill="x", padx=12, pady=(0, 10))
            self.download_detail_btn.configure(text="收起详情 ▴")
            task_id = self.download_current_id
            if task_id:
                self._render_download_panel(task_id)
        else:
            self.download_detail_frame.pack_forget()
            self.download_detail_btn.configure(text="查看详情 ▸")
            if not self.download_tasks.get(self.download_current_id or ""):
                self._download_panel_hide()
        self.root.after_idle(lambda: self._force_page_redraw(self.current_page))

    def _download_status_text(self, status: str) -> str:
        return {
            "waiting": "等待中",
            "running": "下载中",
            "done": "已完成",
            "failed": "失败",
            "skipped": "跳过/已存在",
            "stage": "阶段",
            "success": "已完成",
            "cancelled": "已取消",
        }.get(status, status)

    def _upsert_download_row(self, task_id: str, row_key: str, status: str,
                             name: str, detail: str = "") -> None:
        if not hasattr(self, "download_tree"):
            return
        iid = f"{task_id}:{row_key}"
        values = (self._download_status_text(status), name, detail)
        if self.download_tree.exists(iid):
            self.download_tree.item(iid, values=values, tags=(status,))
        else:
            self.download_tree.insert("", "end", iid=iid, values=values, tags=(status,))
            self.download_tree.see(iid)
        # 防止长时间安装后列表无限增长。
        children = self.download_tree.get_children()
        if len(children) > 240:
            for old in children[: len(children) - 240]:
                self.download_tree.delete(old)

    def _schedule_download_panel_render(self, task_id: str) -> None:
        """下载进度 UI 最多约每 120ms 刷新一次，避免高频回调反复 configure 控件。"""
        if task_id in self._dl_render_after:
            return
        self._dl_render_after[task_id] = self.root.after(
            120, lambda: self._flush_download_panel(task_id)
        )

    def _flush_download_panel(self, task_id: str) -> None:
        self._dl_render_after.pop(task_id, None)
        self._render_download_panel(task_id)

    def _ensure_task_groups(self, task: dict) -> None:
        groups = task.setdefault("groups", {})
        for key, label, desc in DOWNLOAD_STAGE_GROUPS:
            groups.setdefault(key, {"status": "waiting", "detail": "", "files": 0})

    def _classify_download_item(self, text: str = "", path: str = "") -> str:
        blob = f"{text} {path}".lower().replace("\\", "/")
        if any(token in blob for token in ("fabric", "forge", "neoforge", "quilt", "loader")):
            return "loader"
        if "/assets/" in blob or "asset" in blob:
            return "assets"
        if "/libraries/" in blob or "librar" in blob or "dependency" in blob:
            return "libraries"
        if any(token in blob for token in ("install", "解压", "校验", "安装", "完成", "verify", "extract")):
            return "install"
        if any(token in blob for token in ("version", "client", "/versions/", "游戏本体", "minecraft")):
            return "game"
        return "game"

    def _mark_task_group(self, task: dict, key: str, status: str, detail: str = "",
                         increment_files: bool | int = False) -> None:
        self._ensure_task_groups(task)
        group = task["groups"].setdefault(key, {"status": "waiting", "detail": "", "files": 0})
        if status:
            group["status"] = status
        if detail:
            group["detail"] = detail
        if increment_files:
            added = int(increment_files) if isinstance(increment_files, int) else 1
            group["files"] = int(group.get("files") or 0) + max(1, added)

    def _render_download_panel(self, task_id: str | None = None) -> None:
        task_id = task_id or self.download_current_id
        task = self.download_tasks.get(task_id) if task_id else None
        self.download_progress.stop()
        if not task:
            self.download_title_var.set("暂无下载任务")
            self.download_status_badge_var.set("")
            self.download_pct_var.set("")
            self.download_count_var.set("")
            self.download_progress.configure(mode="determinate", value=0, maximum=100)
            self.download_progress_row.pack_forget()
            self.download_actions.pack_forget()
            self.download_retry_btn.configure(state="disabled")
            self.download_cancel_btn.configure(state="disabled")
            self.download_open_btn.configure(state="disabled")
            self.download_detail_btn.configure(text="查看详情 ▸")
            self.download_icon_label.configure(image="", text="⬇")
            self.download_target_var.set("暂无下载任务。新安装的游戏版本、加载器和依赖将写入本启动器专属目录。")
            self.download_current_file_var.set("")
            self.download_stage_row.pack_forget()
            for child in self.download_stage_frame.winfo_children():
                child.destroy()
            self.download_empty_btn.pack(anchor="w", pady=(8, 0))
            self._update_download_entry(None)
            return

        self._ensure_task_groups(task)
        self.download_progress_row.pack(fill="x", pady=(4, 0))
        self.download_actions.pack(side="right", padx=(8, 0))
        status = str(task.get("status") or "queued")
        status_text = self._download_status_text(status)
        loader_label = "原版" if task.get("loader") == "vanilla" else LOADER_LABELS.get(
            task.get("loader"), task.get("loader", ""))
        stage = str(task.get("stage") or "准备中").strip()
        if stage == status_text or stage.startswith(f"{status_text} · "):
            badge_text = stage
        else:
            badge_text = f"{status_text} · {stage}"
        self.download_title_var.set(f"{loader_label} · {task.get('version', '')}")
        self.download_status_badge_var.set(badge_text)

        progress = int(task.get("progress") or 0)
        maximum = int(task.get("max") or 0)
        reliable = maximum > 0 and 0 <= progress <= maximum
        if status == "success":
            pct = 100
            self.download_progress.configure(mode="determinate", value=100, maximum=100)
        elif reliable:
            pct = max(0, min(100, int(progress / maximum * 100)))
            self.download_progress.configure(mode="determinate", value=pct, maximum=100)
        else:
            pct = None
            self.download_progress.configure(mode="indeterminate")
            self.download_progress.start(12)
        self.download_pct_var.set(f"{pct}%" if pct is not None else "进行中")

        count_parts: list[str] = []
        completed_files = int(task.get("completed_files") or 0)
        if reliable:
            count_parts.append(f"已处理 {progress}/{maximum} 个步骤")
        elif progress:
            count_parts.append(f"已处理 {progress} 个文件/步骤（总数未由回调提供）")
        if completed_files and completed_files != progress:
            count_parts.append(f"文件完成 {completed_files}")
        if task.get("failed_files"):
            count_parts.append(f"失败 {task['failed_files']}")
        self.download_count_var.set(" · ".join(count_parts))

        self.download_retry_btn.configure(state="normal" if status == "failed" else "disabled")
        self.download_cancel_btn.configure(
            state="normal" if status in ("queued", "running") else "disabled")
        self.download_open_btn.configure(state="normal" if status == "success" else "disabled")
        self.download_detail_btn.configure(
            text="收起详情 ▴" if self.download_panel_expanded else "查看详情 ▸")

        try:
            icon_name = "mods" if task.get("loader") and task.get("loader") != "vanilla" else "grass"
            photo = mc_icons.icon_photo(task.get("game_dir") or self._current_game_dir(), icon_name, 40)
            if photo is None and getattr(self, "download_entry_icon_path", None):
                photo = mc_icons.load_photo(self.download_entry_icon_path, 40, "grass")
        except Exception:  # noqa: BLE001 - 图标缺失不能影响下载面板
            photo = None
        if photo is not None:
            self.download_icon_label.configure(image=photo, text="")
            self._download_icon_photo = photo
        else:
            self.download_icon_label.configure(image="", text="⬇")

        target = task.get("game_dir") or disk_utils.default_install_dir(self.cfg)
        self.download_target_var.set(f"目标目录：{target}（本启动器专属目录；不写入其他启动器目录）")
        current = task.get("current_file") or ""
        if status == "success":
            current_text = "安装完成；可点击“前往版本选择”查看已安装版本"
        elif status == "failed":
            current_text = current or str(task.get("error") or "下载失败；可点击“重试失败项”")
        elif current:
            current_text = current
        else:
            current_text = "等待回调更新当前文件"
        self.download_current_file_var.set(f"当前文件/阶段：{current_text}")
        self.download_empty_btn.pack_forget()
        self.download_stage_row.pack(fill="x", pady=(0, 6))
        self._update_download_entry(task)
        if self.download_panel_expanded:
            self._render_download_stages(task)

    def _render_download_stages(self, task: dict) -> None:
        for child in self.download_stage_frame.winfo_children():
            child.destroy()
        status_icon = {
            "waiting": ("○", PALETTE["muted"]),
            "running": ("◌", PALETTE["bamboo_d"]),
            "done": ("✓", "#2B2F33"),
            "success": ("✓", "#2B2F33"),
            "failed": ("✕", PALETTE["danger"]),
            "cancelled": ("■", "#3D3D3D"),
            "skipped": ("–", "#3D3D3D"),
        }
        for row_index, (key, label, desc) in enumerate(DOWNLOAD_STAGE_GROUPS):
            group = task.get("groups", {}).get(key, {})
            group_status = str(group.get("status") or "waiting")
            icon, color = status_icon.get(group_status, status_icon["waiting"])
            row = ttk.Frame(self.download_stage_frame, style="Card.TFrame", padding=(8, 6))
            row.grid(row=row_index, column=0, sticky="ew", padx=2, pady=3)
            self.download_stage_frame.columnconfigure(0, weight=1)
            ttk.Label(row, text=icon, width=3, foreground=color,
                      font=("Microsoft YaHei UI", 14, "bold")).pack(side="left")
            title = f"{label}（{int(group.get('files') or 0)} 个文件）"
            ttk.Label(row, text=title, style="CardTitle.TLabel", width=18, anchor="w").pack(side="left")
            ttk.Label(row, text=self._download_status_text(group_status), width=8,
                      foreground=color, anchor="w").pack(side="left")
            detail = str(group.get("detail") or desc)
            ttk.Label(row, text=detail, style="CardMuted.TLabel", wraplength=760,
                      justify="left").pack(side="left", fill="x", expand=True, padx=(8, 0))

    def _open_downloaded_version(self) -> None:
        self._show_page("instances")
        try:
            self.refresh_version_sources()
        except Exception:  # noqa: BLE001 - 页面切换后刷新失败不应阻断
            pass
        self._log("已打开版本选择页；新安装版本位于本启动器专属目录。")

    def _install_dir_choices(self) -> list[str]:
        """安装弹窗下拉候选：上次目录、当前实例、各盘专用子目录和已添加文件夹。"""
        choices: list[str] = []

        def add(path: str | None) -> None:
            if not path:
                return
            abs_path = os.path.abspath(str(path))
            if abs_path not in choices:
                choices.append(abs_path)

        add(disk_utils.default_install_dir(self.cfg))
        for drive in disk_utils.list_drives():
            add(disk_utils.suggested_data_dir(drive))
        for inst in self.cfg.get("instances", []) or []:
            if isinstance(inst, dict):
                add(inst.get("game_directory"))
        for path in self.cfg.get("version_folders", []) or []:
            add(path)
        return choices

    def _browse_install_dir(self, dir_var: tk.StringVar, info_var: tk.StringVar | None = None,
                            confirm_btn: ttk.Button | None = None) -> None:
        current = dir_var.get()
        initial = current if current and os.path.isdir(current) else os.path.dirname(current or "")
        if not initial or not os.path.isdir(initial):
            initial = disk_utils.preferred_dedicated_dir()
            if not os.path.isdir(initial):
                initial = os.path.expanduser("~")
        path = filedialog.askdirectory(
            title="选择本启动器专属游戏目录；若选其他启动器目录会要求二次确认",
            initialdir=initial,
            mustexist=False,
        )
        if not path:
            return
        dir_var.set(os.path.abspath(path))
        if info_var is not None:
            self._update_install_dir_info(dir_var, info_var, confirm_btn)

    def _use_dedicated_install_dir(self, dir_var: tk.StringVar, info_var: tk.StringVar,
                                   confirm_btn: ttk.Button | None = None) -> None:
        dir_var.set(disk_utils.preferred_dedicated_dir())
        self._update_install_dir_info(dir_var, info_var, confirm_btn)

    def _update_install_dir_info(self, dir_var: tk.StringVar, info_var: tk.StringVar,
                                 confirm_btn: ttk.Button | None = None) -> tuple[bool, str]:
        path = dir_var.get()
        ok, message, norm = disk_utils.validate_game_dir(path, create=False)
        preferred, preferred_ok, preferred_reason = disk_utils.dedicated_dir_status()
        if not preferred_ok and norm and os.path.abspath(norm) == os.path.abspath(preferred):
            ok = False
            message = preferred_reason
        free = disk_utils.disk_free_bytes(norm or path)
        drive = os.path.splitdrive(norm or path)[0] or "非 Windows 盘符"
        warnings = disk_utils.detect_other_launcher_dir(norm or path)
        lines = [
            f"当前目录：{norm or path}",
            f"所在盘符：{drive}；可用空间：{disk_utils.format_bytes(free)}",
            message,
            disk_utils.required_space_note(),
        ]
        if not preferred_ok:
            lines.append(preferred_reason)
        if warnings:
            lines.append("风险提示：" + "；".join(warnings) + "。建议改用本启动器专属目录，避免与其他启动器混用。")
        info_var.set("\n".join(lines))
        if confirm_btn is not None:
            confirm_btn.configure(state="normal" if ok else "disabled")
        return ok, norm

    def _prepare_install_target(self, path: str) -> str | None:
        """校验并创建目标目录，记住默认值；不移动/删除已有目录。"""
        ok, message, norm = disk_utils.validate_game_dir(path, create=True)
        preferred, preferred_ok, preferred_reason = disk_utils.dedicated_dir_status()
        if (not ok and norm and os.path.abspath(norm) == os.path.abspath(preferred)
                and not preferred_ok):
            fallback = disk_utils.fallback_dedicated_dir()
            if messagebox.askyesno(
                "D 盘专属目录不可用",
                f"{message}\n{preferred_reason}\n\n是否改用用户目录下的回退专属目录？\n{fallback}",
            ):
                return self._prepare_install_target(fallback)
            return None
        if not ok:
            messagebox.showerror("安装目录不可用", message)
            return None
        layout_ok, layout_message, norm = disk_utils.ensure_game_layout(norm, create=True)
        if not layout_ok:
            messagebox.showerror("安装目录不可用", layout_message)
            return None
        self.cfg.setdefault("download", {})["install_game_dir"] = norm
        folders = self.cfg.setdefault("version_folders", [])
        existing = {os.path.abspath(p) for p in folders if isinstance(p, str)}
        if norm not in existing:
            folders.append(norm)
        cfg_mod.save_config(self.cfg)
        return norm

    def _register_install_dir(self, target: str) -> None:
        """安装完成后把目标目录加入版本选择扫描来源，不改变已有实例文件。"""
        if not target:
            return
        norm = os.path.abspath(target)
        self.cfg.setdefault("download", {})["install_game_dir"] = norm
        folders = self.cfg.setdefault("version_folders", [])
        existing = {os.path.abspath(p) for p in folders if isinstance(p, str)}
        if norm not in existing:
            folders.append(norm)
        cfg_mod.save_config(self.cfg)

    def _confirm_install_from_dialog(
        self, dlg: tk.Toplevel, version_id: str, loader_id: str,
        dir_var: tk.StringVar, info_var: tk.StringVar,
        extra_dialogs: list[tk.Toplevel] | tuple[tk.Toplevel, ...] | None = None,
    ) -> bool:
        warnings = disk_utils.detect_other_launcher_dir(dir_var.get())
        if warnings:
            proceed = messagebox.askyesno(
                "确认使用其他启动器目录？",
                "检测到所选目录可能属于官方或其他启动器：\n- "
                + "\n- ".join(warnings)
                + "\n\n本启动器不会合并、删除或移动其中已有文件，但后续版本/模组可能与其他启动器混在同一目录。\n"
                "推荐改用：" + disk_utils.preferred_dedicated_dir() + "\n\n仍要使用当前目录吗？",
            )
            if not proceed:
                return False
        target = self._prepare_install_target(dir_var.get())
        if not target:
            return False
        dlg.destroy()
        for extra_dlg in extra_dialogs or ():
            try:
                extra_dlg.destroy()
            except tk.TclError:
                pass
        self._start_version_install(version_id, loader_id, game_dir=target)
        return True

    def _start_version_install(
        self, version_id: str, loader_id: str = "vanilla", game_dir: str | None = None,
    ) -> None:
        version_id = str(version_id)
        loader_id = loader_id or "vanilla"
        for tid, task in self.download_tasks.items():
            if (task.get("version") == version_id and task.get("loader") == loader_id
                    and task.get("status") in ("queued", "running")):
                self.download_current_id = tid
                self._download_panel_show()
                self._render_download_panel(tid)
                return

        self._download_seq += 1
        task_id = f"dl_{self._download_seq}_{datetime.now().strftime('%H%M%S')}"
        game_dir = os.path.abspath(game_dir or self._current_game_dir())
        task = {
            "id": task_id,
            "version": version_id,
            "loader": loader_id,
            "game_dir": game_dir,
            "status": "queued",
            "stage": "准备中",
            "current_file": "",
            "progress": 0,
            "max": 1,
            "completed_files": 0,
            "failed_files": 0,
            "error": "",
            "cancel_requested": False,
        }
        self.download_tasks[task_id] = task
        self.download_current_id = task_id
        self._ensure_task_groups(task)
        self._mark_task_group(task, "install", "running", "任务已创建，等待安装回调")
        self._download_panel_show()
        self._render_download_panel(task_id)
        self._upsert_download_row(task_id, "start", "waiting",
                                  f"{LOADER_LABELS.get(loader_id, '原版')} {version_id}", "任务已创建")

        def cb_set_status(text: str) -> None:
            self.q.put(("dl_status", task_id, str(text)))

        def cb_set_progress(value: int) -> None:
            self.q.put(("dl_progress", task_id, int(value), None))

        def cb_set_max(maximum: int) -> None:
            self.q.put(("dl_progress", task_id, None, int(maximum)))

        def cb_file_start(path: str, url: str) -> None:
            self.q.put(("dl_file_start", task_id, str(path), str(url)))

        def cb_file_complete(path: str, result: bool) -> None:
            self.q.put(("dl_file_complete", task_id, str(path), bool(result)))

        def cb_file_error(path: str, exc: Exception) -> None:
            self.q.put(("dl_file_error", task_id, str(path), str(exc)))

        callback = {
            "setStatus": cb_set_status,
            "setProgress": cb_set_progress,
            "setMax": cb_set_max,
            "onFileStart": cb_file_start,
            "onFileComplete": cb_file_complete,
            "onFileError": cb_file_error,
        }

        def work():
            if loader_id == "vanilla":
                installer.install_vanilla(version_id, game_dir, callback=callback)
            else:
                installer.install_loader(loader_id, version_id, game_dir, callback=callback)
            return {"version": version_id, "loader": loader_id}

        def done(result, error):
            self.q.put(("dl_finished", task_id, result, error))

        self._run_bg(work, done)

    def _handle_download_message(self, msg: tuple) -> None:
        kind = msg[0]
        task_id = msg[1]
        task = self.download_tasks.get(task_id)
        if task is None:
            return
        if kind == "dl_status":
            text = msg[2]
            task["stage"] = text
            group_key = self._classify_download_item(text)
            if text.startswith("Download "):
                task["current_file"] = os.path.basename(text)
                self._mark_task_group(task, group_key, "running", os.path.basename(text))
                self._upsert_download_row(task_id, f"stage:{text}", "running",
                                          os.path.basename(text), text)
            else:
                self._mark_task_group(task, group_key, "running", text)
                self._upsert_download_row(task_id, f"stage:{text}", "running", text, "")
            self._schedule_download_panel_render(task_id)
        elif kind == "dl_progress":
            _, _tid, value, maximum = msg
            if value is not None:
                task["progress"] = value
            if maximum is not None:
                task["max"] = max(1, maximum)
                task["progress"] = 0
            self._schedule_download_panel_render(task_id)
        elif kind == "dl_file_start":
            _, _tid, path, url = msg
            name = os.path.basename(path)
            task["current_file"] = name
            group_key = self._classify_download_item(path, url)
            self._mark_task_group(task, group_key, "running", name)
            self._upsert_download_row(task_id, f"file:{path}", "running", name, path)
            self._schedule_download_panel_render(task_id)
        elif kind == "dl_file_complete":
            _, _tid, path, result = msg
            name = os.path.basename(path)
            group_key = self._classify_download_item(path)
            if result:
                status = "done"
                detail = "下载完成"
                task["completed_files"] += 1
                self._mark_task_group(task, group_key, "done", f"{name}：{detail}", increment_files=True)
            elif os.path.exists(path) and os.path.getsize(path) > 0:
                status = "skipped"
                detail = "文件已存在或校验通过，跳过下载"
                self._mark_task_group(task, group_key, "done", f"{name}：{detail}", increment_files=True)
            else:
                status = "failed"
                detail = "下载函数返回失败，未得到有效文件"
                task["failed_files"] += 1
                self._mark_task_group(task, group_key, "failed", f"{name}：{detail}")
            self._upsert_download_row(task_id, f"file:{path}", status, name, detail)
            self._schedule_download_panel_render(task_id)
        elif kind == "dl_file_error":
            _, _tid, path, error = msg
            name = os.path.basename(path)
            task["failed_files"] += 1
            group_key = self._classify_download_item(path)
            self._mark_task_group(task, group_key, "failed", f"{name}：{error}")
            self._upsert_download_row(task_id, f"file:{path}", "failed", name, error)
            self._schedule_download_panel_render(task_id)
        elif kind == "dl_finished":
            _, _tid, result, error = msg
            if error:
                task["status"] = "failed"
                task["error"] = installer.friendly_error(error)
                task["stage"] = "安装失败"
                self._mark_task_group(task, "install", "failed", task["error"])
                for group in task.get("groups", {}).values():
                    if group.get("status") == "running":
                        group["status"] = "failed"
                self._upsert_download_row(task_id, "finish", "failed", "安装失败", task["error"])
                self._log(f"版本安装失败：{task['error']}")
            elif task.get("cancel_requested"):
                task["status"] = "cancelled"
                task["stage"] = "已取消"
                self._mark_task_group(task, "install", "cancelled", "任务已取消；后台当前文件可能仍会结束")
                for group in task.get("groups", {}).values():
                    if group.get("status") == "running":
                        group["status"] = "cancelled"
                self._upsert_download_row(task_id, "finish", "skipped", "已取消", "后台线程可能仍在完成当前阶段")
            else:
                task["status"] = "success"
                task["stage"] = "安装完成"
                task["progress"] = task.get("max") or 1
                for group in task.get("groups", {}).values():
                    if group.get("status") in ("waiting", "running"):
                        group["status"] = "done"
                self._mark_task_group(task, "install", "done", "安装与校验完成")
                self._upsert_download_row(task_id, "finish", "done", "安装完成",
                                          f"{task.get('loader')} {task.get('version')}")
                self._on_version_installed(task)
            self._flush_download_panel(task_id)

    def _on_version_installed(self, task: dict) -> None:
        version = task.get("version", "")
        loader = task.get("loader", "vanilla")
        loaders = self.cfg.setdefault("version_installed_loaders", {})
        if loader and loader != "vanilla":
            loaders[version] = loader
        else:
            loaders.pop(version, None)
        target_dir = task.get("game_dir")
        self._register_install_dir(target_dir)
        cfg_mod.save_config(self.cfg)
        self._sync_game_dir()
        self.refresh_installed()
        if hasattr(self, "refresh_version_sources"):
            try:
                self.refresh_version_sources(select_path=target_dir)
            except TypeError:
                self.refresh_version_sources()
        self._log(f"版本安装完成：{version}（{LOADER_LABELS.get(loader, '原版')}）；目标目录：{target_dir or self._current_game_dir()}")
        self._render_version_cards(self.version_all_versions or self.versions or [])
        self._select_version_card(version)
        self.loader_mc_var.set(version)
        if loader != "vanilla" and hasattr(self, "loader_var"):
            self.loader_var.set(loader)
            self._update_loader_badges()
        self._update_home_summary()

    def _retry_current_download(self) -> None:
        task = self.download_tasks.get(self.download_current_id or "")
        if not task or task.get("status") != "failed":
            return
        self._start_version_install(
            task["version"], task.get("loader", "vanilla"), game_dir=task.get("game_dir")
        )

    def _cancel_current_download(self) -> None:
        task = self.download_tasks.get(self.download_current_id or "")
        if not task or task.get("status") not in ("queued", "running"):
            return
        task["cancel_requested"] = True
        task["status"] = "cancelled"
        task["stage"] = "已取消"
        self._mark_task_group(task, "install", "cancelled", "已请求取消；后台当前文件可能仍会结束")
        self._upsert_download_row(task["id"], "cancel", "skipped", "已取消",
                                 "mclib 8.0 未提供安全中断回调；不会强制杀死线程，已下载文件保留")
        self._render_download_panel(task["id"])
        messagebox.showinfo(
            "取消下载",
            "mclib 8.0 没有安全中断下载的回调。界面已标记为已取消；后台线程可能继续完成当前文件/阶段，已下载文件不会被删除。",
        )

    def _draw_loader_icon(self, canvas: tk.Canvas, loader_id: str, size: int = 34) -> None:
        """加载器选择弹窗/版本设置页统一图标；原版不用草方块，远程品牌图标运行时缓存。"""
        canvas.delete("all")
        key = loader_icons.normalize_loader_id(loader_id)
        photo = None
        try:
            if key == "vanilla":
                game_dir = ""
                try:
                    game_dir = self._current_game_dir()
                except Exception:  # noqa: BLE001
                    game_dir = ""
                photo = loader_icons.loader_icon_photo(key, size, game_dir)
            else:
                photo = loader_icons.loader_icon_photo(key, size)
        except Exception:  # noqa: BLE001
            photo = None

        if photo is not None:
            canvas.create_image(size / 2, size / 2, image=photo, anchor="center")
            # 保留 PhotoImage 引用，避免被 Tk 垃圾回收后图标消失。
            canvas._loader_photo = photo
            return

        self._draw_loader_fallback(canvas, key, size)
        if key == "vanilla":
            # 本机没有 Minecraft 贴图时，后台从官方 client.jar 只取单张贴图。
            self._schedule_vanilla_official_icon(canvas, key, size)
        else:
            self._schedule_loader_icon_download(canvas, key, size)

    def _draw_loader_fallback(self, canvas: tk.Canvas, loader_id: str, size: int) -> None:
        """远程图标缺失时的清晰本地占位；原版画泥土像素块，不使用草方块。"""
        key = loader_icons.normalize_loader_id(loader_id)
        if key == "vanilla":
            canvas.create_rectangle(1, 1, size - 1, size - 1,
                                    fill="#6D6D6D", outline=PALETTE["line"], width=1)
            speckles = [
                (0.16, 0.20, "#3D3D3D"), (0.42, 0.16, "#6D6D6D"), (0.68, 0.24, "#4A4A4A"),
                (0.24, 0.48, "#6D6D6D"), (0.55, 0.52, "#3D3D3D"), (0.78, 0.58, "#6D6D6D"),
                (0.18, 0.76, "#4A4A4A"), (0.46, 0.80, "#3D3D3D"), (0.70, 0.78, "#6D6D6D"),
            ]
            pixel = max(2, int(size * 0.13))
            for rx, ry, color in speckles:
                x = max(2, int(size * rx))
                y = max(2, int(size * ry))
                canvas.create_rectangle(x, y, min(size - 2, x + pixel), min(size - 2, y + pixel),
                                        fill=color, outline="")
            return

        style = loader_icons.fallback_style(key)
        canvas.create_rectangle(1, 1, size - 1, size - 1,
                                fill=style["bg"], outline=PALETTE["line"], width=1)
        canvas.create_rectangle(1, int(size * 0.70), size - 1, size - 1,
                                fill=style["fg"], stipple="gray25", outline="")
        canvas.create_text(
            size / 2, size / 2 - max(1, size * 0.04), text=style["initial"], fill=style["fg"],
            font=("Segoe UI", max(8, int(size * 0.30)), "bold"),
        )

    def _schedule_loader_icon_download(self, canvas: tk.Canvas, loader_id: str, size: int) -> None:
        """后台下载官方组织头像；完成后回到主线程重绘，失败则保留品牌色占位。"""
        if getattr(canvas, "_loader_icon_loading", False):
            return
        canvas._loader_icon_loading = True

        def worker() -> None:
            try:
                loader_icons.ensure_loader_icon(loader_id)
                try:
                    self.root.after(0, lambda: self._redraw_loader_icon(canvas, loader_id, size))
                except Exception:  # noqa: BLE001
                    pass
            except Exception:  # noqa: BLE001
                try:
                    self.root.after(0, lambda: setattr(canvas, "_loader_icon_loading", False))
                except Exception:  # noqa: BLE001
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _schedule_vanilla_official_icon(self, canvas: tk.Canvas, loader_id: str, size: int) -> None:
        """本机无 Minecraft 贴图时，后台从 Mojang 官方 client.jar 取单张贴图。

        只做运行时缓存，不把官方贴图打进 zip；失败保留泥土像素占位，不阻塞启动。
        """
        if getattr(canvas, "_loader_icon_loading", False):
            return
        canvas._loader_icon_loading = True
        game_dir = ""
        try:
            game_dir = self._current_game_dir()
        except Exception:  # noqa: BLE001 - 游戏目录未就绪时不影响图标下载
            game_dir = ""

        def worker() -> None:
            try:
                loader_icons.ensure_vanilla_icon()
                self.root.after(0, lambda: self._redraw_loader_icon(canvas, loader_id, size, game_dir))
            except Exception:  # noqa: BLE001 - 网络/官方目录异常时保留占位
                try:
                    self.root.after(0, lambda: setattr(canvas, "_loader_icon_loading", False))
                except Exception:  # noqa: BLE001
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _redraw_loader_icon(self, canvas: tk.Canvas, loader_id: str, size: int, game_dir: str = "") -> None:
        try:
            if not canvas.winfo_exists():
                return
            photo = loader_icons.loader_icon_photo(loader_id, size, game_dir)
            if photo is None:
                return
            canvas.delete("all")
            canvas.create_image(size / 2, size / 2, image=photo, anchor="center")
            canvas._loader_photo = photo
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                canvas._loader_icon_loading = False
            except Exception:  # noqa: BLE001
                pass

    def _choose_loader_for_version(self, version_id: str) -> None:
        version_id = str(version_id)
        dlg = self._theme_toplevel()
        dlg.title(f"安装 {version_id}：要安装哪种加载器？")
        dlg.geometry("720x540")
        dlg.minsize(640, 500)
        dlg.transient(self.root)
        dlg.grab_set()

        ttk.Label(dlg, text=f"安装 {version_id}：要安装哪种加载器？",
                  style="CardTitle.TLabel", font=FONT_TITLE).pack(anchor="w", padx=18, pady=(16, 4))
        ttk.Label(dlg, text="先选择加载器；下一步再确认游戏目录。安装会下载到所选目录下的 versions/instances 结构，不会弹“另存为”单个文件。",
                  style="CardMuted.TLabel", wraplength=660, justify="left").pack(anchor="w", padx=18, pady=(0, 8))

        grid = ttk.Frame(dlg, style="Card.TFrame")
        grid.pack(fill="both", expand=True, padx=18, pady=8)
        options = [
            ("vanilla", "原版（无加载器）", "只安装 Minecraft 原版文件"),
            ("fabric", "Fabric", "轻量模组加载器"),
            ("forge", "Forge", "经典大型模组加载器"),
            ("neoforge", "NeoForge", "Forge 社区延续加载器"),
            ("quilt", "Quilt", "Fabric 生态兼容加载器"),
        ]
        for idx, (loader_id, name, desc) in enumerate(options):
            row, col = divmod(idx, 2)
            card = ttk.Frame(grid, style="CardBox.TFrame", padding=10)
            card.grid(row=row, column=col, sticky="nsew", padx=6, pady=6)
            grid.columnconfigure(col, weight=1)
            icon = tk.Canvas(card, width=34, height=34, bg=PALETTE["card"], highlightthickness=0)
            icon.pack(side="left", padx=(0, 10))
            self._draw_loader_icon(icon, loader_id, 34)
            info = ttk.Frame(card, style="Card.TFrame")
            info.pack(side="left", fill="x", expand=True)
            ttk.Label(info, text=name, style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(info, text=desc, style="CardMuted.TLabel", wraplength=210, justify="left").pack(anchor="w")
            ttk.Button(card, text="安装", style="Accent.TButton",
                       command=lambda lid=loader_id: self._open_install_dir_dialog(dlg, version_id, lid)
                       ).pack(side="right", padx=(8, 0))
        ttk.Button(dlg, text="取消", style="Small.TButton", command=dlg.destroy).pack(pady=(4, 14))

    def _open_install_dir_dialog(
        self, loader_dlg: tk.Toplevel, version_id: str, loader_id: str
    ) -> None:
        """加载器选定后的第二步：确认/选择游戏目录，有效后才真正启动安装。"""
        version_id = str(version_id)
        loader_id = str(loader_id)
        dlg = self._theme_toplevel()
        dlg.title(f"安装 {version_id}：确认本启动器专属游戏目录")
        dlg.geometry("780x500")
        dlg.minsize(700, 460)
        dlg.transient(loader_dlg)
        dlg.grab_set()

        loader_label = LOADER_LABELS.get(loader_id, "原版（无加载器）")
        ttk.Label(dlg, text=f"安装 {version_id} · {loader_label}",
                  style="CardTitle.TLabel", font=FONT_TITLE).pack(anchor="w", padx=18, pady=(16, 4))
        ttk.Label(dlg, text="确认专用游戏目录后开始下载；换目录只影响本次及后续新安装，不会自动移动旧实例。",
                  style="CardMuted.TLabel", wraplength=700, justify="left").pack(anchor="w", padx=18, pady=(0, 8))

        dir_box = ttk.LabelFrame(dlg, text="安装位置 / 本启动器专属游戏目录", padding=10, style="Card.TLabelframe")
        dir_box.pack(fill="x", padx=18, pady=(0, 8))

        quick_row = ttk.Frame(dir_box, style="Card.TFrame")
        quick_row.pack(fill="x", pady=(0, 8))
        dir_var = tk.StringVar(value=disk_utils.default_install_dir(self.cfg))
        dir_info_var = tk.StringVar()
        ttk.Button(
            quick_row, text="使用 D 盘专属目录（推荐）", style="Accent.TButton",
            command=lambda: self._use_dedicated_install_dir(dir_var, dir_info_var, confirm_btn),
        ).pack(side="left")
        ttk.Button(
            quick_row, text="恢复默认目录", style="Small.TButton",
            command=lambda: (dir_var.set(disk_utils.default_install_dir(self.cfg)),
                             self._update_install_dir_info(dir_var, dir_info_var, confirm_btn)),
        ).pack(side="left", padx=8)

        dir_row = ttk.Frame(dir_box, style="Card.TFrame")
        dir_row.pack(fill="x")
        ttk.Label(dir_row, text="当前目录：").pack(side="left")
        dir_combo = ttk.Combobox(dir_row, textvariable=dir_var, values=self._install_dir_choices(), width=58)
        dir_combo.pack(side="left", fill="x", expand=True)
        ttk.Button(
            dir_row, text="更改目录…", style="Small.TButton",
            command=lambda: self._browse_install_dir(dir_var, dir_info_var, confirm_btn),
        ).pack(side="left", padx=(6, 0))
        ttk.Label(dir_box, textvariable=dir_info_var, style="CardMuted.TLabel",
                  wraplength=690, justify="left").pack(anchor="w", pady=(6, 0))
        dir_combo.bind("<<ComboboxSelected>>",
                       lambda _event: self._update_install_dir_info(dir_var, dir_info_var, confirm_btn))
        dir_combo.bind("<FocusOut>",
                       lambda _event: self._update_install_dir_info(dir_var, dir_info_var, confirm_btn))

        btn_row = ttk.Frame(dlg, style="Card.TFrame")
        btn_row.pack(fill="x", padx=18, pady=(4, 14))

        def back_to_loader() -> None:
            dlg.destroy()
            try:
                loader_dlg.lift()
                loader_dlg.grab_set()
            except tk.TclError:
                pass

        def cancel_dir() -> None:
            dlg.destroy()
            try:
                loader_dlg.grab_set()
            except tk.TclError:
                pass

        ttk.Button(btn_row, text="返回加载器", style="Small.TButton", command=back_to_loader).pack(side="left")
        ttk.Button(btn_row, text="取消", style="Small.TButton", command=cancel_dir).pack(side="left", padx=8)
        confirm_btn = ttk.Button(
            btn_row, text="确认目录并开始下载", style="Accent.TButton",
            command=lambda: self._confirm_install_from_dialog(
                dlg, version_id, loader_id, dir_var, dir_info_var, extra_dialogs=(loader_dlg,)
            ),
        )
        confirm_btn.pack(side="right")
        self._update_install_dir_info(dir_var, dir_info_var, confirm_btn)
        dlg.protocol("WM_DELETE_WINDOW", back_to_loader)

    def _drain(self) -> None:
        try:
            while True:
                msg = self.q.get_nowait()
                try:
                    self._handle(msg)
                except Exception as exc:  # noqa: BLE001 - 单条消息异常不能终止整个轮询
                    kind = msg[0] if isinstance(msg, tuple) else "?"
                    try:
                        self._log(f"界面消息处理异常（{kind}）：{type(exc).__name__}: {exc}")
                    except Exception:  # noqa: BLE001
                        pass
        except queue.Empty:
            pass
        self.root.after(150, self._drain)

    def _handle(self, msg: tuple) -> None:
        kind = msg[0]
        if kind == "log":
            self._log(msg[1])
        elif kind == "status":
            self.status_var.set(msg[1])
        elif kind == "progress":
            # UI18.1：底部装饰进度槽已移除；真实任务进度由下载中心 download_progress 渲染。
            pass
        elif kind == "versions_fetch":
            _, result, error = msg
            self._handle_versions_fetch(result, error)
        elif kind == "java":
            self.java_candidates = msg[1]
            labels = [f"{j['major']} - {j['path']}" for j in self.java_candidates]
            self.java_combo["values"] = labels
            if labels:
                self.java_combo.current(0)
                self._update_java_hint()
        elif kind == "installed":
            self.installed_items = msg[1]
            self.installed_listbox.delete(0, tk.END)
            for v in self.installed_items:
                self.installed_listbox.insert(tk.END, v)
        elif kind == "instances":
            _, items, active_id = msg
            self.instance_items = items
            self.instance_combo["values"] = [f"{i['name']}（{i['id']}）" for i in items]
            self.instance_listbox.delete(0, tk.END)
            for i in items:
                self.instance_listbox.insert(tk.END, f"{i['name']}（{i['id']}）")
            for idx, i in enumerate(items):
                if i["id"] == active_id:
                    self.instance_combo.current(idx)
                    self.instance_listbox.selection_clear(0, tk.END)
                    self.instance_listbox.selection_set(idx)
                    break
            self._sync_game_dir()
            self._update_top_status()
        elif kind == "accounts":
            self.account_items = msg[1]
            self.account_listbox.delete(0, tk.END)
            for a in self.account_items:
                mode_label = self._auth_mode_label(a.get("mode", ""))
                self.account_listbox.insert(tk.END, f"{a.get('name')} [{mode_label}] {a.get('uuid', '')[:8]}")
            self._render_account_rows()
            self._sync_account_fields()
            self._update_top_status()
        elif kind == "account_verify":
            name, _vkind, text = msg
            try:
                self.account_verify_var.set(f"{name}：{text}")
            except Exception:  # noqa: BLE001
                pass
            self._log(f"验证会话 {name}：{text}")
        elif kind == "mod_results":
            _, hits, error = msg
            self.mod_hits = hits
            self.mod_tree.delete(*self.mod_tree.get_children())
            if error:
                self.mod_status_var.set(f"搜索失败：{error}")
                return
            for idx, h in enumerate(hits):
                self.mod_tree.insert("", tk.END, iid=str(idx), values=(h.get("title", ""), h.get("project_type", ""), (h.get("description") or "")[:80]))
            self.mod_status_var.set(f"找到 {len(hits)} 个结果")
        elif kind == "mod_update_progress":
            self.mod_update_status_var.set(str(msg[1]))
            self._log(str(msg[1]))
        elif kind == "local":
            self.local_items = msg[1]
            self.local_listbox.delete(0, tk.END)
            for item in self.local_items:
                self.local_listbox.insert(tk.END, f"{item['name']}（{item['size'] // 1024} KB，{item['mtime']}）")
        elif kind == "launch_started":
            self.launch_status_var.set("运行中")
            self._sync_launch_buttons(running=True)
            self._log(f"游戏进程已启动（PID={msg[1]}）")
            self._update_top_status()
        elif kind == "exit":
            code = msg[1]
            self._log(f"游戏进程已退出，退出码：{code}")
            self.proc = None
            self.launch_status_var.set("已停止" if code == 0 else f"已退出（代码 {code}）")
            self._sync_launch_buttons(running=False)
            self._update_top_status()
            if code not in (0, None):
                self._log("退出码非 0：请查看上方日志或“版本与实例”页的崩溃报告目录。")
        elif kind == "bg_done":
            _, on_done, result, error = msg
            if on_done:
                on_done(result, error)
        elif kind.startswith("dl_"):
            self._handle_download_message(msg)

    _SECRET_PATTERNS = (
        re.compile(
            r'("?(?:access_?token|client_?token|refresh_?token|token)"?\s*[:=]\s*)(["\']?)([^\s"\',}]+)(\2)',
            re.I,
        ),
        re.compile(r'(--(?:accessToken|clientToken|refreshToken)\s+)(\S+)', re.I),
    )

    @classmethod
    def _redact_secrets(cls, text: object) -> str:
        """把常见令牌字段替换为 ***；密码本身不进入日志，这里只做兜底脱敏。"""
        value = str(text)

        def _replace(match: re.Match) -> str:
            if match.lastindex == 4:
                return match.group(1) + match.group(2) + "***REDACTED***" + match.group(4)
            return match.group(1) + "***REDACTED***"

        for pattern in cls._SECRET_PATTERNS:
            value = pattern.sub(_replace, value)
        return value

    def _trim_log(self) -> None:
        """限制日志行数，避免长时间运行后 Text 控件无限增长导致滚动/重绘变慢。"""
        try:
            line_count = int(self.log_text.index("end-1c").split(".")[0])
            max_lines = self._log_max_lines()
            if line_count > max_lines:
                self.log_text.delete("1.0", f"{line_count - max_lines}.0")
        except Exception:  # noqa: BLE001
            pass

    def _safe_log(self, text: str) -> None:
        """写日志但绝不让日志控件缺失/异常打断业务流程（无头测试、早期初始化）。"""
        try:
            self._log(text)
        except Exception:  # noqa: BLE001
            pass

    def _log(self, text: str) -> None:
        self.log_text.insert(tk.END, self._redact_secrets(text) + "\n")
        self._trim_log()
        self.log_text.see(tk.END)
        # 日志追加只影响内容层；由管线合并，避免下载进度每行都触发整页重绘。
        self._mark_render("content", "log")

    def _report_tk_exception(self, exc_type, exc_value, exc_tb) -> None:
        """Tk 回调异常统一写入诊断日志，避免首页/切页异常只在控制台一闪而过。"""
        try:
            detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
            self.diag.write("error", "Tk 回调异常", error=exc_value, traceback=detail)
        except Exception:  # noqa: BLE001
            pass
        try:
            self._log(f"界面回调异常：{type(exc_value).__name__}: {exc_value}")
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _format_command_preview(command, limit: int = 6) -> str:
        """安全拼接启动命令预览：非字符串元素先转 str，避免 join 崩溃；令牌脱敏。"""
        parts: list[str] = []
        for item in list(command)[:limit]:
            if not isinstance(item, str):
                item = str(item)
            parts.append(f'"{item}"' if " " in item else item)
        return LauncherApp._redact_secrets(" ".join(parts))

    # ---------------- 数据刷新（逻辑保持不变） ----------------

    def _refresh_all(self) -> None:
        self.refresh_instances()
        self.refresh_accounts()
        # 启动时只读取本地版本清单缓存，不自动发起远程清单请求；远程加载只在版本页或手动刷新时发生。
        self.load_version_cache_only()
        self.refresh_java()
        self.refresh_installed()
        self.refresh_local()
        self._sync_game_dir()
        self._sync_account_fields()

    def refresh_instances(self) -> None:
        items = inst_mod.list_instances(self.cfg)
        active = self.cfg.get("active_instance_id")
        self.q.put(("instances", items, active))

    def refresh_accounts(self) -> None:
        accounts = self.cfg.get("auth", {}).get("accounts", [])
        self.q.put(("accounts", accounts))

    def load_version_cache_only(self) -> None:
        """启动时只载入本地缓存，不发起远程版本清单请求。"""
        if not hasattr(self, "version_combo"):
            return
        source = self.source_var.get()
        cache = ver_mod.load_version_cache(source)
        if cache and cache.get("versions"):
            self._apply_versions_to_ui(
                cache["versions"], cache.get("cached_source") or source,
                from_cache=True, fetched_at=cache.get("fetched_at", "")
            )
        else:
            self.version_load_var.set("尚未缓存版本清单；打开「版本/下载」页后会自动读取缓存或后台联网加载。")

    def ensure_versions_loaded(self, force: bool = False) -> None:
        """进入版本页时的加载入口：先缓存，新鲜缓存不联网；过期缓存先显示再静默刷新。"""
        if not hasattr(self, "version_combo"):
            return
        source = self.source_var.get()
        cache = ver_mod.load_version_cache(source)
        if cache and cache.get("versions"):
            self._apply_versions_to_ui(
                cache["versions"], cache.get("cached_source") or source,
                from_cache=True, fetched_at=cache.get("fetched_at", "")
            )
            age = ver_mod.cache_age_seconds(source)
            if force or age is None or age > ver_mod.VERSION_CACHE_TTL_SECONDS:
                self._start_version_fetch(show_loading=force, force=True, silent=not force)
            return
        source_changed = self._version_fetch_source != source
        if force or not self._version_fetching or source_changed:
            self._start_version_fetch(show_loading=True, force=force or source_changed)

    def refresh_versions(self) -> None:
        """兼容旧调用名：显式刷新版本清单。"""
        self._start_version_fetch(show_loading=True, force=True)

    def _set_version_loading(self, message: str, *, show_retry: bool = False,
                             disable_combo: bool = False) -> None:
        """r6：加载期间只更新状态文案，不禁用刷新/重试/下拉控件。

        防重复请求与过期回调由 ``_version_fetching``、代际号和 pending 合并负责；
        ``show_retry``/``disable_combo`` 参数保留以兼容旧调用点，但不再改变按钮外观。
        """
        if not hasattr(self, "version_load_var"):
            return
        self.version_load_var.set(message)
        # r7.3：已有缓存/旧列表时只更新顶部状态文案，不销毁卡片、不显示全屏加载占位；
        # 仅首次无数据加载或失败时，在版本卡片区域显示居中加载/重试态。
        if getattr(self, "version_all_versions", None):
            return
        if show_retry:
            self._show_version_error_state(message)
        else:
            self._show_version_loading_state(message)

    def _apply_versions_to_ui(self, versions: list[dict], source: str, *,
                              from_cache: bool = False, fetched_at: str = "") -> None:
        """一次性填充版本下拉框；保留当前选择，避免后台刷新把用户选择重置。"""
        if not hasattr(self, "version_combo"):
            return
        previous_id = self._selected_version_id()
        full = list(versions or [])
        self.version_all_versions = full
        # 折叠分组页始终使用完整清单；隐藏的兼容下拉框也保留全部版本，避免安装链路找不到版本。
        self.versions = full
        self.version_ids = [v.get("id", "") for v in full if v.get("id")]
        labels = [
            f"{v.get('id', '')}（{TYPE_LABELS.get(v.get('type'), v.get('type', ''))}）"
            for v in full
        ]
        self.version_combo["values"] = labels
        if labels:
            selected_index = next(
                (i for i, v in enumerate(full) if v.get("id") == previous_id), 0
            )
            self.version_combo.current(selected_index)
        else:
            self.version_combo.set("")
        self.version_refresh_btn.configure(state="normal")
        self.version_retry_btn.configure(state="disabled")
        self.version_combo.configure(state="readonly")
        self._update_home_summary()
        self._render_version_cards(full)
        # 数据可能在页面尚未映射或后台线程回调中到达；布局完成后显式同步滚动区并重绘。
        self.root.after_idle(lambda: self._sync_scroll_page_height("versions"))
        self.root.after_idle(lambda: self._force_page_redraw("versions"))

        group_counts: dict[str, int] = {}
        for v in full:
            key = self._version_group_key(v)
            group_counts[key] = group_counts.get(key, 0) + 1
        group_summary = "；".join(
            f"{label} {group_counts.get(key, 0)}"
            for key, label in self.VERSION_GROUP_DEFS
            if key != "other" or group_counts.get(key, 0)
        )
        if not full:
            self.version_load_var.set(
                f"当前没有可用版本清单；可点击“刷新列表”重试。分组数量：{group_summary}。"
            )
        elif from_cache:
            cache_time = fetched_at or "未知时间"
            self.version_load_var.set(
                f"已从本地缓存载入 {len(full)} 条（来源：{self._source_label(source)}；缓存时间：{cache_time}）。"
                f"分组数量：{group_summary}。"
            )
        else:
            self.version_load_var.set(
                f"版本清单已更新：{len(full)} 条（来源：{self._source_label(source)}）。分组数量：{group_summary}。"
            )

    def _start_version_fetch(self, *, show_loading: bool = True, force: bool = False,
                             silent: bool = False) -> None:
        """后台拉取版本清单；用代次号丢弃旧请求结果，避免慢请求覆盖新结果。"""
        if not hasattr(self, "version_combo"):
            return
        source = self.source_var.get()
        type_filter = self.type_var.get()
        if self._version_fetching:
            # r6：加载中不并发发请求；同一来源/类型的重复点击直接忽略，不同选择只排队最新一次。
            if (source == getattr(self, "_version_fetch_source", None)
                    and type_filter == getattr(self, "_version_fetch_type", None)):
                return
            self._version_fetch_pending = {
                "show_loading": bool(show_loading), "force": bool(force), "silent": bool(silent),
            }
            return
        self._version_fetch_pending = None
        self._version_fetch_generation += 1
        generation = self._version_fetch_generation
        self._version_fetching = True
        self._version_fetch_source = source
        self._version_fetch_type = type_filter
        # 静默缓存刷新不写首页最近日志；用户手动刷新/切换来源/无缓存首次加载才记录。
        self._version_fetch_manual = bool(show_loading) or (bool(force) and not bool(silent))
        if show_loading:
            self._set_version_loading("正在加载版本清单…", show_retry=False, disable_combo=True)
        elif not silent:
            self.version_load_var.set("正在后台刷新版本清单…")

        def work() -> dict:
            versions, used, error = ver_mod.fetch_version_list_safe(source, timeout=15)
            if not error and versions:
                try:
                    ver_mod.save_version_cache(used, versions)
                    if used != source:
                        ver_mod.save_version_cache(source, versions, fetched_source=used)
                except Exception as cache_exc:  # noqa: BLE001 - 缓存失败不应阻断界面填充
                    self.q.put(("log", f"版本清单缓存写入失败：{type(cache_exc).__name__}: {cache_exc}"))
            filtered = ver_mod.filter_versions(versions, type_filter)
            return {
                "versions": versions,
                "filtered": filtered,
                "used": used,
                "error": error,
                "generation": generation,
                "requested_source": source,
            }

        def done(result, error):
            self.q.put(("versions_fetch", result, error))

        self._run_bg(work, done)

    def _handle_versions_fetch(self, result: dict | None, error: Exception | None) -> None:
        generation = (result or {}).get("generation", -1)
        if generation != self._version_fetch_generation:
            return
        self._version_fetching = False
        fetch_error = str(error) if error else str((result or {}).get("error") or "")
        if fetch_error:
            existing = self.version_all_versions or self.versions
            if existing:
                self._apply_versions_to_ui(
                    existing,
                    (result or {}).get("requested_source") or self._version_fetch_source,
                    from_cache=True,
                )
                self.version_load_var.set(
                    f"版本清单刷新失败：{fetch_error}；当前保留本地/旧列表，可点击“重试加载”。"
                )
                self.status_var.set("版本清单刷新失败；已保留旧列表，可点击“重试加载”。")
                self.version_retry_btn.configure(state="normal")
            else:
                self.versions = []
                self.version_all_versions = []
                self.version_ids = []
                self.version_combo["values"] = []
                self.version_combo.set("")
                self._set_version_loading(
                    f"版本清单加载失败：{fetch_error}", show_retry=True, disable_combo=False
                )
                if hasattr(self, "version_retry_btn"):
                    self.version_retry_btn.configure(state="normal")
                self.status_var.set("版本清单加载失败；可点击“重试加载”。")
            self._log("版本清单加载失败：" + fetch_error)
            self._consume_version_fetch_pending()
            return

        versions = (result or {}).get("versions") or []
        used = (result or {}).get("used") or self._version_fetch_source
        self._version_fetch_manual = False
        self._apply_versions_to_ui(versions, used, from_cache=False)
        filtered_count = len(versions)
        source_label = self._source_label(used)
        self.status_var.set(f"版本清单已更新：{filtered_count} 条（来源：{source_label}）")
        # 版本清单刷新只更新版本页状态条和分组，不写入首页最近日志；下载/安装事件才写日志。
        self._consume_version_fetch_pending()

    def _consume_version_fetch_pending(self) -> None:
        """当前版本请求结束后，若加载期间记录了最新来源/类型选择，只补一次请求。"""
        pending = getattr(self, "_version_fetch_pending", None)
        if not pending:
            return
        self._version_fetch_pending = None
        try:
            self.root.after_idle(lambda: self._start_version_fetch(**pending))
        except Exception:  # noqa: BLE001
            pass

    def on_version_source_changed(self) -> None:
        self.cfg.setdefault("version", {})["source"] = self.source_var.get()
        cfg_mod.save_config(self.cfg)
        self.ensure_versions_loaded()

    def on_version_type_changed(self) -> None:
        self.cfg.setdefault("version", {})["type_filter"] = self.type_var.get()
        cfg_mod.save_config(self.cfg)
        if self.version_all_versions:
            self._apply_versions_to_ui(
                self.version_all_versions, self.source_var.get(), from_cache=True
            )
        else:
            self.ensure_versions_loaded()

    def _on_source_display_changed(self, labels_inv: dict[str, str]) -> None:
        key = labels_inv.get(self.source_display_var.get(), "official")
        self.source_var.set(key)
        self.on_version_source_changed()

    def _on_type_display_changed(self, labels: dict[str, str]) -> None:
        label = self.type_display_var.get()
        key = next((k for k, v in labels.items() if v == label), "release")
        self.type_var.set(key)
        self.on_version_type_changed()

    def _install_selected_version_from_bar(self) -> None:
        version = self._selected_version_id()
        if not version:
            messagebox.showwarning("提示", "请先选择一个游戏版本")
            return
        # 与版本卡片一致：先选择加载器，再确认游戏目录，最后后台安装。
        self._install_version_card(version)

    def refresh_java(self) -> None:
        game_dir = self._current_game_dir()

        def work():
            candidates = java_detect.find_java_candidates(game_dir)
            manual_path = str((self.cfg.get("java", {}) or {}).get("executable_path") or "").strip()
            if manual_path and os.path.isfile(manual_path):
                info = java_detect.run_java_version(manual_path)
                if info:
                    real_manual = os.path.realpath(manual_path)
                    already = any(
                        os.path.realpath(str(c.get("path", ""))) == real_manual
                        for c in candidates
                    )
                    if not already:
                        candidates.insert(0, {
                            "path": manual_path,
                            "major": info["major"],
                            "version_text": info.get("version_text", ""),
                            "source": "手动选择",
                        })
            return candidates

        self._run_bg(work, lambda r, e: self.q.put(("java", r or [])))

    def refresh_installed(self) -> None:
        game_dir = self._current_game_dir()

        def work():
            return ver_mod.installed_version_ids(game_dir)

        self._run_bg(work, lambda r, e: self.q.put(("installed", r or [])))

    def refresh_local(self) -> None:
        game_dir = self._current_game_dir()
        name = self.local_type_var.get()
        exts = None
        if name == "mods":
            exts = (".jar", ".zip")
        elif name == "resourcepacks":
            exts = (".zip",)
        elif name == "shaderpacks":
            exts = (".zip",)
        self._run_bg(lambda: localfiles.list_files(game_dir, name, exts),
                     lambda r, e: self.q.put(("local", r or [])))

    def _current_game_dir(self) -> str:
        return cfg_mod.instance_game_dir(self.cfg)

    def _sync_game_dir(self) -> None:
        self.gamedir_var.set(self._current_game_dir())
        self.loader_mc_var.set(self._selected_version_id() or "")
        self._update_top_status()
        try:
            self._refresh_isolation_labels()
        except Exception:  # noqa: BLE001 - 文案刷新失败不影响启动
            pass

    # ---------------- r7.8 版本隔离：目录解析与目标 ----------------

    def _current_install_root(self) -> str:
        """游戏安装根（版本定义层）：versions/libraries/assets 所在目录。"""
        return cfg_mod.install_root(self.cfg)

    def _version_definition_root(self, version: str) -> str:
        """返回该版本 ``<root>/versions/<版本>/<版本>.json`` 真实所在的根目录。

        解析顺序：版本选择页当前条目的来源目录 → 安装根 → 当前实例目录 →
        其他实例目录 → 已添加文件夹；全都没有时回退安装根（不硬编码盘符/目录名）。
        """
        version = str(version or "").strip()
        if not version:
            return self._current_install_root()
        candidates: list[str] = []
        try:
            entry = self._selected_version_select_item()
        except Exception:  # noqa: BLE001
            entry = None
        if isinstance(entry, dict):
            candidates.append(str(entry.get("source_path") or ""))
            path = str(entry.get("path") or "")
            if path:
                candidates.append(os.path.dirname(os.path.dirname(os.path.abspath(path))))
        candidates.append(self._current_install_root())
        candidates.append(self._current_game_dir())
        for inst in self.cfg.get("instances", []) or []:
            if isinstance(inst, dict):
                candidates.append(cfg_mod.instance_game_dir(self.cfg, inst))
        for folder in self.cfg.get("version_folders", []) or []:
            if isinstance(folder, str):
                candidates.append(folder)
        for cand in candidates:
            if not cand:
                continue
            try:
                if os.path.isfile(os.path.join(cand, "versions", version, f"{version}.json")):
                    return os.path.abspath(cand)
            except OSError:
                continue
        return self._current_install_root()

    def _ensure_active_instance_ready(self) -> dict:
        """启动/安装前按模板补齐当前实例目录，并如实记录新建了哪些子目录。"""
        inst = cfg_mod.get_active_instance(self.cfg)
        version, loader = "", ""
        try:
            version = self._selected_version_id() or ""
            _, loader = self._normalize_game_version_loader(version, "")
        except Exception:  # noqa: BLE001
            pass
        result = cfg_mod.ensure_instance_structure(self.cfg, inst, version=version, loader=loader)
        if result.get("created"):
            self._safe_log(
                f"已按模板初始化实例目录：{result['game_dir']}（新建 {len(result['created'])} 个子目录："
                f"{'、'.join(result['created'])}）")
        if not result.get("ok"):
            self._safe_log(f"实例目录初始化失败：{result.get('error')}")
        return result

    def _instance_target(self, inst: dict | None = None) -> dict:
        """当前（或指定）实例的安装目标。"""
        inst = inst or cfg_mod.get_active_instance(self.cfg)
        return install_targets.target_for_instance(self.cfg, inst)

    def _version_target(self, entry: dict, create: bool = False) -> dict:
        """版本条目 → 安装目标（默认只预演，不建目录）。"""
        return install_targets.target_for_version(self.cfg, entry, create=create)

    def _isolation_status_text(self, target: dict | None = None) -> str:
        """「实例 | 版本 | 加载器 | 运行目录 / 游戏本体目录」一行说明（可见文字不用内部术语）。"""
        target = target or self._instance_target()
        inst = cfg_mod.get_active_instance(self.cfg)
        run_dir = str(target.get("game_dir") or "")
        root = self._current_install_root()
        same = os.path.abspath(run_dir) == os.path.abspath(root)
        flag = "⚠ 与安装根相同（旧共享模式）" if same else "每实例独立目录"
        version = str(target.get("version") or "").strip() or "未绑定版本"
        loader = str(target.get("loader") or "").strip() or "原版"
        return (f"版本隔离：{flag}｜实例：{inst.get('name', '—')}｜版本：{version}｜加载器：{loader}"
                f"｜运行目录：{run_dir or '—'}｜游戏本体目录：{root}")

    def _refresh_isolation_labels(self) -> None:
        """实例切换 / 目录变更后刷新所有与隔离相关的可见文案。"""
        target = self._instance_target()
        text = self._isolation_status_text(target)
        var = getattr(self, "isolation_var", None)
        if var is not None:
            var.set(text)
        hint = getattr(self, "legacy_hint_var", None)
        if hint is not None:
            try:
                legacy = cfg_mod.legacy_shared_resources(self.cfg)
            except Exception:  # noqa: BLE001
                legacy = {}
            if legacy:
                total = sum(info.get("count", 0) for info in legacy.values())
                hint.set(f"旧共享目录还有 {total} 项资源未被本实例使用（可点左侧按钮复制过来，不移动原文件）")
            else:
                hint.set("旧共享目录无待迁移资源。")
        for key, state in getattr(self, "_online_browser_state", {}).items():
            target_var = state.get("target_var")
            if target_var is None:
                continue
            try:
                target_var.set(
                    "安装方式：点任意资源条目 → 在版本列表里选一个目标版本 → 点【下载】。")
            except Exception:  # noqa: BLE001
                pass

    def _offer_legacy_resource_migration(self, force: bool = False) -> None:
        """老数据兼容：旧共享目录有资源、当前实例目录为空时，一次性提示**复制**（不移动）。"""
        if not force and self.cfg.get("download", {}).get("isolation_notice_shown"):
            return
        inst = cfg_mod.get_active_instance(self.cfg)
        found = cfg_mod.legacy_shared_resources(self.cfg, inst)
        self.cfg.setdefault("download", {})["isolation_notice_shown"] = True
        try:
            cfg_mod.save_config(self.cfg)
        except Exception:  # noqa: BLE001
            pass
        if not found:
            if force:
                messagebox.showinfo(
                    "旧共享目录检查",
                    f"没有发现需要迁移的旧共享资源。\n\n"
                    f"运行目录：{cfg_mod.instance_game_dir(self.cfg, inst)}\n"
                    f"安装根：{self._current_install_root()}")
            return
        detail = "\n".join(f"· {sub}：{info['count']} 项 ← {info['from']}"
                           for sub, info in sorted(found.items()))
        if not messagebox.askyesno(
                "版本隔离 · 旧资源共享目录",
                "检测到旧版共用的资源目录里还有文件，而当前实例目录是空的：\n\n"
                f"{detail}\n\n"
                f"实例运行目录：{cfg_mod.instance_game_dir(self.cfg, inst)}\n\n"
                "是否把这些文件**复制**到当前实例目录？\n"
                "（只复制，不移动、不删除原文件；同名文件自动跳过。选“否”则保持现状，"
                "原共享目录里的模组仍不会被该实例加载。）"):
            self._safe_log("用户选择暂不迁移旧共享资源（保持原目录不变）")
            return
        report = cfg_mod.copy_legacy_resources(self.cfg, inst, list(found))
        self._safe_log(
            f"旧共享资源已复制到实例目录：成功 {report.get('copied', 0)} 项，"
            f"跳过 {report.get('skipped', 0)} 项，失败 {len(report.get('errors') or [])} 项")
        self.refresh_resources()
        messagebox.showinfo(
            "迁移完成",
            f"已复制 {report.get('copied', 0)} 项到：\n{cfg_mod.instance_game_dir(self.cfg, inst)}\n\n"
            f"跳过同名 {report.get('skipped', 0)} 项；失败 {len(report.get('errors') or [])} 项。\n"
            "原共享目录未做任何删除。")

    def _sync_account_fields(self) -> None:
        auth = self.cfg.get("auth", {}) or {}
        acc = cfg_mod.get_active_account(self.cfg)
        if acc:
            self.username_var.set(acc.get("name", ""))
            self.uuid_var.set(acc.get("uuid", ""))
            self.skin_info_var.set(
                f"当前账户：{acc.get('name')} [{self._auth_mode_label(acc.get('mode', ''))}]；"
                f"皮肤模型：{acc.get('model', 'classic')}；"
                f"皮肤 URL：{acc.get('skin_url') or '（未设置；将显示中性占位头像）'}"
            )
        else:
            self.username_var.set(auth.get("offline_username", ""))
            self.uuid_var.set(auth.get("offline_uuid", ""))
        ext = auth.get("external", {}) or {}
        if hasattr(self, "ext_server_var"):
            self.ext_server_var.set(ext.get("server_url", ""))
            self.ext_user_var.set(ext.get("username", ""))
            self.ext_agent_var.set(ext.get("agent_jar", ""))
            if hasattr(self, "ext_login_status_var"):
                self.ext_login_status_var.set(
                    f"已登录：{ext.get('username')}（外置 Yggdrasil）" if ext.get("access_token")
                    else "未登录；密码只用于本次登录请求，不会写入 config.json。"
                )
        ms = auth.get("microsoft", {}) or {}
        if hasattr(self, "ms_client_var"):
            self.ms_client_var.set(ms.get("client_id", ""))
            self.ms_redirect_var.set(ms.get("redirect_uri", ""))
            if hasattr(self, "ms_login_status_var"):
                self.ms_login_status_var.set(
                    f"已登录：{ms.get('username')}（微软正版）" if ms.get("access_token")
                    else "未登录；本启动器不内置他人 client_id 或凭据。"
                )
        if hasattr(self, "home_account_name_var"):
            self._update_home_accounts()
            # 登录成功/切换账户后，首页登录方式面板必须跟随真实 auth.mode，不能停留在离线页。
            self._sync_home_account_panel()
        self._update_top_status()

    def _selected_version_id(self) -> str:
        idx = self.version_combo.current()
        if 0 <= idx < len(self.version_ids):
            return self.version_ids[idx]
        # 本地版本选择页可能直接写入 version_var，而不经过远程版本下拉。
        return self.version_var.get().strip()

    def _selected_instance_id(self) -> str:
        idx = self.instance_combo.current()
        if 0 <= idx < len(self.instance_items):
            return self.instance_items[idx]["id"]
        return self.cfg.get("active_instance_id", "default")

    # ---------------- 首页/启动页事件（逻辑保持不变） ----------------

    def on_refresh_uuid(self) -> None:
        name = self.username_var.get().strip()
        if not name:
            messagebox.showwarning("提示", "请先输入离线用户名")
            return
        if not self._valid_offline_username(name):
            messagebox.showwarning("离线账户", OFFLINE_USERNAME_RULE_TEXT)
            return
        uuid = cfg_mod.offline_uuid(name)
        self.uuid_var.set(uuid)
        self.cfg.setdefault("auth", {})["offline_username"] = name
        self.cfg["auth"]["offline_uuid"] = uuid
        cfg_mod.save_config(self.cfg)
        self._upsert_offline_account(name, uuid)

    def _upsert_offline_account(self, name: str, uuid: str) -> None:
        auth = self.cfg.setdefault("auth", {})
        accounts = auth.setdefault("accounts", [])
        for acc in accounts:
            if acc.get("mode") == "offline" and acc.get("name") == name:
                acc["uuid"] = uuid
                auth["active_account_id"] = acc["id"]
                cfg_mod.save_config(self.cfg)
                self.refresh_accounts()
                return
        acc = {"id": f"offline-{uuid[:8]}", "mode": "offline", "auth_type": "offline",
               "name": name, "uuid": uuid, "skin_url": "", "model": "classic",
               "cape_url": ""}
        accounts.append(acc)
        auth["active_account_id"] = acc["id"]
        cfg_mod.save_config(self.cfg)
        self.refresh_accounts()

    def on_instance_select(self, _event=None) -> None:
        inst_id = self._selected_instance_id()
        inst_mod.set_active(self.cfg, inst_id)
        cfg_mod.save_config(self.cfg)
        self._ensure_active_instance_ready()
        self._sync_game_dir()
        self.refresh_java()
        self.refresh_installed()
        self.refresh_local()
        # r7.8：切换实例后资源页必须整体按新实例刷新，不能残留上一个实例的列表。
        try:
            self.refresh_resources()
        except Exception as exc:  # noqa: BLE001
            self._safe_log(f"切换实例后刷新资源失败：{type(exc).__name__}: {exc}")
        self._safe_log(f"已切换实例：{cfg_mod.get_active_instance(self.cfg).get('name')}"
                       f"｜运行目录：{self._current_game_dir()}")

    def on_instance_list_select(self) -> None:
        sel = self.instance_listbox.curselection()
        if not sel:
            return
        inst_id = self.instance_items[sel[0]]["id"]
        inst_mod.set_active(self.cfg, inst_id)
        cfg_mod.save_config(self.cfg)
        self._ensure_active_instance_ready()
        self.refresh_instances()
        self._sync_game_dir()
        self.refresh_java()
        self.refresh_installed()
        try:
            self.refresh_resources()
        except Exception as exc:  # noqa: BLE001
            self._safe_log(f"切换实例后刷新资源失败：{type(exc).__name__}: {exc}")
        self.refresh_version_sources()

    def on_new_instance(self) -> None:
        name = simpledialog.askstring("新建实例", "实例名称（如：生存存档、整合包测试）：", parent=self.root)
        if not name:
            return
        try:
            inst = inst_mod.create_instance(self.cfg, name)
            cfg_mod.save_config(self.cfg)
            self.refresh_instances()
            self._sync_game_dir()
            try:
                self.refresh_resources()
            except Exception:  # noqa: BLE001
                pass
            self._log(f"已新建实例：{inst['name']}（{inst['id']}），"
                      f"独立运行目录：{cfg_mod.instance_game_dir(self.cfg, inst)}")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("新建失败", str(exc))

    def on_copy_instance(self) -> None:
        src = cfg_mod.get_active_instance(self.cfg)
        name = simpledialog.askstring("复制实例", "新实例名称（将复制 mods/资源包/config/存档，不含游戏本体）：", parent=self.root)
        if not name:
            return
        try:
            new = inst_mod.create_instance(self.cfg, name)
            src_dir = src["game_directory"]
            dst_dir = new["game_directory"]
            for d in ["mods", "resourcepacks", "shaderpacks", "datapacks", "config", "saves", "screenshots"]:
                s = os.path.join(src_dir, d)
                if os.path.isdir(s):
                    shutil.copytree(s, os.path.join(dst_dir, d), dirs_exist_ok=True)
            cfg_mod.save_config(self.cfg)
            self.refresh_instances()
            self._log(f"已复制用户文件到新实例：{new['name']}（游戏本体需在新实例重新安装版本）")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("复制失败", str(exc))

    def on_rename_instance(self) -> None:
        inst = cfg_mod.get_active_instance(self.cfg)
        name = simpledialog.askstring("重命名实例", "新名称：", initialvalue=inst.get("name", ""), parent=self.root)
        if not name:
            return
        inst["name"] = name
        cfg_mod.save_config(self.cfg)
        self.refresh_instances()

    def on_delete_instance(self) -> None:
        inst = cfg_mod.get_active_instance(self.cfg)
        if len(self.instance_items) <= 1:
            messagebox.showwarning("无法删除", "至少保留一个实例")
            return
        if not messagebox.askyesno("确认删除", f"删除实例「{inst['name']}」？\n内部实例目录会一并删除；外部手动选择的目录只移除记录。"):
            return
        try:
            inst_mod.delete_instance(self.cfg, inst["id"], delete_files=True)
            cfg_mod.save_config(self.cfg)
            self.refresh_instances()
            self._ensure_active_instance_ready()
            self._sync_game_dir()
            self.refresh_installed()
            try:
                self.refresh_resources()
            except Exception:  # noqa: BLE001
                pass
            self._safe_log(f"已删除实例「{inst.get('name')}」；当前实例切换为 "
                           f"{cfg_mod.get_active_instance(self.cfg).get('name')}"
                           f"（{self._current_game_dir()}）")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("删除失败", str(exc))

    def on_open_instance_dir(self) -> None:
        localfiles.open_folder(self._current_game_dir())

    def on_browse_game_dir(self) -> None:
        path = filedialog.askdirectory(title="选择游戏目录（可选择已有 .minecraft 目录，或新建空目录）")
        if not path:
            return
        inst = cfg_mod.get_active_instance(self.cfg)
        inst["game_directory"] = os.path.abspath(path)
        cfg_mod.save_config(self.cfg)
        self._sync_game_dir()
        self.refresh_java()
        self.refresh_installed()
        self.refresh_local()

    def on_refresh_versions(self) -> None:
        self.cfg.setdefault("version", {})["source"] = self.source_var.get()
        self.cfg["version"]["type_filter"] = self.type_var.get()
        cfg_mod.save_config(self.cfg)
        # 手动刷新时重新扫描本机 MC 资源，便于用户刚安装游戏后读取草方块贴图。
        self._grass_texture_paths = None
        self._grass_texture_scanned_dir = None
        self.status_var.set("正在加载版本清单…")
        self._start_version_fetch(show_loading=True, force=True)

    def on_install_version(self) -> None:
        version = self._selected_version_id()
        if not version:
            messagebox.showwarning("提示", "请先刷新并选择一个版本")
            return
        # 统一走“加载器选择 → 目录确认 → 下载”的新流程，避免旧入口绕过目录确认。
        self._install_version_card(version)

    def on_refresh_java(self) -> None:
        self.refresh_java()

    def on_pick_java(self) -> None:
        path = filedialog.askopenfilename(title="选择 java.exe（通常在 Java 安装目录的 bin 下）",
                                          filetypes=[("java.exe", "java.exe"), ("可执行文件", "*.exe"), ("所有文件", "*.*")])
        if not path:
            return
        self.cfg.setdefault("java", {})["executable_path"] = path
        cfg_mod.save_config(self.cfg)
        self.refresh_java()
        self._log(f"已手动指定 Java：{path}")

    def _update_java_hint(self) -> None:
        version = self._selected_version_id()
        game_dir = self._current_game_dir()
        required = java_detect.required_java_major(game_dir, version) if version else None
        manual_path = str((self.cfg.get("java", {}) or {}).get("executable_path") or "").strip()
        chosen = None
        if manual_path and os.path.isfile(manual_path):
            chosen = next(
                (c for c in self.java_candidates
                 if os.path.realpath(str(c.get("path", ""))) == os.path.realpath(manual_path)),
                None,
            )
        if chosen is None and not (manual_path and os.path.isfile(manual_path)) and self.java_candidates:
            chosen = self.java_candidates[0]
        if required:
            if chosen and chosen["major"] >= required:
                self.java_hint_var.set(f"该版本建议 Java {required}+；当前首选 Java {chosen['major']}，匹配。")
            else:
                self.java_hint_var.set(f"该版本建议 Java {required}+；当前未找到匹配 Java，可手动选择或在“版本”页下载运行时（未实测）。")
        else:
            self.java_hint_var.set("选择版本后可查看建议 Java 版本。")
        if hasattr(self, "hero_java_var"):
            if chosen and chosen.get("path"):
                is_manual = chosen.get("source") == "手动选择" or (
                    manual_path and os.path.realpath(str(chosen.get("path", ""))) == os.path.realpath(manual_path)
                )
                suffix = "（手动）" if is_manual else "（自动检测）"
                # 状态卡标签列已有「Java」，值只放版本号与来源，避免重复前缀。
                self.hero_java_var.set(f"{chosen.get('major', '?')}{suffix}")
            else:
                self.hero_java_var.set(ui_text.STATUS_JAVA_EMPTY)

    def on_launch(self) -> None:
        if getattr(self, "mod_update_busy", False):
            messagebox.showwarning(
                "模组更新中",
                "模组正在下载或替换旧 jar，为避免文件占用导致启动失败，请等待更新完成后再启动；"
                "如需中止，请回到「资源 → 模组」页查看状态（当前版本不会在更新中强行启动游戏）。")
            return
        # 用户名由下方按 offline/external/microsoft 分支解析；不能在分支前强制离线输入框。
        username = ""
        version = self._selected_version_id()
        if not version:
            messagebox.showwarning("提示", "请先选择游戏版本")
            return
        # r7.8 版本隔离：run_dir 是实例运行目录（--gameDir），install_root 是版本定义根
        # （versions/libraries/assets），两者必须分开解析，否则多实例会共用同一个目录。
        game_dir = self._current_game_dir()
        install_root = self._version_definition_root(version)
        self._ensure_active_instance_ready()
        if not ver_mod.is_version_installed(version, install_root):
            if messagebox.askyesno(
                    "版本未安装",
                    f"版本 {version} 尚未安装在游戏安装根：\n{install_root}\n\n是否先下载安装？"):
                self.on_install_version()
            return
        java_path = self.cfg.get("java", {}).get("executable_path") or ""
        if not isinstance(java_path, str):
            # 配置被写成非字符串（例如误存了 Java 候选 dict）时不直接使用，改为自动探测
            java_path = ""
        if not java_path:
            resolved = java_detect.resolve_java(self.cfg, game_dir)
            if not resolved:
                messagebox.showerror("缺少 Java", "未找到 Java。请安装 Java 17/21（按 MC 版本），或在首页手动选择 java.exe。")
                return
            # resolve_java 返回候选 dict（{"path","major","version_text","source"}），
            # 真正的可执行文件路径在 "path" 键。若把整个 dict 当路径传入，命令首元素会变成
            # dict，日志 " ".join(...) 即抛 TypeError: sequence item 0: expected str instance, dict found。
            if isinstance(resolved, dict):
                java_path = resolved.get("path") or ""
            else:
                java_path = str(resolved)
            if not java_path or not isinstance(java_path, str):
                messagebox.showerror("缺少 Java", "Java 探测结果异常，请在首页手动选择 java.exe。")
                return
        # 按当前账户模式准备启动身份；三种模式都必须有真实可用的身份材料。
        auth_cfg = self.cfg.setdefault("auth", {})
        auth_mode = auth_cfg.get("mode", "offline")
        active_acc = cfg_mod.get_active_account(self.cfg) or {}
        if auth_mode == "offline":
            username = str(active_acc.get("name") or self.username_var.get().strip() or "").strip()
            if not username:
                messagebox.showwarning("提示", "请先在「账户」页添加或选择离线用户名")
                return
            uuid = str(active_acc.get("uuid") or self.uuid_var.get().strip() or cfg_mod.offline_uuid(username)).strip()
            auth_cfg["mode"] = "offline"
            auth_cfg["offline_username"] = username
            auth_cfg["offline_uuid"] = uuid
            self.username_var.set(username)
            self.uuid_var.set(uuid)
            self._upsert_offline_account(username, uuid)
        elif auth_mode == "external":
            ext = auth_cfg.get("external", {}) or {}
            if not ext.get("access_token"):
                messagebox.showwarning("外置账户未登录", "请先在「账户」页填写外置账号密码并点击“登录外置账户”。")
                return
            username = str(ext.get("username") or active_acc.get("name") or "").strip()
            uuid = str(ext.get("profile_uuid") or active_acc.get("uuid") or "").strip()
            if not username or not uuid:
                messagebox.showwarning("外置账户信息不完整", "登录响应缺少角色名或 UUID，请重新登录外置账户。")
                return
            agent = str(ext.get("agent_jar") or "").strip()
            agent_candidates = [agent] if agent else []
            if agent and not os.path.isfile(agent):
                agent_candidates.append(os.path.join(cfg_mod.project_root(), agent))
            if not agent or not any(os.path.isfile(p) for p in agent_candidates):
                messagebox.showerror(
                    "缺少 authlib-injector.jar",
                    "外置登录启动需要有效的 authlib-injector.jar。\n"
                    "请在「账户」页选择 jar 路径后再启动；当前不会伪装成已注入。",
                )
                return
        elif auth_mode == "microsoft":
            ms = auth_cfg.get("microsoft", {}) or {}
            if not ms.get("access_token"):
                messagebox.showwarning("微软账户未登录", "请先在「账户」页完成微软正版授权登录。")
                return
            username = str(ms.get("username") or active_acc.get("name") or "").strip()
            uuid = str(ms.get("profile_uuid") or active_acc.get("uuid") or "").strip()
            if not username or not uuid:
                messagebox.showwarning("微软账户信息不完整", "登录响应缺少账户名或 UUID，请重新登录。")
                return
        else:
            messagebox.showerror("未知账户模式", f"config.json 中 auth.mode={auth_mode!r}，请在账户页重新选择。")
            return
        # 保存启动参数（与账户模式无关）
        self.cfg.setdefault("launch", {})["memory_mb"] = int(self.memory_var.get())
        self.cfg["launch"]["jvm_arguments"] = self.jvm_var.get().strip()
        self.cfg["launch"]["auto_close_after_launch"] = bool(self.auto_close_var.get())
        self.cfg["launch"]["kill_on_close"] = bool(self.kill_on_close_var.get())
        self.cfg["launch"]["auto_chinese_language"] = bool(self.auto_chinese_var.get())
        cfg_mod.save_config(self.cfg)

        # r7.7：该实例 / 版本的独立启动参数优先于全局设置（没有配置时与 r7.6 完全相同）。
        profile_key, launch_profile = self._launch_profile_for(game_dir, version)
        memory_mb = int(self.memory_var.get())
        jvm_args = list(self.jvm_var.get().split())
        auto_chinese = bool(self.cfg.get("launch", {}).get("auto_chinese_language", True))
        if launch_profile:
            try:
                if int(launch_profile.get("memory_mb") or 0) > 0:
                    memory_mb = int(launch_profile["memory_mb"])
            except Exception:  # noqa: BLE001
                pass
            profile_jvm = str(launch_profile.get("jvm_arguments") or "").strip()
            if profile_jvm:
                jvm_args = profile_jvm.split()
            profile_java = str(launch_profile.get("java_path") or "").strip()
            if profile_java and os.path.isfile(profile_java):
                java_path = profile_java
            if "auto_chinese_language" in launch_profile:
                auto_chinese = bool(launch_profile.get("auto_chinese_language"))
            self._safe_log(f"使用实例独立启动参数：{profile_key}（内存 {memory_mb} MB，JVM 参数 {len(jvm_args)} 项）")

        # 启动前静态写入游戏内语言；失败只记录明确提示，不伪装成功，也不阻断用户启动。
        language_result = game_language.prepare_game_language(
            game_dir,
            version,
            enabled=auto_chinese,
        )
        self._log(language_result.get("message", "游戏语言配置未执行。"))
        if language_result.get("error"):
            self.status_var.set("自动中文设置失败；可在游戏内手动选择简体中文。")
        elif language_result.get("language_available") is False:
            self.status_var.set("已写入 zh_cn，但未检测到完整中文语言文件。")

        try:
            options = game_launcher.build_options(
                self.cfg.get("auth", {}), username, uuid, game_dir, java_path,
                memory_mb, jvm_args, version, install_root=install_root,
            )
            command = game_launcher.build_command(version, install_root, options)
            command = game_launcher.post_process_command(command, self.cfg.get("auth", {}))
            # 最后一道防线：统一为纯字符串列表，保证日志拼接与 subprocess 都不会收到 dict
            command = game_launcher.normalize_command(command)
        except NotImplementedError as exc:
            messagebox.showinfo("尚未实现", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("组装启动命令失败", installer.friendly_error(exc))
            return

        inst_now = cfg_mod.get_active_instance(self.cfg)
        self._safe_log(
            f"版本隔离：实例「{inst_now.get('name', '—')}」｜--gameDir={game_dir}｜"
            f"版本定义根={install_root}｜版本={version}")
        self._log("启动命令：" + self._format_command_preview(command) + " …（已省略参数）")
        self.launch_status_var.set("启动中…")
        try:
            self.proc = game_launcher.launch_game(command, game_dir, self.q)
            self.q.put(("launch_started", self.proc.pid))
            if self.auto_close_var.get():
                self.root.after(1500, self.root.destroy)
        except Exception as exc:  # noqa: BLE001
            self.launch_status_var.set("启动失败")
            self._sync_launch_buttons(running=False)
            self.diag.stage("launch_failed", ok=False, error=exc)
            messagebox.showerror("启动失败", f"{type(exc).__name__}: {exc}\n请检查 Java 路径、游戏目录与版本文件。")
            self._log("启动失败：" + str(exc))

    def on_stop(self) -> None:
        if self.proc:
            self.launch_status_var.set("正在停止…")
            game_launcher.stop_process(self.proc)
            self._log("已发送停止信号。")

    def on_save_log(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".log", filetypes=[("日志文件", "*.log"), ("文本", "*.txt")])
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.log_text.get("1.0", tk.END))
        self._log(f"日志已保存：{path}")

    # ---------------- 版本/实例页事件（逻辑保持不变） ----------------

    def on_install_loader(self) -> None:
        loader_id = self.loader_var.get()
        mc_version = self.loader_mc_var.get().strip() or self._selected_version_id()
        if not mc_version:
            messagebox.showwarning("提示", "请填写或选择 MC 版本")
            return
        game_dir = self._current_game_dir()
        cb = {"setStatus": lambda s: self.q.put(("status", str(s))),
              "setProgress": lambda p: self.q.put(("progress", p, None)),
              "setMax": lambda m: self.q.put(("progress", None, m))}

        def work():
            return installer.install_loader(loader_id, mc_version, game_dir, callback=cb)

        def done(result, error):
            if error:
                self._log("加载器安装失败：" + installer.friendly_error(error))
                messagebox.showerror("加载器安装失败", installer.friendly_error(error))
            else:
                self._log(f"{LOADER_LABELS.get(loader_id, loader_id)} 安装完成，启动版本 id：{result}")
                self.refresh_installed()

        self._run_bg(work, done)

    # ---------------- 整合包统一导入 / 导出（ui5 收敛：一个主入口 + 自动识别） ----------------

    def _dnd_available(self) -> bool:
        """可选拖拽库 tkinterdnd2；缺失时静默回退到点击选择，不影响启动。"""
        try:
            import tkinterdnd2  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False

    def _enable_drop_zone(
        self,
        widget: tk.Widget,
        kind: str = "modpack",
        enabled_text: str | None = None,
        fallback_text: str | None = None,
    ) -> None:
        """注册拖拽目标；tkinterdnd2 缺失或初始化失败时保留点击选择，不让资源页崩溃。"""
        if not self._dnd_available():
            if fallback_text:
                try:
                    widget.configure(text=fallback_text)
                except Exception:  # noqa: BLE001
                    pass
            return
        try:
            from tkinterdnd2 import DND_FILES, TkinterDnD

            try:
                TkinterDnD._require(self.root)
            except Exception:  # noqa: BLE001
                pass
            try:
                widget._dnd_original_bg = widget.cget("bg")
            except Exception:  # noqa: BLE001
                widget._dnd_original_bg = "#F5F6F7"
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", lambda e, k=kind: self._on_drop_files(e, k))
            widget.dnd_bind("<<DragEnter>>", lambda e, w=widget: self._set_drop_highlight(w, True))
            widget.dnd_bind("<<DragOver>>", lambda e, w=widget: self._set_drop_highlight(w, True))
            widget.dnd_bind("<<DragLeave>>", lambda e, w=widget: self._set_drop_highlight(w, False))
            widget.configure(text=enabled_text or "已启用拖拽：将 .mrpack / .zip 拖到此处（也可点击选择）")
        except Exception as exc:  # noqa: BLE001
            # 拖拽初始化失败不影响点击选择与其它功能；保留具体原因到日志和按钮提示。
            reason = f"{type(exc).__name__}: {exc}"[:120]
            try:
                widget.configure(text=f"拖拽初始化失败，仍可点击选择（{reason}）")
            except Exception:  # noqa: BLE001
                pass
            self._log(f"tkinterdnd2 拖拽初始化失败，已回退点击选择：{type(exc).__name__}: {exc}")

    def _set_drop_highlight(self, widget: tk.Widget, active: bool) -> None:
        """拖入悬停反馈；只改背景/边框，不做高频重绘。"""
        try:
            if active:
                widget.configure(bg="#E4E4E4", relief="solid", borderwidth=2)
            else:
                original = getattr(widget, "_dnd_original_bg", "#F5F6F7")
                widget.configure(bg=original, relief="solid", borderwidth=1)
        except Exception:  # noqa: BLE001
            pass

    def _on_drop_files(self, event: tk.Event, kind: str = "modpack") -> None:
        raw = getattr(event, "data", "") or ""
        paths = resource_drag.parse_drop_data(raw, getattr(self.root.tk, "splitlist", None))
        if not paths:
            return
        self._log(f"收到拖入文件（{kind}）：{', '.join(paths)}")
        if kind == "mods":
            self._handle_mod_drop_paths(paths)
        elif kind == "modpack":
            self._handle_modpack_drop_paths(paths)
        else:
            self._handle_resource_drop_paths(kind, paths)

    def _handle_modpack_drop_paths(self, paths: list[str]) -> None:
        urls = [p for p in paths if resource_drag.is_url(p)]
        local = [p for p in paths if not resource_drag.is_url(p) and os.path.exists(p)]
        missing = [p for p in paths if not resource_drag.is_url(p) and not os.path.exists(p)]
        if urls:
            messagebox.showinfo(
                "网页链接暂不直接下载",
                "检测到 http(s) 链接。请先把网页中的文件保存到本地，再拖入整合包区；"
                "在线搜索/下载仍可使用资源页原有链路。",
            )
        if missing:
            messagebox.showerror("文件不存在", "以下拖入路径无法访问：\n" + "\n".join(missing[:5]))
        if not local:
            return
        if len(local) > 1:
            self._log("本次拖入多个整合包，先处理第一个；其余文件请逐个拖入。")
        try:
            self.on_import_modpack(local[0])
        except Exception as exc:  # noqa: BLE001
            self.diag.stage("modpack_drop_failed", ok=False, error=exc)
            messagebox.showerror("整合包导入失败", f"{type(exc).__name__}: {exc}")

    def _copy_dropped_path(self, src: str, target_dir: str) -> str:
        """把拖入的文件/文件夹复制到目标目录；文件夹合并复制，文件覆盖同名项。"""
        os.makedirs(target_dir, exist_ok=True)
        dest = os.path.join(target_dir, os.path.basename(src.rstrip("/\\")))
        if os.path.isdir(src):
            shutil.copytree(src, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dest)
        return dest

    def _import_world_folder_path(self, src: str, saves_dir: str) -> str:
        """把含 level.dat 的世界文件夹非破坏复制到 saves，重名时加时间戳。"""
        world_name = localfiles._safe_world_folder_name(os.path.basename(src.rstrip("/\\")), "imported_world")
        target = os.path.join(saves_dir, world_name)
        if os.path.exists(target):
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            candidate = os.path.join(saves_dir, f"{world_name}_imported_{stamp}")
            index = 1
            while os.path.exists(candidate):
                candidate = os.path.join(saves_dir, f"{world_name}_imported_{stamp}_{index}")
                index += 1
            target = candidate
        shutil.copytree(src, target)
        return target

    def _handle_resource_drop_paths(self, kind: str, paths: list[str]) -> None:
        """资源包/光影/皮肤/世界/数据包拖放路由；世界 zip 走解压导入，数据包选择目标存档。"""
        urls = [p for p in paths if resource_drag.is_url(p)]
        local = [p for p in paths if not resource_drag.is_url(p) and os.path.exists(p)]
        missing = [p for p in paths if not resource_drag.is_url(p) and not os.path.exists(p)]
        if urls:
            messagebox.showinfo(
                "网页链接暂不直接下载",
                "检测到 http(s) 链接。请先把资源文件保存到本地，再拖入对应资源区；"
                "在线资源仍可使用资源页的搜索与安装按钮。",
            )
        if missing:
            messagebox.showerror("文件不存在", "以下拖入路径无法访问：\n" + "\n".join(missing[:5]))
        if not local:
            return
        game_dir = self._current_game_dir()
        if not game_dir or not os.path.isdir(game_dir):
            target = self._ask_import_target("拖入的资源")
            if target is None:
                return
            game_dir, _inst = target
        try:
            imported: list[str] = []
            failed: list[str] = []
            if kind == "saves":
                saves_dir = localfiles.subdir(game_dir, "saves")
                os.makedirs(saves_dir, exist_ok=True)
                for path in local:
                    try:
                        if os.path.isfile(path) and path.lower().endswith(".zip"):
                            result = localfiles.import_world_zip(path, saves_dir)
                            imported.append(str(result.get("world_name") or result.get("target_dir") or path))
                        elif os.path.isdir(path) and os.path.isfile(os.path.join(path, "level.dat")):
                            target_dir = self._import_world_folder_path(path, saves_dir)
                            imported.append(os.path.basename(target_dir))
                        else:
                            failed.append(path)
                    except Exception as exc:  # noqa: BLE001
                        failed.append(f"{path}（{type(exc).__name__}: {exc}）")
                title = "世界导入完成"
                detail = "已导入：\n" + "\n".join(imported[:8]) if imported else "没有可导入的世界。"
                if failed:
                    detail += "\n\n失败：\n" + "\n".join(failed[:5])
                messagebox.showwarning(title, detail) if failed else messagebox.showinfo(title, detail)
            elif kind == "datapacks":
                saves_dir = localfiles.subdir(game_dir, "saves")
                save_dir = filedialog.askdirectory(
                    title="选择目标世界存档（文件夹内须有 level.dat）",
                    initialdir=saves_dir if os.path.isdir(saves_dir) else game_dir,
                    mustexist=True,
                )
                if not save_dir:
                    return
                if not os.path.isfile(os.path.join(save_dir, "level.dat")):
                    messagebox.showerror("不是有效世界存档", "请选择包含 level.dat 的世界文件夹；数据包必须放入具体存档的 datapacks 目录。")
                    return
                target_dir = os.path.join(save_dir, "datapacks")
                for path in local:
                    try:
                        self._copy_dropped_path(path, target_dir)
                        imported.append(os.path.basename(path.rstrip("/\\")))
                    except Exception as exc:  # noqa: BLE001
                        failed.append(f"{path}（{type(exc).__name__}: {exc}）")
                messagebox.showinfo(
                    "数据包已放入目标存档",
                    f"目标：{target_dir}\n已导入：{', '.join(imported[:8]) or '无'}"
                    + (f"\n失败：{len(failed)} 项" if failed else ""),
                )
            else:
                target_dir = localfiles.subdir(game_dir, kind)
                for path in local:
                    try:
                        dest = self._copy_dropped_path(path, target_dir)
                        imported.append(os.path.basename(dest))
                    except Exception as exc:  # noqa: BLE001
                        failed.append(f"{path}（{type(exc).__name__}: {exc}）")
                label = localfiles.MANAGED_LABELS.get(kind, kind)
                messagebox.showinfo(
                    f"{label}导入完成",
                    f"目标目录：{target_dir}\n已导入：{', '.join(imported[:8]) or '无'}"
                    + (f"\n失败：{len(failed)} 项" if failed else ""),
                )
            self.refresh_resource_category(kind)
            self.refresh_local()
            self.refresh_resources()
        except Exception as exc:  # noqa: BLE001
            self.diag.stage("resource_drop_failed", ok=False, error=exc)
            messagebox.showerror("资源导入失败", f"{type(exc).__name__}: {exc}")
            self._log(f"资源拖入导入失败：{type(exc).__name__}: {exc}")

    def _handle_mod_drop_paths(self, paths: list[str]) -> None:
        """模组拖入：识别 jar/zip/文件夹，校验目标实例，复用 resource_import 复制并刷新。"""
        items, routed_modpacks, unsupported = resource_drag.mod_items_from_paths(paths)
        if routed_modpacks:
            self._handle_modpack_drop_paths(routed_modpacks)
        urls = [p for p in unsupported if resource_drag.is_url(p)]
        bad = [p for p in unsupported if not resource_drag.is_url(p)]
        if urls:
            messagebox.showinfo(
                "网页链接暂不直接下载",
                "检测到 http(s) 链接。请先把模组文件保存到本地，再拖入模组区；"
                "在线搜索/下载仍可使用资源页原有链路。",
            )
        if bad:
            messagebox.showwarning(
                "不支持的文件类型",
                "以下内容不是可导入的模组文件（支持 .jar、含模组的 .zip 或模组文件夹）：\n"
                + "\n".join(bad[:5]),
            )
        if not items:
            return

        zip_items = [item for item in items if item.get("path", "").lower().endswith(".zip")]
        if zip_items:
            continue_zip = messagebox.askyesno(
                "确认 .zip 模组",
                "检测到 .zip 文件。\n\n"
                "【是】安全解压并导入其中的 .jar；若压缩包本身是模组 jar，会自动改名为 .jar；\n"
                "【否】取消这些 .zip（如果它是整合包，请拖到“整合包”区）。",
            )
            if not continue_zip:
                items = [item for item in items if not item.get("path", "").lower().endswith(".zip")]
        if not items:
            return

        game_dir = self._current_game_dir()
        if not game_dir or not os.path.isdir(game_dir):
            target = self._ask_import_target("拖入的模组")
            if target is None:
                return
            game_dir, _inst = target
        try:
            installed_versions = ver_mod.installed_version_ids(game_dir)
        except Exception:  # noqa: BLE001 - 版本扫描失败不阻断导入
            installed_versions = []
        if not installed_versions:
            proceed = messagebox.askyesno(
                "当前目录还没有游戏版本",
                f"目标游戏目录：{game_dir}\n\n"
                "这里尚未检测到已安装的 Minecraft 版本。\n"
                "【是】仍导入到该目录的 mods 文件夹；之后安装版本时请选择同一个目录。\n"
                "【否】先去版本下载页安装版本，避免版本选择页看不到模组。",
            )
            if not proceed:
                self._show_page("versions")
                return
        try:
            os.makedirs(game_dir, exist_ok=True)
            report = resource_drag.install_mod_items(items, game_dir, conflict="rename")
        except Exception as exc:  # noqa: BLE001
            self.diag.stage("mod_drop_install_failed", ok=False, error=exc)
            messagebox.showerror("模组导入失败", f"{type(exc).__name__}: {exc}")
            self._log(f"模组拖入导入失败：{type(exc).__name__}: {exc}")
            return

        self.local_type_var.set("mods")
        self.refresh_local()
        self.refresh_resources()
        summary = resource_drag.report_summary(report)
        self._log("模组拖入导入结果：\n" + summary)
        self.diag.stage(
            "mod_drop_installed",
            imported=len(report.get("imported", [])),
            skipped=len(report.get("skipped", [])),
            failed=len(report.get("failed", [])),
            target_game_dir=report.get("target_game_dir", ""),
        )
        if report.get("failed"):
            messagebox.showwarning("模组导入完成但有失败项", summary)
        else:
            messagebox.showinfo("模组导入完成", summary)

    @staticmethod
    def _zip_find_member(names: list[str], filename: str, max_depth: int = 2) -> str | None:
        for n in names:
            parts = n.replace("\\", "/").split("/")
            if len(parts) <= max_depth and parts[-1].lower() == filename.lower():
                return n
        return None

    @staticmethod
    def _zip_has_top_marker(names: list[str], markers: set[str]) -> bool:
        tops = set()
        for n in names:
            parts = n.replace("\\", "/").split("/")
            if len(parts) >= 2 and parts[0]:
                tops.add(parts[0].lower())
        return bool(tops & {m.lower() for m in markers})

    def _detect_modpack_kind(self, path: str) -> tuple[str, dict]:
        """识别整合包类型。返回 (kind, info)。

        kind: mrpack / cf / generic / corrupt / unknown。
        不假设所有 zip 同构：按清单文件与目录标记分别判断。
        """
        low = path.lower()
        if os.path.isdir(path):
            if os.path.isfile(os.path.join(path, "modrinth.index.json")):
                return "mrpack", {"reason": "folder-modrinth-index"}
            if os.path.isfile(os.path.join(path, "manifest.json")):
                return "cf", {"reason": "folder-curseforge-manifest"}
            markers = {"mods", "resourcepacks", "shaderpacks", "config", "saves", "datapacks", "instance-manifest.json"}
            if any(os.path.exists(os.path.join(path, m)) for m in markers):
                return "generic", {"reason": "folder-markers"}
            return "unknown", {"reason": "folder-no-manifest"}

        if low.endswith(".mrpack"):
            return "mrpack", {"reason": "extension-mrpack"}

        if low.endswith(".zip"):
            try:
                with zipfile.ZipFile(path, "r") as zf:
                    names = zf.namelist()
            except zipfile.BadZipFile as exc:
                return "corrupt", {"error": f"压缩包损坏或不是有效 zip：{exc}"}
            except Exception as exc:  # noqa: BLE001
                return "corrupt", {"error": f"无法读取 zip：{type(exc).__name__}: {exc}"}
            if self._zip_find_member(names, "modrinth.index.json"):
                return "mrpack", {"reason": "zip-modrinth-index"}
            if self._zip_find_member(names, "manifest.json"):
                return "cf", {"reason": "zip-curseforge-manifest"}
            if self._zip_find_member(names, "instance-manifest.json") or self._zip_has_top_marker(
                names, {"mods", "resourcepacks", "shaderpacks", "config", "saves", "datapacks"}
            ):
                return "generic", {"reason": "zip-instance-markers"}
            return "unknown", {"reason": "zip-no-manifest"}

        return "unknown", {"reason": "unsupported-extension"}

    def _ask_import_target(self, default_name: str) -> tuple[str, dict | None] | None:
        """询问新建独立实例还是导入当前实例。返回 (game_dir, inst)；取消返回 None。"""
        ans = messagebox.askyesnocancel(
            "选择导入目标",
            f"是否为「{default_name}」创建独立新实例？\n\n"
            "【是】新建实例并切换（推荐，版本隔离，不影响当前实例）\n"
            "【否】导入到当前实例\n"
            "【取消】放弃导入",
        )
        if ans is None:
            return None
        if ans:
            try:
                inst = inst_mod.create_instance(self.cfg, default_name)
                cfg_mod.save_config(self.cfg)
                self.refresh_instances()
                self._sync_game_dir()
                # 内部实例的 game_directory 可能为空串，统一用 instance_game_dir 解析为绝对目录
                game_dir = cfg_mod.instance_game_dir(self.cfg, inst)
                return game_dir, inst
            except Exception as exc:  # noqa: BLE001
                messagebox.showerror("创建实例失败", str(exc))
                return None
        return self._current_game_dir(), cfg_mod.get_active_instance(self.cfg)

    def _stage_mrpack_file(self, path: str) -> tuple[str, str | None]:
        """把含 modrinth.index.json 的 zip/文件夹统一暂存为 .mrpack 供 mclib 安装。"""
        if os.path.isfile(path) and path.lower().endswith(".mrpack"):
            return path, None
        fd, tmp = tempfile.mkstemp(suffix=".mrpack", prefix="mc_imp_")
        os.close(fd)
        try:
            if os.path.isfile(path):
                with open(path, "rb") as src, open(tmp, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            else:
                with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
                    for root, _dirs, files in os.walk(path):
                        for f in files:
                            full = os.path.join(root, f)
                            zf.write(full, os.path.relpath(full, path))
        except Exception:  # noqa: BLE001
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        return tmp, tmp

    def _import_mrpack_path(self, path: str) -> None:
        base = os.path.splitext(os.path.basename(path.rstrip("/\\")))[0] or "整合包"
        target = self._ask_import_target(base)
        if target is None:
            return
        game_dir, _inst = target
        try:
            stage_path, tmp_path = self._stage_mrpack_file(path)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导入失败", f"无法准备整合包文件：{exc}")
            return
        cb = {"setStatus": lambda s: self.q.put(("status", str(s))),
              "setProgress": lambda p: self.q.put(("progress", p, None)),
              "setMax": lambda m: self.q.put(("progress", None, m))}

        def work():
            info = installer.mrpack_info(stage_path)
            installer.install_mrpack(stage_path, game_dir, callback=cb,
                                     install_root=self._current_install_root())
            return info

        def done(result, error):
            if tmp_path:
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            if error:
                self._log("整合包导入失败：" + installer.friendly_error(error))
                messagebox.showerror("导入失败", installer.friendly_error(error))
            else:
                name = (result or {}).get("name") or base
                mc = (result or {}).get("minecraftVersion") or "未知"
                self._log(f"整合包「{name}」导入完成：MC {mc}，目录 {game_dir}")
                self.refresh_installed()
                self.refresh_local()
                self.refresh_instances()
                messagebox.showinfo("导入完成", f"整合包「{name}」已导入（MC {mc}）。\n实例目录：{game_dir}\n请在「版本」页确认加载器与版本。")

        self._run_bg(work, done)

    def _import_generic_archive(self, path: str, is_folder: bool = False) -> None:
        base = os.path.basename(path.rstrip("/\\")) or "整合包"
        target = self._ask_import_target(base)
        if target is None:
            return
        game_dir, _inst = target
        try:
            if is_folder:
                copied = localfiles.import_local_folder(path, game_dir)
                detail = f"已从文件夹复制：{', '.join(copied) or '无匹配目录'}"
            else:
                top = localfiles.import_local_zip(path, game_dir)
                detail = f"已解压到实例目录；顶层条目：{', '.join(top)}"
            self._log(detail)
            self.refresh_local()
            self.refresh_instances()
            messagebox.showinfo(
                "导入完成",
                detail + "\n\n说明：通用 zip/文件夹只复制 mods/资源包/config/saves 等用户文件，"
                "不会自动安装 MC 版本或加载器；请在「版本」页安装对应版本与加载器。",
            )
        except zipfile.BadZipFile:
            messagebox.showerror("导入失败", "文件损坏或不是有效 zip（可能下载不完整、被改后缀或已加密）。请重新下载或解压后用“选择文件夹”导入。")
        except PermissionError:
            messagebox.showerror("导入失败", "无法写入实例目录（文件被占用、权限不足或目录只读）。请关闭游戏后重试，或更换实例目录。")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导入失败", f"解压/复制失败：{type(exc).__name__}: {exc}")

    def _import_cf_path(self, path: str) -> None:
        try:
            manifest_path = path
            tmp_dir = None
            if os.path.isfile(path) and path.lower().endswith(".zip"):
                tmp_dir = tempfile.mkdtemp(prefix="mc_cf_")
                with zipfile.ZipFile(path, "r") as zf:
                    member = self._zip_find_member(zf.namelist(), "manifest.json")
                    if not member:
                        raise ValueError("zip 内未找到 manifest.json")
                    zf.extract(member, tmp_dir)
                manifest_path = os.path.join(tmp_dir, member)
            info = localfiles.parse_curseforge_manifest(manifest_path)
            loader_text = ", ".join(
                str(l.get("id", "")) for l in info["loaders"] if isinstance(l, dict) and l.get("id")
            ) or "未标注"
            files = "\n".join(
                f"- projectID {f['projectID']} / fileID {f['fileID']}（required={f['required']}）"
                for f in info["files"][:30]
            )
            messagebox.showinfo(
                "CurseForge 清单解析结果",
                f"名称：{info['name']}\nMC 版本：{info['mc_version']}\n加载器：{loader_text}\n"
                f"文件数：{len(info['files'])}\n{files}\n\n{info['note']}\n"
                "提示：CurseForge 自动下载需要 API Key；建议改用 .mrpack、本地文件夹或通用 zip 导入。",
            )
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("解析失败", f"无法解析 CurseForge 清单：{type(exc).__name__}: {exc}")

    def on_import_modpack(self, path: str | None = None) -> None:
        """统一导入主入口：自动识别 .mrpack / zip / 文件夹，不让用户先判断格式。"""
        if path is None:
            path = filedialog.askopenfilename(
                title="选择整合包文件（.mrpack / .zip）；文件夹请点“选择文件夹”",
                filetypes=[("整合包文件", "*.mrpack *.zip"), ("所有文件", "*.*")],
            )
        if not path:
            return
        if os.path.isdir(path):
            kind, _info = self._detect_modpack_kind(path)
            if kind == "mrpack":
                self._import_mrpack_path(path)
            elif kind == "cf":
                self._import_cf_path(path)
            elif kind == "generic":
                self._import_generic_archive(path, is_folder=True)
            else:
                messagebox.showerror(
                    "无法识别的文件夹",
                    "该文件夹缺少整合包清单或 mods/resourcepacks/config 等目录。\n"
                    "请选择解压后的整合包文件夹，或直接选择原始 .mrpack/.zip 文件。",
                )
            return
        if not os.path.isfile(path):
            messagebox.showerror("导入失败", f"找不到文件：\n{path}")
            return
        kind, info = self._detect_modpack_kind(path)
        if kind == "mrpack":
            self._import_mrpack_path(path)
        elif kind == "cf":
            self._import_cf_path(path)
        elif kind == "generic":
            self._import_generic_archive(path, is_folder=False)
        elif kind == "corrupt":
            messagebox.showerror("导入失败", info.get("error", "文件损坏或无法读取。"))
        else:
            messagebox.showerror(
                "无法识别的整合包",
                "未找到可识别的整合包清单：\n"
                "· Modrinth：modrinth.index.json（.mrpack 本质是 zip）\n"
                "· CurseForge：manifest.json（自动下载需 API Key）\n"
                "· 通用实例包：instance-manifest.json 或 mods/resourcepacks/config/saves 等目录\n\n"
                "若这是普通 zip，请先解压，再用“选择文件夹”导入；若文件下载不完整，请重新下载。",
            )

    def on_import_advanced(self) -> None:
        """高级/特定格式入口：保留旧的四个指定入口，主界面不铺一排按钮。"""
        win = self._theme_toplevel()
        win.title("高级导入方式")
        win.transient(self.root)
        win.grab_set()
        win.geometry("420x260")
        box = ttk.Frame(win, padding=16)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="选择特定导入方式（常规导入请用实例页“导入整合包”）：",
                  foreground=PALETTE["muted"], wraplength=380).pack(anchor="w", pady=(0, 10))
        ttk.Button(box, text="导入 .mrpack（Modrinth，指定文件）", style="Accent.TButton",
                   command=lambda: (win.destroy(), self.on_import_mrpack())).pack(fill="x", pady=4)
        ttk.Button(box, text="导入本地 zip（通用实例包）", style="Small.TButton",
                   command=lambda: (win.destroy(), self.on_import_zip())).pack(fill="x", pady=4)
        ttk.Button(box, text="导入本地文件夹（mods/资源包/config 等）", style="Small.TButton",
                   command=lambda: (win.destroy(), self.on_import_folder())).pack(fill="x", pady=4)
        ttk.Button(box, text="解析 CurseForge manifest（仅元数据，不下载）", style="Small.TButton",
                   command=lambda: (win.destroy(), self.on_parse_cf())).pack(fill="x", pady=4)
        ttk.Button(box, text="关闭", style="Small.TButton", command=win.destroy).pack(fill="x", pady=(10, 0))

    def on_export_modpack(self) -> None:
        """统一导出主入口：弹窗选择通用 zip / .mrpack / 仅备份，主界面只留一个按钮。"""
        win = self._theme_toplevel()
        win.title("导出整合包 / 备份")
        win.transient(self.root)
        win.grab_set()
        win.geometry("520x410")
        win.update_idletasks()
        try:
            px = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - 520) // 2)
            py = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - 410) // 2)
            win.geometry(f"520x410+{px}+{py}")
        except Exception:  # noqa: BLE001
            pass
        box = ttk.Frame(win, padding=18)
        box.pack(fill="both", expand=True)
        ttk.Label(box, text="选择导出类型：", font=FONT_BOLD).pack(anchor="w", pady=(0, 8))
        kind_var = tk.StringVar(value="zip")
        saves_var = tk.BooleanVar(value=False)
        choices = [
            ("zip", "通用 zip 备份（推荐）：mods / 资源包 / 光影 / 数据包 / config"),
            ("mrpack", "Modrinth .mrpack（overrides 方式；index.files 为空，不含在线下载条目）"),
            ("backup", "仅备份核心文件：mods / config / saves（不含资源包、光影、数据包）"),
        ]
        for value, label in choices:
            ttk.Radiobutton(box, text=label, variable=kind_var, value=value).pack(anchor="w", pady=3)
        save_chk = ttk.Checkbutton(box, text="同时包含 saves 存档目录（通用 zip / .mrpack 生效）", variable=saves_var)
        save_chk.pack(anchor="w", pady=(8, 4))
        loader_row = ttk.Frame(box)
        loader_row.pack(fill="x", pady=(4, 0))
        ttk.Label(loader_row, text=".mrpack 加载器（可选）：").pack(side="left")
        ttk.Combobox(loader_row, textvariable=self.export_loader_var,
                     values=[""] + list(LOADER_LABELS), state="readonly", width=14).pack(side="left")
        ttk.Label(box, text="说明：导出只含用户文件，不含官方 jar/库/资源；他人版权模组/资源请确认分发许可。",
                  foreground=PALETTE["muted"], wraplength=470, justify="left").pack(anchor="w", pady=(6, 10))

        def confirm() -> None:
            kind = kind_var.get()
            include_saves = bool(saves_var.get())
            win.destroy()
            if kind == "zip":
                path = filedialog.asksaveasfilename(defaultextension=".zip", filetypes=[("zip", "*.zip")],
                                                     initialfile="instance-export.zip")
                if path:
                    self._export_zip_to(path, include_saves=include_saves, dirs=None)
            elif kind == "backup":
                path = filedialog.asksaveasfilename(defaultextension=".zip", filetypes=[("zip", "*.zip")],
                                                     initialfile="instance-backup.zip")
                if path:
                    self._export_zip_to(path, include_saves=True, dirs=["mods", "config", "saves"])
            else:
                path = filedialog.asksaveasfilename(defaultextension=".mrpack", filetypes=[("mrpack", "*.mrpack")],
                                                    initialfile="export.mrpack")
                if path:
                    self._export_mrpack_to(path, include_saves=include_saves)

        btn_row = ttk.Frame(box)
        btn_row.pack(fill="x", pady=(8, 0))
        ttk.Button(btn_row, text="确定导出", style="Accent.TButton", command=confirm).pack(side="right", padx=(8, 0))
        ttk.Button(btn_row, text="取消", style="Small.TButton", command=win.destroy).pack(side="right")

    def _export_zip_to(self, path: str, include_saves: bool, dirs: list[str] | None) -> None:
        game_dir = self._current_game_dir()
        try:
            localfiles.export_instance_zip(game_dir, path, include_saves=include_saves, dirs=dirs)
            self._log(f"已导出通用 zip：{path}")
            messagebox.showinfo("导出完成", f"已导出：{path}\n注意：不含官方游戏本体；他人版权模组/资源请确认分发许可。")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导出失败", f"{type(exc).__name__}: {exc}")

    def _export_mrpack_to(self, path: str, include_saves: bool) -> None:
        game_dir = self._current_game_dir()
        mc_version = self._selected_version_id() or simpledialog.askstring("MC 版本", "请输入该实例的 MC 版本（如 1.21.1）：")
        if not mc_version:
            return
        try:
            localfiles.export_mrpack(
                game_dir, path,
                name=cfg_mod.get_active_instance(self.cfg).get("name", "导出整合包"),
                mc_version=mc_version, loader=self.export_loader_var.get() or None,
                include_saves=include_saves,
            )
            self._log(f"已导出 mrpack（overrides 方式）：{path}")
            messagebox.showinfo("导出完成", "已生成 .mrpack（模组/资源/config 放在 overrides；index.files 为空，未含在线下载 URL/sha1）。")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导出失败", f"{type(exc).__name__}: {exc}")

    def on_import_mrpack(self) -> None:
        path = filedialog.askopenfilename(title="选择 .mrpack 整合包", filetypes=[("Modrinth 整合包", "*.mrpack"), ("所有文件", "*.*")])
        if not path:
            return
        game_dir = self._current_game_dir()
        cb = {"setStatus": lambda s: self.q.put(("status", str(s))),
              "setProgress": lambda p: self.q.put(("progress", p, None)),
              "setMax": lambda m: self.q.put(("progress", None, m))}

        def work():
            info = installer.mrpack_info(path)
            installer.install_mrpack(path, game_dir, callback=cb,
                                     install_root=self._current_install_root())
            return info

        def done(result, error):
            if error:
                self._log("mrpack 导入失败：" + installer.friendly_error(error))
                messagebox.showerror("导入失败", installer.friendly_error(error))
            else:
                self._log(f"整合包「{result.get('name')}」导入完成：MC {result.get('minecraftVersion')}，目录 {game_dir}")
                self.refresh_installed()
                self.refresh_local()

        self._run_bg(work, done)

    def on_import_zip(self) -> None:
        path = filedialog.askopenfilename(title="选择本地 zip 整合包/实例压缩包", filetypes=[("zip", "*.zip"), ("所有文件", "*.*")])
        if not path:
            return
        game_dir = self._current_game_dir()
        try:
            top = localfiles.import_local_zip(path, game_dir)
            self._log(f"已解压到实例目录：{game_dir}；顶层条目：{', '.join(top)}")
            self.refresh_local()
            messagebox.showinfo("导入完成", "已解压到当前实例目录。请在“模组”页检查 mods/资源包，必要时安装对应版本与加载器。")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导入失败", str(exc))

    def on_import_folder(self) -> None:
        src = filedialog.askdirectory(title="选择包含 mods/resourcepacks/config 等目录的整合包文件夹")
        if not src:
            return
        game_dir = self._current_game_dir()
        try:
            copied = localfiles.import_local_folder(src, game_dir)
            self._log(f"已从文件夹复制：{', '.join(copied) or '无匹配目录'}")
            self.refresh_local()
            messagebox.showinfo("导入完成", f"已复制目录：{', '.join(copied) or '无'}")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导入失败", str(exc))

    def on_parse_cf(self) -> None:
        path = filedialog.askopenfilename(title="选择 CurseForge manifest.json 或其所在文件夹",
                                          filetypes=[("manifest.json", "manifest.json"), ("json", "*.json"), ("文件夹", "*.*")])
        if not path:
            return
        try:
            info = localfiles.parse_curseforge_manifest(path)
            files = "\n".join(f"- projectID {f['projectID']} / fileID {f['fileID']}（required={f['required']}）" for f in info["files"][:30])
            messagebox.showinfo(
                "CurseForge manifest 解析结果",
                f"名称：{info['name']}\nMC 版本：{info['mc_version']}\n加载器：{info['loaders']}\n"
                f"文件数：{len(info['files'])}\n{files}\n\n{info['note']}",
            )
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("解析失败", str(exc))

    def on_export_zip(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".zip", filetypes=[("zip", "*.zip")], initialfile="instance-export.zip")
        if not path:
            return
        game_dir = self._current_game_dir()
        try:
            localfiles.export_instance_zip(game_dir, path, include_saves=messagebox.askyesno("包含存档？", "是否把 saves 存档目录也打包进去？"))
            self._log(f"已导出通用 zip：{path}")
            messagebox.showinfo("导出完成", f"已导出：{path}\n注意：不含官方游戏本体；他人版权模组/资源请确认分发许可。")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导出失败", str(exc))

    def on_export_mrpack(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".mrpack", filetypes=[("mrpack", "*.mrpack")], initialfile="export.mrpack")
        if not path:
            return
        game_dir = self._current_game_dir()
        mc_version = self._selected_version_id() or simpledialog.askstring("MC 版本", "请输入该实例的 MC 版本（如 1.21.1）：")
        if not mc_version:
            return
        try:
            localfiles.export_mrpack(
                game_dir, path, name=cfg_mod.get_active_instance(self.cfg).get("name", "导出整合包"),
                mc_version=mc_version, loader=self.export_loader_var.get() or None,
                include_saves=messagebox.askyesno("包含存档？", "是否把 saves 存档目录也放入 overrides？"),
            )
            self._log(f"已导出 mrpack（overrides 方式）：{path}")
            messagebox.showinfo("导出完成", "已生成 .mrpack（模组/资源/config 放在 overrides；index.files 为空，未含在线下载 URL/sha1）。")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导出失败", str(exc))

    def on_delete_version(self) -> None:
        sel = self.installed_listbox.curselection()
        if not sel:
            return
        version = self.installed_items[sel[0]]
        game_dir = self._current_game_dir()
        if not messagebox.askyesno("确认删除", f"删除版本 {version} 的游戏文件？（不影响实例内 mods/存档）"):
            return
        try:
            ver_mod.delete_version(version, game_dir)
            self._log(f"已删除版本文件：{version}")
            self.refresh_installed()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("删除失败", str(exc))

    def on_reinstall_version(self) -> None:
        sel = self.installed_listbox.curselection()
        if not sel:
            return
        version = self.installed_items[sel[0]]
        game_dir = self._current_game_dir()
        cb = {"setStatus": lambda s: self.q.put(("status", str(s))),
              "setProgress": lambda p: self.q.put(("progress", p, None)),
              "setMax": lambda m: self.q.put(("progress", None, m))}
        self._run_bg(lambda: installer.install_vanilla(version, game_dir, callback=cb),
                     lambda r, e: (self._log("修复安装完成") if not e else messagebox.showerror("修复失败", installer.friendly_error(e)),
                                   self.refresh_installed()))

    def on_open_crash(self) -> None:
        localfiles.open_folder(localfiles.subdir(self._current_game_dir(), "crash-reports"))

    # ---------------- 模组页事件（逻辑保持不变） ----------------

    def on_mod_search(self) -> None:
        query = self.mod_query_var.get().strip()
        if not query:
            messagebox.showwarning("提示", "请输入搜索关键词")
            return
        self.mod_status_var.set("搜索中…")
        project_type = self.mod_type_var.get()
        game_version = self.mod_mc_var.get().strip() or None
        loader = self.mod_loader_var.get() or None

        def work():
            return modrinth.search_projects(query, project_type=project_type, game_version=game_version, loader=loader, limit=20)

        def done(result, error):
            self.q.put(("mod_results", result or [], str(error) if error else ""))

        self._run_bg(work, done)

    def on_mod_install(self) -> None:
        sel = self.mod_tree.selection()
        if not sel:
            messagebox.showwarning("提示", "请先在结果列表选择一个项目")
            return
        hit = self.mod_hits[int(sel[0])]
        project_id = hit.get("project_id")
        project_type = self.mod_type_var.get()
        game_version = self.mod_mc_var.get().strip() or None
        loader = self.mod_loader_var.get() or None
        if not game_version:
            try:
                selected_version = str(self._selected_version_id() or "").strip()
            except Exception:  # noqa: BLE001 - 版本选择状态不可用时保持为空
                selected_version = ""
            game_version = selected_version or None
        if not game_version:
            proceed = messagebox.askyesno(
                "未指定 MC 版本",
                "没有填写或选择 MC 版本，Modrinth 可能返回不兼容的模组文件。\n\n"
                "【是】仍尝试安装；\n【否】返回填写 MC 版本。",
            )
            if not proceed:
                return
        if project_type == "mod" and not loader:
            try:
                _ctx_game_dir, ctx_game_version, ctx_loader = self._mod_update_context()
                loader = ctx_loader or None
                if not game_version and ctx_game_version:
                    game_version = ctx_game_version
            except Exception:  # noqa: BLE001 - 上下文不可用时保留用户手动选择
                pass
        if game_version:
            game_version, loader = self._normalize_game_version_loader(game_version, loader or "")
        if project_type == "mod" and not loader:
            proceed = messagebox.askyesno(
                "未指定加载器",
                "没有选择 Fabric / Forge / Quilt / NeoForge 加载器，可能下载到不匹配的模组文件。\n\n"
                "【是】仍尝试安装；\n【否】返回选择加载器。",
            )
            if not proceed:
                return
        game_dir = self._current_game_dir()
        target_map = {"mod": "mods", "resourcepack": "resourcepacks", "datapack": "datapacks", "shader": "shaderpacks"}
        target_key = target_map.get(project_type, "mods")
        target_dir = ""
        if project_type != "mod":
            loader = None
        try:
            if not game_dir or not os.path.isabs(game_dir):
                raise ValueError("当前游戏目录无效，请先选择或安装一个实例/版本。")
            target_dir = localfiles.subdir(game_dir, target_key)
            if project_type == "mod":
                try:
                    installed_versions = ver_mod.installed_version_ids(game_dir)
                except Exception:  # noqa: BLE001 - 版本扫描失败不阻断目录写入
                    installed_versions = []
                if not installed_versions:
                    proceed = messagebox.askyesno(
                        "当前目录还没有游戏版本",
                        f"目标目录：{game_dir}\n\n"
                        "这里尚未检测到已安装的 Minecraft 版本。\n"
                        "【是】仍写入 mods 目录（之后安装版本时请选择同一个游戏目录）；\n"
                        "【否】先去版本下载页安装版本。",
                    )
                    if not proceed:
                        self._show_page("versions")
                        return
            os.makedirs(target_dir, exist_ok=True)
            test_file = os.path.join(target_dir, ".write_test")
            with open(test_file, "wb") as handle:
                handle.write(b"ok")
            os.remove(test_file)
        except Exception as exc:  # noqa: BLE001 - 目录创建/权限失败要给中文原因
            self.mod_status_var.set("目标目录不可用")
            messagebox.showerror(
                "无法写入安装目录",
                f"目标目录：{target_dir}\n原因：{type(exc).__name__}: {exc}\n"
                "请先在版本/实例页选择有效游戏目录，或检查目录权限与磁盘空间。",
            )
            return
        self.mod_status_var.set(f"下载安装中…目标：{target_dir}")

        def work():
            return modrinth.install_mod(project_id, target_dir, game_version=game_version, loader=loader)

        def done(result, error):
            if error:
                self.mod_status_var.set("安装失败")
                messagebox.showerror("安装失败", f"{type(error).__name__}: {error}\n可能是版本不匹配、网络问题或该项目无匹配文件。")
            else:
                filename, version_number = result
                self.mod_status_var.set(f"已安装：{filename}（{version_number}）→ {target_dir}")
                self._log(f"已安装 {project_type}：{filename} -> {target_dir}")
                self.refresh_local()
                messagebox.showinfo(
                    "安装完成",
                    f"文件：{filename}\n版本：{version_number}\n目标目录：{target_dir}",
                )

        self._run_bg(work, done)

    # ---------------- 模组更新检查 / 手动更新 / 自动更新框架 ----------------

    def _load_mod_update_settings(self) -> None:
        mu = self.cfg.setdefault("mod_updates", {})
        if hasattr(self, "auto_mod_update_var"):
            self.auto_mod_update_var.set(bool(mu.get("auto_mod_update", False)))
        mode = str(mu.get("auto_mod_update_mode", "check_only"))
        if mode not in ("check_only", "auto_download"):
            mode = "check_only"
        if hasattr(self, "auto_mod_update_mode_var"):
            self.auto_mod_update_mode_var.set(mode)
        if hasattr(self, "mod_check_on_open_var"):
            self.mod_check_on_open_var.set(bool(mu.get("check_on_page_open", True)))
        if hasattr(self, "mod_backup_before_update_var"):
            self.mod_backup_before_update_var.set(bool(mu.get("backup_before_update", True)))

    def _save_mod_update_settings(self) -> None:
        mu = self.cfg.setdefault("mod_updates", {})
        mu["auto_mod_update"] = bool(self.auto_mod_update_var.get())
        mu["auto_mod_update_mode"] = self.auto_mod_update_mode_var.get()
        mu["check_on_page_open"] = bool(self.mod_check_on_open_var.get())
        mu["backup_before_update"] = bool(self.mod_backup_before_update_var.get())
        try:
            cfg_mod.save_config(self.cfg)
        except Exception as exc:  # noqa: BLE001
            self._log(f"模组更新设置保存失败：{type(exc).__name__}: {exc}")

    def _normalize_game_version_loader(self, version_id: str, loader: str = "") -> tuple[str, str]:
        """把 fabric-loader-... 内部 ID 归一化为游戏版本，并在缺失时补加载器。"""
        raw = str(version_id or "").strip()
        info = local_versions.detect_loader(raw) if raw else {}
        game_version = str(info.get("game_version") or raw).strip()
        if not loader and info.get("loader") and info.get("loader") != "vanilla":
            loader = str(info.get("loader")).strip()
        return game_version, loader

    def _mod_update_context(self) -> tuple[str, str, str]:
        game_dir = self._current_game_dir()
        game_version = ""
        if hasattr(self, "_selected_version_id"):
            try:
                game_version = str(self._selected_version_id() or "").strip()
            except Exception:  # noqa: BLE001
                game_version = ""
        if not game_version and hasattr(self, "version_var"):
            game_version = self.version_var.get().strip()
        if not game_version:
            game_version = str(self.cfg.get("version", {}).get("selected", "") or "").strip()
        loader = ""
        active_instance_id = ""
        if hasattr(self, "_selected_instance_id"):
            try:
                active_instance_id = str(self._selected_instance_id() or "")
            except Exception:  # noqa: BLE001
                active_instance_id = ""
        for inst in getattr(self, "instance_items", []) or []:
            if str(inst.get("id") or "") == active_instance_id:
                loader = str(inst.get("loader") or inst.get("mod_loader") or "").strip()
                break
        if not loader and hasattr(self, "loader_var"):
            loader = self.loader_var.get().strip()
        game_version, loader = self._normalize_game_version_loader(game_version, loader)
        return game_dir, game_version, loader

    def _set_mod_update_busy(self, busy: bool) -> None:
        self.mod_update_busy = busy
        state = "disabled" if busy else "normal"
        if hasattr(self, "mod_check_btn"):
            self.mod_check_btn.configure(state=state)
        if hasattr(self, "mod_update_btn"):
            self.mod_update_btn.configure(state=state)

    def on_check_mod_updates(self, manual: bool = False, auto: bool = False) -> None:
        if self.mod_update_busy:
            if manual:
                messagebox.showinfo("模组更新", "正在检查或更新中，请稍候。")
            return
        game_dir, game_version, loader = self._mod_update_context()
        if not game_dir or not os.path.isdir(game_dir):
            self.mod_update_status_var.set("当前实例游戏目录无效，无法检查模组更新。")
            if manual:
                messagebox.showwarning("模组更新", "当前实例游戏目录无效，请先选择实例。")
            return
        self._set_mod_update_busy(True)
        self.mod_update_status_var.set(f"正在检查 {game_version or '未知版本'} / {loader or '未知加载器'} 的兼容更新…")
        base = str(self.cfg.get("download", {}).get("modrinth_base", modrinth.DEFAULT_BASE))
        timeout = int(self.cfg.get("download", {}).get("request_timeout", 25) or 25)

        def work():
            return mod_updates.scan_installed_mods(
                game_dir, game_version=game_version, loader=loader, base=base, timeout=timeout)

        def done(result, error):
            self._on_mod_update_scan(result or [], error, manual=manual, auto=auto)

        self._run_bg(work, done)

    def _on_mod_update_scan(self, result: list[dict], error, manual: bool = False, auto: bool = False) -> None:
        self._set_mod_update_busy(False)
        if error:
            self.mod_update_status_var.set(f"检查失败：{type(error).__name__}: {error}")
            if manual:
                messagebox.showerror("模组更新检查失败", f"{type(error).__name__}: {error}\n请检查网络或 Modrinth 服务状态。")
            return
        self.mod_update_items = result
        self.mod_update_tree.delete(*self.mod_update_tree.get_children())
        update_count = 0
        unknown_count = 0
        for idx, item in enumerate(result):
            if item.get("update_available"):
                update_count += 1
            if item.get("status") == "无法识别来源":
                unknown_count += 1
            self.mod_update_tree.insert(
                "", "end", iid=str(idx),
                values=(item.get("name", item.get("file", "")),
                        item.get("current_version", "—") or "—",
                        item.get("latest_version", "—") or "—",
                        item.get("status", ""),
                        item.get("detail", "")))
        self.mod_update_status_var.set(
            f"扫描 {len(result)} 个模组；可更新 {update_count} 个；无法识别来源 {unknown_count} 个。"
            "仅可更新可匹配 Modrinth 元数据的模组，手动复制/来源不明的模组不会猜测更新。")
        if manual and update_count == 0:
            messagebox.showinfo("模组更新", "检查完成：没有发现可更新模组，或当前没有兼容版本。")
        if auto and self.auto_mod_update_var.get() and self.auto_mod_update_mode_var.get() == "auto_download":
            available = [x for x in result if x.get("update_available")]
            if available:
                self._start_mod_update(available)

    def on_update_selected_mods(self) -> None:
        selected = self.mod_update_tree.selection()
        if not selected:
            messagebox.showwarning("模组更新", "请先在列表中选择要更新的模组。")
            return
        items = []
        for iid in selected:
            try:
                idx = int(iid)
            except ValueError:
                continue
            if 0 <= idx < len(self.mod_update_items):
                item = self.mod_update_items[idx]
                if item.get("update_available"):
                    items.append(item)
        if not items:
            messagebox.showwarning("模组更新", "所选模组没有可更新版本；无法识别来源的模组不会自动更新。")
            return
        backup = bool(self.mod_backup_before_update_var.get())
        if not messagebox.askyesno(
                "确认更新模组",
                f"将更新 {len(items)} 个模组。\n"
                f"更新前{'会' if backup else '不会'}备份旧 jar；下载失败或校验失败会保留旧文件。\n是否继续？"):
            return
        self._start_mod_update(items)

    def _start_mod_update(self, items: list[dict]) -> None:
        if self.mod_update_busy:
            return
        game_dir, _game_version, _loader = self._mod_update_context()
        if not game_dir or not os.path.isdir(game_dir):
            messagebox.showerror("模组更新", "当前实例游戏目录无效，无法更新。")
            return
        backup = bool(self.mod_backup_before_update_var.get())
        self._set_mod_update_busy(True)
        self.mod_update_status_var.set(f"正在下载并替换 {len(items)} 个模组；旧文件备份策略：{'开启' if backup else '关闭'}…")

        def progress(message: str) -> None:
            self.q.put(("mod_update_progress", str(message)))

        def work():
            return mod_updates.update_mods(items, game_dir, backup=backup, progress_cb=progress)

        def done(result, error):
            self._on_mod_update_done(result, error)

        self._run_bg(work, done)

    def _on_mod_update_done(self, report: dict | None, error) -> None:
        self._set_mod_update_busy(False)
        if error:
            self.mod_update_status_var.set(f"模组更新失败：{type(error).__name__}: {error}")
            messagebox.showerror("模组更新失败", f"{type(error).__name__}: {error}\n旧文件应已保留；请查看日志。")
            return
        self.mod_update_report = report or {}
        updated = report.get("updated", []) if report else []
        failed = report.get("failed", []) if report else []
        skipped = report.get("skipped", []) if report else []
        self.mod_update_status_var.set(
            f"更新完成：成功 {len(updated)}，失败 {len(failed)}，跳过 {len(skipped)}。备份目录：{report.get('backup_dir', '未备份') if report else '—'}")
        for row in updated:
            self._log(f"模组已更新：{row.get('name')} {row.get('old_version', '')} -> {row.get('new_version', '')}；备份：{row.get('backup_path', '')}")
        for row in failed:
            self._log(f"模组更新失败：{row.get('name')}：{row.get('error', '')}")
        messagebox.showinfo(
            "模组更新报告",
            f"成功 {len(updated)} 个；失败 {len(failed)} 个；跳过 {len(skipped)} 个。\n"
            f"备份目录：{report.get('backup_dir', '未备份') if report else '—'}\n"
            "失败项已尽量保留旧 jar；如需回滚可使用备份目录中的旧文件。")
        self.on_check_mod_updates(manual=False)

    def _maybe_check_mod_updates_on_page(self) -> None:
        if not hasattr(self, "mod_check_on_open_var"):
            return
        if self.mod_check_on_open_var.get() and not self.mod_update_busy:
            self.on_check_mod_updates(manual=False, auto=True)

    def on_local_delete(self) -> None:
        sel = self.local_listbox.curselection()
        if not sel:
            return
        item = self.local_items[sel[0]]
        game_dir = self._current_game_dir()
        if not messagebox.askyesno("确认删除", f"删除 {item['name']}？"):
            return
        try:
            localfiles.delete_path(item["path"], game_dir)
            self.refresh_local()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("删除失败", str(exc))

    def on_local_open(self) -> None:
        localfiles.open_folder(localfiles.subdir(self._current_game_dir(), self.local_type_var.get()))

    def on_local_add(self) -> None:
        category = self.local_type_var.get()
        if category == "mods":
            files = filedialog.askopenfilenames(
                title="选择模组 .jar / .zip（可多选）",
                filetypes=[("模组文件", "*.jar *.zip"), ("所有文件", "*.*")],
            )
            if files:
                self._handle_mod_drop_paths(list(files))
            return
        game_dir = self._current_game_dir()
        if not game_dir or not os.path.isabs(game_dir):
            messagebox.showwarning("无法确定游戏目录", "请先在版本/实例页选择或安装一个游戏目录，再导入本地文件。")
            return
        files = filedialog.askopenfilenames(title="选择要复制进实例目录的文件")
        if not files:
            return
        target = localfiles.subdir(game_dir, category)
        os.makedirs(target, exist_ok=True)
        copied = 0
        if category == "saves":
            for f in files:
                if f.lower().endswith(".zip"):
                    result = localfiles.import_world_zip(f, target)
                    copied += 1
                    self._log(f"世界 zip 已导入：{result.get('world_name')} -> {result.get('target_dir')}")
                else:
                    shutil.copy2(f, os.path.join(target, os.path.basename(f)))
                    copied += 1
        elif category == "datapacks":
            saves_dir = localfiles.subdir(game_dir, "saves")
            save_dir = filedialog.askdirectory(
                title="选择目标世界存档（文件夹内须有 level.dat）",
                initialdir=saves_dir if os.path.isdir(saves_dir) else game_dir,
                mustexist=True,
            )
            if not save_dir:
                return
            if not os.path.isfile(os.path.join(save_dir, "level.dat")):
                messagebox.showerror("不是有效世界存档", "数据包必须放入包含 level.dat 的世界文件夹下的 datapacks 目录。")
                return
            target = os.path.join(save_dir, "datapacks")
            os.makedirs(target, exist_ok=True)
            for f in files:
                shutil.copy2(f, os.path.join(target, os.path.basename(f)))
                copied += 1
        else:
            for f in files:
                shutil.copy2(f, os.path.join(target, os.path.basename(f)))
                copied += 1
        self.refresh_local()
        self.refresh_resources()
        self._log(f"已复制 {copied} 个文件到 {target}")

    def on_local_import_folder(self) -> None:
        """选择文件夹导入；模组文件夹走拖拽同款解析/解压/冲突重命名链路。"""
        category = self.local_type_var.get()
        folder = filedialog.askdirectory(title="选择要导入的文件夹")
        if not folder:
            return
        if category == "mods":
            self._handle_mod_drop_paths([folder])
            return
        game_dir = self._current_game_dir()
        if not game_dir or not os.path.isabs(game_dir):
            messagebox.showwarning("无法确定游戏目录", "请先在版本/实例页选择或安装一个游戏目录，再导入文件夹。")
            return
        target = localfiles.subdir(game_dir, category)
        os.makedirs(target, exist_ok=True)
        dest = resource_import._unique_destination(target, os.path.basename(folder.rstrip("/\\")), "rename")
        if dest is None:
            messagebox.showinfo("导入跳过", f"目标已存在：{folder}")
            return
        try:
            shutil.copytree(folder, dest)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("文件夹导入失败", f"{type(exc).__name__}: {exc}")
            return
        self.refresh_local()
        self._log(f"已复制文件夹到 {dest}")

    # ---------------- 账户页事件（逻辑保持不变） ----------------

    def on_account_add(self) -> None:
        name = simpledialog.askstring(
            "添加离线账户",
            "离线用户名（3–16 位，仅英文字母、数字、下划线或连字符）：",
            parent=self.root,
        )
        if not name:
            return
        name = name.strip()
        if not self._valid_offline_username(name):
            messagebox.showwarning("离线账户", OFFLINE_USERNAME_RULE_TEXT)
            return
        uuid = cfg_mod.offline_uuid(name)
        self._upsert_offline_account(name, uuid)
        self._sync_account_fields()

    def on_account_switch(self) -> None:
        sel = self.account_listbox.curselection()
        if not sel:
            return
        acc = self.account_items[sel[0]]
        auth = self.cfg.setdefault("auth", {})
        mode = acc.get("mode", "offline")
        auth["active_account_id"] = acc["id"]
        auth["mode"] = mode
        if mode == "offline":
            auth["offline_username"] = acc.get("name", "")
            auth["offline_uuid"] = acc.get("uuid", "")
        elif mode == "external":
            ext = auth.setdefault("external", {})
            ext["server_url"] = acc.get("server_url") or ext.get("server_url", "")
            ext["username"] = acc.get("name") or ext.get("username", "")
            ext["agent_jar"] = acc.get("agent_jar") or ext.get("agent_jar", "")
            ext["profile_uuid"] = acc.get("uuid", "")
            ext["access_token"] = acc.get("access_token", "")
            ext["client_token"] = acc.get("client_token", "")
            ext["user_properties"] = acc.get("user_properties") or "{}"
        elif mode == "microsoft":
            ms = auth.setdefault("microsoft", {})
            ms["client_id"] = acc.get("client_id") or ms.get("client_id", "")
            ms["redirect_uri"] = acc.get("redirect_uri") or ms.get("redirect_uri", "")
            ms["access_token"] = acc.get("access_token", "")
            ms["refresh_token"] = acc.get("refresh_token", "")
            ms["profile_uuid"] = acc.get("uuid", "")
            ms["username"] = acc.get("name", "")
            ms["expires_at"] = acc.get("expires_at", "")
        cfg_mod.save_config(self.cfg)
        self._sync_account_fields()
        self._update_top_status()
        self._log(f"已切换账户：{acc.get('name')} [{mode}]")

    def on_account_delete(self) -> None:
        sel = self.account_listbox.curselection()
        if not sel:
            return
        acc = self.account_items[sel[0]]
        mode = acc.get("mode", "offline")
        if not messagebox.askyesno("确认删除", f"删除账户 {acc.get('name')} [{mode}]？"):
            return
        auth = self.cfg.setdefault("auth", {})
        accounts = auth.get("accounts", [])
        auth["accounts"] = [a for a in accounts if a.get("id") != acc["id"]]
        if auth.get("active_account_id") == acc["id"]:
            auth["active_account_id"] = "offline-default"
            auth["mode"] = "offline"
            if mode == "offline":
                # r5：删除当前离线账户后清掉残留身份，首页回到“未创建角色”空白态。
                auth["offline_username"] = ""
                auth["offline_uuid"] = ""
            if mode == "external":
                ext = auth.setdefault("external", {})
                ext["access_token"] = ""
                ext["client_token"] = ""
                ext["user_properties"] = "{}"
            elif mode == "microsoft":
                ms = auth.setdefault("microsoft", {})
                ms["access_token"] = ""
                ms["refresh_token"] = ""
                ms["profile_uuid"] = ""
                ms["username"] = ""
                ms["expires_at"] = ""
        cfg_mod.save_config(self.cfg)
        self.refresh_accounts()
        self._sync_account_fields()
        self._update_top_status()

    def on_pick_agent(self) -> None:
        path = filedialog.askopenfilename(title="选择 authlib-injector.jar", filetypes=[("jar", "*.jar"), ("所有文件", "*.*")])
        if path:
            self.ext_agent_var.set(path)

    def on_save_external(self) -> None:
        ext = self.cfg.setdefault("auth", {}).setdefault("external", {})
        ext["server_url"] = self.ext_server_var.get().strip()
        ext["username"] = self.ext_user_var.get().strip()
        ext["agent_jar"] = self.ext_agent_var.get().strip()
        # 密码不写入配置；accessToken/clientToken 仅在登录成功后按当前本地配置能力保存。
        cfg_mod.save_config(self.cfg)
        self._log("已保存外置账户地址/用户名/agent 路径；密码未保存。")
        messagebox.showinfo("已保存", "外置配置已保存。密码不会写入 config.json；请点击“登录外置账户”发起真实 Yggdrasil 请求。")

    def on_save_microsoft(self) -> None:
        ms = self.cfg.setdefault("auth", {}).setdefault("microsoft", {})
        ms["client_id"] = self.ms_client_var.get().strip()
        ms["redirect_uri"] = self.ms_redirect_var.get().strip()
        cfg_mod.save_config(self.cfg)
        self._log("已保存微软 client_id/redirect_uri；未写入任何令牌。")
        messagebox.showinfo("已保存", "微软配置已保存。请点击“开始微软登录”完成浏览器授权；本启动器不内置他人 client_id。")

    @staticmethod
    def _safe_auth_error(exc: Exception) -> str:
        """把网络/授权异常转成中文摘要；不拼接密码、access_token 或 refresh_token。"""
        try:
            import requests
            if isinstance(exc, requests.HTTPError) and exc.response is not None:
                status = exc.response.status_code
                detail = ""
                try:
                    data = exc.response.json()
                    detail = data.get("message") or data.get("errorMessage") or data.get("error") or ""
                except Exception:  # noqa: BLE001
                    detail = (exc.response.text or "")[:160]
                return LauncherApp._redact_secrets(f"HTTP {status}：{detail or '服务器拒绝请求'}")
        except Exception:  # noqa: BLE001
            pass
        if isinstance(exc, (RuntimeError, ValueError, PermissionError, TimeoutError)) and str(exc).strip():
            return LauncherApp._redact_secrets(str(exc)[:220])
        return LauncherApp._redact_secrets(f"{type(exc).__name__}: {str(exc)[:220]}")

    def _upsert_auth_account(self, auth: dict, acc: dict) -> None:
        accounts = auth.setdefault("accounts", [])
        for idx, existing in enumerate(accounts):
            if existing.get("id") == acc.get("id"):
                accounts[idx].update(acc)
                return
        accounts.append(acc)

    def on_external_login(self) -> None:
        server = self.ext_server_var.get().strip()
        username = self.ext_user_var.get().strip()
        password = self.ext_password_var.get()
        agent = self.ext_agent_var.get().strip()
        if not server or not username or not password:
            messagebox.showwarning("缺少外置登录信息", "请填写 Yggdrasil 服务器地址、用户名和密码。")
            return
        if agent and not os.path.isfile(agent):
            if not messagebox.askyesno("agent jar 不存在", f"未找到：\n{agent}\n\n仍要继续登录吗？启动游戏时需要有效 authlib-injector.jar。"):
                return
        self.ext_login_status_var.set("正在请求 Yggdrasil 登录…")

        def work():
            return external_auth.yggdrasil_authenticate(server, username, password, timeout=20)

        def done(result, error):
            if error:
                self.ext_login_status_var.set("外置登录失败，请检查地址、账号密码或皮肤站状态。")
                self._log("外置登录失败：" + self._safe_auth_error(error))
                messagebox.showerror("外置登录失败", self._safe_auth_error(error))
                return
            try:
                self._save_external_login_result(result, server, username, agent)
            except Exception as exc:  # noqa: BLE001
                self.ext_login_status_var.set("登录响应保存失败。")
                self._log("外置登录响应保存失败：" + self._safe_auth_error(exc))
                messagebox.showerror("外置登录响应异常", self._safe_auth_error(exc))

        self._run_bg(work, done)

    def _save_external_login_result(self, result: dict, server: str, username: str, agent: str) -> None:
        profile = external_auth.selected_profile_from_response(result)
        uuid = str(profile.get("id") or "")
        name = str(profile.get("name") or username)
        access_token = str(result.get("accessToken") or "")
        client_token = str(result.get("clientToken") or "")
        skin_url = external_auth.skin_url_from_profile(profile)
        skin_model = external_auth.skin_model_from_profile(profile)
        if not access_token or not uuid:
            raise ValueError("皮肤站响应缺少 accessToken 或角色 UUID，不能切换为外置账户。")
        auth = self.cfg.setdefault("auth", {})
        ext = auth.setdefault("external", {})
        ext.update({
            "server_url": server,
            "username": name,
            "agent_jar": agent,
            "profile_uuid": uuid,
            "access_token": access_token,
            "client_token": client_token,
            "skin_url": skin_url,
            "skin_model": skin_model,
            "user_properties": external_auth.user_properties_json(result),
        })
        acc_id = f"ext-{uuid[:8]}"
        self._upsert_auth_account(auth, {
            "id": acc_id,
            "mode": "external",
            "auth_type": "yggdrasil",
            "name": name,
            "uuid": uuid,
            # r7.8：账户自己也存一份皮肤地址与模型——不用“有没有皮肤文件”隐式判断，
            # 头像按 auth_type 走分支，服务端给了皮肤就原样渲染。
            "skin_url": skin_url,
            "model": skin_model or "classic",
            "cape_url": "",
            "server_url": server,
            "agent_jar": agent,
            "access_token": access_token,
            "client_token": client_token,
            "user_properties": external_auth.user_properties_json(result),
            "expires_at": str(result.get("expiresAt") or result.get("expires_at") or ""),
        })
        auth["active_account_id"] = acc_id
        auth["mode"] = "external"
        cfg_mod.save_config(self.cfg)
        self.ext_password_var.set("")
        self.ext_login_status_var.set(f"已登录：{name}（外置 Yggdrasil）")
        self._log(f"外置账户登录成功：{name} [{uuid[:8]}]；令牌已保存，日志不记录令牌。")
        self.refresh_accounts()
        self._sync_account_fields()
        self._update_top_status()
        messagebox.showinfo("外置登录成功", f"已登录 {name}。启动游戏时将使用 Yggdrasil 令牌与 authlib-injector。")

    def on_external_refresh(self) -> None:
        ext = self.cfg.get("auth", {}).get("external", {}) or {}
        server = ext.get("server_url") or self.ext_server_var.get().strip()
        access_token = ext.get("access_token") or ""
        client_token = ext.get("client_token") or ""
        if not server or not access_token or not client_token:
            messagebox.showwarning("无法刷新外置令牌", "请先完成一次外置登录，并保存服务器地址与令牌。")
            return
        self.ext_login_status_var.set("正在刷新外置令牌…")

        def work():
            return external_auth.yggdrasil_refresh(server, access_token, client_token, timeout=20)

        def done(result, error):
            if error:
                self.ext_login_status_var.set("外置令牌刷新失败，可能需要重新登录。")
                self._log("外置令牌刷新失败：" + self._safe_auth_error(error))
                messagebox.showerror("外置令牌刷新失败", self._safe_auth_error(error))
                return
            try:
                auth = self.cfg.setdefault("auth", {})
                new_access = str(result.get("accessToken") or "")
                new_client = str(result.get("clientToken") or client_token)
                if not new_access:
                    raise ValueError("刷新响应缺少 accessToken。")
                ext["access_token"] = new_access
                ext["client_token"] = new_client
                profile = external_auth.selected_profile_from_response(result)
                if profile.get("id"):
                    ext["profile_uuid"] = str(profile["id"])
                    ext["username"] = str(profile.get("name") or ext.get("username", ""))
                active_acc = next(
                    (a for a in auth.get("accounts", []) if a.get("id") == auth.get("active_account_id")),
                    None,
                )
                if active_acc and active_acc.get("mode") == "external":
                    active_acc.update({
                        "name": ext.get("username", active_acc.get("name", "")),
                        "uuid": ext.get("profile_uuid", active_acc.get("uuid", "")),
                        "server_url": ext.get("server_url", ""),
                        "agent_jar": ext.get("agent_jar", ""),
                        "access_token": new_access,
                        "client_token": new_client,
                        "user_properties": ext.get("user_properties", "{}"),
                    })
                cfg_mod.save_config(self.cfg)
                self.ext_login_status_var.set("外置令牌已刷新。")
                self._log("外置账户令牌刷新成功；日志不记录令牌。")
                self._sync_account_fields()
                self._update_top_status()
            except Exception as exc:  # noqa: BLE001
                self._log("外置令牌刷新保存失败：" + self._safe_auth_error(exc))
                messagebox.showerror("外置令牌刷新异常", self._safe_auth_error(exc))

        self._run_bg(work, done)

    def on_microsoft_login(self) -> None:
        ms = self.cfg.setdefault("auth", {}).setdefault("microsoft", {})
        client_id = str(ms.get("client_id") or "").strip()
        if not client_id and hasattr(self, "ms_client_var"):
            client_id = self.ms_client_var.get().strip()
        redirect_uri = str(ms.get("redirect_uri") or "").strip()
        if not redirect_uri and hasattr(self, "ms_redirect_var"):
            redirect_uri = self.ms_redirect_var.get().strip()
        if not ms_auth.is_valid_azure_client_id(client_id):
            messagebox.showwarning(
                "缺少有效 Azure client_id",
                "当前 client_id 为空或不是 UUID 格式（例如 `gvds` 不能用于微软登录）。"
                "请在首页登录窗口的“高级设置”或账户页填写你自己的 Azure 应用 ID；本启动器不内置他人凭据。",
            )
            return
        if not redirect_uri:
            messagebox.showwarning("缺少重定向 URI", "请填写与 Azure 应用注册一致的重定向 URI。")
            return
        ms["client_id"] = client_id
        ms["redirect_uri"] = redirect_uri
        cfg_mod.save_config(self.cfg)
        try:
            from minecraft_launcher_lib import microsoft_account
            url, state, code_verifier = microsoft_account.get_secure_login_data(client_id, redirect_uri)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("无法生成微软登录链接", self._safe_auth_error(exc))
            return
        login_state = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "code_verifier": code_verifier,
        }
        self._ms_login_state = login_state
        callback_state = None
        try:
            callback_state = ms_auth.start_callback_server(redirect_uri, state)
        except OSError as exc:
            self._log("本地微软回调监听未启动，将使用手动粘贴：" + self._safe_auth_error(exc))
        self._ms_callback_state = callback_state
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
        self._open_ms_login_dialog(url, callback_state)

    def _open_ms_login_center(self) -> None:
        """UI19.4：极简登录窗（一个按钮 → 浏览器），技术选项收进「高级选项」。"""
        from . import gui_ms_login_simple

        gui_ms_login_simple.open_simple_ms_login(self)

    def _apply_ms_profile_simple(self, profile: dict) -> None:
        """极简登录成功后落库：只保存账户与令牌，不弹多余窗口。"""
        auth = self.cfg.setdefault("auth", {})
        ms = auth.setdefault("microsoft", {})
        name = profile.get("name") or "Player"
        uuid_value = profile.get("id") or ""
        ms.update({
            "access_token": profile.get("access_token", ""),
            "refresh_token": profile.get("refresh_token", ""),
            "username": name,
            "uuid": uuid_value,
        })
        auth["mode"] = "microsoft"
        try:
            cfg_mod.save_config(self.cfg)
        except Exception as exc:  # noqa: BLE001
            self._log("微软账户保存失败：" + self._safe_auth_error(exc))
        try:
            self.ms_login_status_var.set(f"已登录：{name}（微软正版）")
        except Exception:  # noqa: BLE001
            pass
        self._log(f"微软账户登录成功：{name} [{str(uuid_value)[:8]}]；令牌已保存，日志不记录令牌。")
        for step in ("refresh_accounts", "_sync_account_fields", "_update_top_status"):
            try:
                getattr(self, step)()
            except Exception:  # noqa: BLE001
                pass

    def _open_ms_login_center_legacy(self) -> None:
        """旧版设备码弹窗（含 client_id 输入框），保留仅供回退参考。"""
        win = self._theme_toplevel()
        win.title("登录 Minecraft")
        win.transient(self.root)
        win.grab_set()
        win.geometry("820x520")
        win.minsize(720, 460)

        ms_cfg = self.cfg.get("auth", {}).get("microsoft", {}) or {}
        state = {
            "cancel_event": None,
            "poll_thread": None,
            "completing": False,
            "device_data": None,
            "generation": 0,
            "open_url": "",
            "display_url": "",
        }

        header = ttk.Frame(win, style="Card.TFrame")
        header.pack(fill="x", padx=20, pady=(18, 8))
        ttk.Label(header, text="登录 Minecraft", style="CardTitle.TLabel", font=FONT_TITLE).pack(anchor="w")
        ttk.Label(
            header,
            text="确认后会自动复制验证码并打开微软官方登录页；在网页中输入验证码，本窗口会等待授权并自动完成。",
            style="CardMuted.TLabel", wraplength=760, justify="left",
        ).pack(anchor="w", pady=(4, 0))

        config_frame = ttk.Frame(win, style="Card.TFrame")
        config_frame.pack(fill="x", padx=20, pady=(0, 4))
        ttk.Label(config_frame, text="Azure 应用客户端 ID：", style="CardMuted.TLabel").pack(side="left")
        client_id_var = tk.StringVar(value=ms_cfg.get("client_id", ""))
        client_id_entry = ttk.Entry(config_frame, textvariable=client_id_var, width=44)
        client_id_entry.pack(side="left", fill="x", expand=True, padx=(4, 0))
        ttk.Label(
            win,
            text="需填写你在 Microsoft Entra 应用注册中获得的 client_id；启动器不内置他人凭据。设备码流程使用官方默认 common 租户。",
            style="CardMuted.TLabel", wraplength=760, justify="left",
        ).pack(anchor="w", padx=24, pady=(0, 4))

        hero = ttk.LabelFrame(win, text="设备码登录", padding=14, style="Card.TLabelframe")
        hero.pack(fill="x", padx=20, pady=8)
        dc_status_var = tk.StringVar(
            value="已读取保存的 client_id；点击下方“确认并打开登录页”开始。"
            if str(ms_cfg.get("client_id") or "").strip()
            else "请填写 Azure 应用客户端 ID，然后点击“确认并打开登录页”。"
        )
        ttk.Label(
            hero, textvariable=dc_status_var, style="CardTitle.TLabel",
            wraplength=740, justify="left",
        ).pack(anchor="w")

        code_row = ttk.Frame(hero, style="Card.TFrame")
        code_row.pack(fill="x", pady=(10, 2))
        ttk.Label(code_row, text="验证码", style="CardMuted.TLabel").pack(side="left")
        dc_code_var = tk.StringVar(value="—")
        ttk.Label(
            code_row, textvariable=dc_code_var, font=("Consolas", 34, "bold"),
            foreground=PALETTE.get("accent", PALETTE["text"]),
        ).pack(side="left", padx=14)
        copied_var = tk.StringVar(value="")
        ttk.Label(code_row, textvariable=copied_var, style="CardMuted.TLabel").pack(side="left", padx=8)

        ttk.Label(
            hero,
            text="登录网页将自动开启。若网络不佳或浏览器没有弹出，可复制上方网址手动打开；也可在其他设备打开 https://www.microsoft.com/link 并输入验证码，实际授权地址以微软返回的 verification_uri 为准。",
            style="CardMuted.TLabel", wraplength=740, justify="left",
        ).pack(anchor="w", pady=(4, 8))

        url_row = ttk.Frame(hero, style="Card.TFrame")
        url_row.pack(fill="x")
        ttk.Label(url_row, text="登录网址：", style="CardMuted.TLabel").pack(side="left")
        dc_url_var = tk.StringVar(value="")
        ttk.Entry(url_row, textvariable=dc_url_var, state="readonly").pack(
            side="left", fill="x", expand=True, padx=(4, 0)
        )

        btn_row = ttk.Frame(win, style="Card.TFrame")
        btn_row.pack(side="bottom", fill="x", padx=20, pady=(4, 12))
        start_btn = ttk.Button(btn_row, text="确认并打开登录页", style="Accent.TButton")
        start_btn.pack(side="left")
        refresh_btn = ttk.Button(btn_row, text="刷新验证码", style="Small.TButton", state="disabled")
        refresh_btn.pack(side="left", padx=(8, 0))
        copy_code_btn = ttk.Button(btn_row, text="复制验证码", style="Small.TButton", state="disabled")
        copy_code_btn.pack(side="left", padx=(8, 0))
        copy_url_btn = ttk.Button(btn_row, text="复制网址", style="Small.TButton", state="disabled")
        copy_url_btn.pack(side="left", padx=(8, 0))
        reopen_btn = ttk.Button(btn_row, text="重新打开网页", style="Small.TButton", state="disabled")
        reopen_btn.pack(side="left", padx=(8, 0))
        cancel_btn = ttk.Button(btn_row, text="取消登录", style="DangerGhost.TButton")
        cancel_btn.pack(side="right")

        def copy_text(text: str, status: str) -> None:
            if not text or text == "—":
                dc_status_var.set("暂无可复制内容。")
                return
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            dc_status_var.set(status)

        def open_url(url: str, automatic: bool = False) -> None:
            if not url:
                dc_status_var.set("暂无可打开的网址。")
                return
            try:
                webbrowser.open(url)
                dc_status_var.set(
                    "已自动打开浏览器；若没有弹出，请点击“重新打开网页”或复制网址手动打开。"
                    if automatic else "已尝试打开浏览器；若未打开，请复制网址手动访问。"
                )
            except Exception:  # noqa: BLE001
                dc_status_var.set("自动打开浏览器失败，请复制网址后手动打开。")

        def cancel_login() -> None:
            state["generation"] += 1
            event = state.get("cancel_event")
            if event is not None:
                event.set()
            state["cancel_event"] = None
            self._ms_login_state = None
            if win.winfo_exists():
                win.destroy()

        def on_device_error(exc: Exception, generation: int) -> None:
            if generation != state.get("generation") or not win.winfo_exists():
                return
            if isinstance(exc, ms_auth.DeviceCodeCancelled):
                dc_status_var.set("已取消设备码登录。")
            else:
                dc_status_var.set(
                    "设备码登录失败：" + self._safe_auth_error(exc) + " 可点击“刷新验证码”重试。"
                )
            start_btn.configure(state="normal", text="重试并打开登录页")
            refresh_btn.configure(state="normal")
            client_id_entry.configure(state="normal")

        def complete_device_token(token_response: dict, generation: int) -> None:
            if generation != state.get("generation") or state["completing"] or not win.winfo_exists():
                return
            state["completing"] = True
            dc_status_var.set("正在完成 Xbox / Minecraft 登录，请稍候…")
            start_btn.configure(state="disabled")
            refresh_btn.configure(state="disabled")
            client_id_entry.configure(state="disabled")
            client_id = client_id_var.get().strip() or ms_cfg.get("client_id", "")
            redirect_uri = str(ms_cfg.get("redirect_uri") or "")
            self._ms_login_state = {"client_id": client_id, "redirect_uri": redirect_uri}

            def work():
                return ms_auth.complete_minecraft_profile_from_msa(
                    str(token_response.get("access_token") or ""),
                    str(token_response.get("refresh_token") or ""),
                )

            def done(result, error):
                if generation != state.get("generation") or not win.winfo_exists():
                    return
                if error:
                    state["completing"] = False
                    start_btn.configure(state="normal", text="重试并打开登录页")
                    refresh_btn.configure(state="normal")
                    client_id_entry.configure(state="normal")
                    dc_status_var.set("微软登录失败：" + self._safe_auth_error(error) + " 可刷新验证码重试。")
                    self._log("微软设备码登录失败：" + self._safe_auth_error(error))
                    return
                try:
                    self._save_microsoft_login_result(result)
                except Exception as exc:  # noqa: BLE001
                    state["completing"] = False
                    start_btn.configure(state="normal", text="重试并打开登录页")
                    refresh_btn.configure(state="normal")
                    client_id_entry.configure(state="normal")
                    dc_status_var.set("登录结果保存失败：" + self._safe_auth_error(exc))
                    return
                event = state.get("cancel_event")
                if event is not None:
                    event.set()
                state["cancel_event"] = None
                self._ms_login_state = None
                win.destroy()

            self._run_bg(work, done)

        def poll_device_code(data: dict, client_id: str, generation: int) -> None:
            cancel_event = threading.Event()
            state["cancel_event"] = cancel_event
            state["device_data"] = data
            state["poll_done"] = False
            state["poll_token"] = None
            state["poll_error"] = None
            state["poll_status"] = ""

            def poll():
                try:
                    token = ms_auth.poll_device_code_token(
                        client_id,
                        str(data.get("device_code") or ""),
                        interval=int(data.get("interval") or 5),
                        expires_in=int(data.get("expires_in") or 900),
                        cancel_event=cancel_event,
                        status_callback=lambda msg: state.__setitem__("poll_status", str(msg)),
                    )
                    state["poll_token"] = token
                except Exception as exc:  # noqa: BLE001
                    state["poll_error"] = exc
                finally:
                    state["poll_done"] = True

            def watch_poll() -> None:
                if not win.winfo_exists() or generation != state.get("generation"):
                    return
                if state.get("poll_done"):
                    if state.get("poll_error") is not None:
                        on_device_error(state["poll_error"], generation)
                    elif state.get("poll_token") is not None:
                        complete_device_token(state["poll_token"], generation)
                    return
                if state.get("poll_status"):
                    dc_status_var.set(state["poll_status"])
                win.after(200, watch_poll)

            state["poll_thread"] = threading.Thread(target=poll, daemon=True)
            state["poll_thread"].start()
            win.after(200, watch_poll)

        def start_device_code() -> None:
            generation = int(state.get("generation", 0)) + 1
            state["generation"] = generation
            old_event = state.get("cancel_event")
            if old_event is not None:
                old_event.set()
            state["cancel_event"] = None
            state["completing"] = False

            client_id = client_id_var.get().strip()
            if not ms_auth.is_valid_azure_client_id(client_id):
                client_id_entry.focus_set()
                dc_code_var.set("—")
                dc_url_var.set("")
                copied_var.set("")
                state["open_url"] = ""
                state["display_url"] = ""
                dc_status_var.set(
                    "未检测到有效 Azure client_id。请在上方填写你自己的 UUID 格式应用 ID 后再开始；本启动器不内置他人凭据。"
                )
                start_btn.configure(state="normal", text="确认并打开登录页")
                refresh_btn.configure(state="disabled")
                copy_code_btn.configure(state="disabled")
                copy_url_btn.configure(state="disabled")
                reopen_btn.configure(state="disabled")
                return

            ms = self.cfg.setdefault("auth", {}).setdefault("microsoft", {})
            ms["client_id"] = client_id
            cfg_mod.save_config(self.cfg)
            if hasattr(self, "ms_client_var"):
                self.ms_client_var.set(client_id)

            start_btn.configure(state="disabled", text="正在获取验证码…")
            refresh_btn.configure(state="disabled")
            copy_code_btn.configure(state="disabled")
            copy_url_btn.configure(state="disabled")
            reopen_btn.configure(state="disabled")
            client_id_entry.configure(state="disabled")
            dc_status_var.set("正在获取设备码…")

            def work():
                return ms_auth.request_device_code(client_id)

            def done(data, error):
                if generation != state.get("generation") or not win.winfo_exists():
                    return
                if error:
                    dc_status_var.set("获取设备码失败：" + self._safe_auth_error(error) + " 可点击重试。")
                    start_btn.configure(state="normal", text="重试并打开登录页")
                    refresh_btn.configure(state="normal")
                    client_id_entry.configure(state="normal")
                    return
                user_code = str(data.get("user_code") or "")
                # 官方明确不保证返回 verification_uri_complete；只打开 verification_uri，
                # user_code 由弹窗展示并自动复制，由用户在网页手动粘贴。
                base_uri = str(
                    data.get("verification_uri")
                    or data.get("verification_url")
                    or "https://microsoft.com/devicelogin"
                )
                state["device_data"] = data
                state["open_url"] = base_uri
                state["display_url"] = base_uri
                dc_code_var.set(user_code)
                dc_url_var.set(base_uri)
                copied_var.set("已自动复制到剪贴板")
                copy_text(user_code, "验证码已自动复制；登录网页将自动开启，请在网页中输入验证码。")
                open_url(base_uri, automatic=True)
                copy_code_btn.configure(state="normal")
                copy_url_btn.configure(state="normal")
                reopen_btn.configure(state="normal")
                start_btn.configure(state="disabled", text="等待网页授权…")
                refresh_btn.configure(state="normal")
                poll_device_code(data, client_id, generation)

            self._run_bg(work, done)

        start_btn.configure(command=start_device_code)
        refresh_btn.configure(command=start_device_code)
        copy_code_btn.configure(command=lambda: copy_text(dc_code_var.get(), "验证码已复制。"))
        copy_url_btn.configure(command=lambda: copy_text(dc_url_var.get(), "登录网址已复制。"))
        reopen_btn.configure(
            command=lambda: open_url(state.get("open_url") or dc_url_var.get(), automatic=False)
        )
        cancel_btn.configure(command=cancel_login)
        win.update_idletasks()
        try:
            fit_height = max(460, min(580, int(win.winfo_reqheight()) + 18))
            win.geometry(f"820x{fit_height}")
        except Exception:  # noqa: BLE001 - 尺寸自适应失败时保留默认 520 高度
            pass
        win.protocol("WM_DELETE_WINDOW", cancel_login)

    def _open_ms_login_dialog(self, url: str, callback_state: ms_auth.CallbackState | None = None) -> None:
        win = self._theme_toplevel()
        win.title("微软正版登录")
        win.transient(self.root)
        win.grab_set()
        win.geometry("660x430")
        win.minsize(600, 380)
        ttk.Label(win, text="步骤：① 确认 client_id 与重定向 URI 已在 Azure 注册；② 浏览器打开微软授权页；③ 授权后自动回调；若自动回调不可用，再粘贴回调 URL 或授权码。",
                  wraplength=620, justify="left", style="CardMuted.TLabel").pack(anchor="w", padx=16, pady=(14, 8))
        status_var = tk.StringVar(value=(
            "已启动本地回调监听，等待浏览器授权…" if callback_state else
            "未检测到本机 HTTP 回调地址；请在授权后复制完整回调 URL 或授权码粘贴到下方。"
        ))
        ttk.Label(win, textvariable=status_var, wraplength=620, justify="left",
                  style="CardTitle.TLabel").pack(anchor="w", padx=16, pady=(0, 8))

        ttk.Label(win, text="登录链接：").pack(anchor="w", padx=16)
        link_row = ttk.Frame(win)
        link_row.pack(fill="x", padx=16, pady=4)
        link_var = tk.StringVar(value=url)
        ttk.Entry(link_row, textvariable=link_var, state="readonly").pack(side="left", fill="x", expand=True)
        ttk.Button(link_row, text="复制链接", style="Small.TButton",
                   command=lambda: (self.root.clipboard_clear(), self.root.clipboard_append(url),
                                    status_var.set("登录链接已复制。"))).pack(side="left", padx=(6, 0))

        ttk.Label(win, text="手动备用：回调 URL / 授权码").pack(anchor="w", padx=16, pady=(8, 0))
        code_var = tk.StringVar()
        ttk.Entry(win, textvariable=code_var, width=78).pack(fill="x", padx=16, pady=4)
        btn_row = ttk.Frame(win)
        btn_row.pack(fill="x", padx=16, pady=(8, 14))
        submit_btn = ttk.Button(btn_row, text="完成登录", style="Accent.TButton")
        submit_btn.pack(side="left")
        ttk.Button(btn_row, text="取消", style="Small.TButton").pack(side="left", padx=8)
        completing = {"value": False}

        def cancel() -> None:
            if callback_state is not None:
                callback_state.stop()
            self._ms_callback_state = None
            self._ms_login_state = None
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", cancel)
        btn_row.winfo_children()[1].configure(command=cancel)

        def submit() -> None:
            raw = code_var.get().strip()
            login_state = getattr(self, "_ms_login_state", None)
            if not raw or not login_state:
                status_var.set("请粘贴回调 URL 或授权码。")
                return
            try:
                from minecraft_launcher_lib import microsoft_account
                if raw.startswith("http://") or raw.startswith("https://"):
                    auth_code = microsoft_account.parse_auth_code_url(raw, login_state["state"])
                else:
                    auth_code = raw
            except Exception as exc:  # noqa: BLE001
                status_var.set("授权码解析失败：" + self._safe_auth_error(exc))
                return
            self._complete_ms_login_code(auth_code, login_state, win, status_var, submit_btn,
                                         callback_state, completing)

        submit_btn.configure(command=submit)

        if callback_state is not None:
            def poll_callback() -> None:
                if not win.winfo_exists():
                    return
                if callback_state.event.is_set():
                    if callback_state.error:
                        status_var.set("浏览器回调返回错误：" + callback_state.error)
                        callback_state.stop()
                        return
                    if callback_state.state and callback_state.state != self._ms_login_state.get("state"):
                        status_var.set("回调 state 不匹配，已拒绝；请重新发起登录。")
                        callback_state.stop()
                        return
                    code = callback_state.code
                    if code and not completing["value"]:
                        self._complete_ms_login_code(
                            code, self._ms_login_state, win, status_var, submit_btn,
                            callback_state, completing,
                        )
                    return
                win.after(200, poll_callback)

            win.after(200, poll_callback)

    def _complete_ms_login_code(
        self,
        auth_code: str,
        login_state: dict,
        win: tk.Toplevel,
        status_var: tk.StringVar,
        submit_btn: ttk.Button,
        callback_state: ms_auth.CallbackState | None = None,
        completing: dict | None = None,
    ) -> None:
        if completing is not None:
            completing["value"] = True
        status_var.set("正在完成微软 / Xbox / Minecraft 登录，请稍候…")
        submit_btn.configure(state="disabled")

        def work():
            from minecraft_launcher_lib import microsoft_account
            return microsoft_account.complete_login(
                login_state["client_id"], None, login_state["redirect_uri"],
                auth_code, login_state["code_verifier"],
            )

        def done(result, error):
            if error:
                if win.winfo_exists():
                    status_var.set("微软登录失败：" + self._safe_auth_error(error))
                    submit_btn.configure(state="normal")
                if completing is not None:
                    completing["value"] = False
                self._log("微软登录失败：" + self._safe_auth_error(error))
                return
            try:
                self._save_microsoft_login_result(result)
            except Exception as exc:  # noqa: BLE001
                if win.winfo_exists():
                    status_var.set("登录结果保存失败：" + self._safe_auth_error(exc))
                    submit_btn.configure(state="normal")
                if completing is not None:
                    completing["value"] = False
                return
            if callback_state is not None:
                callback_state.stop()
            self._ms_callback_state = None
            self._ms_login_state = None
            if win.winfo_exists():
                win.destroy()

        self._run_bg(work, done)

    def on_microsoft_refresh(self) -> None:
        ms = self.cfg.get("auth", {}).get("microsoft", {}) or {}
        refresh_token = ms.get("refresh_token") or ""
        client_id = ms.get("client_id") or self.ms_client_var.get().strip()
        redirect_uri = ms.get("redirect_uri") or self.ms_redirect_var.get().strip()
        if not refresh_token or not client_id or not redirect_uri:
            messagebox.showwarning("无法刷新微软令牌", "请先完成微软登录，并保存 client_id 与重定向 URI。")
            return
        self.ms_login_status_var.set("正在刷新微软令牌…")

        def work():
            from minecraft_launcher_lib import microsoft_account
            return microsoft_account.complete_refresh(client_id, None, redirect_uri, refresh_token)

        def done(result, error):
            if error:
                self.ms_login_status_var.set("微软令牌刷新失败，可能需要重新登录。")
                self._log("微软令牌刷新失败：" + self._safe_auth_error(error))
                messagebox.showerror("微软令牌刷新失败", self._safe_auth_error(error))
                return
            try:
                self._save_microsoft_login_result(result)
            except Exception as exc:  # noqa: BLE001
                self._log("微软刷新结果保存失败：" + self._safe_auth_error(exc))
                messagebox.showerror("微软刷新异常", self._safe_auth_error(exc))

        self._run_bg(work, done)

    def _save_microsoft_login_result(self, result: dict) -> None:
        uuid = str(result.get("id") or "")
        name = str(result.get("name") or "")
        access_token = str(result.get("access_token") or "")
        refresh_token = str(result.get("refresh_token") or "")
        if not uuid or not name or not access_token:
            raise ValueError("微软登录响应缺少 profile id/name 或 access_token。")
        auth = self.cfg.setdefault("auth", {})
        ms = auth.setdefault("microsoft", {})
        login_state = getattr(self, "_ms_login_state", None) or {}
        client_id = str(login_state.get("client_id") or ms.get("client_id") or "")
        redirect_uri = str(login_state.get("redirect_uri") or ms.get("redirect_uri") or "")
        expires_at = str(result.get("expires_at") or result.get("expiresAt") or "")
        skins = result.get("skins") or []
        active_skin = next((s for s in skins if isinstance(s, dict) and s.get("state") == "ACTIVE"), {})
        skin_url = str(active_skin.get("url") or "")
        model = "slim" if any(isinstance(s, dict) and s.get("variant") == "SLIM" for s in skins) else "classic"
        ms.update({
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "profile_uuid": uuid,
            "username": name,
            "skin_url": skin_url,
            "skin_model": model,
            "expires_at": expires_at,
        })
        acc_id = f"ms-{uuid[:8]}"
        self._upsert_auth_account(auth, {
            "id": acc_id,
            "mode": "microsoft",
            "auth_type": "microsoft",
            "name": name,
            "uuid": uuid,
            "skin_url": skin_url,
            "model": model,
            "cape_url": "",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": expires_at,
        })
        auth["active_account_id"] = acc_id
        auth["mode"] = "microsoft"
        cfg_mod.save_config(self.cfg)
        self.ms_login_status_var.set(f"已登录：{name}（微软正版）")
        self._log(f"微软账户登录成功：{name} [{uuid[:8]}]；令牌已保存，日志不记录令牌。")
        self.refresh_accounts()
        self._sync_account_fields()
        self._update_top_status()
        messagebox.showinfo("微软登录成功", f"已登录 {name}。启动游戏时将使用 MSA 令牌；皮肤下载与切换仍为后续能力。")

    # ---------------- 设置页事件（逻辑保持不变） ----------------

    def on_save_settings(self) -> None:
        self.cfg.setdefault("version", {})["source"] = self.set_source_var.get()
        self.cfg.setdefault("ui", {})["theme"] = self.set_theme_var.get()
        self.cfg.setdefault("launch", {})["memory_mb"] = int(self.memory_var.get())
        self.cfg["launch"]["jvm_arguments"] = self.jvm_var.get().strip()
        self.cfg["launch"]["auto_close_after_launch"] = bool(self.auto_close_var.get())
        self.cfg["launch"]["kill_on_close"] = bool(self.kill_on_close_var.get())
        self.cfg["launch"]["auto_chinese_language"] = bool(self.auto_chinese_var.get())
        cfg_mod.save_config(self.cfg)
        self._apply_theme(self.set_theme_var.get())
        if hasattr(self, "pers_theme_var"):
            self.pers_theme_var.set(self.set_theme_var.get())
        self._log("设置已保存。")
        messagebox.showinfo("已保存", "设置已写入 config.json。")

    def on_open_config_dir(self) -> None:
        localfiles.open_folder(cfg_mod.project_root())

    def on_backup(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".zip", filetypes=[("zip", "*.zip")], initialfile="instance-backup.zip")
        if not path:
            return
        game_dir = self._current_game_dir()
        self._run_bg(lambda: localfiles.backup_instance(game_dir, path, include_saves=True),
                     lambda r, e: messagebox.showinfo("备份完成", f"已备份到：{r}") if not e else messagebox.showerror("备份失败", str(e)))

    def on_restore(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("备份 zip", "*.zip"), ("所有文件", "*.*")])
        if not path:
            return
        game_dir = self._current_game_dir()
        if not messagebox.askyesno("确认恢复", "恢复会把备份中的 mods/配置/存档合并到当前实例（同名文件覆盖），继续？"):
            return
        self._run_bg(lambda: localfiles.restore_backup(path, game_dir),
                     lambda r, e: (self.refresh_local(), messagebox.showinfo("恢复完成", f"已恢复到：{r}")) if not e else messagebox.showerror("恢复失败", str(e)))

    def on_self_check(self) -> None:
        def work():
            return check.run_checks(include_network=True)

        def done(result, error):
            if error:
                messagebox.showerror("自检失败", str(error))
                return
            report = check.format_report(result)
            win = self._theme_toplevel()
            win.title("环境自检报告")
            txt = ScrolledText(win, width=86, height=24, font=FONT_MONO)
            txt.pack(fill="both", expand=True, padx=8, pady=8)
            txt.insert("1.0", report)
            txt.config(state="disabled")

    def on_open_config_dir_alt(self) -> None:
        self.on_open_config_dir()


def _enable_windows_dpi_awareness() -> None:
    """Windows 下在创建 Tk 前声明系统 DPI 感知；失败时静默回退，不阻断启动。"""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # PROCESS_SYSTEM_DPI_AWARE
        except Exception:  # noqa: BLE001
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:  # noqa: BLE001
        pass


def _apply_window_icon(root: tk.Tk) -> None:
    """窗口标题栏/任务栏统一使用品牌 3D 头像；失败静默回退 Tk 默认羽毛图标。

    Windows 优先 ``iconbitmap``（多尺寸 ico，任务栏清晰），再用 ``iconphoto``
    兜底 PNG；PhotoImage 挂在 root 上保引用，避免被垃圾回收导致图标消失。
    """
    try:
        ico_path = branding.logo_ico_path()
        if os.path.isfile(ico_path):
            try:
                root.iconbitmap(ico_path)
            except Exception:  # noqa: BLE001 - 非 Windows 或 ico 解析失败时走 PNG
                pass
        png_path = branding.logo_head_path()
        if os.path.isfile(png_path):
            photo = tk.PhotoImage(file=png_path)
            root.iconphoto(True, photo)
            root._qingyao_window_icon = photo  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass


def run_gui() -> None:
    _enable_windows_dpi_awareness()
    root = tk.Tk()
    try:
        root.configure(bg=PALETTE["pale"])
    except Exception:  # noqa: BLE001
        pass
    _apply_window_icon(root)
    LauncherApp(root)
    root.mainloop()
