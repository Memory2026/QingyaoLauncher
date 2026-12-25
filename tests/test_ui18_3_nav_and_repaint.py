"""UI18.1.2：顶部导航精简 + 切页主动重绘的无头测试。

覆盖：
- 顶部导航不再包含「资源」「账户」，页面本身仍保留；
- 无导航入口的页面高亮上级入口，不出现“没有任何选中态”；
- 切页后主动执行绘制泵（root.update + <Expose>/<Configure>），不依赖鼠标事件；
- 内容刷新发生在主动绘制之前（首帧就是新内容）；
- 绘制泵有重入保护，重复切页不会无限递归；
- 切页日志包含页面键、耗时、是否主动绘制；
- 源码中不存在“只靠 <Motion> 才刷新”的绑定。
"""
import os
import sys
from unittest.mock import MagicMock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from launcher import gui  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


def make_app(pages=("home", "versions", "resources", "accounts", "personalize", "settings",
                   "instances", "mods")):
    app = gui.LauncherApp.__new__(gui.LauncherApp)
    app.root = MagicMock()
    app.render_mode = "standard"
    app._perf_mode = False
    app.current_page = "home"
    app.pages = {key: MagicMock() for key in pages}
    app.page_canvases = {}
    app.page_inners = {}
    app.nav_buttons = {key: MagicMock() for key, _text in gui.NAV_ITEMS}
    app._hide_download_panel_if_visible = MagicMock()
    app._sync_scroll_page_height = MagicMock()
    app._redraw_page_now = MagicMock()
    app._schedule_bg_apply = MagicMock()
    app._record_page_switch = MagicMock()
    app.diag = MagicMock()
    return app


# ---------------- 1. 顶部导航项 ----------------
nav_keys = [key for key, _text in gui.NAV_ITEMS]
check(nav_keys == ["home", "versions", "personalize", "settings"],
      "顶部导航只剩 首页/启动、游戏版本下载、外观、设置")
check("resources" not in nav_keys, "顶部导航已移除「资源」入口")
check("accounts" not in nav_keys, "顶部导航已移除「账户」入口")
nav_texts = " ".join(text for _key, text in gui.NAV_ITEMS)
check("资源" not in nav_texts and "账户" not in nav_texts, "导航按钮文案中不再出现资源/账户")
for key in ("resources", "accounts", "instances"):
    check(key in gui.PAGE_ORDER, f"{key} 页面仍在 PAGE_ORDER 中构建，只删导航入口不删功能")

check(gui.NAV_HIGHLIGHT_FALLBACK.get("resources") == "versions",
      "资源页高亮上级「游戏版本下载」，选中态不错位")
check(gui.NAV_HIGHLIGHT_FALLBACK.get("accounts") == "home",
      "账户页高亮上级「首页/启动」，选中态不错位")

gui_path = os.path.join(ROOT, "launcher", "gui.py")
with open(gui_path, "r", encoding="utf-8") as f:
    gui_source = f.read()

navbar_start = gui_source.index("def _build_navbar(")
navbar_end = gui_source.index("def _build_body(", navbar_start)
navbar_src = gui_source[navbar_start:navbar_end]
check("for key, text in ui_text.NAV" in navbar_src, "导航按钮由 ui_text.NAV 单一数据源生成，不写死按钮")
check("资源中心（模组/整合包/地图）" in navbar_src and "账户与皮肤" in navbar_src,
      "「更多」菜单保留资源中心/账户与皮肤入口，删掉顶部按钮后功能仍有入口")
check('_show_page("resources")' in navbar_src, "「更多」菜单里的资源入口指向仍存在的资源页")

body_start = gui_source.index("def _build_body(")
body_end = gui_source.index("def _build_bottombar(", body_start)
body_src = gui_source[body_start:body_end]
check('_safe_build_page("resources"' in body_src and "self._build_resources_page" in body_src,
      "资源页仍被构建（经 _safe_build_page 隔离包装）")
check('_safe_build_page("accounts"' in body_src and "self._build_accounts_page" in body_src,
      "账户页仍被构建（经 _safe_build_page 隔离包装）")
check("for key in PAGE_ORDER" in body_src, "页面栈按 PAGE_ORDER 构建，不因导航精简而缺页")

# 默认首屏仍是首页
check('self._show_page("home")' in body_src or '_show_page("home")' in gui_source[gui_source.index("def _build_ui("):body_start],
      "首次启动默认进入首页/启动")

