# -*- coding: utf-8 -*-
"""r7.3 守护测试：同页导航拦截、版本页缓存/加载/失败态、代际丢弃、
鼠标/滚轮误刷新防护、公共滚动合并与轻量增量加载锁、图标缓存复用。

云主机无法真实 Tk 像素截图，本文件使用 __new__ + MagicMock + 源码契约做
headless 验证；Windows 实机的快速滚动手感、DPI 与视觉仍需人工复核。
"""
from __future__ import annotations

import os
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
    app._version_increment_loading = False
    app._version_increment_after = None
    return app


source = read_source()

# ---------------- 1. 同页导航点击拦截 ----------------
app = make_bare_app()
app.current_page = "versions"
app._page_shown_once = {"versions"}
app.pages = {"versions": MagicMock()}
app._hide_download_panel_if_visible = MagicMock()
app._refresh_page_content = MagicMock()
app._pump_page_repaint = MagicMock(return_value=True)
app._schedule_page_repaint_chain = MagicMock()
app._schedule_bg_apply = MagicMock()
app._record_page_switch = MagicMock()
app._show_page("versions")
check(app.current_page == "versions", "已选中版本页时重复点击仍保持当前页")
check(not app._hide_download_panel_if_visible.called, "同页点击不执行切页前置浮层收起")
check(not app._refresh_page_content.called, "同页点击不重新刷新页面内容")
check(not app._pump_page_repaint.called, "同页点击不触发绘制泵/闪屏")
check(not app._schedule_page_repaint_chain.called, "同页点击不安排延迟重绘链")
check(not app._schedule_bg_apply.called, "同页点击不重新应用背景")
check(not app._record_page_switch.called, "同页点击不记录一次新的页面切换")

# 首次启动 current_page 虽为 home，但尚未进入过，仍需完成首屏。
first_app = make_bare_app()
first_app.current_page = "home"
first_app._page_shown_once = set()
first_app.pages = {"home": MagicMock()}
first_app._hide_download_panel_if_visible = MagicMock()
first_app._remember_page_scroll = MagicMock()
first_app._page_state_snapshot = MagicMock()
first_app._sync_scroll_page_height = MagicMock()
first_app._redraw_page_now = MagicMock()
first_app._refresh_page_content = MagicMock()
first_app._pump_page_repaint = MagicMock(return_value=True)
first_app._schedule_page_repaint_chain = MagicMock()
first_app._schedule_bg_apply = MagicMock()
first_app._record_page_switch = MagicMock()
first_app._page_state_last = {}
first_app._page_scroll_state = {}
first_app._bg_applied_key = set()
first_app.nav_buttons = {"home": MagicMock()}
first_app._show_page("home")
check(first_app._refresh_page_content.called, "首次进入首页仍正常刷新内容")
check(first_app._pump_page_repaint.called, "首次进入首页仍执行首帧绘制泵")

# ---------------- 2. 版本页缓存优先、加载态、失败重试 ----------------
loading_app = make_bare_app()
loading_app.version_load_var = MagicMock()
loading_app.version_all_versions = []
loading_app.version_cards_frame = MagicMock()
loading_app.version_retry_btn = MagicMock()
loading_app.on_refresh_versions = MagicMock()
with patch.object(gui.ttk, "Frame", MagicMock()), patch.object(gui.ttk, "Label", MagicMock()), \
        patch.object(gui.ttk, "Progressbar", MagicMock()), patch.object(gui.ttk, "Button", MagicMock()):
    loading_app._set_version_loading("正在加载版本清单…", show_retry=False)
    check(loading_app.version_load_var.set.called, "无缓存加载时更新顶部状态文案")
    check(gui.ttk.Progressbar.called, "无缓存加载时显示居中进度条")
    check(loading_app._version_loading_frame is not None, "无缓存加载时创建加载占位 Frame")

    loading_app._set_version_loading("版本清单加载失败", show_retry=True)
    check(gui.ttk.Button.called, "无缓存失败时显示页内重试按钮")
    check(loading_app._version_error_frame is not None, "无缓存失败时创建错误态 Frame")

