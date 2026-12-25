# -*- coding: utf-8 -*-
"""r7 守护测试：版本/资源 rail 旧大品牌行删除，首页保留紧凑品牌块，原生标题栏不动。

用户最终口径：版本下载页左侧“原版游戏”上方的大 Logo+大 Qingyao 必须删除；上方原生标题栏
名称保留；首页内容区放置“放大 Logo + 不变字号名称”的品牌组合。窗口控制按钮风险高，不做
自定义标题栏。云主机无法真实创建 Windows Tk 窗口，因此本测试只做源码静态契约、模块导入和
资源存在性检查，不伪造 Windows 截图，也不声称已验证真实标题栏拖动/缩放/任务栏行为。
"""
from __future__ import annotations

import ast
import os
import sys
from unittest.mock import MagicMock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from launcher import branding  # noqa: E402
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


def read_gui() -> str:
    with open(os.path.join(ROOT, "launcher", "gui.py"), encoding="utf-8") as f:
        return f.read()


source = read_gui()
tree = ast.parse(source, filename="launcher/gui.py")
method_names = {
    node.name
    for node in ast.walk(tree)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
}

# ---------------- 1. r7：版本/资源 rail 旧大品牌行删除，首页品牌块保留 ----------------
check("def _build_rail_brand(" not in source,
      "Tk 源码不再定义 r6 侧栏大品牌行构建函数")
check("def _build_rail_brand_block(" not in source,
      "Tk 源码不再保留曾临时放在 rail 的紧凑品牌块方法")
check("_build_rail_brand" not in method_names,
      "AST 中不存在任何 _build_rail_brand* rail 品牌方法")
check("self._build_rail_brand(rail)" not in source,
      "版本/资源 rail 不再调用旧大品牌行")
check("self._build_rail_brand_block(rail)" not in source,
      "版本/资源 rail 不再调用临时 rail 品牌块")
check("def _build_home_brand_block(" not in source,
      "r7.9 首页内容区品牌块构建方法已删除")
check("_build_home_brand_block" not in method_names,
      "AST 中不再存在 _build_home_brand_block 方法")
check("self._build_home_brand_block(left)" not in source,
      "首页左列不再调用品牌块")
check(source.count("text=ui_text.BRAND") == 0,
      "Tk 应用内容区不再渲染 Qingyao 文字（r7.9 删掉账户卡上方那一行）")
check('FONT_BOLD = ("Microsoft YaHei UI", 10, "bold")' in source,
      "品牌名称继续使用既有 10pt FONT_BOLD，不恢复 18pt 超大标题")

versions_start = source.index("def _build_versions_page(")
versions_end = source.index("def _build_resources_page(", versions_start)
versions_src = source[versions_start:versions_end]
check("_build_rail_brand" not in versions_src,
      "版本页 rail 不调用任何 rail 品牌行")
check("_build_home_brand_block" not in versions_src,
      "版本页 rail 不放置首页品牌块，避免“原版游戏”上方再次出现品牌行")
check('ttk.Label(rail, text="◆ 原版游戏"' in versions_src,
      "版本页 rail 仍保留原版游戏标题作为首个内容")
check("padx=14, pady=(12, 6)" in versions_src,
      "版本页 rail 标题顶部间距保持 r6 安全节奏，不挤压下方内容")

resources_start = source.index("def _build_resources_page(")
resources_end = source.index("def _build_mods_page(", resources_start)
resources_src = source[resources_start:resources_end]
check("_build_rail_brand" not in resources_src,
      "资源页 rail 不调用任何 rail 品牌行")
check("_build_home_brand_block" not in resources_src,
      "资源页 rail 不放置首页品牌块")
check('ttk.Label(rail, text="◆ 原版游戏"' in resources_src,
      "资源页 rail 仍保留原版游戏标题作为首个内容")
check("padx=14, pady=(12, 6)" in resources_src,
      "资源页 rail 标题顶部间距保持 r6 安全节奏，不挤压下方内容")

home_start = source.index("def _build_home_page(")
home_end = source.index("def _build_resources_page(", home_start)
home_src = source[home_start:home_end]
check("self.home_brand_block" not in home_src,
      "r7.9 首页左列不再挂品牌块容器")
check('left.rowconfigure(0, weight=0)' in home_src,
      "r7.9 左列第 0 行留给账户卡（首行），不再被品牌块占位")
check('left.grid(row=0, column=0, sticky="nsew", padx=(14, 10), pady=(4, 14))' in home_src,
      "r7.1 首页左列顶部留白收紧，左右列边距保持 r7")
check('acct = ttk.Frame(left, style="CardBox.TFrame", padding=16)' in home_src,
      "账户卡内容列保持 16px 内边距，作为品牌块水平对齐基准")
check("acct.grid(row=0, column=0, sticky=\"ew\")" in home_src,
      "r7.9 账户卡上移到左列第 0 行，成为第一个可见控件")
