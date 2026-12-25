"""r6 合并守护：背景局部衬底、滚轮不加载、按钮不禁用、请求代际/ pending、诊断降噪。

不创建真实 Tk 窗口；Tk 样式/控件均用 MagicMock 或纯函数验证。
"""
import contextlib
import io
import os
import sys
import tempfile
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PIL import Image  # noqa: E402

from launcher import gui  # noqa: E402
from launcher import diagnostics as diag_mod  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


def read_source() -> str:
    with open(os.path.join(ROOT, "launcher", "gui.py"), "r", encoding="utf-8") as f:
        return f.read()


# ---------------- 1. 诊断控制台降噪 ----------------
with tempfile.TemporaryDirectory() as tmp:
    d = diag_mod.Diagnostics(project_root=tmp, app=MagicMock(cfg={}))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        d.write("info", "渲染帧", page="home", reason="frame")
        d.write("info", "切页绘制泵", page="home")
        d.write("info", "正在加载版本清单…")
        d.write("error", "加载失败：mock")
    out = buf.getvalue()
    check("渲染帧" not in out, "默认控制台不打印高频「渲染帧」")
    check("切页绘制泵" not in out, "默认控制台不打印高频「切页绘制泵」")
    check("正在加载版本清单" in out, "普通加载状态仍打印到控制台")
    check("加载失败：mock" in out, "错误日志仍打印到控制台")

    old_env = os.environ.get("QINGYAO_DIAG_VERBOSE")
    os.environ["QINGYAO_DIAG_VERBOSE"] = "1"
    try:
        d2 = diag_mod.Diagnostics(project_root=tmp, app=MagicMock(cfg={}))
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            d2.write("info", "渲染帧", page="home")
        check("渲染帧" in buf2.getvalue(), "显式 QINGYAO_DIAG_VERBOSE=1 可恢复高频控制台日志")
    finally:
        if old_env is None:
            os.environ.pop("QINGYAO_DIAG_VERBOSE", None)
        else:
            os.environ["QINGYAO_DIAG_VERBOSE"] = old_env

check("CONSOLE_DEBUG_MESSAGES" in diag_mod.Diagnostics.__dict__,
      "诊断器保留高频消息白名单，不删除文件日志能力")

# ---------------- 2. 背景采样与局部衬底纯函数 ----------------
with tempfile.TemporaryDirectory() as tmp:
    red_path = os.path.join(tmp, "red.png")
    white_path = os.path.join(tmp, "white.png")
    Image.new("RGB", (4, 4), (200, 40, 40)).save(red_path)
    Image.new("RGB", (4, 4), (245, 248, 252)).save(white_path)

    app = gui.LauncherApp.__new__(gui.LauncherApp)
    dark_pal = app._home_glass_palette(red_path)
    light_pal = app._home_glass_palette(white_path)
    check(dark_pal is not None and dark_pal["dark"] is True, "深色背景平均色判定为深衬底方案")
    check(light_pal is not None and light_pal["dark"] is False, "浅色背景平均色判定为浅衬底方案")
    check(dark_pal["panel"] != "#C82828" and dark_pal["log_bg"] != dark_pal["panel"],
          "深背景面板/日志衬底为混色结果而非原图纯色")
    check(light_pal["text"] == "#1B1B1B" and light_pal["log_fg"] == "#1B1B1B",
          "浅背景使用深色文字保证对比")

    style_mock = MagicMock()
    app._resolve_background_path = lambda: red_path
    app.CARD_TINT_STYLES = gui.LauncherApp.CARD_TINT_STYLES
    app.log_text = MagicMock()
    app.home_left_frame = MagicMock()
    app.home_avatar_canvas = MagicMock()
    with patch.object(gui.ttk, "Style", return_value=style_mock):
        app._apply_home_glass()
    check(style_mock.configure.called, "背景玻璃方案会配置 ttk 样式")
    check(any(call.args and call.args[0] == "BottomBar.TFrame" for call in style_mock.configure.call_args_list),
          "底栏条带衬底样式被配置")
    check(app.log_text.configure.called, "日志文本获得局部强衬底配置")

    app._resolve_background_path = lambda: ""
    with patch.object(gui.ttk, "Style", return_value=style_mock):
        app._apply_home_glass()
    reset_calls = [call for call in app.log_text.configure.call_args_list if call.kwargs.get("bg") == gui.PALETTE["pale"]]
    check(bool(reset_calls), "无背景时日志文本恢复主题浅色底")

