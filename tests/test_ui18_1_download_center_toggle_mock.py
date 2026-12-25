"""UI18.1 下载中心 toggle / 切页收起的无显示环境 mock 测试。

云端 Xvfb + 当前 Tk 组合下经典 tk.Label 构造会触发 XCB abort，无法实例化完整
LauncherApp；本测试用 MagicMock 替换 Tk 控件，只验证下载中心状态机和切页钩子。
完整 Tk 渲染回归仍需 Windows 实机或可用 X 显示环境执行。
"""
import os
import sys
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from launcher import gui  # noqa: E402

FAILURES = []


def check(cond: bool, msg: str) -> None:
    print(("PASS" if cond else "FAIL"), "-", msg)
    if not cond:
        FAILURES.append(msg)


def make_app() -> gui.LauncherApp:
    app = gui.LauncherApp.__new__(gui.LauncherApp)
    app.root = MagicMock()
    app.download_tasks = {}
    app.download_panel_visible = False
    app.download_panel_expanded = False
    app.current_page = "home"
    app.download_panel = MagicMock()
    app.bottom_bar = MagicMock()
    app.body_frame = MagicMock()
    app.download_entry_btn = MagicMock()
    app.download_entry_badge = MagicMock()
    app._update_download_entry = MagicMock()
    return app


# ---------------- 面板显示/隐藏 ----------------
app = make_app()
app._download_panel_show()
check(app.download_panel.pack.called, "展开下载中心时调用 pack 挂载面板")
app.download_panel.pack.assert_called_once_with(
    side="bottom", fill="x", after=app.bottom_bar
)
check(app.download_panel_visible is True, "展开后 download_panel_visible 为 True")
check(app.body_frame.pack_forget.called and app.body_frame.pack.called,
      "展开时重排主体区域，避免面板被压缩")

app.download_tasks["t1"] = {"status": "running", "progress": 40, "max": 100}
app._download_panel_hide()
check(app.download_panel.pack_forget.called, "隐藏下载中心时执行 pack_forget")
check(app.download_panel_visible is False, "隐藏后 download_panel_visible 为 False")
check(app.download_panel_expanded is False, "隐藏后展开状态复位")
check(app.download_tasks["t1"]["status"] == "running", "隐藏面板不取消后台下载任务")
check(app._update_download_entry.called, "隐藏后按任务状态刷新入口角标")

# ---------------- 入口 toggle 路由 ----------------
app = make_app()
app._open_download_center = MagicMock()
app._download_panel_hide = MagicMock()
app._toggle_download_center()
check(app._open_download_center.called, "初始隐藏时点击入口调用展开")
app.download_panel_visible = True
app._toggle_download_center()
check(app._download_panel_hide.called, "展开时再次点击同一入口调用隐藏")

# ---------------- 面板内按钮跳转 ----------------
app = make_app()
app._download_panel_hide = MagicMock()
app._show_page = MagicMock()
app._go_download_versions_from_center()
check(app._download_panel_hide.called, "“去下载游戏版本”先收起下载中心")
app._show_page.assert_called_once_with("versions")
check(app._show_page.call_count == 1, "“去下载游戏版本”跳转到版本下载页")

# ---------------- 切页/切分类自动收起 ----------------
app = make_app()
app._hide_download_panel_if_visible = MagicMock()
app.pages = {"home": MagicMock()}
app.nav_buttons = {}
app._sync_scroll_page_height = MagicMock()
app._redraw_page_now = MagicMock()
app._schedule_bg_apply = MagicMock()
app._force_page_redraw = MagicMock()
app._record_page_switch = MagicMock()
app._refresh_home_page = MagicMock()
app._perf_mode = False
app.current_page = "versions"
app._show_page("home")
check(app._hide_download_panel_if_visible.called, "点击顶部导航切页时自动收起下载中心")
check(app.current_page == "home", "切页状态更新为目标首页")
check(app.pages["home"].tkraise.called, "目标页面被提升显示")
check(app._refresh_home_page.called, "首页切换后执行首页刷新")

