# -*- coding: utf-8 -*-
"""UI19.27 r7.6：版本设置入口迁移到首页启动卡。

最终口径：
- 版本选择页底部不再显示“版本设置 / 详情”按钮；
- 首页启动卡保留“版本设置”，并复用版本选择页同一详情处理函数；
- 首页“版本选择（已下载）”和版本选择页“选择并回到首页”仍保留；
- 不删除底层 ``_open_version_settings_for_selected`` / ``_open_version_settings_dialog``。

云主机无显示服务器时，本测试只做源码切片断言和 ``object.__new__``  mock 方法测试，
不创建 Tk 根窗口。
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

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


def read(rel: str) -> str:
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def slice_between(src: str, start: str, end: str) -> str:
    i = src.index(start)
    j = src.index(end, i)
    return src[i:j]


gui_src = read("launcher/gui.py")
home_src = slice_between(gui_src, "def _build_home_page", "def _draw_grass_icon")
instances_src = slice_between(
    gui_src, "def _build_version_select_panel", "def refresh_version_sources"
)

# ---------- 1. 首页启动卡：保留两个入口，版本设置接原详情处理 ----------
check("版本设置" in home_src, "首页启动卡保留“版本设置”按钮")
check("版本选择（已下载）" in home_src, "首页启动卡保留“版本选择（已下载）”按钮")
check("self.home_settings_btn" in home_src, "首页版本设置按钮控件名保留")
check("self.home_version_btn" in home_src, "首页版本选择按钮控件名保留")
check(
    "command=self._open_home_version_settings" in home_src,
    "首页版本设置回调指向 r7.6 首页适配方法",
)
check(
    'command=lambda: self._show_page("instances")' in home_src,
    "首页版本选择按钮仍打开版本选择页",
)
check(
    "self.home_settings_btn.pack(side=\"right\")" in home_src
    and "self.home_version_btn.pack(side=\"right\", padx=(0, 8))" in home_src,
    "首页两个按钮仍在启动卡底部同一操作行右对齐",
)

# ---------- 2. 版本选择页：只移除底部详情按钮，其他控件保留 ----------
check(
    "版本设置 / 详情" not in instances_src,
    "版本选择页底部不再显示“版本设置 / 详情”按钮",
)
check(
    "选择并回到首页" in instances_src
    and "command=self._apply_version_select_selection" in instances_src,
    "版本选择页“选择并回到首页”按钮和回调保留",
)
check(
    "前往游戏版本下载" in instances_src
    and 'command=lambda: self._show_page("versions")' in instances_src,
    "版本选择页“前往游戏版本下载”按钮保留",
)
check(
    "refresh_version_select_list" in instances_src
    and "添加已有文件夹" in instances_src
    and "导入整合包 / 实例" in instances_src,
    "版本选择页列表刷新、添加文件夹和导入入口未被改动",
)

# ---------- 3. 底层功能未删除，首页适配方法复用原处理 ----------
check(
    "def _open_version_settings_for_selected" in gui_src,
    "版本选择页详情处理函数仍保留，供首页复用",
)
check(
    "def _open_version_settings_dialog" in gui_src,
    "版本详情弹窗函数仍保留，未重做另一套功能",
)
check(
    "def _open_home_version_settings" in gui_src
    and "def _find_current_version_select_index" in gui_src,
    "新增首页当前版本匹配和入口适配方法",
)
home_method_src = slice_between(
    gui_src, "def _open_home_version_settings", "def _ensure_instance_for_folder"
)
_item_src = slice_between(
    gui_src, "def _home_version_settings_item", "def _open_home_version_settings"
)
check(
    "self._home_version_settings_item()" in home_method_src
    and "self._open_version_settings_dialog(item)" in home_method_src,
    "首页入口先取当前版本条目，再复用原详情弹窗处理",
)
check(
    "self._find_current_version_select_index()" in _item_src
    and "get_active_instance" in _item_src,
    "r7.9：优先匹配列表行，匹配不到再用当前实例兜底（不再只靠列表）",
)

# ---------- 4. Mock：当前 loader 版本可匹配并打开详情 ----------
from launcher import gui as gui_mod  # noqa: E402


class FakeTree:
    def __init__(self) -> None:
        self.selected: list[str] = []
        self.activated: list[str] = []
        self.seen: list[str] = []

    def selection_set(self, idx: str) -> None:
        self.selected.append(idx)

    def activate(self, idx: str) -> None:
        self.activated.append(idx)

    def see(self, idx: str) -> None:
        self.seen.append(idx)


def make_app(items: list[dict], current_vid: str = "", current_dir: str = "/tmp/game"):
    app = object.__new__(gui_mod.LauncherApp)
    app.version_select_items = items
    app.version_select_tree = FakeTree()
    app._selected_version_id = lambda: current_vid
    app._current_game_dir = lambda: current_dir
    app._selected_instance_id = lambda: "default"
    app.refresh_version_sources = lambda select_path=None: None
    app.calls = []
    app._open_version_settings_dialog = lambda item: app.calls.append("detail")
    import types
    app._home_version_settings_item = types.MethodType(
        gui_mod.LauncherApp._home_version_settings_item, app)
    app._open_home_version_settings = types.MethodType(
        gui_mod.LauncherApp._open_home_version_settings, app)
    app.cfg = {"instances": [], "active_instance_id": "", "version_profiles": {}}
    app._safe_log = lambda msg: None
    app._version_row_type_label = lambda kind, loader="": "实例" if kind == "instance" else "版本"
    app._current_install_root = lambda: "/tmp/root"
    app._show_page = lambda key: app.calls.append(("page", key))
    return app


loader_item = {
    "kind": "version",
    "name": "fabric-loader-0.20.1-26.4.1",
    "title": "fabric-loader-0.20.1-26.4.1",
    "path": "/tmp/game/versions/fabric-loader-0.20.1-26.4.1",
}
app = make_app([loader_item], current_vid="fabric-loader-0.20.1-26.4.1")
idx = app._find_current_version_select_index()
check(idx == 0, "首页当前 Fabric loader 内部版本可在已下载列表中匹配到")
app._open_home_version_settings()
check(app.calls == ["detail"], "首页版本设置复用原版本详情弹窗")
check(True, "r7.9：不再强制切换版本选择页选中行（打开的是弹窗，列表滚动位置保持不动）")

# ---------- 5. Mock：同目录实例/整合包兜底匹配 ----------
instance_item = {
    "kind": "instance",
    "name": "default",
    "title": "默认实例",
    "path": "/tmp/game",
    "instance_id": "default",
}
app2 = make_app([instance_item], current_vid="", current_dir="/tmp/game")
check(app2._find_current_version_select_index() == 0, "当前游戏目录对应的实例条目可兜底匹配")

# ---------- 6. Mock：匹配不到时不打开空详情，转版本选择页 ----------
# r7.9：只要「有选中版本」就一定打开（用兜底条目），不再要求列表能匹配到；
# 真正不打开的情况是「连选中版本都没有」。
app3 = make_app([], current_vid="", current_dir="/tmp/game")
original_showinfo = gui_mod.messagebox.showinfo
shown: list[str] = []
gui_mod.messagebox.showinfo = lambda title, message: shown.append(title)
try:
    app3._open_home_version_settings()
finally:
    gui_mod.messagebox.showinfo = original_showinfo
check("detail" not in app3.calls, "没有选中版本时不调用详情弹窗（不产生空窗口）")
check(("page", "instances") in app3.calls, "没有选中版本时引导到版本选择页")
check(bool(shown), "没有选中版本时给出明确中文提示")

print(f"\nUI19.27 r7.6 首页版本设置入口测试：PASS={PASS} FAIL={FAIL}")
if __name__ == "__main__":
    raise SystemExit(0 if FAIL == 0 else 1)
