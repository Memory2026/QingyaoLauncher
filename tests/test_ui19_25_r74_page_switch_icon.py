# -*- coding: utf-8 -*-
"""r7.4 守护测试：切页闪烁收敛、首页 light 刷新最小化、背景缓存复用、
官方立体图标几何/哈希与 GUI 图标尺寸保护。

云主机无法真实截图，本文件使用 __new__ + MagicMock、源码契约和 Pillow 静态几何检查；
Windows 实机的切页闪烁、DPI 1.333 图标观感仍需人工验收。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from launcher import gui  # noqa: E402

PASS = 0
FAIL = 0


def check(cond: bool, message: str) -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {message}")
    else:
        FAIL += 1
        print(f"FAIL - {message}")


def read_source() -> str:
    with open(os.path.join(ROOT, "launcher", "gui.py"), encoding="utf-8") as f:
        return f.read()


def slice_method(source: str, start: str) -> str:
    i = source.index(start)
    nxt = source.find("\n    def ", i + len(start))
    return source[i:nxt if nxt != -1 else len(source)]


def make_bare_app() -> gui.LauncherApp:
    app = gui.LauncherApp.__new__(gui.LauncherApp)
    app.root = MagicMock()
    app.pages = {}
    app.page_canvases = {}
    app.page_inners = {}
    app.nav_buttons = {}
    app._page_scroll_after = {}
    app._page_scroll_hooks = {}
    app._page_scroll_state = {}
    app._page_state_last = {}
    app.bg_applied_key = {}
    app.bg_photos = {}
    app._bg_photo_cache = {}
    app._bg_after = {}
    app._bg_rendering = set()
    app._version_icon_cache = {}
    return app


def prepare_switch_app(current: str = "home", shown: set[str] | None = None) -> gui.LauncherApp:
    app = make_bare_app()
    app.current_page = current
    app._page_shown_once = set(shown or set())
    app.pages = {"home": MagicMock(), "versions": MagicMock()}
    for page in app.pages.values():
        page.winfo_manager.return_value = "grid"
    app._hide_download_panel_if_visible = MagicMock()
    app._remember_page_scroll = MagicMock()
    app._page_state_snapshot = MagicMock(return_value={})
    app._refresh_page_content = MagicMock()
    app._sync_scroll_page_height = MagicMock()
    app._redraw_page_now = MagicMock()
    app._pump_page_repaint = MagicMock(return_value=True)
    app._schedule_page_repaint_chain = MagicMock()
    app._schedule_bg_apply = MagicMock()
    app._record_page_switch = MagicMock()
    app._log_page_consistency = MagicMock()
    app.nav_buttons = {"home": MagicMock(), "versions": MagicMock()}
    return app


source = read_source()

# ---------------- 1. 非首页切换：先准备内容，再一次性显示目标页 ----------------
order_app = prepare_switch_app(current="home", shown={"home", "versions"})
order = []
order_app._refresh_page_content = MagicMock(
    side_effect=lambda *args, **kwargs: order.append("refresh"))
order_app.pages["versions"].grid = MagicMock(side_effect=lambda *args, **kwargs: order.append("grid"))
order_app.pages["versions"].tkraise = MagicMock(side_effect=lambda *args, **kwargs: order.append("tkraise"))
order_app._redraw_page_now = MagicMock(side_effect=lambda *args, **kwargs: order.append("redraw"))
order_app._show_page("versions")
check(order.index("refresh") < order.index("grid"), "切到版本页时先刷新/准备内容，再显示目标 frame")
check(order.index("grid") < order.index("tkraise"), "目标 frame 先 grid 再 tkraise，避免旧页先消失")
check(order.index("tkraise") < order.index("redraw"), "目标页显示后再做几何/重绘同步")
check(order_app._refresh_page_content.call_args.kwargs.get("light") is True,
      "再次进入版本页使用 light 缓存同步，不强制整页网络刷新")
check(order_app._schedule_bg_apply.call_args.kwargs.get("immediate") is True,
      "切页背景调度优先立即复用缓存")

first_versions_app = prepare_switch_app(current="home", shown=set())
first_versions_app._show_page("versions")
check(first_versions_app._refresh_page_content.call_args.kwargs.get("light") is False,
      "首次进入版本页仍走完整数据加载/缓存优先入口")

# ---------------- 2. 首页首次进入与切回首页仍保持 r7.3 行为 ----------------
home_first = prepare_switch_app(current="home", shown=set())
del home_first._refresh_page_content
home_first._refresh_home_page = MagicMock()
home_first._show_page("home")
check(home_first._refresh_home_page.called, "首次进入首页仍调用首页完整刷新链路")
check(home_first._refresh_home_page.call_args.kwargs.get("light") is False,
      "首次首页刷新 light=False，保留首屏账户/状态/日志同步")

home_order = prepare_switch_app(current="versions", shown={"home", "versions"})
del home_order._refresh_page_content
home_order_events = []
home_order._refresh_home_page = MagicMock(
    side_effect=lambda *args, **kwargs: home_order_events.append("home_refresh"))
home_order.pages["home"].grid = MagicMock(
    side_effect=lambda *args, **kwargs: home_order_events.append("grid"))
home_order.pages["home"].tkraise = MagicMock(
    side_effect=lambda *args, **kwargs: home_order_events.append("tkraise"))
home_order._redraw_page_now = MagicMock(
    side_effect=lambda *args, **kwargs: home_order_events.append("redraw"))
home_order._show_page("home")
check(home_order_events.index("grid") < home_order_events.index("home_refresh"),
      "首页保持 r7.3 时序：先 grid 显示，再执行首页刷新")
check(home_order_events.index("redraw") < home_order_events.index("home_refresh"),
      "首页保持 r7.3 时序：先几何重绘，再执行首页刷新")

home_back = prepare_switch_app(current="versions", shown={"home", "versions"})
del home_back._refresh_page_content
home_back._refresh_home_page = MagicMock()
home_back._show_page("home")
check(home_back._refresh_home_page.called, "切回首页仍执行首页 light 状态同步")
check(home_back._refresh_home_page.call_args.kwargs.get("light") is True,
      "切回已显示过的首页使用 light=True，不做整页重建")

# ---------------- 3. 首页 light：字段同步保留，仅无变化时抑制诊断阶段 ----------------
home_light = make_bare_app()
home_light.diag = MagicMock()
home_light._home_light_signature = MagicMock(return_value=("same-signature",))
home_light._home_light_signature_last = ("same-signature",)
home_light._update_home_summary = MagicMock()
home_light._update_top_status = MagicMock()
home_light._sync_launch_buttons = MagicMock()
home_light._update_java_hint = MagicMock()
home_light.java_candidates = ["/tmp/java"]
home_light._refresh_home_page(light=True)
check(home_light._update_home_summary.called, "首页 light 仍同步版本/内存摘要")
check(home_light._update_top_status.called, "首页 light 仍同步实例/账户/顶部状态")
check(home_light._sync_launch_buttons.called, "首页 light 仍同步启动按钮可用态")
check(home_light._update_java_hint.called, "首页 light 仍同步 Java 提示")
check(not home_light.diag.stage.called, "首页状态签名未变化时不重复写 home_refresh_light 诊断阶段")

home_changed = make_bare_app()
home_changed.diag = MagicMock()
home_changed._home_light_signature = MagicMock(return_value=("changed-signature",))
home_changed._home_light_signature_last = ("old-signature",)
home_changed._update_home_summary = MagicMock()
home_changed._update_top_status = MagicMock()
home_changed._sync_launch_buttons = MagicMock()
home_changed.java_candidates = []
home_changed._refresh_home_page(light=True)
check(home_changed.diag.stage.called, "首页状态变化时仍记录 home_refresh_light 诊断阶段")
check(home_changed.diag.stage.call_args.args[0] == "home_refresh_light",
      "变化时诊断阶段名称保持 home_refresh_light")
check(home_changed._home_light_signature_last == ("changed-signature",),
      "首页 light 成功同步后记录新签名，避免下一次无变化重复日志")

home_full = make_bare_app()
home_full.diag = MagicMock()
home_full.root = MagicMock()
home_full._home_light_signature = MagicMock(return_value=("full-signature",))
home_full._update_home_summary = MagicMock()
home_full._update_top_status = MagicMock()
home_full._sync_launch_buttons = MagicMock()
home_full._force_page_redraw = MagicMock()
home_full._refresh_home_page(light=False)
check(home_full._force_page_redraw.called, "首页完整刷新仍保留原有强制重绘")
check(home_full._home_light_signature_last == ("full-signature",),
      "首页完整刷新后更新 light 签名基线")

home_light_src = slice_method(source, "def _refresh_home_page(")
for required in ("_update_home_summary()", "_update_top_status()", "_sync_launch_buttons()"):
    check(required in home_light_src, f"首页 light 保留必要字段同步：{required}")
check("if not light_unchanged:" in home_light_src, "home_refresh_light 日志由状态签名变化门控")

# ---------------- 4. 背景缓存命中立即复用，未命中才延迟 ----------------
bg_app = make_bare_app()
bg_app._perf_mode = False
bg_app.cfg = {"ui": {"background_mode": "cover", "background_scale": 100,
                     "background_offset_x": 0, "background_offset_y": 0,
                     "background_blur": 0, "background_saturation": 100}}
inner = MagicMock()
inner.winfo_width.return_value = 1000
inner.winfo_height.return_value = 700
bg_app.page_inners = {"home": inner}
bg_app._resolve_background_path = MagicMock(return_value="/tmp/custom-bg.png")
bg_app._bg_mode_key = MagicMock(return_value="cover")
bg_app._set_page_bg_image = MagicMock()
bg_app._render_bg_photo = MagicMock(return_value=MagicMock(name="bg_photo"))
with patch.object(gui.render_pipeline, "quantize_size", return_value=(1024, 768)):
    first_bg = bg_app._apply_bg_to_page("home")
    check(first_bg is True, "首次背景未命中缓存时渲染并应用成功")
    check(bg_app._render_bg_photo.called, "首次背景允许解码/缩放")
    bg_app._render_bg_photo.reset_mock()
    bg_app._set_page_bg_image.reset_mock()
    second_bg = bg_app._apply_bg_to_page("home")
    check(second_bg is True, "同键背景第二次切页直接复用")
    check(not bg_app._render_bg_photo.called, "背景缓存命中时不重复解码/缩放")

sched_hit = make_bare_app()
sched_hit._perf_mode = False
sched_hit._apply_bg_to_page = MagicMock(return_value=True)
sched_hit._schedule_bg_apply("home", immediate=True)
check(sched_hit._apply_bg_to_page.called, "立即背景调度先尝试同步应用")
check(not sched_hit.root.after.called, "背景缓存命中时不安排 120ms 延迟任务")

sched_miss = make_bare_app()
sched_miss._perf_mode = False
sched_miss._apply_bg_to_page = MagicMock(return_value=False)
sched_miss._schedule_bg_apply("home", immediate=True)
check(sched_miss.root.after.called, "背景未命中时保留 120ms 延迟兜底")
check(sched_miss.root.after.call_args.args[0] == 120, "背景延迟兜底时间保持 120ms")

# ---------------- 5. 图标缓存尺寸保护与 Canvas 加固 ----------------
class FakePhoto:
    def __init__(self, width: int, height: int):
        self._width = width
        self._height = height

    def width(self) -> int:
        return self._width

    def height(self) -> int:
        return self._height


icon_app = make_bare_app()
icon_app._version_icon_cache = {("release", 34): FakePhoto(64, 64)}
icon_app._load_group_block_photo = MagicMock(return_value=FakePhoto(34, 34))
icon_canvas = MagicMock()
icon_app._draw_version_icon(icon_canvas, 34, "release")
check(icon_app._load_group_block_photo.called, "缓存图片大于 Canvas 时失效并重新加载")
check(icon_canvas.create_image.called, "尺寸合法的新图标仍居中绘制")
create_kwargs = icon_canvas.create_image.call_args.kwargs
check(create_kwargs.get("anchor") == "center", "图标保持 anchor=center 居中")
check(icon_canvas.configure.called, "绘制前显式配置 Canvas 无边框/高亮边")

fit_app = make_bare_app()
fit_app._version_icon_cache = {("release", 34): FakePhoto(34, 34)}
fit_app._load_group_block_photo = MagicMock()
fit_canvas = MagicMock()
fit_app._draw_version_icon(fit_canvas, 34, "release")
check(not fit_app._load_group_block_photo.called, "尺寸匹配的图标缓存直接复用")
check(fit_canvas.create_image.called, "尺寸匹配缓存图标正常绘制")

check(gui.LauncherApp._icon_photo_fits(FakePhoto(58, 58), 58) is True, "58px 图片可放入 58px Canvas")
check(gui.LauncherApp._icon_photo_fits(FakePhoto(64, 64), 58) is False, "64px 图片不能直接放入 58px Canvas")
check(gui.LauncherApp._icon_photo_fits(MagicMock(), 34) is True, "mock 图片不被尺寸辅助函数误判")

# DPI 1.333 下 58 逻辑像素约对应 77 物理像素；尺寸守卫按目标画布物理尺寸拦截超大图。
dpi_target = int(round(58 * 1.333))
for target in (34, 58, dpi_target):
    check(gui.LauncherApp._icon_photo_fits(FakePhoto(target, target), target) is True,
          f"{target}px 目标尺寸允许同尺寸图标")
    check(gui.LauncherApp._icon_photo_fits(FakePhoto(target + 1, target), target) is False,
          f"{target}px 目标尺寸拒绝超宽图标，避免 Canvas 裁切")


class FakeTkPhoto:
    def __init__(self, file: str | None = None, width: int = 60, height: int = 60):
        self.file = file
        self._width = width
        self._height = height
        self.subsample_factor = None

    def width(self) -> int:
        return self._width

    def height(self) -> int:
        return self._height

    def subsample(self, x: int, y: int):
        self.subsample_factor = (x, y)
        return self


with patch.object(gui.tk, "PhotoImage", FakeTkPhoto):
    scaled_photo = icon_app._load_png_photo("/tmp/fake-icon.png", 58)
check(scaled_photo.subsample_factor == (2, 2),
      "PNG 兜底缩放使用向上取整：60px 源图进入 58px 目标时按 2 倍 subsample，而不是 round 后保留 60px")

# ---------------- 5b. 版本页缓存、加载态、旧代际与快速切页 ----------------
cached_versions = make_bare_app()
cached_versions.version_combo = MagicMock()
cached_versions.source_var = MagicMock()
cached_versions.source_var.get.return_value = "official"
cached_versions._apply_versions_to_ui = MagicMock()
cached_versions._start_version_fetch = MagicMock()
with patch.object(gui.ver_mod, "load_version_cache",
                  return_value={"versions": [{"id": "26.4.1"}], "cached_source": "official",
                                "fetched_at": "2026-12-23"}), \
     patch.object(gui.ver_mod, "cache_age_seconds", return_value=10):
    cached_versions.ensure_versions_loaded()
check(cached_versions._apply_versions_to_ui.called, "首次进入版本页时新鲜缓存立即应用到 UI")
check(cached_versions._apply_versions_to_ui.call_args.kwargs.get("from_cache") is True,
      "缓存应用路径标记 from_cache=True")
check(not cached_versions._start_version_fetch.called, "新鲜缓存不立即发起联网刷新")

stale_versions = make_bare_app()
stale_versions.version_combo = MagicMock()
stale_versions.source_var = MagicMock()
stale_versions.source_var.get.return_value = "official"
stale_versions._apply_versions_to_ui = MagicMock()
stale_versions._start_version_fetch = MagicMock()
with patch.object(gui.ver_mod, "load_version_cache",
                  return_value={"versions": [{"id": "26.4.1"}], "cached_source": "official",
                                "fetched_at": "2026-12-20"}), \
     patch.object(gui.ver_mod, "cache_age_seconds", return_value=None):
    stale_versions.ensure_versions_loaded()
check(stale_versions._start_version_fetch.called, "过期缓存仍安排后台静默刷新")
stale_kwargs = stale_versions._start_version_fetch.call_args.kwargs
check(stale_kwargs.get("show_loading") is False and stale_kwargs.get("silent") is True,
      "已有缓存的后台刷新不显示全屏加载态")

empty_versions = make_bare_app()
empty_versions.version_combo = MagicMock()
empty_versions.source_var = MagicMock()
empty_versions.source_var.get.return_value = "official"
empty_versions._version_fetch_source = ""
empty_versions._version_fetching = False
empty_versions._start_version_fetch = MagicMock()
with patch.object(gui.ver_mod, "load_version_cache", return_value=None):
    empty_versions.ensure_versions_loaded()
check(empty_versions._start_version_fetch.called, "无缓存首次进入版本页才发起带加载态的请求")
check(empty_versions._start_version_fetch.call_args.kwargs.get("show_loading") is True,
      "无缓存时保留稳定居中加载态")

loading_app = make_bare_app()
loading_app.version_load_var = MagicMock()
loading_app.version_all_versions = []
loading_app._show_version_loading_state = MagicMock()
loading_app._set_version_loading("正在加载版本清单")
check(loading_app._show_version_loading_state.called, "无版本数据时显示居中加载态")
loading_app.version_all_versions = [{"id": "26.4.1"}]
loading_app._show_version_loading_state.reset_mock()
loading_app._set_version_loading("后台静默刷新")
check(not loading_app._show_version_loading_state.called, "已有版本列表时不重建/遮挡加载态")

light_versions = make_bare_app()
light_versions.version_all_versions = [{"id": "26.4.1"}]
light_versions.version_cards_frame = MagicMock()
light_versions.version_cards_frame.winfo_children.return_value = [MagicMock()]
light_versions._version_render_signature = MagicMock(return_value="same-signature")
light_versions._version_last_render_signature = "same-signature"
light_versions._render_version_cards = MagicMock()
light_versions._show_version_loading_state = MagicMock()
light_versions._refresh_page_content("versions", light=True)
check(not light_versions._render_version_cards.called, "缓存内容未变化且卡片存在时不重复重建版本卡片")
check(not light_versions._show_version_loading_state.called, "切回有缓存版本页时不闪加载态")
light_versions._version_last_render_signature = "old-signature"
light_versions._refresh_page_content("versions", light=True)
check(light_versions._render_version_cards.called, "版本签名变化时才一次性重渲染卡片")

generation_app = make_bare_app()
generation_app._version_fetch_generation = 2
generation_app._version_fetching = True
generation_app._apply_versions_to_ui = MagicMock()
generation_app._handle_versions_fetch({"generation": 1}, None)
check(not generation_app._apply_versions_to_ui.called, "旧代际版本响应不覆盖当前版本页")
check(generation_app._version_fetching is True, "旧代际响应不提前清除当前请求的加载状态")

rapid_app = prepare_switch_app(current="home", shown={"home", "versions", "resources"})
rapid_app.pages["resources"] = MagicMock()
rapid_app.pages["resources"].winfo_manager.return_value = "grid"
rapid_app._refresh_page_content = MagicMock()
rapid_app._show_page("versions")
rapid_app._show_page("resources")
rapid_app._show_page("versions")
rapid_keys = [call.args[0] for call in rapid_app._refresh_page_content.call_args_list]
check(rapid_keys == ["versions", "resources", "versions"], "快速来回切页按实际目标页顺序准备内容")
check(rapid_app.current_page == "versions", "快速切页结束后当前页为最后点击的版本页")

icon_src = slice_method(source, "def _draw_version_icon(")
check("borderwidth=0" in icon_src, "图标 Canvas 绘制前关闭 borderwidth")
check("_icon_photo_fits(photo, size_i)" in icon_src, "绘制前校验缓存 PhotoImage 尺寸")
check("factor = max(1, (photo.width() + size - 1) // size)" in source,
      "PNG 兜底缩放使用向上取整，避免返回大于目标 Canvas 的图片")
check(source.count("borderwidth=0") >= 3, "34px/58px 图标 Canvas 创建与绘制均显式无边框")

# ---------------- 6. 官方图标 PNG 几何、留白、哈希与清单 ----------------
from PIL import Image  # noqa: E402

icon_stems = {
    "grass_block": "release",
    "command_block": "snapshot",
    "cobblestone": "old",
    "gold_block": "april_fools",
    "stone_block": "other",
}
for stem, group in icon_stems.items():
    for size in (64, 34, 36, 58):
        filename = f"{stem}.png" if size == 64 else f"{stem}_{size}.png"
        path = os.path.join(ROOT, "assets", "logo", filename)
        check(os.path.isfile(path), f"{group} {size}px 图标文件存在：{filename}")
        if not os.path.isfile(path):
            continue
        with Image.open(path) as im:
            im = im.convert("RGBA")
            check(im.size == (size, size), f"{filename} 画布为 {size}x{size}")
            bbox = im.getchannel("A").getbbox()
            check(bbox is not None, f"{filename} 存在非透明主体")
            if bbox is None:
                continue
            left, top, right, bottom = bbox
            check(0 <= left < right <= size and 0 <= top < bottom <= size,
                  f"{filename} 主体包围盒落在画布内")
            check(right - left == bottom - top, f"{filename} 主体宽高相等，无单侧压扁/裁切")
            check(abs((left + right) / 2 - size / 2) <= 1.5, f"{filename} 主体水平居中")
            check(abs((top + bottom) / 2 - size / 2) <= 1.5, f"{filename} 主体垂直居中")
            check(abs(left - top) <= 1 and abs((size - right) - (size - bottom)) <= 1,
                  f"{filename} 四向留白对称")
            fill_ratio = ((right - left) * (bottom - top)) / (size * size)
            check(fill_ratio >= 0.55, f"{filename} 主体填充率 {fill_ratio:.3f} 不低于 0.55")
            for xy in ((0, 0), (size - 1, 0), (0, size - 1), (size - 1, size - 1)):
                check(im.getpixel(xy)[3] == 0, f"{filename} 角落保持透明，不贴边裁切")

manifest_path = os.path.join(ROOT, "assets", "logo", "official_block_sources.json")
check(os.path.isfile(manifest_path), "官方图标来源清单存在")
with open(manifest_path, encoding="utf-8") as f:
    manifest = json.load(f)
check(str(manifest.get("client_jar_sha256", "")).startswith("32a48281531d930e37901a7dda4bfa945f4ad92cbd3bd00308bfcc63a52809a1"),
      "清单仍记录 r7.2 校验通过的 Mojang 26.4.1 client.jar SHA256")
check(int(manifest.get("client_jar_size", 0)) == 42629497, "清单 client.jar 大小保持 42,629,497 B")
icons_meta = manifest.get("icons", {})
for stem in icon_stems:
    entry = icons_meta.get(stem, {})
    packaged = entry.get("packaged_files", {})
    check(bool(packaged), f"清单包含 {stem} 的打包文件哈希")
    for filename, meta in packaged.items():
        path = os.path.join(ROOT, "assets", "logo", filename)
        if not os.path.isfile(path):
            check(False, f"清单文件存在：{filename}")
            continue
        with open(path, "rb") as f:
            actual_sha = hashlib.sha256(f.read()).hexdigest()
        check(actual_sha == meta.get("sha256"), f"{filename} 实际 SHA256 与清单一致")
        size_match = re.search(r"_(\d+)\.png$", filename)
        expected_size = int(size_match.group(1)) if size_match else 64
        check(meta.get("dimensions") == [expected_size, expected_size],
              f"{filename} 清单尺寸记录正确")

generator_path = os.path.join(ROOT, "tools", "make_r72_isometric_icons.py")
with open(generator_path, encoding="utf-8") as f:
    generator_src = f.read()
check("def fit_master_to_size(" in generator_src, "生成器包含 alpha bbox 居中适配函数")
check("OUTPUT_FIT_PADDING = {64: 3, 34: 1, 36: 1, 58: 2}" in generator_src,
      "生成器记录 r7.5 输出留白参数（含 36px 条目安全尺寸）")
check("alpha_bbox_crop_center_fit" in generator_src, "清单记录输出几何适配方法")

# ---------------- 7. 非首页切换不引入鼠标/滚轮刷新，旧代际保护仍在 ----------------
wheel_src = slice_method(source, "def _on_mousewheel(")
for banned in ("_refresh_page_content", "_show_page", "home_refresh_light", "_start_version_fetch"):
    check(banned not in wheel_src, f"滚轮处理不直接调用 {banned}")
check("_schedule_page_scroll_settle(key, 90)" in wheel_src, "滚轮仍只安排合并滚动 settle")

show_src = slice_method(source, "def _show_page(")
check("if (key == getattr(self, \"current_page\", \"\")" in show_src, "同页重复点击拦截保留")
check("_refresh_page_content(key, light=shown_before)" in show_src, "切页主流程保留 light/首次刷新分流")
check("_pump_page_repaint(key, \"switch\")" in show_src or "pipeline.flush" in show_src,
      "切页绘制泵/渲染管线合并帧保留")

print(f"\n==== r7.4 专项汇总：PASS={PASS} FAIL={FAIL} ====")
if FAIL:
    sys.exit(1)