check('launch.grid(row=2, column=0, sticky="ew", pady=(14, 0))' in home_src,
      "启动卡上移到第 2 行，仍落底且布局整体紧凑")
check(home_src.index("acct.grid(row=0") < home_src.index("launch.grid(row=2"),
      "账户卡构建在启动卡之前，顺序保持")

check("def _load_brand_logo_photo(" not in source,
      "r7.9 品牌 Logo 加载方法一并删除，不留死代码")
check('FONT_BOLD = ("Microsoft YaHei UI", 10, "bold")' in source,
      "字体常量保留（账户卡等处仍在用），不因删品牌条而改动")

# 未绑定实例只验证方法面，不创建 Tk 根窗口。
app = gui.LauncherApp.__new__(gui.LauncherApp)
check(not hasattr(app, "_build_home_brand_block"),
      "r7.9 LauncherApp 不再具备首页品牌块方法")
check(not hasattr(app, "_load_brand_logo_photo"),
      "r7.9 LauncherApp 不再具备品牌 Logo 加载方法")
check(not hasattr(app, "_build_rail_brand"),
      "LauncherApp 实例不再具备旧 rail 大品牌行方法")
check(not hasattr(app, "_build_rail_brand_block"),
      "LauncherApp 实例不再具备临时 rail 品牌块方法")
check(os.path.getsize(branding.logo_head_path()) > 10000,
      "首页品牌块使用的高清 Logo 资源存在且非空")

# ---------------- 2. 原生标题栏 / 系统窗口按钮不得被改造 ----------------
check("root.title(LAUNCHER_NAME)" in source,
      "Windows 原生窗口标题文字保留")
run_start = source.index("def run_gui(")
run_src = source[run_start:]
check("_apply_window_icon(root)" in run_src,
      "run_gui 仍调用原生窗口图标设置，不替换为自绘标题栏图标")
check("self.root.overrideredirect" not in source and "root.overrideredirect" not in source,
      "主窗口不使用 overrideredirect 隐藏原生标题栏")
check("def _build_window_controls" not in method_names,
      "不存在自绘窗口控制按钮容器")
check("def _toggle_maximize" not in method_names,
      "不存在自绘最大化/还原切换逻辑")
check('self.root.protocol("WM_DELETE_WINDOW", self._on_close)' in source,
      "原生关闭协议仍绑定既有 _on_close，系统关闭行为未被替换")
check("root.resizable(False, False)" in source,
      "r6 既有固定窗口尺寸策略保留，r7 不借标题栏改造改变窗口行为")

# 原生标题栏图标资源仍在包内，供 Windows 标题栏/任务栏使用。
check(os.path.isfile(branding.logo_head_path()),
      "原生标题栏 PNG 图标资源存在")
check(os.path.isfile(branding.logo_ico_path()),
      "原生标题栏/任务栏 ICO 图标资源存在")

# ---------------- 3. r6 安全布局与修复锚点不回退 ----------------
check('more.pack(side="left", padx=(12, 0), pady=0)' in source,
      "设置页/导航栏“更多”仍紧邻设置导航项，不移动到窗口最右侧")
check("more = tk.Menubutton(center_frame" in source,
      "“更多”仍位于导航 center_frame，而不是自绘窗口控制栏")
check("CONSOLE_DEBUG_MESSAGES" in open(
    os.path.join(ROOT, "launcher", "diagnostics.py"), encoding="utf-8").read(),
    "r6 高频诊断日志默认降噪白名单保留")
check("def _on_mousewheel(" in source,
      "r6 滚轮事件入口保留，未因品牌行删除而移除")

# ---------------- 4. r7：版本下载页分组默认全部收起，最新卡片保留 ----------------
check("self.version_group_expanded: dict[str, bool] = {}" in source,
      "版本分组初始展开状态为空，正式版不再默认展开")
render_cards_start = source.index("def _render_version_cards(")
render_cards_end = source.index("def _build_version_group_bar(", render_cards_start)
render_cards_src = source[render_cards_start:render_cards_end]
check("self._render_latest_version_card(latest)" in render_cards_src,
      "最新版本卡片在分组列表前独立渲染，不随正式版分组收起而隐藏")
check("version_group_expanded[" not in render_cards_src
      and "version_group_expanded.update" not in render_cards_src,
      "渲染版本清单时不强制写入任何分组展开状态")

build_bar_start = source.index("def _build_version_group_bar(")
build_bar_end = source.index("def _toggle_version_group(", build_bar_start)
build_bar_src = source[build_bar_start:build_bar_end]
check("bool(self.version_group_expanded.get(key, False))" in build_bar_src,
      "每个分组条默认按 False 收起，未记录状态的分组不展开")
check('text="▼" if expanded else "▶"' in build_bar_src,
      "分组箭头随展开/收起状态切换")