# ---------------- 3. 在线分页：加载中同请求忽略、异请求排队、过期回调丢弃 ----------------
app = gui.LauncherApp.__new__(gui.LauncherApp)
app.root = MagicMock()
app._online_hits = {}
state = {
    "loading": True, "gen": 1, "page": 2, "page_size": 12, "offset": 12,
    "query_var": MagicMock(get=lambda: ""),
    "mc_var": MagicMock(get=lambda: ""),
    "loader": "all", "type": "all",
    "request": {"page": 2, "query": "", "mc": "", "loader": "all", "type": "all"},
    "status_var": MagicMock(), "inner": MagicMock(), "canvas": MagicMock(),
}
app._online_browser_state = {"mods": state}
app._run_bg = MagicMock()
app._set_online_pager_busy = MagicMock()
app._show_online_loading_placeholder = MagicMock()
app._consume_online_pending = MagicMock()
app._load_online_resources("mods", page=2)
check(app._run_bg.call_count == 0 and "pending" not in state,
      "加载中重复点击同一页/同一筛选不重复发请求、不排队")
app._load_online_resources("mods", page=3)
check(app._run_bg.call_count == 0 and state.get("pending") == {"reset": False, "page": 3},
      "加载中切换到不同页码只记录最新 pending，不并发请求")

app._render_online_resource_cards = MagicMock()
app._update_online_pager = MagicMock()
app._clear_online_loading_placeholder = MagicMock()
app._on_online_resources_loaded("mods", ([], 0), None, 2, 2)
check(state["loading"] is True and app._render_online_resource_cards.call_count == 0,
      "旧代际在线结果晚到被丢弃，不覆盖当前加载状态")
app._on_online_resources_loaded("mods", ([], 0), None, 1, 2)
check(state["loading"] is False and app._render_online_resource_cards.call_count == 1,
      "当前代际成功结果一次性渲染")
check(app._consume_online_pending.called, "当前请求结束后消费最新 pending 选择")

state["loading"] = True
state["pending"] = None
app._consume_online_pending.reset_mock()
app._on_online_resources_loaded("mods", None, RuntimeError("mock network"), 1, 2)
check(app._clear_online_loading_placeholder.called, "失败时清除加载占位")
check(any("失败" in str(call.args[0]) for call in state["status_var"].set.call_args_list),
      "失败只显示一次中文失败/重试提示，不自动反复重试")
check(app._consume_online_pending.called, "失败后也消费 pending，避免最新选择丢失")

# ---------------- 4. 版本清单：按钮不禁用、同请求忽略、来源切换排队 ----------------
app = gui.LauncherApp.__new__(gui.LauncherApp)
app.version_combo = MagicMock()
app.version_load_var = MagicMock()
app.version_refresh_btn = MagicMock()
app.version_retry_btn = MagicMock()
app.source_var = MagicMock(get=lambda: "official")
app.type_var = MagicMock(get=lambda: "release")
app.root = MagicMock()
app._set_version_loading = MagicMock()
app._run_bg = MagicMock()
app._version_fetching = True
app._version_fetch_source = "official"
app._version_fetch_type = "release"
app._version_fetch_pending = None
app._start_version_fetch(show_loading=True, force=True)
check(app._run_bg.call_count == 0 and app._version_fetch_pending is None,
      "版本加载中重复点击同一来源/类型不重复请求")
app.source_var = MagicMock(get=lambda: "bmclapi")
app._start_version_fetch(show_loading=True, force=True)
check(app._run_bg.call_count == 0 and app._version_fetch_pending is not None,
      "版本加载中切换来源只记录最新选择，不并发请求")
app._set_version_loading("正在加载版本清单…")
check(app.version_refresh_btn.configure.call_count == 0
      and app.version_retry_btn.configure.call_count == 0
      and app.version_combo.configure.call_count == 0,
      "r6 版本加载期间不禁用刷新/重试/下拉控件")
app._consume_version_fetch_pending()
check(app.root.after_idle.called and app._version_fetch_pending is None,
      "版本请求结束后按 pending 最新选择补一次请求")

# ---------------- 5. 滚轮真实 fake 调用只滚动，不触发其它链路 ----------------
app = gui.LauncherApp.__new__(gui.LauncherApp)
app.current_page = "home"
app.nav_bar = None
canvas = MagicMock()
app.page_canvases = {"home": canvas}
event = MagicMock(delta=120)
event.widget.master = None
app._on_mousewheel(event)
check(canvas.yview_scroll.call_count == 1, "滚轮事件只调用画布原生滚动")