cached_app = make_bare_app()
cached_app.version_load_var = MagicMock()
cached_app.version_all_versions = [{"id": "26.4.1", "type": "release"}]
cached_app.version_cards_frame = MagicMock()
with patch.object(gui.ttk, "Frame", MagicMock()) as frame_cls:
    cached_app._set_version_loading("后台静默刷新中", show_retry=False)
    check(not frame_cls.called, "已有缓存/旧列表时不创建加载遮罩，避免白屏")

success_app = make_bare_app()
success_app.version_combo = MagicMock()
success_app.version_refresh_btn = MagicMock()
success_app.version_retry_btn = MagicMock()
success_app.version_load_var = MagicMock()
success_app.status_var = MagicMock()
success_app.root = MagicMock()
success_app._selected_version_id = MagicMock(return_value="")
success_app._update_home_summary = MagicMock()
success_app._render_version_cards = MagicMock()
success_app._source_label = MagicMock(return_value="official")
success_app._sync_scroll_page_height = MagicMock()
success_app._force_page_redraw = MagicMock()
success_app._apply_versions_to_ui([{"id": "26.4.1", "type": "release"}], "official")
check(success_app._render_version_cards.call_count == 1, "版本数据成功后一次性渲染卡片")
check(success_app.version_retry_btn.configure.called, "成功后禁用失败重试按钮")
check(success_app.root.after_idle.called, "成功后安排一次滚动几何/重绘同步")

# 缓存优先进入版本页：新鲜缓存不联网；过期缓存才静默后台刷新。
cache_app = make_bare_app()
cache_app.version_combo = MagicMock()
cache_app.source_var = MagicMock()
cache_app.source_var.get.return_value = "official"
cache_app._apply_versions_to_ui = MagicMock()
cache_app._start_version_fetch = MagicMock()
with patch.object(gui.ver_mod, "load_version_cache", return_value={"versions": [{"id": "cached"}], "cached_source": "official", "fetched_at": "t"}), \
        patch.object(gui.ver_mod, "cache_age_seconds", return_value=0):
    cache_app.ensure_versions_loaded()
check(cache_app._apply_versions_to_ui.called, "进入版本页先渲染本地缓存")
check(not cache_app._start_version_fetch.called, "新鲜缓存不触发网络请求")

with patch.object(gui.ver_mod, "load_version_cache", return_value={"versions": [{"id": "cached"}], "cached_source": "official", "fetched_at": "t"}), \
        patch.object(gui.ver_mod, "cache_age_seconds", return_value=999999):
    cache_app.ensure_versions_loaded()
check(cache_app._start_version_fetch.called, "过期缓存允许后台静默更新")
kwargs = cache_app._start_version_fetch.call_args.kwargs
check(kwargs.get("show_loading") is False and kwargs.get("silent") is True, "过期缓存后台刷新不显示全屏加载态")

# ---------------- 3. 旧代际响应不得覆盖新请求/新页面 ----------------
gen_app = make_bare_app()
gen_app._version_fetch_generation = 2
gen_app._version_fetching = True
gen_app._version_fetch_pending = None
gen_app._handle_versions_fetch({"generation": 1, "versions": []}, None)
check(gen_app._version_fetching is True, "旧代际响应不复位当前请求锁")
check(gen_app._version_fetch_generation == 2, "旧代际响应不改变当前代际号")

fail_app = make_bare_app()
fail_app._version_fetch_generation = 1
fail_app._version_fetching = True
fail_app.version_all_versions = []
fail_app.versions = []
fail_app.version_combo = MagicMock()
fail_app.version_retry_btn = MagicMock()
fail_app.version_load_var = MagicMock()
fail_app.status_var = MagicMock()
fail_app._set_version_loading = MagicMock()
fail_app._log = MagicMock()
fail_app._consume_version_fetch_pending = MagicMock()
fail_app._handle_versions_fetch({"generation": 1, "error": "timeout"}, Exception("timeout"))
check(fail_app._set_version_loading.called, "无旧列表失败时进入错误/重试态")
check(fail_app._set_version_loading.call_args.kwargs.get("show_retry") is True, "失败态显式提供重试入口")
check(fail_app.version_retry_btn.configure.called, "失败后重试按钮恢复可用")