# ---------------- 2. 切页高亮与页面切换 ----------------
app = make_app()
app._show_page("resources")
check(app.pages["resources"].tkraise.called, "进入资源页仍能正常 tkraise 显示")
active = [key for key, btn in app.nav_buttons.items()
          if btn.configure.called and "TopNavActive" in str(btn.configure.call_args)]
check(active == ["versions"], f"资源页高亮游戏版本下载入口（实际 {active}）")

app = make_app()
app._show_page("accounts")
active = [key for key, btn in app.nav_buttons.items()
          if btn.configure.called and "TopNavActive" in str(btn.configure.call_args)]
check(active == ["home"], f"账户页高亮首页入口（实际 {active}）")

app = make_app()
app._show_page("settings")
active = [key for key, btn in app.nav_buttons.items()
          if btn.configure.called and "TopNavActive" in str(btn.configure.call_args)]
check(active == ["settings"], "有导航入口的页面高亮自己")

# ---------------- 3. 切页顺序：先刷新内容，再主动绘制 ----------------
events = []
app = make_app()
app._refresh_home_page = lambda light=False: events.append("refresh_home")
app._pump_page_repaint = lambda key, reason="switch": (events.append("pump"), True)[1]
app._schedule_page_repaint_chain = lambda key: events.append("chain")
app._show_page("home")
check(events[:1] == ["refresh_home"], "切页先刷新页面内容（首页状态卡/账户/日志）")
check(events[1:2] == ["pump"], "内容刷新后立即执行主动绘制，不等鼠标事件")
check("chain" in events, "切页后安排了延迟重绘链，覆盖 DPI 二次布局")

for page_key, hook_name in [
    ("versions", "ensure_versions_loaded"),
    ("accounts", "refresh_accounts"),
    ("instances", "refresh_instances"),
]:
    app = make_app()
    setattr(app, hook_name, MagicMock())
    app._pump_page_repaint = MagicMock(return_value=True)
    app._schedule_page_repaint_chain = MagicMock()
    if page_key == "instances":
        app.refresh_version_sources = MagicMock()
    app._show_page(page_key)
    called = getattr(app, hook_name).called
    check(called, f"切到 {page_key} 页会触发 {hook_name} 内容刷新")

# ---------------- 4. 绘制泵真的会处理绘制事件 ----------------
app = make_app()
app._show_page("home")
check(app.root.update.called, "切页时调用 root.update() 处理 <Expose> 等绘制事件")
check(app.root.update_idletasks.called, "切页时仍同步几何（update_idletasks）")

pump_app = make_app()
page = MagicMock()
canvas = MagicMock()
pump_app.pages = {"versions": page}
pump_app.page_canvases = {"versions": canvas}
result = pump_app._pump_page_repaint("versions", "unit")
check(result is True, "绘制泵返回已执行标记，便于日志/测试断言")
check(any("<Expose>" in str(call) for call in page.event_generate.call_args_list),
      "主动向页面派发 <Expose> 强制重绘")
check(any("<Configure>" in str(call) for call in page.event_generate.call_args_list),
      "主动向页面派发 <Configure>，处理 DPI 二次布局")
check(canvas.event_generate.called and "<Configure>" in str(canvas.event_generate.call_args),
      "主动向画布派发 <Configure> 同步嵌入窗口尺寸")
check(pump_app.diag.write.called, "绘制泵写入诊断日志")

# ---------------- 5. 重入保护：不会无限递归 ----------------
guard_app = make_app()
guard_app.paint_calls = 0
guard_app._paint_pump_guard = True
res = guard_app._pump_page_repaint("home", "reentrant")
check(res is False, "绘制泵重入时直接返回 False，不递归")
check(not guard_app.root.update.called, "重入时不重复调用 update()")

# 正常一次泵完成后 guard 复位
normal_app = make_app()
normal_app._pump_page_repaint("home", "first")
check(getattr(normal_app, "_paint_pump_guard", False) is False, "绘制泵结束后重入标记复位")

# 重复切页不会爆炸：连续 5 次“不同切页动作”，泵调用次数等于切页次数。
# r7.3 起同一已选中页重复点击会在回调层直接拦截，因此这里每次模拟一次新的进入动作。
repeat_app = make_app()
pump_mock = MagicMock(return_value=True)
repeat_app._pump_page_repaint = pump_mock
repeat_app._schedule_page_repaint_chain = MagicMock()
for _ in range(5):
    repeat_app._page_shown_once = set()
    repeat_app._show_page("home")