# ---------------- 6. 源码契约：滚轮/滚动条/按钮/超时/背景接线 ----------------
source = read_source()
wheel_src = source[source.index("def _on_mousewheel("):source.index("def _show_page(")]
for banned in ("_load_online_resources", "_goto_online_page", "_mark_render", "_pump_page_repaint",
                "_render_regions", "_on_page_scrolled", "search_resources", "_redraw_page_now"):
    check(banned not in wheel_src, f"滚轮处理源码不调用 {banned}")

# r7.3：增量检查已从空的 _on_page_scrolled 移到独立 settle 调度；这里只截取
# _on_page_scrolled 自身方法体，避免把后续新增的调度方法误纳入旧契约。
hook_start = source.index("def _on_page_scrolled(")
hook_end = source.index("\n    def ", hook_start + 1)
scroll_hook_src = source[hook_start:hook_end]
check("_maybe_load_more_visible_version_group" not in scroll_hook_src,
      "页面滚动钩子不再触发版本分组近底部自动展开")

after_scroll_start = source.index("def _after_scroll()")
after_scroll_end = source.index("def _scrollbar_command", after_scroll_start)
after_scroll_src = source[after_scroll_start:after_scroll_end]
check("_on_page_scrolled" not in after_scroll_src and "_redraw_page_now" not in after_scroll_src,
      "滚动条拖动回调不触发滚动钩子或整页重绘")

pager_busy_src = source[source.index("def _set_online_pager_busy("):source.index("def _show_online_loading_placeholder(")]
check('configure(state="disabled")' not in pager_busy_src,
      "在线分页忙态方法不再禁用上一页/下一页按钮")

version_loading_src = source[source.index("def _set_version_loading("):source.index("def _apply_versions_to_ui(")]
check("version_refresh_btn.configure" not in version_loading_src
      and "version_retry_btn.configure" not in version_loading_src
      and "version_combo.configure" not in version_loading_src,
      "版本加载状态方法不改变按钮/下拉可用状态")

check("self._apply_home_glass()" in source[source.index("def _apply_background_all("):source.index("def _schedule_bg_apply(")],
      "背景应用链路调用首页玻璃衬底")
check("self._apply_home_glass()" in source[source.index("def _apply_theme("):source.index("def _build_theme_scheme_card(")],
      "主题重建链路调用首页玻璃衬底")
check("timeout=15" in source[source.index("def _load_online_resources("):source.index("def _set_online_pager_busy(")],
      "在线资源 GUI 请求使用 15s 较短超时")
check("fetch_version_list_safe(source, timeout=15)" in source,
      "版本清单 GUI 请求透传 15s 超时")
check("timeout: int = 25" in open(os.path.join(ROOT, "launcher", "versions.py"), encoding="utf-8").read(),
      "版本底层默认超时仍保留 25s，避免影响其它调用方")
check("CONSOLE_DEBUG_MESSAGES" in open(os.path.join(ROOT, "launcher", "diagnostics.py"), encoding="utf-8").read(),
      "诊断器默认高频消息静默开关存在")

# ---------------- 7. r6 布局：设置旁“更多”、系统按钮与品牌区边界 ----------------
navbar_start = source.index("def _build_navbar(")
navbar_end = source.index("def _build_body(", navbar_start)
navbar_src = source[navbar_start:navbar_end]
check("for key, text in ui_text.NAV" in navbar_src, "导航按钮仍由统一 NAV 数据源生成")
check("more = tk.Menubutton(center_frame" in navbar_src,
      "“更多”父容器是导航按钮所在 center_frame，而不是窗口右侧独立容器")
check('more.pack(side="left", padx=(12, 0), pady=0)' in navbar_src,
      "“更多”以 left 布局紧邻最后一个导航项（设置）同一行")
check('more.pack(side="right"' not in navbar_src,
      "“更多”不再 pack 到窗口最右侧")
check("menu = tk.Menu(more" in navbar_src and "more.configure(menu=menu)" in navbar_src,
      "“更多”下拉菜单对象与绑定关系保留")
for label in ("版本选择（已下载）", "资源中心（模组/整合包/地图）", "账户与皮肤",
              "环境自检", "打开配置目录", "保存日志", "打开实例目录",
              "备份当前实例", "从备份恢复", "高级导入整合包"):
    check(label in navbar_src, f"“更多”菜单项保留：{label}")

settings_start = source.index("def _build_settings_page(")
settings_end = source.index("def _build_", settings_start + 10)
settings_src = source[settings_start:settings_end]
check("Menubutton" not in settings_src and "更多" not in settings_src,
      "设置页不另建第二个“更多”入口，避免菜单/回调重复")