# ---------------- 4. 鼠标事件不得触发整页刷新 ----------------
check('bind("<Motion>"' not in source, "源码没有把刷新挂到鼠标移动 <Motion>")
bind_lines = [line for line in source.splitlines() if ".bind(" in line]
check(not any("home_refresh_light" in line for line in bind_lines), "事件绑定行不直接调用 home_refresh_light")
tooltip_src = slice_method(source, "def _attach_tooltip(")
check("home_refresh_light" not in tooltip_src and "_start_version_fetch" not in tooltip_src,
      "悬停 tooltip 的 Enter/Leave 只处理提示显示隐藏，不刷新数据")

wheel_src = slice_method(source, "def _on_mousewheel(")
for banned in ("home_refresh_light", "_start_version_fetch", "_pump_page_repaint",
                "_render_regions", "_redraw_page_now", "search_resources", "_refresh_page_content"):
    check(banned not in wheel_src, f"滚轮处理函数不调用 {banned}")

wheel_app = make_bare_app()
wheel_app.current_page = "home"
wheel_app.nav_bar = None
wheel_canvas = MagicMock()
wheel_app.page_canvases = {"home": wheel_canvas}
wheel_app._schedule_page_scroll_settle = MagicMock()
wheel_event = MagicMock(delta=120)
wheel_event.widget.master = None
wheel_app._on_mousewheel(wheel_event)
check(wheel_canvas.yview_scroll.called, "滚轮仍执行原生 yview_scroll")
check(wheel_app._schedule_page_scroll_settle.called, "滚轮只安排合并后的滚动 settle 检查")

# ---------------- 5. 公共滚动合并、几何同步与版本增量锁 ----------------
settle_app = make_bare_app()
settle_app.current_page = "versions"
settle_app.page_canvases = {"versions": MagicMock()}
settle_app._sync_scroll_page_height = MagicMock()
settle_app._run_version_increment_check = MagicMock()
settle_app._schedule_page_scroll_settle("versions", 90)
settle_app._schedule_page_scroll_settle("versions", 90)
check(settle_app.root.after.call_count == 2, "连续滚动事件只安排 trailing 定时器")
check(settle_app.root.after_cancel.called, "新滚动事件取消旧定时器，实现合并节流")
last_callback = settle_app.root.after.call_args_list[-1][0][1]
last_callback()
check(settle_app._sync_scroll_page_height.called, "滚动停止后同步公共滚动容器几何")
check(settle_app._run_version_increment_check.called, "版本页 settle 后执行受控增量检查")
check(settle_app._page_scroll_after["versions"] is None, "settle 回调清理定时器句柄")

settings_app = make_bare_app()
settings_app.current_page = "settings"
settings_app.page_canvases = {"settings": MagicMock()}
settings_app._sync_scroll_page_height = MagicMock()
settings_app._run_version_increment_check = MagicMock()
settings_hook = MagicMock()
settings_app._page_scroll_hooks = {"settings": settings_hook}
settings_app._run_page_scroll_settle("settings")
check(settings_app._sync_scroll_page_height.called, "非版本页也复用公共滚动几何同步")
check(not settings_app._run_version_increment_check.called, "非版本页不执行版本增量加载")
check(settings_hook.called, "公共滚动钩子可注册页面级轻量可见区补齐")