app = make_app()
app._hide_download_panel_if_visible = MagicMock()
app.version_panels = {"game": MagicMock(), "maint": MagicMock()}
app.version_rail_buttons = {}
app._sync_scroll_page_height = MagicMock()
app._force_page_redraw = MagicMock()
app._show_version_category("game")
check(app._hide_download_panel_if_visible.called, "切换版本页左侧分类时自动收起下载中心")
check(app.version_panels["game"].grid.called, "版本分类目标面板显示")
check(app.version_panels["maint"].grid_remove.called, "其他版本分类面板隐藏")

app = make_app()
app._hide_download_panel_if_visible = MagicMock()
app.resource_panels = {"saves": MagicMock(), "mods": MagicMock()}
app.resource_rail_buttons = {}
app._sync_scroll_page_height = MagicMock()
app._force_page_redraw = MagicMock()
app.refresh_resource_category = MagicMock()
app._ensure_online_resource_browser = MagicMock()
app.current_page = "resources"
app._show_resource_category("saves")
check(app._hide_download_panel_if_visible.called, "切换资源页分类时自动收起下载中心")
check(app.resource_panels["saves"].grid.called, "地图分类面板显示")
check(app.resource_panels["mods"].grid_remove.called, "其他资源分类面板隐藏")
app.refresh_resource_category.assert_called_once_with("saves")

# ---------------- 入口角标/高亮 ----------------
app = make_app()
del app._update_download_entry
app._current_game_dir = MagicMock(return_value="/tmp/mc-game")
app.download_tasks = {"t1": {"status": "running", "progress": 40, "max": 100}}
with patch.object(gui.mc_icons, "icon_photo", return_value=None):
    app._update_download_entry(app.download_tasks["t1"])
check(app.download_entry_badge.configure.called, "运行中任务刷新入口角标")
badge_args = app.download_entry_badge.configure.call_args
check(badge_args and badge_args.kwargs.get("text") == "40%", "进度角标显示 40%")
check(app.download_entry_badge.place.called, "运行中角标定位到入口右上角")
check(app.download_entry_btn.configure.called, "运行中入口刷新高亮样式")

app = make_app()
del app._update_download_entry
app._current_game_dir = MagicMock(return_value="/tmp/mc-game")
app.download_tasks = {}
with patch.object(gui.mc_icons, "icon_photo", return_value=None):
    app._update_download_entry(None)
check(app.download_entry_badge.configure.called, "无任务时清空角标文本")
check(app.download_entry_badge.place_forget.called, "无任务时隐藏角标")

# ---------------- 源码接线与底部文案静态断言 ----------------
gui_path = os.path.join(ROOT, "launcher", "gui.py")
source = open(gui_path, "r", encoding="utf-8").read()
check('command=self._toggle_download_center' in source, "下载中心入口绑定 toggle 方法")
check('command=self._go_download_versions_from_center' in source,
      "空状态按钮绑定版本页跳转方法")
check("text=ui_text.FOOTER_NOTE" in source, "底部右侧使用锁定原文 FOOTER_NOTE（截图全文案）")
check('text="不含官方游戏文件"' not in source, "底部标签不再硬编码短文案")
check("仅使用 Python 标准库 · 不含官方游戏文件" not in source,
      "旧底部完整文案（无 PySide6 字样）已移除")
check("self.download_progress = ttk.Progressbar" in source,
      "真实下载中心任务进度条仍保留")
check("self.download_entry_btn = ttk.Button" in source,
      "左下角下载中心入口仍保留")
check("self.progress = ttk.Progressbar" not in source,
      "底部装饰性空进度槽控件已删除")

if FAILURES:
    print(f"UI18_1_DOWNLOAD_CENTER_TOGGLE_MOCK_FAILED: {len(FAILURES)}")
    raise SystemExit(1)
print("UI18_1_DOWNLOAD_CENTER_TOGGLE_MOCK_ALL_PASSED")