check(pump_mock.call_count == 5, "重复切页每次只泵一次，不叠加递归重绘")

same_app = make_app()
same_app.current_page = "home"
same_app._page_shown_once = {"home"}
same_app._refresh_page_content = MagicMock()
same_app._pump_page_repaint = MagicMock(return_value=True)
same_app._schedule_page_repaint_chain = MagicMock()
same_app._show_page("home")
check(not same_app._refresh_page_content.called, "r7.3 同页重复点击不刷新内容")
check(not same_app._pump_page_repaint.called, "r7.3 同页重复点击不触发绘制泵")

# ---------------- 6. 性能模式仍保留一次主动绘制 ----------------
perf_app = make_app()
perf_app._perf_mode = True
perf_app._show_page("home")
check(perf_app.root.update.called, "性能模式仍执行一次主动绘制（否则会重现鼠标碰一下才刷新）")
perf_app2 = make_app()
perf_app2._perf_mode = True
perf_app2._schedule_page_repaint_chain("home")
check(perf_app2.root.after.call_count == 1, "性能模式只保留 16ms 一次延迟泵，不再叠加更多重绘")

# ---------------- 7. 系统级 Expose 也触发同步 ----------------
expose_app = make_app()
expose_app.current_page = "versions"
expose_app._on_page_expose("home")
check(not expose_app._redraw_page_now.called, "非当前页的 <Expose> 不触发重绘")
expose_app._on_page_expose("versions")
check(expose_app._redraw_page_now.called, "当前页的 <Expose> 会同步几何，覆盖窗口还原/遮挡场景")
expose_app._redraw_page_now.reset_mock()
expose_app._paint_pump_guard = True
expose_app._on_page_expose("versions")
check(not expose_app._redraw_page_now.called, "绘制泵进行中的 <Expose> 不会重入")

# ---------------- 8. 日志字段 ----------------
log_app = make_app()
log_app._count_widgets = lambda page: 7
log_app._update_render_stats_label = MagicMock()
log_app.render_stats = {"mode": "standard", "page_switches": 0, "last_page": "",
                        "last_switch_ms": 0.0, "last_widget_count": 0,
                        "last_version_rows": 0, "last_list_items": 0}
log_app._record_page_switch = gui.LauncherApp._record_page_switch.__get__(log_app)
log_app._record_page_switch("versions", __import__("time").perf_counter(), True)
kwargs = log_app.diag.write.call_args.kwargs
check(kwargs.get("page") == "versions", "切页日志记录页面键")
check("ms" in kwargs and isinstance(kwargs["ms"], float), "切页日志记录耗时（毫秒）")
check(kwargs.get("pumped") is True, "切页日志记录是否执行了主动绘制")
check(log_app.render_stats.get("last_repaint_pumped") is True, "渲染统计同步记录主动绘制标记")

# ---------------- 9. 不依赖鼠标事件的静态检查 ----------------
check('bind("<Motion>"' not in gui_source, "界面没有把刷新挂到 <Motion>（鼠标移动才刷新）")
show_start = gui_source.index("def _show_page(")
content_start = gui_source.index("def _refresh_page_content(", show_start)
show_src = gui_source[show_start:content_start]
check("_pump_page_repaint" in show_src, "_show_page 内部主动执行绘制泵")
check("_schedule_page_repaint_chain" in show_src, "_show_page 内部安排 16ms/70ms 延迟重绘链")
check("root.update()" in gui_source[gui_source.index("def _pump_page_repaint("):],
      "绘制泵调用 root.update()（会处理绘制事件，区别于 update_idletasks）")
check('outer.bind("<Expose>"' in gui_source, "页面绑定 <Expose>，系统重绘后同步几何")

# ---------------- 10. 旧行为不回归 ----------------
check("_hide_download_panel_if_visible()" in show_src, "切页仍自动收起下载中心浮层")
check("_schedule_bg_apply" in show_src, "切页后仍按页面尺寸重绘背景图")

print()
if FAILURES:
    print(f"UI18.1.2 导航与切页重绘测试失败：{len(FAILURES)} 项")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("UI18_1_2_NAV_AND_REPAINT_ALL_PASSED")