apply_start = source.index("def _apply_versions_to_ui(")
apply_end = source.index("def _start_version_fetch(", apply_start)
apply_src = source[apply_start:apply_end]
check("self._render_version_cards(full)" in apply_src,
      "缓存/远程清单应用后仍走统一分组渲染")
check("version_group_expanded[" not in apply_src
      and "version_group_expanded.update" not in apply_src,
      "刷新版本清单不自动展开正式版或其他分组")

refresh_page_start = source.index("def _refresh_page_content(")
refresh_page_end = source.index("def _refresh_all(", refresh_page_start)
refresh_page_src = source[refresh_page_start:refresh_page_end]
check("self._render_version_cards(self.version_all_versions)" in refresh_page_src,
      "切回版本页时重渲染现有清单，但不重置/强制展开分组状态")

# 用 MagicMock 演练点击正式版分组：首次展开、再次收起；不创建真实 Tk 窗口。
toggle_app = gui.LauncherApp.__new__(gui.LauncherApp)
toggle_app.version_group_expanded = {}
toggle_app.version_group_rendered = {}
toggle_app.version_group_items = {"release": [{"id": "26.4.1", "type": "release"}]}
toggle_bar = MagicMock()
toggle_arrow = MagicMock()
toggle_body = MagicMock()
toggle_app.version_group_headers = {"release": (toggle_bar, toggle_arrow)}
toggle_app.version_group_bodies = {"release": toggle_body}
toggle_app.root = MagicMock()
toggle_app._render_version_group_body = MagicMock()
toggle_app._sync_scroll_page_height = MagicMock()
toggle_app._force_page_redraw = MagicMock()
toggle_app._redraw_page_now = MagicMock()
toggle_app._toggle_version_group("release")
check(toggle_app.version_group_expanded.get("release") is True,
      "点击正式版分组后记录为展开")
toggle_arrow.configure.assert_any_call(text="▼")
check(toggle_body.pack.called, "首次点击后正式版分组体执行 pack 显示")
check(toggle_app._render_version_group_body.called,
      "首次展开时懒渲染正式版版本条目")
toggle_app._toggle_version_group("release")
check(toggle_app.version_group_expanded.get("release") is False,
      "再次点击正式版分组后记录为收起")
toggle_arrow.configure.assert_any_call(text="▶")
check(toggle_body.pack_forget.called, "再次点击后正式版分组体执行 pack_forget 隐藏")

# 用 mock 数据验证渲染入口：最新 26.4.1 卡片保留，四个分组条均构建且不自动展开。
render_app = gui.LauncherApp.__new__(gui.LauncherApp)
render_app.version_group_expanded = {}
render_app.version_group_rendered = {}
render_app.version_group_bodies = {}
render_app.version_group_headers = {}
render_app.version_group_items = {}
render_app.version_group_visible_limit = {}
render_app.version_installed_ids = set()
render_app.version_cards_frame = MagicMock()
render_app.version_cards_frame.winfo_children.return_value = []
render_app.version_latest_card = MagicMock()
render_app.version_latest_card.winfo_children.return_value = []
render_app._scan_installed_versions = MagicMock(return_value=set())
render_app._render_latest_version_card = MagicMock()
render_app._build_version_group_bar = MagicMock()
sample_versions = [
    {"id": "26.4.1", "type": "release", "releaseTime": "2026-12-17 14:36"},
    {"id": "25w02a", "type": "snapshot", "releaseTime": "2025-01-01 00:00"},
    {"id": "b1.7.3", "type": "old_beta", "releaseTime": "2011-10-26 00:00"},
    {"id": "25w14craftmine", "type": "snapshot", "releaseTime": "2025-04-01 00:00"},
]
render_app._render_version_cards(sample_versions)
check(render_app._render_latest_version_card.call_count == 1,
      "版本清单渲染时顶部最新版本卡片仍调用一次")
latest_arg = render_app._render_latest_version_card.call_args.args[0]
check(latest_arg is not None and latest_arg.get("id") == "26.4.1"
      and latest_arg.get("type") == "release",
      "最新版本卡片数据为 26.4.1 正式版")
built_group_keys = [call.args[0] for call in render_app._build_version_group_bar.call_args_list]
check(all(key in built_group_keys for key in ("release", "snapshot", "old", "april_fools")),
      "正式版/预览版/远古版/愚人节版四个分组条均保留构建")
check(render_app.version_group_expanded == {},
      "渲染完成后不会把任何分组自动标记为展开")

print()
if FAIL:
    print(f"R7_BRAND_TITLEBAR_GUARD_FAILED: PASS={PASS} FAIL={FAIL}")
    sys.exit(1)
print(f"R7_BRAND_TITLEBAR_GUARD_ALL_PASSED: PASS={PASS} FAIL=0")