increment_app = make_bare_app()
increment_app.current_page = "versions"
increment_app.render_mode = "light_list"
increment_app._light_list_mode = True
increment_app._version_increment_loading = False
increment_app.version_group_expanded = {"release": True}
increment_app.version_group_items = {"release": [{"id": "a"}, {"id": "b"}]}
increment_app.version_group_visible_limit = {"release": 1}
body = MagicMock()
body.winfo_ismapped.return_value = True
body.winfo_rooty.return_value = 350
body.winfo_height.return_value = 100
increment_app.version_group_bodies = {"release": body}
inc_canvas = MagicMock()
inc_canvas.yview.return_value = (0.0, 0.98)
inc_canvas.winfo_height.return_value = 500
inc_canvas.winfo_rooty.return_value = 0
increment_app.page_canvases = {"versions": inc_canvas}
increment_app._show_more_version_group = MagicMock()
increment_app._maybe_load_more_visible_version_group()
check(increment_app._show_more_version_group.called, "轻量列表真实接近底部时追加本地分组条目")
check(increment_app._version_increment_loading is True, "增量加载期间设置锁，防止重复触发")
increment_app._show_more_version_group.reset_mock()
increment_app._maybe_load_more_visible_version_group()
check(not increment_app._show_more_version_group.called, "加载锁存在时重复滚动事件不并发追加")
increment_app._finish_version_increment_check()
check(increment_app._version_increment_loading is False, "增量检查完成后释放锁")

increment_app._version_increment_loading = False
inc_canvas.yview.return_value = (0.0, 0.50)
increment_app._show_more_version_group.reset_mock()
increment_app._maybe_load_more_visible_version_group()
check(not increment_app._show_more_version_group.called, "未接近底部时不触发增量加载")

increment_app._light_list_mode = False
inc_canvas.yview.return_value = (0.0, 0.98)
increment_app._show_more_version_group.reset_mock()
increment_app._maybe_load_more_visible_version_group()
check(not increment_app._show_more_version_group.called, "标准模式不自动增量，保留明确显示更多按钮")

schedule_app = make_bare_app()
schedule_app.current_page = "versions"
schedule_app._light_list_mode = True
schedule_app._version_increment_loading = False
schedule_app._version_increment_after = None
schedule_app._schedule_version_increment_check()
check(schedule_app.root.after.called, "轻量模式下增量检查有独立节流定时器")
schedule_app.root.after.reset_mock()
schedule_app._version_increment_loading = True
schedule_app._schedule_version_increment_check()
check(not schedule_app.root.after.called, "增量加载锁期间不重复安排检查")

scroll_page_src = slice_method(source, "def _make_scroll_page(")
check("_schedule_page_scroll_settle(key, 80)" in scroll_page_src, "滚动条拖动也走公共 settle 合并")
check("_schedule_page_scroll_settle(key, 90)" in wheel_src, "鼠标滚轮走公共 settle 合并")
check("for key in PAGE_ORDER" in slice_method(source, "def _build_body("), "所有页面经同一页面栈/滚动容器构建")

# ---------------- 6. 图标缓存与 r7.2/r7.1 契约不回退 ----------------
icon_app = make_bare_app()
icon_photo = MagicMock(name="cached_photo")
icon_app._version_icon_cache = {("release", 34): icon_photo}
icon_app._load_group_block_photo = MagicMock()
icon_app._current_game_dir = MagicMock()
icon_canvas = MagicMock()
icon_app._draw_version_icon(icon_canvas, 34, "release")
check(not icon_app._load_group_block_photo.called, "滚动重建行时命中版本图标缓存，不重复解码/缩放")
check(icon_canvas.create_image.called, "缓存图标仍被绘制到 Canvas")
check(hasattr(gui.mc_icons.load_photo, "cache_info"), "底层 mc_icons.load_photo 具备 lru_cache 复用")

check('BG_PRESET_CACHE_VERSION = "r72clean"' in source, "r7.2 背景预设缓存版本保持 r72clean")
for group, filename in {
    "release": "grass_block.png",
    "snapshot": "command_block.png",
    "old": "cobblestone.png",
    "april_fools": "gold_block.png",
    "other": "stone_block.png",
}.items():
    check(f'"{group}": "{filename}"' in source, f"r7.2 立体图标映射保留 {group} -> {filename}")
check("self.version_group_expanded: dict[str, bool] = {}" in source, "r7.1 版本分组默认收起状态保留")
check("_render_latest_version_card(latest)" in source, "r7.1 顶部最新版本卡片渲染保留")

print(f"\n==== r7.3 专项汇总：PASS={PASS} FAIL={FAIL} ====")
if FAIL:
    sys.exit(1)