build_ui_start = source.index("def _build_ui(")
build_ui_end = source.index("def _build_navbar(", build_ui_start)
build_ui_src = source[build_ui_start:build_ui_end]
check("overrideredirect" not in build_ui_src and "iconify" not in build_ui_src
      and "maximize" not in build_ui_src,
      "主窗口未使用自定义标题栏/自绘最小化最大化关闭按钮，系统按钮保持 Windows 原生")
check("_apply_window_icon(root)" in source[source.index("def run_gui("):],
      "主窗口仍只设置原生标题栏图标，不移动系统控制按钮")
check("_load_brand_logo_photo" not in navbar_src and "LAUNCHER_NAME" not in navbar_src,
      "Tk 顶部导航栏不重复添加 Logo+Qingyao 品牌行（r5 去重守护；原生标题栏品牌不动）")

# r7：版本/资源 rail 旧大品牌行删除；首页内容区保留紧凑品牌块；上方名称仍在原生标题栏。
check("def _build_rail_brand(" not in source and "def _build_rail_brand_block(" not in source,
      "r7 删除版本/资源侧栏旧大品牌行及临时 rail 品牌块，不保留空品牌容器")
check("self._build_rail_brand(rail)" not in source and "self._build_rail_brand_block(rail)" not in source,
      "版本/资源页不再调用 rail 品牌行")
check("def _build_home_brand_block(" not in source
      and "self._build_home_brand_block(left)" not in source,
      "r7.9 首页左列顶部「小 Logo + Qingyao 名称」品牌条已整条删除，也不再保留构建方法")
check(source.count("text=ui_text.BRAND") == 0,
      "r7.9 Tk 应用内容区不再渲染 Qingyao 名称文字（名称只在系统原生标题栏）")
versions_start = source.index("def _build_versions_page(")
versions_end = source.index("def _build_resources_page(", versions_start)
versions_src = source[versions_start:versions_end]
check("_build_rail_brand" not in versions_src and "_build_home_brand_block" not in versions_src,
      "版本页侧栏不再显示品牌行，原版游戏上方保持干净")
check('ttk.Label(rail, text="◆ 原版游戏"' in versions_src and 'padx=14, pady=(12, 6)' in versions_src,
      "版本页 rail 首个内容仍为原版游戏标题，顶部间距保持 r6 安全节奏")
resources_start = source.index("def _build_resources_page(")
resources_end = source.index("def _build_mods_page(", resources_start)
resources_src = source[resources_start:resources_end]
check("_build_rail_brand" not in resources_src and "_build_home_brand_block" not in resources_src,
      "资源页侧栏不再显示品牌行")
check('ttk.Label(rail, text="◆ 原版游戏"' in resources_src and 'padx=14, pady=(12, 6)' in resources_src,
      "资源页 rail 首个内容仍为原版游戏标题，顶部间距保持 r6 安全节奏")
home_start = source.index("def _build_home_page(")
home_end = source.index("def _build_resources_page(", home_start)
home_src = source[home_start:home_end]
check("self.home_brand_block" not in home_src,
      "r7.9 首页左列不再有 home_brand_block 容器，账户卡上移后不留空白行")
check("acct.grid(row=0, column=0, sticky=\"ew\")" in home_src
      and 'launch.grid(row=2, column=0, sticky="ew", pady=(14, 0))' in home_src,
      "r7.9 账户卡回到第 0 行即左列首行，启动卡第 2 行仍落底，中间由弹性行撑开")
check("root.title(LAUNCHER_NAME)" in source,
      "Windows 原生窗口标题文字保留，不把标题栏品牌移入应用内容区")
check("_apply_window_icon(root)" in source[source.index("def run_gui("):],
      "Windows 原生标题栏图标保留，不自定义或替换系统窗口图标")
check("self.root.overrideredirect" not in source and "root.overrideredirect" not in source,
      "r7 不使用 overrideredirect 隐藏原生标题栏")
check("def _build_window_controls" not in source and "def _toggle_maximize" not in source,
      "r7 不自绘最小化/最大化/关闭按钮，不重绑系统窗口控制逻辑")
check('self.root.protocol("WM_DELETE_WINDOW", self._on_close)' in source,
      "原生关闭协议仍绑定既有 _on_close，系统关闭行为未被替换")
check("root.title(" not in build_ui_src and "iconbitmap" not in build_ui_src,
      "应用 UI 构建层不改动原生窗口标题/图标与系统控制按钮")

print()
if FAILURES:
    print(f"r6 背景/加载/诊断守护测试失败：{len(FAILURES)} 项")
    for msg in FAILURES:
        print(" -", msg)
    sys.exit(1)
print("R6_BG_LOADING_DIAG_ALL_PASSED")
